"""Market data for the coin analyzer, from MEXC (works from anywhere) with Bybit as a fallback.
Returns candles, ticker, funding, open interest and the order book for any symbol the user types."""
import time
import httpx
import numpy as np
import pandas as pd

UA = {"User-Agent": "cryptopilot-analyzer"}
MEXC_IV = {"5min": "Min5", "15min": "Min15", "1h": "Min60", "4h": "Hour4", "1d": "Day1"}
BYBIT_IV = {"5min": "5", "15min": "15", "1h": "60", "4h": "240", "1d": "D"}
_c = httpx.Client(timeout=20, headers=UA)


def _norm(symbol):
    s = symbol.upper().replace("-", "").replace("_", "").replace("/", "")
    if not s.endswith("USDT"):
        s += "USDT"
    return s                                           # e.g. "SOL" -> "SOLUSDT"


def _df(ts, o, h, l, c, v):
    return pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=v),
                        index=pd.to_datetime(np.asarray(ts, dtype="int64"), unit="s"))


def mexc(sym, tf, limit=300):
    s = sym[:-4] + "_USDT"
    j = _c.get(f"https://contract.mexc.com/api/v1/contract/kline/{s}", params={"interval": MEXC_IV[tf]}).json()
    d = j.get("data") or {}
    if not d.get("time"):
        return None
    return _df(d["time"], d["open"], d["high"], d["low"], d["close"], d["vol"]).tail(limit)


def bybit(sym, tf, limit=300):
    r = _c.get("https://api.bybit.com/v5/market/kline",
               params=dict(category="linear", symbol=sym, interval=BYBIT_IV[tf], limit=limit)).json()
    rows = (r.get("result") or {}).get("list") or []
    if not rows:
        return None
    a = np.array([[float(x) for x in k[:6]] for k in rows[::-1]])
    now = time.time(); sec = {"5min": 300, "15min": 900, "1h": 3600, "4h": 14400, "1d": 86400}[tf]
    a = a[a[:, 0] / 1000 + sec <= now]
    return _df(a[:, 0] / 1000, a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]).tail(limit)


def candles(sym, tf, limit=300):
    sym = _norm(sym)
    for fn in (mexc, bybit):
        try:
            df = fn(sym, tf, limit)
            if df is not None and len(df) > 60:
                return df
        except Exception:
            pass
    return None


_cache = {}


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


def fear_greed():
    """Crypto Fear & Greed index (0-100). Free, works from anywhere. Cached 30 min."""
    def _fetch():
        d = _c.get("https://api.alternative.me/fng/", params={"limit": 1}).json()["data"][0]
        return dict(value=int(d["value"]), label=d.get("value_classification", ""))
    return _cached("fng", 1800, _fetch)


def long_short(symbol):
    """Binance global + top-trader long/short account ratio (1h). Works where Binance is reachable
    (e.g. the tablet); returns None where it is geo-blocked, so the agent abstains cleanly. Cached 5 min."""
    sym = _norm(symbol)

    def _fetch():
        g = _c.get("https://fapi.binance.com/futures/data/globalLongShortAccountRatio",
                   params=dict(symbol=sym, period="1h", limit=1)).json()
        t = _c.get("https://fapi.binance.com/futures/data/topLongShortPositionRatio",
                   params=dict(symbol=sym, period="1h", limit=1)).json()
        if not g or not t:
            return None
        return dict(crowd=float(g[0]["longShortRatio"]), top=float(t[0]["longShortRatio"]))
    return _cached("ls:" + sym, 300, _fetch)


def context(symbol):
    """Price, 24h change, funding, open interest and order-book imbalance. MEXC first, Bybit fallback."""
    sym = _norm(symbol); out = dict(symbol=sym, source=None)
    try:
        s = sym[:-4] + "_USDT"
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
        r = (_c.get("https://api.bybit.com/v5/market/tickers", params=dict(category="linear", symbol=sym)).json()
             ["result"]["list"][0])
        out.update(source="Bybit", price=float(r["lastPrice"]), chg24=float(r.get("price24hPcnt") or 0) * 100,
                   turnover=float(r.get("turnover24h") or 0), oi=float(r.get("openInterestValue") or 0),
                   funding=float(r.get("fundingRate") or 0) * 100, book_imbalance=0.0)
        return out
    except Exception:
        return out
