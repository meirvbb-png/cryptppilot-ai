"""📐 AlphaTrend agent — a community TradingView strategy (AlphaTrend by KivancOzbilgic), re-written here from its
published logic, traded with CoinPilot's own risk management and the daily-trend filter.

  AlphaTrend line: while MFI(period) >= 50 it trails  low - ATR*coeff  upward, otherwise  high + ATR*coeff  downward.
  Signal: the line crosses its own value 2 bars ago (up = long, down = short), on closed 1h bars.
  Filter: only in the direction of the daily trend (close vs daily EMA50) — the filter the contest showed helps most.
  Exits: 1.5 ATR stop, 2.5R target, 72h expiry, break-even at +1R (the room's track() runs them).

Contest (3×90 days, 10 coins, 1h): with the daily filter +94R / −6R / −29R; as published it lost in all three.
period/coeff come from the fair optimizer (optimizer.py) when it found settings that held up on unseen data.
"""
import numpy as np, pandas as pd
from . import data as X, store as db

# v23: default 10/3 — the setting the walk-forward test (learn 180 days, trade the next 90, 540 days) picked most
# often (10/3 ×2, 10/2, 7/3, 14/2, 28/3). The published 14/1 lost after costs in the deep test (−18.9R / 360 days).
DEFAULT = dict(period=10, coeff=3.0)
TF, EXP_H, SL_ATR, TP_R = "1h", 72, 1.5, 2.5
# v28: stop at least 2.5% from entry. With the old 0.4% floor, fees + slippage ate up to 0.4R a trade on quiet hours;
# picked on the older year (2024-25), confirmed on the newer one: +46→+81R / +92→+121R, and profitable with double fees.
MIN_STOP = 0.025


def params():
    o = db.get("opt_alpha") or {}
    p = o.get("use") or {}
    return dict(period=int(p.get("period", DEFAULT["period"])), coeff=float(p.get("coeff", DEFAULT["coeff"])))


def rma(s, n):
    return s.ewm(alpha=1 / n, adjust=False).mean()


def true_range(df):
    return pd.concat([df.high - df.low, (df.high - df.close.shift()).abs(), (df.low - df.close.shift()).abs()], axis=1).max(axis=1)


def line(df, period=14, coeff=1.0):
    """The AlphaTrend line (numpy loop, same maths as the Pine original)."""
    a = true_range(df).rolling(period).mean().values
    tp = (df.high + df.low + df.close) / 3; mf = tp * df.volume
    pos = mf.where(tp > tp.shift(), 0).rolling(period).sum(); neg = mf.where(tp < tp.shift(), 0).rolling(period).sum()
    mfi = (100 - 100 / (1 + pos / neg.replace(0, np.nan))).fillna(50).values
    up, dn = df.low.values - a * coeff, df.high.values + a * coeff
    at = np.zeros(len(a))
    for i in range(1, len(a)):
        if np.isnan(a[i]):
            continue
        if mfi[i] >= 50:
            at[i] = at[i - 1] if up[i] < at[i - 1] else up[i]
        else:
            at[i] = at[i - 1] if dn[i] > at[i - 1] else dn[i]
    return pd.Series(at, df.index)


def signals(df, period=14, coeff=1.0):
    """+1 long / −1 short on the bar the line crosses its value 2 bars back, else 0."""
    at = line(df, period, coeff); a2 = at.shift(2)
    up = (at > a2) & (at.shift() <= a2.shift()); dn = (at < a2) & (at.shift() >= a2.shift())
    return up.astype(int) - dn.astype(int)


def daily_side(d1):
    """Side of the last closed daily close vs its EMA50, per daily bar (shifted: only closed days count)."""
    return np.sign(d1.close - d1.close.ewm(span=50, adjust=False).mean()).shift(1)


def verdict(coin):
    """Live signal on the last closed 1h bar, shaped like a room verdict so open_position can take it."""
    p = params()
    h1 = X.candles(coin, TF, 300); d1 = X.candles(coin, "1d", 300)
    if h1 is None or d1 is None or len(h1) < 60 or len(d1) < 60:
        return dict(action="no_trade", reason="no data")
    h1 = h1.iloc[:-1]                                  # last candle is still forming
    s = int(signals(h1, p["period"], p["coeff"]).iloc[-1])
    dside = int(np.sign(d1.close.iloc[-2] - d1.close.iloc[:-1].ewm(span=50, adjust=False).mean().iloc[-1]))
    if not s:
        return dict(action="no_trade", reason="no AlphaTrend cross")
    if s != dside:
        return dict(action="no_trade", reason="against the daily trend")
    price = float(h1.close.iloc[-1]); a = float(rma(true_range(h1), 14).iloc[-1])
    r = max(SL_ATR * a, MIN_STOP * price)
    return dict(action="trade", side=s, entry=price, sl=price - s * r, tp=price + s * TP_R * r,
                symbol=X.norm(coin) + "USDT", style="day", exp_h=EXP_H, strength=50,
                bar=int(h1.index[-1].timestamp()), params=p)
