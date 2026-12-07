"""📅 Daily trend rider — a classic 20-day breakout (Donchian / "turtle" system 1), only with the daily trend.

Entry: the last closed daily candle closes above the highest high of the 20 days before it (long) or below the
lowest low (short), and the daily trend (close vs EMA50) points the same way.
Risk: stop 2×ATR(14); no fixed target — the stop is pulled along the 10-day opposite channel (only tightens),
plus the room's usual break-even at +1R. Expiry 60 days.

Deep test (v21, 730 days, 10 coins, full costs + real funding, run the way the room runs it):
+24.7R on 240 trades, P(profit) 89%, beats random entries 88% and trend-side random entries 90%.
Neighbouring settings (10/5, 30/15, 55/20) are all positive too — it is not one lucky parameter.
"""
import numpy as np
from . import alpha as AL, data as X

N_IN, N_OUT, SL_ATR, EXP_H = 20, 10, 2.0, 60 * 24


def _closed(coin):
    d1 = X.candles(coin, "1d", 300)
    if d1 is None or len(d1) < 80:
        return None
    return d1.iloc[:-1]             # the last row is today's candle, still forming


def channel(coin, side):
    """Exit channel for an open trade: lowest low (long) / highest high (short) of the last 10 closed days."""
    d1 = _closed(coin)
    if d1 is None:
        return None
    return float(d1.low.iloc[-N_OUT:].min()) if side > 0 else float(d1.high.iloc[-N_OUT:].max())


def verdict(coin):
    d1 = _closed(coin)
    if d1 is None:
        return dict(action="no_trade", reason="אין מספיק נרות יומיים")
    c = float(d1.close.iloc[-1]); hh = float(d1.high.iloc[-N_IN - 1:-1].max()); ll = float(d1.low.iloc[-N_IN - 1:-1].min())
    side = 1 if c > hh else (-1 if c < ll else 0)
    trend = int(np.sign(c - float(d1.close.ewm(span=50, adjust=False).mean().iloc[-1])))
    bar = int(d1.index[-1].timestamp())
    if not side or side != trend:
        return dict(action="no_trade", bar=bar, reason="אין פריצה של 20 יום עם המגמה")
    atr = float(AL.rma(AL.true_range(d1), 14).iloc[-1])
    live = X.candles(coin, "1d", 300); px = float(live.close.iloc[-1]) if live is not None and len(live) else c
    risk = max(SL_ATR * atr, 0.004 * px)
    return dict(action="trade", side=side, entry=px, sl=px - side * risk, tp=px + side * 50 * risk,
                symbol=X.norm(coin) + "USDT", style="swing", exp_h=EXP_H, strength=50, bar=bar,
                reason=f"פריצה של {N_IN} יום {'למעלה' if side > 0 else 'למטה'} · עם המגמה היומית")
