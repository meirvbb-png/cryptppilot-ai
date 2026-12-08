"""📡 Signals feed — every signal the two advisors gave in the last days, on all 10 coins, and how each one went.

The same rules the agent trades by (alpha.py / rider.py), replayed on the closed candles:
  AlphaTrend: cross on a closed 1h bar, only with the daily trend; stop 1.5 ATR, target 2.5R, 72h expiry.
  Daily rider: 20-day breakout with the daily trend; stop 2 ATR, then pulled along the 10-day channel.
Outcome per signal: hit target / stopped / expired / still running (marked to the live price), in R.
"""
import time
import numpy as np
from . import alpha as AL, rider as RD, data as X, store as db

DAYS_H1, DAYS_D1 = 14, 90
_cache = {}


def _status(side, entry, sl, tp, bars, exp_bars, trail=None):
    """Walk the bars after the signal, stop first. Returns (status, r, exit_px)."""
    risk = abs(entry - sl) or 1e-12
    stop = sl
    for i, (h, l, c) in enumerate(bars):
        if i >= exp_bars:
            return "expired", side * (c - entry) / risk, c
        if (side > 0 and l <= stop) or (side < 0 and h >= stop):
            return ("trail" if side * (stop - entry) >= 0 and stop != sl else "stop"), side * (stop - entry) / risk, stop
        if tp and ((side > 0 and h >= tp) or (side < 0 and l <= tp)):
            return "target", side * (tp - entry) / risk, tp
        if side * ((h if side > 0 else l) - entry) >= risk:          # +1R reached: stop to break-even, like the book
            stop = max(stop, entry) if side > 0 else min(stop, entry)
        if trail is not None and i < len(trail) and trail[i] is not None:
            stop = max(stop, trail[i]) if side > 0 else min(stop, trail[i])
    last = bars[-1][2] if bars else entry
    return "live", side * (last - entry) / risk, last


def _alpha(coin, h1, d1):
    p = AL.params()
    h = h1.iloc[:-1]
    s = AL.signals(h, p["period"], p["coeff"])
    ds = AL.daily_side(d1).reindex(h.index.floor("D")).values
    atr = AL.rma(AL.true_range(h), 14)
    t0 = time.time() - DAYS_H1 * 86400
    out = []
    H, L, C = h.high.values, h.low.values, h.close.values
    live = float(h1.close.iloc[-1])
    for i in np.nonzero(s.values)[0]:
        t = int(h.index[i].timestamp())
        if t < t0 or not ds[i] or int(s.iloc[i]) != int(ds[i]):
            continue
        side = int(s.iloc[i]); e = float(C[i]); r = max(AL.SL_ATR * float(atr.iloc[i]), AL.MIN_STOP * e)
        sl, tp = e - side * r, e + side * AL.TP_R * r
        bars = list(zip(H[i + 1:], L[i + 1:], C[i + 1:])) + [(live, live, live)]
        st, rr, xp = _status(side, e, sl, tp, bars, AL.EXP_H)
        out.append(dict(coin=coin, adv="alpha", t=t + 3600, side=side, entry=e, sl=sl, tp=tp, status=st, r=round(rr, 2), px=xp))
    return out


def _rider(coin, d1):
    d = d1.iloc[:-1]
    if len(d) < 80:
        return []
    hh = d.high.rolling(RD.N_IN).max().shift(1); ll = d.low.rolling(RD.N_IN).min().shift(1)
    ema = d.close.ewm(span=50, adjust=False).mean()
    atr = AL.rma(AL.true_range(d), 14)
    lo10 = d.low.rolling(RD.N_OUT).min(); hi10 = d.high.rolling(RD.N_OUT).max()
    t0 = time.time() - DAYS_D1 * 86400
    live = float(d1.close.iloc[-1])
    out, busy = [], {1: 0, -1: 0}
    for i in range(60, len(d)):
        c = float(d.close.iloc[i]); t = int(d.index[i].timestamp())
        side = 1 if c > hh.iloc[i] else (-1 if c < ll.iloc[i] else 0)
        if not side or side != int(np.sign(c - ema.iloc[i])) or t < t0 or t < busy[side]:
            continue
        r = max(RD.SL_ATR * float(atr.iloc[i]), 0.004 * c); sl = c - side * r
        bars = [(float(d.high.iloc[j]), float(d.low.iloc[j]), float(d.close.iloc[j])) for j in range(i + 1, len(d))] + [(live, live, live)]
        trail = [float((lo10 if side > 0 else hi10).iloc[j]) for j in range(i + 1, len(d))]
        st, rr, xp = _status(side, c, sl, None, bars, RD.EXP_H // 24, trail)
        out.append(dict(coin=coin, adv="rider", t=t + 86400, side=side, entry=c, sl=sl, tp=None, status=st, r=round(rr, 2), px=xp))
        # one rider trade per side at a time — the next breakout only counts after this one ended
        busy[side] = 10 ** 12 if st == "live" else t + 86400 * (1 + _bars_until_exit(side, sl, bars, trail))
    return out


def _bars_until_exit(side, sl, bars, trail):
    stop = sl
    for i, (h, l, c) in enumerate(bars):
        if (side > 0 and l <= stop) or (side < 0 and h >= stop):
            return i + 1
        if i < len(trail):
            stop = max(stop, trail[i]) if side > 0 else min(stop, trail[i])
    return len(bars)


def _taken(sigs):
    """Mark signals the agent actually traded (a position by the same advisor on the coin within 2 hours / 2 days)."""
    rows = db.q("SELECT coin, side, opened_by, ts FROM positions ORDER BY ts DESC LIMIT 400")
    for s in sigs:
        win = 7200 if s["adv"] == "alpha" else 2 * 86400
        s["taken"] = any(r["coin"] == s["coin"] and r["side"] == s["side"] and r["opened_by"] == s["adv"] and abs(r["ts"] - s["t"]) <= win for r in rows)
    return sigs


def coin_signals(coin):
    coin = X.norm(coin)
    hit = _cache.get(coin)
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    h1 = X.candles(coin, "1h", 400); d1 = X.candles(coin, "1d", 300)
    out = []
    try:
        if h1 is not None and d1 is not None and len(h1) > 80 and len(d1) > 80:
            out += _alpha(coin, h1, d1)
        if d1 is not None:
            out += _rider(coin, d1)
    except Exception:
        pass
    out.sort(key=lambda s: -s["t"])
    _cache[coin] = (time.time(), out)
    return out


def feed(coins):
    sigs = []
    for c in coins:
        sigs += coin_signals(c)
    sigs = _taken([dict(s) for s in sigs])
    sigs.sort(key=lambda s: -s["t"])
    done = [s for s in sigs if s["status"] != "live"]
    stats = dict(n=len(done), win=round(100 * sum(s["r"] > 0 for s in done) / len(done)) if done else None,
                 sum=round(sum(s["r"] for s in done), 1), live=sum(s["status"] == "live" for s in sigs))
    return dict(signals=sigs[:80], stats=stats, days_h1=DAYS_H1, days_d1=DAYS_D1)
