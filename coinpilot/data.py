"""Market data for CoinPilot. Candles / ticker / funding / order-book from MEXC (works almost anywhere) and
Bybit, with CoinGecko as a last-resort global fallback so the room still loads where MEXC/Bybit are geo-blocked.
Everything is cached briefly so the live room can poll a whole watchlist cheaply."""
import time
import httpx
import numpy as np
import pandas as pd

UA = {"User-Agent": "coinpilot"}
_c = httpx.Client(timeout=20, headers=UA)
_cache = {}

MEXC_IV = {"5min": "Min5", "15min": "Min15", "1h": "Min60", "4h": "Hour4", "1d": "Day1"}
BYBIT_IV = {"5min": "5", "15min": "15", "1h": "60", "4h": "240", "1d": "D"}
TF_SEC = {"1min": 60, "5min": 300, "15min": 900, "1h": 3600, "4h": 14400, "1d": 86400}
# CoinGecko: the `days` window fixes its candle size (1->5min region, 7->hourly, 30->4h). symbol->id for the majors.
CG_ID = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana", "BNB": "binancecoin", "XRP": "ripple",
         "DOGE": "dogecoin", "PEPE": "pepe", "ADA": "cardano", "AVAX": "avalanche-2", "LINK": "chainlink",
         "MATIC": "matic-network", "DOT": "polkadot", "TON": "the-open-network", "SHIB": "shiba-inu",
         "SUI": "sui", "APT": "aptos", "ARB": "arbitrum", "OP": "optimism", "LTC": "litecoin", "TRX": "tron"}
CG_DAYS = {"5min": 1, "15min": 1, "1h": 7, "4h": 30, "1d": 90}


def _cached(key, ttl, fn):
    now = time.time(); hit = _cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    try:
        val = fn()
    except Exception:
        val = hit[1] if hit else None
    _cache[key] = (now, val)
    return val


def norm(symbol):
    s = symbol.upper().replace("-", "").replace("_", "").replace("/", "")
    if s.endswith("USDT"):
        s = s[:-4]
    return s                                               # bare coin, e.g. "SOL"


def _df(ts, o, h, l, c, v):
    return pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=v),
                        index=pd.to_datetime(np.asarray(ts, dtype="int64"), unit="s"))


def _mexc(coin, tf, limit):
    s = coin + "_USDT"
    j = _c.get(f"https://contract.mexc.com/api/v1/contract/kline/{s}", params={"interval": MEXC_IV[tf]}).json()
    d = j.get("data") or {}
    if not d.get("time"):
        return None
    return _df(d["time"], d["open"], d["high"], d["low"], d["close"], d["vol"]).tail(limit)


def _bybit(coin, tf, limit):
    r = _c.get("https://api.bybit.com/v5/market/kline",
               params=dict(category="linear", symbol=coin + "USDT", interval=BYBIT_IV[tf], limit=limit)).json()
    rows = (r.get("result") or {}).get("list") or []
    if not rows:
        return None
    a = np.array([[float(x) for x in k[:6]] for k in rows[::-1]])
    now = time.time(); sec = TF_SEC[tf]
    a = a[a[:, 0] / 1000 + sec <= now]
    return _df(a[:, 0] / 1000, a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]).tail(limit)


def _coingecko(coin, tf, limit):
    cid = CG_ID.get(coin)
    if not cid:
        return None
    days = CG_DAYS.get(tf, 7)
    rows = _c.get(f"https://api.coingecko.com/api/v3/coins/{cid}/ohlc",
                  params=dict(vs_currency="usd", days=days)).json()
    if not isinstance(rows, list) or not rows:
        return None
    a = np.array([[float(x) for x in r] for r in rows])     # [ms, o, h, l, c]
    df = _df(a[:, 0] / 1000, a[:, 1], a[:, 2], a[:, 3], a[:, 4], np.zeros(len(a)))
    return df.tail(limit)


def candles(symbol, tf, limit=300):
    coin = norm(symbol)
    return _cached(f"k:{coin}:{tf}:{limit}", 45, lambda: _candles(coin, tf, limit))


def _candles(coin, tf, limit):
    for fn in (_mexc, _bybit, _coingecko):
        try:
            df = fn(coin, tf, limit)
            if df is not None and len(df) > 60:
                return df
        except Exception:
            pass
    return None


# ---- free-form chart history: any timeframe, any date (the full-screen chart viewer) ----
CH_TF = {  # key: (seconds, MEXC contract interval, MEXC spot interval)
    "1m": (60, "Min1", "1m"), "5m": (300, "Min5", "5m"), "15m": (900, "Min15", "15m"), "30m": (1800, "Min30", "30m"),
    "1h": (3600, "Min60", "60m"), "4h": (14400, "Hour4", "4h"), "1D": (86400, "Day1", "1d"),
    "1W": (604800, "Week1", "1W"), "1M": (2592000, "Month1", "1M")}


def chart_history(symbol, tf="1h", end=0, bars=400):
    """Candles [[ts,o,h,l,c,v],...] ending at `end` (unix sec, 0 = now). MEXC futures, then MEXC spot
    (spot goes back further, e.g. BTC to 2017). Returns (rows, source)."""
    coin = norm(symbol)
    if tf not in CH_TF:
        tf = "1h"
    bars = max(20, min(1500, int(bars or 400)))
    now = int(time.time())
    end = int(end or 0)
    live = not end or end >= now - CH_TF[tf][0]
    end = now if live else end
    key = f"ch:{coin}:{tf}:{bars}:{0 if live else end}"
    return _cached(key, 30 if live else 86400, lambda: _chart_history(coin, tf, end, bars))


def _chart_history(coin, tf, end, bars):
    sec, civ, siv = CH_TF[tf]
    start = end - sec * (bars + 2)
    rows = []
    try:
        j = _c.get(f"https://contract.mexc.com/api/v1/contract/kline/{coin}_USDT",
                   params=dict(interval=civ, start=start, end=end)).json()
        d = j.get("data") or {}
        if d.get("time"):
            rows = [[int(d["time"][i]), float(d["open"][i]), float(d["high"][i]), float(d["low"][i]),
                     float(d["close"][i]), float(d["vol"][i])] for i in range(len(d["time"]))]
    except Exception:
        rows = []
    src = "MEXC futures"
    # futures listing is younger than spot: if the window starts before what futures have, try spot
    if len(rows) < bars * 0.6:
        try:
            r = _c.get("https://api.mexc.com/api/v3/klines",
                       params=dict(symbol=coin + "USDT", interval=siv, startTime=start * 1000,
                                   endTime=end * 1000, limit=1000)).json()
            if isinstance(r, list) and len(r) > len(rows):
                rows = [[int(k[0] / 1000), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])] for k in r]
                src = "MEXC spot"
        except Exception:
            pass
    rows = [k for k in rows if k[0] <= end][-bars:]
    return rows, src


def minute_bars(symbol, since_ms):
    """1-minute candles since a timestamp, for tracking demo trades (MEXC then Bybit)."""
    coin = norm(symbol)
    try:
        s = coin + "_USDT"
        j = _c.get(f"https://contract.mexc.com/api/v1/contract/kline/{s}", params={"interval": "Min1"}).json()
        d = j.get("data") or {}
        if d.get("time"):
            a = np.array([[d["time"][i] * 1000, d["open"][i], d["high"][i], d["low"][i], d["close"][i], d["vol"][i]]
                          for i in range(len(d["time"]))], float)
            return a[a[:, 0] >= since_ms]
    except Exception:
        pass
    try:
        r = _c.get("https://api.bybit.com/v5/market/kline",
                   params=dict(category="linear", symbol=coin + "USDT", interval="1", limit=200)).json()
        rows = (r.get("result") or {}).get("list") or []
        if rows:
            a = np.array([[float(x) for x in k[:6]] for k in rows[::-1]])
            return a[a[:, 0] >= since_ms]
    except Exception:
        pass
    return None


def tickers():
    """Every MEXC perpetual's 24h ticker in one call (the scanner's view of the whole market)."""
    return _cached("tickers", 60, lambda: _c.get("https://contract.mexc.com/api/v1/contract/ticker").json().get("data") or [])


def context(symbol):
    coin = norm(symbol)
    return _cached("ctx:" + coin, 45, lambda: _context(coin))


def _context(coin):
    out = dict(symbol=coin + "USDT", source=None)
    try:
        s = coin + "_USDT"
        t = (_c.get("https://contract.mexc.com/api/v1/contract/ticker", params={"symbol": s}).json().get("data")) or {}
        if t.get("lastPrice"):
            out.update(source="MEXC", price=float(t["lastPrice"]), chg24=float(t.get("riseFallRate") or 0) * 100,
                       turnover=float(t.get("amount24") or 0), oi=float(t.get("holdVol") or 0),
                       funding=float(t.get("fundingRate") or 0) * 100)
            dp = (_c.get("https://contract.mexc.com/api/v1/contract/depth/" + s).json().get("data")) or {}
            bids = sum(float(x[1]) for x in (dp.get("bids") or [])[:20]); asks = sum(float(x[1]) for x in (dp.get("asks") or [])[:20])
            out["book_imbalance"] = (bids - asks) / (bids + asks) if bids + asks else 0.0
            return out
    except Exception:
        pass
    try:
        r = (_c.get("https://api.bybit.com/v5/market/tickers", params=dict(category="linear", symbol=coin + "USDT")).json()
             ["result"]["list"][0])
        out.update(source="Bybit", price=float(r["lastPrice"]), chg24=float(r.get("price24hPcnt") or 0) * 100,
                   turnover=float(r.get("turnover24h") or 0), oi=float(r.get("openInterestValue") or 0),
                   funding=float(r.get("fundingRate") or 0) * 100, book_imbalance=0.0)
        return out
    except Exception:
        pass
    try:                                                   # last resort: CoinGecko price only (keeps the room alive)
        cid = CG_ID.get(coin)
        if cid:
            j = _c.get("https://api.coingecko.com/api/v3/simple/price",
                       params=dict(ids=cid, vs_currencies="usd", include_24hr_change="true")).json().get(cid, {})
            if j.get("usd"):
                out.update(source="CoinGecko", price=float(j["usd"]), chg24=float(j.get("usd_24h_change") or 0),
                           turnover=0.0, oi=0.0, funding=0.0, book_imbalance=0.0)
    except Exception:
        pass
    return out


def fear_greed():
    def _f():
        d = _c.get("https://api.alternative.me/fng/", params={"limit": 1}).json()["data"][0]
        return dict(value=int(d["value"]), label=d.get("value_classification", ""))
    return _cached("fng", 1800, _f)


def long_short(symbol):
    coin = norm(symbol)

    def _f():
        g = _c.get("https://fapi.binance.com/futures/data/globalLongShortAccountRatio",
                   params=dict(symbol=coin + "USDT", period="1h", limit=1)).json()
        t = _c.get("https://fapi.binance.com/futures/data/topLongShortPositionRatio",
                   params=dict(symbol=coin + "USDT", period="1h", limit=1)).json()
        if not g or not t:
            return None
        return dict(crowd=float(g[0]["longShortRatio"]), top=float(t[0]["longShortRatio"]))
    return _cached("ls:" + coin, 300, _f)


def reachable():
    """Which data sources answer from wherever this is running — for the /api/ping health badge."""
    out = {}
    for name, url in [("MEXC", "https://contract.mexc.com/api/v1/contract/ticker?symbol=BTC_USDT"),
                      ("Bybit", "https://api.bybit.com/v5/market/time"),
                      ("Binance", "https://fapi.binance.com/fapi/v1/time"),
                      ("CoinGecko", "https://api.coingecko.com/api/v3/ping"),
                      ("FearGreed", "https://api.alternative.me/fng/?limit=1")]:
        try:
            out[name] = _c.get(url, timeout=6).status_code == 200
        except Exception:
            out[name] = False
    return out
