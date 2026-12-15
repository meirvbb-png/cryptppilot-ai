"""The two live methods — the same rules that were tested in research/cp2_methods.py and research/cp2_quick.py."""
import time
import numpy as np, pandas as pd
from coinpilot import data as X

UNIVERSE = ["BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "ADA", "LINK", "AVAX", "LTC", "TRX", "DOT", "BCH", "SUI", "NEAR",
            "APT", "UNI", "ATOM", "XLM", "HBAR", "ETC", "ARB", "OP", "INJ", "AAVE", "PEPE", "ZEC", "TAO", "TON", "FIL"]

RIDER = dict(n_in=30, n_out=20, sl_atr=2.0, trend=50, max_days=60, risk_pct=1.5, lev=3)
QUICK = dict(top=3, sl_atr=2.0, tp_r=3.0, vol_x=1.5, max_h=48, risk_pct=0.5, lev=10, min_stop=0.006)


def rma(x, n):
    return pd.Series(x).ewm(alpha=1 / n, adjust=False).mean().values


def atr(df, n=14):
    h, l, c = df.high.values, df.low.values, df.close.values
    pc = np.r_[c[0], c[:-1]]
    return rma(np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc))), n)


def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().values


def rsi(c, n=14):
    d = np.diff(c, prepend=c[0]); up = rma(np.clip(d, 0, None), n); dn = rma(np.clip(-d, 0, None), n)
    return 100 - 100 / (1 + up / np.maximum(dn, 1e-12))


def closed(df, sec):
    """Drop the bar that is still forming."""
    if df is None or not len(df):
        return df
    last = int(df.index[-1].timestamp())
    return df.iloc[:-1] if last + sec > time.time() else df


def daily(coin):
    return closed(X.candles(coin, "1d", 300), 86400)


def hourly(coin):
    return closed(X.candles(coin, "1h", 300), 3600)


# ── 1. Trend Rider (proven) ───────────────────────────────────────────────────────────────────────────────────────
def rider(coin, d1=None):
    """Signal on the last closed day: close above the 30-day high and above EMA50 → long (mirror for short).
    Stop 2×ATR (at least 0.4%). The paper book fills this close, trails the 20-day channel, and moves the
    stop to entry the day after +1R — see cp2/RIDER.md. Returns dict or None."""
    d1 = d1 if d1 is not None else daily(coin)
    p = RIDER
    if d1 is None or len(d1) < 60:
        return None
    c = d1.close.values; a = atr(d1); e = ema(c, p["trend"])
    hh = d1.high.rolling(p["n_in"]).max().shift().values; ll = d1.low.rolling(p["n_in"]).min().shift().values
    i = len(c) - 1
    side = 1 if c[i] > hh[i] and c[i] > e[i] else (-1 if c[i] < ll[i] and c[i] < e[i] else 0)
    out = dict(coin=coin, day=int(d1.index[i].timestamp()), close=float(c[i]), atr=float(a[i]), ema=float(e[i]),
               hi30=float(hh[i]), lo30=float(ll[i]), side=side, trend=1 if c[i] > e[i] else -1)
    out["dist_hi"] = round(100 * (hh[i] / c[i] - 1), 2); out["dist_lo"] = round(100 * (1 - ll[i] / c[i]), 2)
    if side:
        out["sl"] = float(c[i] - side * max(p["sl_atr"] * a[i], 0.004 * c[i]))
    return out


def rider_trail(coin, side, d1=None):
    d1 = d1 if d1 is not None else daily(coin)
    if d1 is None or len(d1) < 25:
        return None
    n = RIDER["n_out"]
    return float(d1.low.values[-n:].min() if side > 0 else d1.high.values[-n:].max())


# ── 2. Quick momentum (experimental) ──────────────────────────────────────────────────────────────────────────────
def features(coin, h1=None, d1=None):
    """Everything the scanner and the quick bot need from the last closed hour."""
    h1 = h1 if h1 is not None else hourly(coin)
    if h1 is None or len(h1) < 60:
        return None
    d1 = d1 if d1 is not None else daily(coin)
    c = h1.close.values; a = atr(h1); r = rsi(c); e20 = ema(c, 20)
    i = len(c) - 1
    hh = float(h1.high.values[i - 24:i].max()); ll = float(h1.low.values[i - 24:i].min())
    va = float(h1.volume.values[i - 20:i].mean()) or 1e-12
    dtrend = 0
    if d1 is not None and len(d1) > 55:
        dc = d1.close.values; dtrend = 1 if dc[-1] > ema(dc, 50)[-1] else -1
    return dict(coin=coin, ts=int(h1.index[i].timestamp()), close=float(c[i]), atr=float(a[i]), rsi=round(float(r[i]), 1),
                chg24=round(100 * (c[i] / c[i - 24] - 1), 2), chg1=round(100 * (c[i] / c[i - 1] - 1), 2),
                hi24=hh, lo24=ll, vol_x=round(float(h1.volume.values[i]) / va, 2), ema20=float(e20[i]),
                ext=round((c[i] - e20[i]) / a[i], 2) if a[i] else 0, dtrend=dtrend)


def plan(f, side, px=None):
    """A trade plan for a coin from the live price: stop 2×ATR(1h) (at least 0.6%), targets 1:2 and 1:3, and a
    leverage that keeps the liquidation well beyond the stop."""
    px = px or f.get("live") or f["close"]; r = max(QUICK["sl_atr"] * f["atr"], QUICK["min_stop"] * px)
    stop_pct = 100 * r / px
    lev_max = int(max(1, min(25, 100 / (stop_pct * 2.2))))
    return dict(side=side, entry=px, sl=px - side * r, tp2=px + side * 2 * r, tp3=px + side * 3 * r,
                stop_pct=round(stop_pct, 2), lev_max=lev_max, lev=min(10, lev_max))


def quick_side(f, rank_up, rank_dn):
    """The tested rule: a top-3 24h mover (in the 30-coin universe) whose last hour broke the 24h high (low)
    on ≥1.5× volume, with the daily trend."""
    q = QUICK
    if f["vol_x"] < q["vol_x"]:
        return 0
    if rank_up <= q["top"] and f["close"] > f["hi24"] and f["dtrend"] > 0:
        return 1
    if rank_dn <= q["top"] and f["close"] < f["lo24"] and f["dtrend"] < 0:
        return -1
    return 0
