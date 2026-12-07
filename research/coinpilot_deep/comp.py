"""Strategy contest: 12 popular TradingView community strategies (logic re-written here from their published Pine
source, not their code) vs the CoinPilot league agents. 1h bars, 10 coins, two 90-day windows.
A = as published (follow the strategy's own long/short signals, stop-and-reverse, % return, fees 0.06%/side)
B = its entry signal + CoinPilot day-style risk management (1.5 ATR stop, (2+0.5)R target, 72h expiry, BE at +1R) -> R
C = B + CoinPilot daily-trend filter (only trade with the daily EMA50 side)"""
import sys, os, json, time
import numpy as np, pandas as pd
os.environ.setdefault("BT_SHIFT_DAYS", "0")
sys.argv = [sys.argv[0]]
import bt  # cached MEXC history
from concurrent.futures import ProcessPoolExecutor

COINS = "BTC,ETH,SOL,XRP,DOGE,BNB,ADA,LINK,AVAX,LTC".split(",")
DAYS, FEE = 90, 0.0006


def ema(s, n): return s.ewm(span=n, adjust=False).mean()
def rma(s, n): return s.ewm(alpha=1 / n, adjust=False).mean()
def wma(s, n):
    n = int(n); w = np.arange(1, n + 1)
    return s.rolling(n).apply(lambda x: np.dot(x, w) / w.sum(), raw=True)
def atr(df, n=14, f=rma):
    tr = pd.concat([df.high - df.low, (df.high - df.close.shift()).abs(), (df.low - df.close.shift()).abs()], axis=1).max(axis=1)
    return f(tr, n)
def rsi(c, n=14):
    d = c.diff(); u = rma(d.clip(lower=0), n); v = rma((-d).clip(lower=0), n)
    return 100 - 100 / (1 + u / v)
def cross(a, b): return (a > b) & (a.shift() <= b.shift())


def supertrend(df, n=10, f=3.0):
    hl2 = (df.high + df.low) / 2; a = atr(df, n).values; c = df.close.values
    up = hl2.values - f * a; dn = hl2.values + f * a
    tu, td, tr = up.copy(), dn.copy(), np.ones(len(c))
    for i in range(1, len(c)):
        tu[i] = max(up[i], tu[i - 1]) if c[i - 1] > tu[i - 1] else up[i]
        td[i] = min(dn[i], td[i - 1]) if c[i - 1] < td[i - 1] else dn[i]
        tr[i] = 1 if c[i] > td[i - 1] else -1 if c[i] < tu[i - 1] else tr[i - 1]
    return pd.Series(tr, df.index)


def flips(state):
    s = state.fillna(0); return (s != s.shift()).astype(int) * s   # +1 long signal, -1 short signal at the flip


# ---- the 12 strategies: each returns a Series of signals (+1 long, -1 short, 0 none) ----
def s_supertrend(df): return flips(supertrend(df, 10, 3.0))

def s_chandelier(df, n=22, m=3.0):
    a = m * atr(df, n).values; c = df.close.values
    hc, lc = df.close.rolling(n).max().values - a, df.close.rolling(n).min().values + a
    ls, ss, d = hc.copy(), lc.copy(), np.ones(len(c))
    for i in range(1, len(c)):
        if c[i - 1] > ls[i - 1]: ls[i] = max(hc[i], ls[i - 1])
        if c[i - 1] < ss[i - 1]: ss[i] = min(lc[i], ss[i - 1])
        d[i] = 1 if c[i] > ss[i - 1] else -1 if c[i] < ls[i - 1] else d[i - 1]
    return flips(pd.Series(d, df.index))

def s_alphatrend(df, n=14, k=1.0):
    a = (pd.concat([df.high - df.low, (df.high - df.close.shift()).abs(), (df.low - df.close.shift()).abs()], axis=1).max(axis=1)).rolling(n).mean().values
    tp = (df.high + df.low + df.close) / 3; mf = tp * df.volume
    pos = mf.where(tp > tp.shift(), 0).rolling(n).sum(); neg = mf.where(tp < tp.shift(), 0).rolling(n).sum()
    mfi = (100 - 100 / (1 + pos / neg)).values
    up, dn = df.low.values - a * k, df.high.values + a * k; at = np.zeros(len(a))
    for i in range(1, len(a)):
        if mfi[i] >= 50: at[i] = at[i - 1] if up[i] < at[i - 1] else up[i]
        else: at[i] = at[i - 1] if dn[i] > at[i - 1] else dn[i]
    at = pd.Series(at, df.index); a2 = at.shift(2)
    return cross(at, a2).astype(int) - cross(a2, at).astype(int)

def s_donchian(df, n=20):
    up, lo = df.high.rolling(n).max().shift(), df.low.rolling(n).min().shift()
    return cross(df.close, up).astype(int) - cross(lo, df.close).astype(int)

def s_ema_cross(df):
    h = (df.high + df.low) / 2; f, s = ema(h, 20), ema(h, 60)
    return cross(f, s).astype(int) - cross(s, f).astype(int)

def s_ichimoku(df):
    don = lambda n: (df.high.rolling(n).max() + df.low.rolling(n).min()) / 2
    l1 = ((don(9) + don(26)) / 2).shift(26); l2 = don(52).shift(26)
    st = pd.Series(np.where((df.close > l1) & (df.close > l2), 1, np.where((df.close < l1) & (df.close < l2), -1, np.nan)), df.index).ffill()
    return flips(st)

def s_hull(df, n=55):
    c = df.close; h = wma(2 * wma(c, n // 2) - wma(c, n), round(np.sqrt(n)))
    return flips(np.sign(h - h.shift(2)))

def s_adx(df):
    up, dn = df.high.diff(), -df.low.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0); ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = atr(df, 14); pdi = 100 * rma(pd.Series(pdm, df.index), 14) / tr; ndi = 100 * rma(pd.Series(ndm, df.index), 14) / tr
    adx = rma(100 * (pdi - ndi).abs() / (pdi + ndi), 14); e200 = ema(df.close, 200)
    vol = df.volume > 2 * df.volume.rolling(20).mean()
    base = (adx - adx.shift(3) > 0) & (adx > 23) & vol
    sig = (base & (pdi > ndi) & (df.close >= e200)).astype(int) - (base & (pdi < ndi) & (df.close <= e200)).astype(int)
    return sig * (sig != sig.shift())           # first bar of each signal

def s_gaussian(df, per=144, N=4, mult=1.414):
    beta = (1 - np.cos(2 * np.pi / per)) / (1.414 ** (2 / N) - 1); alpha = -beta + np.sqrt(beta * beta + 2 * beta)
    f = (df.high + df.low + df.close) / 3
    for _ in range(N):                          # an N-pole Gaussian filter = N cascaded one-pole filters
        f = f.ewm(alpha=alpha, adjust=False).mean()
    return cross(df.close, f).astype(int) - cross(f, df.close).astype(int)

def s_macd(df):
    c = df.close; m = ema(c, 12) - ema(c, 26); sg = ema(m, 9)
    return cross(m, sg).astype(int) - cross(sg, m).astype(int)

def s_bb_rsi(df):
    c = df.close; mid = c.rolling(20).mean(); sd = c.rolling(20).std(); r = rsi(c)
    lo, hi = mid - 2 * sd, mid + 2 * sd
    return ((c < lo) & (r < 30)).astype(int) - ((c > hi) & (r > 70)).astype(int)

def s_golden(df):
    f, s = df.close.rolling(20).mean(), df.close.rolling(200).mean()
    return cross(f, s).astype(int) - cross(s, f).astype(int)

STRATS = {"Supertrend": s_supertrend, "Chandelier Exit": s_chandelier, "AlphaTrend": s_alphatrend,
          "Donchian Breakout": s_donchian, "EMA Crossover": s_ema_cross, "Ichimoku Cloud": s_ichimoku,
          "Hull Suite": s_hull, "ADX/DMI Trend": s_adx, "Gaussian Channel": s_gaussian,
          "MACD Cross": s_macd, "Bollinger+RSI": s_bb_rsi, "SMA 20/200 Cross": s_golden}


def as_published(df, sig, i0):
    """Stop-and-reverse on every signal; compounded % return."""
    c = df.close.values; s = sig.values; pos, eq, n = 0, 1.0, 0
    for i in range(i0, len(c)):
        if pos: eq *= 1 + pos * (c[i] / c[i - 1] - 1)
        if s[i] and s[i] != pos:
            eq *= (1 - FEE) ** (2 if pos else 1); pos = int(s[i]); n += 1
    return (eq - 1) * 100, n


def with_risk(df, sig, i0, dtrend=None):
    hi, lo, cl = df.high.values, df.low.values, df.close.values; a = atr(df).values; s = sig.values
    rs, pos = [], None
    for i in range(i0, len(cl)):
        if pos:
            d = pos["d"]; ex = None
            if (d > 0 and lo[i] <= pos["sl"]) or (d < 0 and hi[i] >= pos["sl"]): ex = pos["sl"]
            elif (d > 0 and hi[i] >= pos["tp"]) or (d < 0 and lo[i] <= pos["tp"]): ex = pos["tp"]
            elif i - pos["i"] >= 72: ex = cl[i]
            if ex is not None:
                rs.append(d * (ex - pos["e"]) / pos["r"] - FEE * (pos["e"] + ex) / pos["r"]); pos = None
            elif ((hi[i] - pos["e"]) if d > 0 else (pos["e"] - lo[i])) >= pos["r"]:
                pos["sl"] = pos["e"]
            continue
        if not s[i] or i >= len(cl) - 1: continue
        if dtrend is not None and dtrend[i] != s[i]: continue
        d = int(s[i]); e = cl[i]; r = max(1.5 * a[i], 0.004 * e)
        pos = dict(d=d, e=e, r=r, sl=e - d * r, tp=e + d * 2.5 * r, i=i)
    return rs


def run(args):
    coin, shift = args
    end = int(time.time()) // 3600 * 3600 - shift * 86400; t0 = end - DAYS * 86400
    bt.END = end
    h1 = bt.hist(coin, "1h", t0 - 300 * 3600, end)
    d1 = bt.hist(coin, "1d", t0 - 300 * 86400, end)
    i0 = int(np.searchsorted(h1.ts.values, t0))
    # daily trend known at each 1h bar: side of the last *closed* daily close vs its EMA50
    dside = np.sign(d1.close - ema(d1.close, 50)).shift(1)
    dt = pd.Series(dside.values, index=d1.ts.values).reindex(h1.ts.values, method="ffill").values
    out = {}
    for name, fn in STRATS.items():
        sig = fn(h1).fillna(0).astype(int)
        pa, na = as_published(h1, sig, i0)
        out[name] = dict(A=round(pa, 1), An=na, B=with_risk(h1, sig, i0), C=with_risk(h1, sig, i0, dt))
    hold = (h1.close.values[-1] / h1.close.values[i0] - 1) * 100
    return dict(coin=coin, shift=shift, res=out, hold=round(hold, 1))


if __name__ == "__main__":
    jobs = [(c, s) for s in [int(x) for x in os.environ.get("CMP_SHIFTS", "0,90").split(",")] for c in COINS]
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(run, jobs))
    json.dump(res, open(os.environ.get("CMP_OUT", "comp.json"), "w"))
    print("ok", len(res))
