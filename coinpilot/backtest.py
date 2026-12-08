"""Weekly backtest of the one agent, run inside the app on MEXC history (last DAYS days, its 10 coins).

Replays both advisors exactly like the agent trades them — AlphaTrend (1h, daily-trend filter, 1.5 ATR stop, 2.5R
target, 72h, break-even at +1R) and the daily rider (20-day breakout with the trend, stop pulled along the 10-day
channel, break-even at +1R, 60 days) — then applies the agent's rule: one trade per coin per advisor, never long and
short on the same coin at once. Taker fee + slippage (0.075%) per side. Results in R (1R = what a trade risked).
Before it, the fair optimizer (optimizer.py, vectorbt) picks AlphaTrend's settings. Runs about once a week.
"""
import threading, time
import numpy as np, pandas as pd
from . import alpha as AL, data as X, rider as RD, store as db, optimizer as OPT

DAYS = 365
EVERY = 7 * 86400
FEE = 0.00055 + 0.0002            # taker fee + slippage per side, same as the live book
WARM = 300
TF_MAP = {"5min": "5m", "15min": "15m", "1h": "1h", "4h": "4h", "1d": "1D"}
SEC = {"5min": 300, "15min": 900, "1h": 3600, "4h": 14400, "1d": 86400}
_state = dict(running=False, progress="", started=0)
_lock = threading.Lock()


def _hist(coin, tf, t0, t1):
    rows, end = [], t1
    for _ in range(40):
        r, _x = X.chart_history(coin, TF_MAP[tf], end, 1500)
        r = [k for k in r if k[0] < end] if rows else r
        if not r:
            break
        rows = r + rows
        if r[0][0] <= t0 or len(r) < 50:
            break
        end = r[0][0]
        time.sleep(0.2)
    a = np.array([k for k in rows if k[0] >= t0], dtype=float)
    if not len(a):
        raise ValueError(f"no {tf} history")
    df = pd.DataFrame(a[:, 1:6], columns=["open", "high", "low", "close", "volume"],
                      index=pd.to_datetime(a[:, 0].astype("int64"), unit="s"))
    df["ts"] = a[:, 0].astype("int64")
    return df[~df.index.duplicated()].sort_index()


def run_alpha(coin, end):
    """AlphaTrend agent: its own 1h signal + daily filter, exits exactly like the room (BE at +1R, 72h expiry)."""
    t0 = end - DAYS * 86400; p = AL.params()
    h1 = _hist(coin, "1h", t0 - WARM * 3600, end); d1 = _hist(coin, "1d", t0 - WARM * 86400, end)
    sig = AL.signals(h1, p["period"], p["coeff"]).values
    dside = AL.daily_side(d1)
    dt = pd.Series(dside.values, index=d1.ts.values).reindex(h1.ts.values, method="ffill").values
    hi, lo, cl = h1.high.values, h1.low.values, h1.close.values; a = AL.rma(AL.true_range(h1), 14).values
    i0 = int(np.searchsorted(h1.ts.values, t0)); rs, pos = [], None
    for i in range(i0, len(cl)):
        if pos:
            d = pos["d"]; ex = None
            if (d > 0 and lo[i] <= pos["sl"]) or (d < 0 and hi[i] >= pos["sl"]): ex = pos["sl"]
            elif (d > 0 and hi[i] >= pos["tp"]) or (d < 0 and lo[i] <= pos["tp"]): ex = pos["tp"]
            elif i - pos["i"] >= AL.EXP_H: ex = cl[i]
            if ex is not None:
                rs.append(dict(t=int(h1.ts.values[pos["i"]]), tx=int(h1.ts.values[i]), side=d, r=d * (ex - pos["e"]) / pos["r"] - FEE * (pos["e"] + ex) / pos["r"])); pos = None
            elif ((hi[i] - pos["e"]) if d > 0 else (pos["e"] - lo[i])) >= pos["r"]:
                pos["sl"] = pos["e"]
            continue
        if not sig[i] or sig[i] != dt[i] or i >= len(cl) - 1:
            continue
        d = int(sig[i]); e = cl[i]; r = max(AL.SL_ATR * a[i], AL.MIN_STOP * e)
        pos = dict(d=d, e=e, r=r, sl=e - d * r, tp=e + d * AL.TP_R * r, i=i)
    return dict(trades=rs, hold=round((cl[-1] / cl[i0] - 1) * 100, 1))


def run_rider(coin, end):
    """Daily rider on daily bars, exactly like the room runs it: stop 2×ATR, pulled along the 10-day channel,
    break-even at +1R, 60-day expiry. Same-day stop/BE ambiguity is resolved against us (stop first)."""
    t0 = end - DAYS * 86400
    d1 = _hist(coin, "1d", t0 - WARM * 86400, end)
    d1 = d1[d1.ts < end - 86400]                                  # closed days only
    hi, lo, cl = d1.high.values, d1.low.values, d1.close.values
    hh = d1.high.rolling(RD.N_IN).max().shift().values; ll = d1.low.rolling(RD.N_IN).min().shift().values
    chl = d1.low.rolling(RD.N_OUT).min().shift().values; chh = d1.high.rolling(RD.N_OUT).max().shift().values
    trend = np.sign(cl - d1.close.ewm(span=50, adjust=False).mean().values)
    a = AL.rma(AL.true_range(d1), 14).values
    i0 = int(np.searchsorted(d1.ts.values, t0)); rs, pos = [], None
    for i in range(i0, len(cl)):
        if pos:
            d = pos["d"]; ch = chl[i] if d > 0 else chh[i]
            if not np.isnan(ch) and (d > 0 and ch > pos["sl"] or d < 0 and ch < pos["sl"]):
                pos["sl"] = ch
            ex = None
            if (d > 0 and lo[i] <= pos["sl"]) or (d < 0 and hi[i] >= pos["sl"]):
                ex = pos["sl"] if (d > 0 and cl[i - 1] > pos["sl"]) or (d < 0 and cl[i - 1] < pos["sl"]) else cl[i]
            elif i - pos["i"] >= RD.EXP_H // 24:
                ex = cl[i]
            if ex is not None:
                rs.append(dict(t=int(d1.ts.values[pos["i"]]) + 86400, tx=int(d1.ts.values[i]) + 86400, side=d, r=d * (ex - pos["e"]) / pos["r"] - FEE * (pos["e"] + ex) / pos["r"])); pos = None
            elif not pos["be"] and ((hi[i] - pos["e"]) if d > 0 else (pos["e"] - lo[i])) >= pos["r"]:
                pos["be"] = True
                if d > 0 and pos["e"] > pos["sl"] or d < 0 and pos["e"] < pos["sl"]:
                    pos["sl"] = pos["e"]
            continue
        d = 1 if cl[i] > hh[i] else (-1 if cl[i] < ll[i] else 0)
        if not d or d != trend[i] or i >= len(cl) - 1:
            continue
        e = cl[i]; r = max(RD.SL_ATR * a[i], 0.004 * e)
        pos = dict(d=d, e=e, r=r, sl=e - d * r, i=i, be=False)
    return dict(trades=rs)


def combine(trades):
    """The agent's rule over all trades of all coins: one per coin per advisor, no opposite sides on one coin."""
    kept, open_ = [], []
    for t in sorted(trades, key=lambda x: (x["t"], x["adv"] != "rider")):
        open_ = [o for o in open_ if o["tx"] > t["t"]]
        if any(o["coin"] == t["coin"] and (o["adv"] == t["adv"] or o["side"] != t["side"]) for o in open_):
            continue
        kept.append(t); open_.append(t)
    return kept


def _stats(rs):
    rs = [x for x in rs]
    if not rs:
        return dict(n=0, sum=0, avg=0, win=0, dd=0)
    eq = np.cumsum(rs); dd = float(np.max(np.maximum.accumulate(eq) - eq))
    return dict(n=len(rs), sum=round(float(sum(rs)), 1), avg=round(float(np.mean(rs)), 3),
                win=round(100 * sum(1 for x in rs if x > 0) / len(rs)), dd=round(dd, 1))


def run(coins=None):
    if not _lock.acquire(blocking=False):
        return False
    try:
        from . import pilot as P
        _state.update(running=True, started=time.time(), progress="")
        coins = coins or P.COINS
        end = int(time.time()) // 3600 * 3600
        if OPT.available():
            _state["progress"] = "optimizer (vectorbt)"
            try:
                OPT.run(coins, _hist); db.put("opt_err", None)
            except Exception as e:
                db.put("opt_err", str(e))
        allt, errors, hold = [], [], {}
        for k, coin in enumerate(coins):
            _state["progress"] = f"{k + 1}/{len(coins)} · {coin}"
            for adv, fn in (("alpha", run_alpha), ("rider", run_rider)):
                try:
                    r = fn(coin, end)
                except Exception as e:
                    errors.append(f"{adv} {coin}: {e}"); continue
                allt += [dict(t, coin=coin, adv=adv) for t in r["trades"]]
                if adv == "alpha":
                    hold[coin] = r["hold"]
        kept = combine(allt)
        kept.sort(key=lambda t: t["tx"])
        eq, curve = 0.0, []
        for t in kept:
            eq += t["r"]; curve.append([t["tx"], round(eq, 2)])
        out = dict(t=time.time(), end=end, days=DAYS, coins=coins, errors=errors, hold=hold, params=AL.params(),
                   agent=_stats([t["r"] for t in kept]), curve=curve[-400:],
                   advisors={a: _stats([t["r"] for t in kept if t["adv"] == a]) for a in ("alpha", "rider")},
                   per_coin={c: round(sum(t["r"] for t in kept if t["coin"] == c), 1) for c in coins},
                   took=round(time.time() - _state["started"]))
        db.put("bt_one", out)
        hist = db.get("bt_one_hist", []) or []
        hist.append(dict(t=out["t"], sum=out["agent"]["sum"], n=out["agent"]["n"]))
        db.put("bt_one_hist", hist[-26:])
        return True
    finally:
        _state.update(running=False, progress="")
        _lock.release()


def due():
    last = db.get("bt_one") or {}
    return not _state["running"] and time.time() - (last.get("t") or 0) >= EVERY


def start():
    if _state["running"]:
        return False
    threading.Thread(target=run, daemon=True, name="backtest").start()
    return True


def summary():
    return dict(running=_state["running"], progress=_state["progress"], last=db.get("bt_one"),
                hist=db.get("bt_one_hist", []) or [], opt=OPT.status(), opt_err=db.get("opt_err"))
