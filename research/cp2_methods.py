"""CoinPilot 2 — which swing methods hold up on 30 coins?

Every method is a plain rule with a fixed stop at entry. One engine walks every trade bar by bar:
stop first (when stop and target touch in the same bar, the stop wins), then target, then expiry; optional
break-even at +1R and an optional trailing channel. Fees: taker 0.055% + 0.02% slippage per side, funding
0.01% / 8h. Results in R (1R = the amount the trade risked).

Protocol: parameters are picked on period A (older), then reported unchanged on period B (the newest ~12 months).
A method passes only if it is positive in A and B, on most coins, and with doubled fees.
"""
import numpy as np, pandas as pd

FEE = 0.00055 + 0.0002
FUND_8H = 0.0001


def rma(x, n):
    return pd.Series(x).ewm(alpha=1 / n, adjust=False).mean().values


def atr(df, n=14):
    h, l, c = df.high.values, df.low.values, df.close.values
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    return rma(tr, n)


def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().values


def resample(h1, rule):
    d = h1.resample(rule, origin="epoch").agg(dict(open="first", high="max", low="min", close="last", volume="sum")).dropna()
    d["ts"] = d.index.as_unit("s").astype("int64")
    return d


def walk(df, entries, bar_sec, fee=None, be=True, trail=None, max_bars=None):
    fee = FEE if fee is None else fee
    """entries: list of (i, side, risk, target_or_None). Enter at close of bar i. trail: array of channel stop per bar
    (long uses trail_lo, short trail_hi) given as (lo, hi) tuple. Returns trades (t_in, t_out, side, r, bars)."""
    hi, lo, cl, ts = df.high.values, df.low.values, df.close.values, df.ts.values
    n = len(cl); out = []; busy_until = -1
    for (i, d, r, tp) in entries:
        if i <= busy_until or i >= n - 1 or not r or r <= 0:
            continue
        e = cl[i]; sl = e - d * r; moved = False; ex = None
        for j in range(i + 1, n):
            if trail is not None:
                ch = trail[0][j] if d > 0 else trail[1][j]
                if not np.isnan(ch) and (d > 0 and ch > sl or d < 0 and ch < sl):
                    sl = ch
            if (d > 0 and lo[j] <= sl) or (d < 0 and hi[j] >= sl):
                ex = sl; break
            if tp is not None and ((d > 0 and hi[j] >= tp) or (d < 0 and lo[j] <= tp)):
                ex = tp; break
            if max_bars and j - i >= max_bars:
                ex = cl[j]; break
            if be and not moved and ((hi[j] - e) if d > 0 else (e - lo[j])) >= r:
                moved = True
                if (d > 0 and e > sl) or (d < 0 and e < sl):
                    sl = e
        if ex is None:
            j = n - 1; ex = cl[j]
        held_h = (j - i) * bar_sec / 3600
        cost = fee * (e + ex) + FUND_8H * e * held_h / 8
        out.append((int(ts[i]), int(ts[j]), d, (d * (ex - e) - cost) / r, j - i))
        busy_until = j
    return out


# ── methods ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def m_donchian(h4, n=55, sl_atr=2.0, tp_atr=10.0, trend=200, min_stop=0.0):
    """Breakout: 4h close above the highest high of the last n bars (below the lowest low for shorts),
    only in the direction of the 4h EMA(trend). Stop sl_atr×ATR, target tp_atr×ATR."""
    c = h4.close.values; a = atr(h4); e = ema(c, trend)
    hh = h4.high.rolling(n).max().shift().values; ll = h4.low.rolling(n).min().shift().values
    ent = []
    for i in range(max(n, trend), len(c)):
        d = 1 if c[i] > hh[i] and c[i] > e[i] else (-1 if c[i] < ll[i] and c[i] < e[i] else 0)
        if d:
            r = max(sl_atr * a[i], min_stop * c[i]); ent.append((i, d, r, c[i] + d * tp_atr * a[i] if tp_atr else None))
    return walk(h4, ent, 14400)


def m_rider(d1, n_in=20, n_out=10, sl_atr=2.0, trend=50, max_days=60):
    """Daily breakout: close above the n_in-day high with the daily EMA(trend); stop sl_atr×ATR, then trailed
    along the n_out-day channel. No fixed target — the trend decides the exit."""
    c = d1.close.values; a = atr(d1); e = ema(c, trend)
    hh = d1.high.rolling(n_in).max().shift().values; ll = d1.low.rolling(n_in).min().shift().values
    tlo = d1.low.rolling(n_out).min().shift().values; thi = d1.high.rolling(n_out).max().shift().values
    ent = []
    for i in range(max(n_in, trend), len(c)):
        d = 1 if c[i] > hh[i] and c[i] > e[i] else (-1 if c[i] < ll[i] and c[i] < e[i] else 0)
        if d:
            ent.append((i, d, max(sl_atr * a[i], 0.004 * c[i]), None))
    return walk(d1, ent, 86400, trail=(tlo, thi), max_bars=max_days)


def m_alpha(h1, d1, period=10, coeff=3.0, min_stop=0.025, tp_r=2.5, max_h=72):
    """AlphaTrend (KivancOzbilgic) on 1h, only with the daily trend (close vs daily EMA50). Stop max(1.5 ATR,
    min_stop), target tp_r × R, 72h expiry."""
    from coinpilot import alpha as AL
    sig = AL.signals(h1, period, coeff).values
    dside = np.sign(d1.close - d1.close.ewm(span=50, adjust=False).mean())
    dt = pd.Series(dside.values, index=d1.ts.values).shift(1).reindex(h1.ts.values, method="ffill").fillna(0).values
    c = h1.close.values; a = atr(h1)
    ent = []
    for i in range(60, len(c)):
        s = int(sig[i])
        if s and s == dt[i]:
            r = max(1.5 * a[i], min_stop * c[i]); ent.append((i, s, r, c[i] + s * tp_r * r))
    return walk(h1, ent, 3600, max_bars=max_h)


def m_emacross(h4, fast=20, slow=200, sl_atr=2.0, tp_atr=6.0):
    """4h EMA(fast) crosses EMA(slow); stop sl_atr×ATR, target tp_atr×ATR."""
    c = h4.close.values; a = atr(h4); f = ema(c, fast); s = ema(c, slow)
    up = (f > s) & (np.r_[False, f[:-1] <= s[:-1]]); dn = (f < s) & (np.r_[False, f[:-1] >= s[:-1]])
    ent = [(i, 1 if up[i] else -1, sl_atr * a[i], c[i] + (1 if up[i] else -1) * tp_atr * a[i])
           for i in range(slow, len(c)) if up[i] or dn[i]]
    return walk(h4, ent, 14400)


def m_pullback(h4, d1, n_ema=20, sl_atr=1.5, tp_r=3.0, trend=50):
    """Trend pullback: daily trend up (close > daily EMA trend), 4h low touches EMA(n_ema) and the bar closes back
    above it → long (mirror for shorts). Stop sl_atr×ATR below, target tp_r × R."""
    c, h, l = h4.close.values, h4.high.values, h4.low.values; a = atr(h4); e = ema(c, n_ema)
    dside = np.sign(d1.close - d1.close.ewm(span=trend, adjust=False).mean())
    dt = pd.Series(dside.values, index=d1.ts.values).shift(1).reindex(h4.ts.values, method="ffill").fillna(0).values
    ent = []
    for i in range(60, len(c)):
        if dt[i] > 0 and l[i] <= e[i] < c[i]:
            r = sl_atr * a[i]; ent.append((i, 1, r, c[i] + tp_r * r))
        elif dt[i] < 0 and h[i] >= e[i] > c[i]:
            r = sl_atr * a[i]; ent.append((i, -1, r, c[i] - tp_r * r))
    return walk(h4, ent, 14400)
