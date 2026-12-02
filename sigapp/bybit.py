"""Bybit public REST (no keys): tradable crypto universe, closed klines, tickers, long/short ratio."""
import threading, time
import httpx
import numpy as np
import pandas as pd
from . import config as C

CAT = {"futures": "linear", "spot": "spot"}
IV = {"1min": "1", "5min": "5", "15min": "15", "1h": "60", "4h": "240", "1d": "D"}
TF_SEC = {"1min": 60, "5min": 300, "15min": 900, "1h": 3600, "4h": 14400, "1d": 86400}
NON_CRYPTO = {"stock", "ETF", "commodity", "forex"}
STABLE = {"USDC", "USDE", "FDUSD", "DAI", "TUSD", "USD1", "PYUSD", "BUSD", "USDD", "RLUSD", "XAUT", "PAXG"}

_client = httpx.Client(base_url=C.REST, timeout=20, headers={"User-Agent": "cryptopilot-signals"})
_rl = threading.Lock(); _last = [0.0]


def get(path, **params):
    with _rl:                                     # global pacing
        wait = 1 / C.REQ_PER_SEC - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
    for a in range(4):
        try:
            j = _client.get(path, params=params).json()
            if j.get("retCode") == 0:
                return j["result"]
            if j.get("retCode") in (10006, 10018):        # rate limited
                time.sleep(2 + 3 * a); continue
            raise RuntimeError(f"{path}: {j.get('retMsg')}")
        except httpx.HTTPError:
            time.sleep(1 + 2 * a)
    raise RuntimeError(f"{path}: no answer")


def tickers(market):
    return {t["symbol"]: t for t in get("/v5/market/tickers", category=CAT[market])["list"]}


def universe(market):
    """USDT crypto pairs that are trading, with 24h turnover >= the configured minimum (most liquid first)."""
    cat = CAT[market]; inst, cur = [], ""
    while True:
        r = get("/v5/market/instruments-info", category=cat, limit=1000, **({"cursor": cur} if cur else {}))
        inst += r["list"]; cur = r.get("nextPageCursor") or ""
        if not cur or market == "spot":
            break
    ok = {}
    for i in inst:
        s = i["symbol"]
        if not s.endswith("USDT") or i.get("status") != "Trading":
            continue
        if market == "futures" and (i.get("symbolType") or "") in NON_CRYPTO:
            continue
        if market == "spot" and i.get("quoteCoin") != "USDT":
            continue
        base = s[:-4]
        if base in STABLE:
            continue
        tick = float((i.get("priceFilter") or {}).get("tickSize") or 0)
        ok[s] = dict(tick=tick, launch=float(i.get("launchTime") or 0) / 1000)
    tk = tickers(market)
    rows = [dict(symbol=s, base=s[:-4], turnover=float(tk[s].get("turnover24h") or 0), **meta)
            for s, meta in ok.items() if s in tk]
    rows = [r for r in rows if r["turnover"] >= C.MIN_TURNOVER[market]]
    return sorted(rows, key=lambda r: -r["turnover"])


def klines(market, symbol, tf, limit=400, now=None):
    """Closed candles only (Bybit returns the running candle first - dropped)."""
    r = get("/v5/market/kline", category=CAT[market], symbol=symbol, interval=IV[tf], limit=limit)["list"]
    if not r:
        return None
    a = np.array([[float(v) for v in k[:7]] for k in r[::-1]])
    now = now or time.time()
    a = a[a[:, 0] / 1000 + TF_SEC[tf] <= now]
    df = pd.DataFrame(dict(open=a[:, 1], high=a[:, 2], low=a[:, 3], close=a[:, 4], volume=a[:, 5], quote_vol=a[:, 6]),
                      index=pd.to_datetime(a[:, 0], unit="ms"))
    df["buy_vol"] = 0.0; df["trades"] = 0
    return df


def minute_range(market, symbol, since_ms):
    """1-minute high/low since `since_ms` (to see if a stop or target was touched between checks)."""
    r = get("/v5/market/kline", category=CAT[market], symbol=symbol, interval="1", start=int(since_ms), limit=1000)["list"]
    if not r:
        return None
    a = np.array([[float(v) for v in k[:5]] for k in r[::-1]])
    return a                                           # columns: start_ms, open, high, low, close


def long_short(symbol):
    try:
        r = get("/v5/market/account-ratio", category="linear", symbol=symbol, period="1h", limit=1)["list"]
        return float(r[0]["buyRatio"]) if r else None
    except Exception:
        return None


def history(market, symbol, tf, bars, now=None):
    """Up to `bars` closed candles, paging back 1000 at a time."""
    now = now or time.time(); end = int(now * 1000); rows = {}
    while len(rows) < bars:
        r = get("/v5/market/kline", category=CAT[market], symbol=symbol, interval=IV[tf], end=end, limit=1000)["list"]
        if not r:
            break
        for k in r:
            rows[int(k[0])] = [float(v) for v in k[1:6]]
        end = int(r[-1][0]) - TF_SEC[tf] * 1000
        if len(r) < 1000:
            break
    t = np.array(sorted(x for x in rows if x / 1000 + TF_SEC[tf] <= now)[-bars:], dtype=np.int64)
    if not len(t):
        return None
    a = np.array([rows[x] for x in t])
    return pd.DataFrame(dict(open=a[:, 0], high=a[:, 1], low=a[:, 2], close=a[:, 3], volume=a[:, 4]),
                        index=pd.to_datetime(t, unit="ms"))
