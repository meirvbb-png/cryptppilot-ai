"""Weekly backtest of the agents league, run inside the app on MEXC history.

Replays the last DAYS days bar by bar with the app's own technical analysts (trend, structure, momentum,
mean-reversion, levels + the skeptic) and the same entry rules the league books use live (league.RULES),
then manages each trade like the room does: stop first, then target, then expiry; stop to break-even at +1R;
taker fee + slippage (0.075%) per side. Results are in R (1R = what the trade risked).

Order flow / positioning / sentiment / news have no history, so they sit out here — the live books use them.
Before it, the fair optimizer (optimizer.py, vectorbt) picks the AlphaTrend agent's settings.
Runs in one background thread, about once a week (and once after a fresh start), results kept in the store.
"""
import threading, time
import numpy as np, pandas as pd
from . import agents as AG, alpha as AL, data as X, rider as RD, store as db, league as LG, optimizer as OPT

DAYS, SCALP_DAYS, RIDER_DAYS = 90, 45, 365     # the daily rider trades rarely, so it gets a year
EVERY = 7 * 86400
FEE = 0.00055 + 0.0002            # taker fee + slippage per side, same as the live room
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


def panel(fr):
    """The technical half of the analyst panel, scored like agents.analyze."""
    core = [AG.agent_trend(fr), AG.agent_structure(fr), AG.agent_momentum(fr, {}), AG.agent_meanrev(fr), AG.agent_levels(fr)]
    sk = AG.agent_skeptic(fr, {}, core)
    score = sum(a["bias"] * a["conf"] for a in core); w = sum(a["conf"] for a in core) or 1
    d = int(np.sign(score)); strength = abs(score) / w
    agree = sum(1 for a in core if a["bias"] == d and d)
    ok = not sk["veto"] and d != 0 and agree >= 3 and strength >= 0.22
    return dict(d=d, ok=ok, strength=strength, agree=agree, mom=core[2], atr=core[4]["levels"]["atr"])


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
                rs.append(d * (ex - pos["e"]) / pos["r"] - FEE * (pos["e"] + ex) / pos["r"]); pos = None
            elif ((hi[i] - pos["e"]) if d > 0 else (pos["e"] - lo[i])) >= pos["r"]:
                pos["sl"] = pos["e"]
            continue
        if not sig[i] or sig[i] != dt[i] or i >= len(cl) - 1:
            continue
        d = int(sig[i]); e = cl[i]; r = max(AL.SL_ATR * a[i], 0.004 * e)
        pos = dict(d=d, e=e, r=r, sl=e - d * r, tp=e + d * AL.TP_R * r, i=i)
    return dict(rs=[round(x, 3) for x in rs], hold=round((cl[-1] / cl[i0] - 1) * 100, 1), days=DAYS)


def run_rider(coin, end):
    """Daily rider on daily bars, exactly like the room runs it: stop 2×ATR, pulled along the 10-day channel,
    break-even at +1R, 60-day expiry. Same-day stop/BE ambiguity is resolved against us (stop first)."""
    t0 = end - RIDER_DAYS * 86400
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
                rs.append(d * (ex - pos["e"]) / pos["r"] - FEE * (pos["e"] + ex) / pos["r"]); pos = None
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
    return dict(rs=[round(x, 3) for x in rs], hold=round((cl[-1] / cl[i0] - 1) * 100, 1), days=RIDER_DAYS)


def run_one(coin, agent, end):
    if agent == "alpha":
        return run_alpha(coin, end)
    if agent == "rider":
        return run_rider(coin, end)
    style = LG.STYLE[agent]; st = AG.STYLES[style]; rule = LG.RULES[agent]
    days = SCALP_DAYS if agent == "scalper" else DAYS
    t0 = end - days * 86400
    ttf = rule.get("trend_tf")
    tfs = set(st["tfs"]) | ({ttf} if ttf else set()) | (set(AG.STYLES["day"]["tfs"]) if agent == "hedge" else set())
    frames = {tf: _hist(coin, tf, t0 - WARM * SEC[tf], end) for tf in tfs}
    fast_tf = st["tfs"][0]; fast = frames[fast_tf]; fsec = SEC[fast_tf]
    idx = int(np.searchsorted(fast.ts.values, t0))
    hi, lo, cl, ts = (fast[k].values for k in ("high", "low", "close", "ts"))
    step = 2 if agent == "scalper" else 1

    def view(t, keys):
        out = {}
        for tf in keys:
            df = frames[tf]; j = np.searchsorted(df.ts.values, t - SEC[tf] + 1, side="right")
            if j >= 60:
                out[tf] = df.iloc[max(0, j - 300):j]
        return out

    rs, pos = [], None
    for i in range(idx, len(fast)):
        tc = int(ts[i]) + fsec
        if pos:
            s = pos["side"]; ex = None
            if (s > 0 and lo[i] <= pos["sl"]) or (s < 0 and hi[i] >= pos["sl"]):
                ex = pos["sl"]
            elif (s > 0 and hi[i] >= pos["tp"]) or (s < 0 and lo[i] <= pos["tp"]):
                ex = pos["tp"]
            elif tc >= pos["exp"]:
                ex = cl[i]
            if ex is not None:
                risk = pos["risk"]
                rs.append(s * (ex - pos["entry"]) / risk - FEE * (pos["entry"] + ex) / risk)
                pos = None
            elif ((hi[i] - pos["entry"]) if s > 0 else (pos["entry"] - lo[i])) >= pos["risk"]:
                pos["sl"] = pos["entry"]
            continue
        if (i - idx) % step or i >= len(fast) - 1:
            continue
        fr = view(tc, st["tfs"])
        if len(fr) < len(st["tfs"]):
            continue
        try:
            p = panel(fr)
        except Exception:
            continue
        if not p["ok"] or p["strength"] < rule.get("min_str", 0) or p["agree"] < rule.get("min_agree", 0):
            continue
        if ttf:
            tv = view(tc, [ttf])
            if ttf not in tv or AG.agent_trend(tv)["bias"] != p["d"]:
                continue
        if agent == "scalper" and not (p["mom"]["bias"] == p["d"] and p["mom"]["conf"] >= rule["min_mom"]):
            continue
        if agent == "hedge":
            try:
                team = panel(view(tc, AG.STYLES["day"]["tfs"]))
            except Exception:
                continue
            tdir = team["d"] if team["ok"] else 0
            if not ((tdir and p["d"] * tdir < 0) or (not tdir and p["strength"] * 100 >= rule["flat_str"])):
                continue
        price = float(cl[i]); sl_d = max(st["atr"] * p["atr"], 0.004 * price); tp_d = (st["tp"] + p["strength"]) * sl_d
        pos = dict(side=p["d"], entry=price, sl=price - p["d"] * sl_d, risk=sl_d, tp=price + p["d"] * tp_d,
                   exp=tc + st["exp_h"] * 3600)
    return dict(rs=[round(r, 3) for r in rs], hold=round((cl[-1] / cl[idx] - 1) * 100, 1), days=days)


def _stats(rs):
    n = len(rs)
    if not n:
        return dict(n=0, win=0, sum=0, avg=0, dd=0)
    eq = pk = dd = 0
    for r in rs:
        eq += r; pk = max(pk, eq); dd = max(dd, pk - eq)
    return dict(n=n, win=round(100 * sum(1 for r in rs if r > 0) / n), sum=round(sum(rs), 1),
                avg=round(sum(rs) / n, 2), dd=round(dd, 1))


def run(coins=None):
    if not _lock.acquire(blocking=False):
        return False
    try:
        _state.update(running=True, started=time.time(), progress="")
        from . import room as R
        coins = (coins or R.watchlist())[:10]
        end = int(time.time()) // 3600 * 3600
        if OPT.available():                                   # fair optimizer first: it picks AlphaTrend's settings
            _state["progress"] = "optimizer (vectorbt)"
            try:
                OPT.run(coins, _hist); db.put("opt_err", None)
            except Exception as e:
                db.put("opt_err", str(e))
        out = dict(t=time.time(), end=end, days=DAYS, scalp_days=SCALP_DAYS, coins=coins, books={}, hold={}, errors=[])
        jobs = [(a, c) for a in LG.RULES for c in coins]
        for k, (agent, coin) in enumerate(jobs):
            _state["progress"] = f"{k}/{len(jobs)} · {agent} {coin}"
            try:
                r = run_one(coin, agent, end)
            except Exception as e:
                out["errors"].append(f"{agent} {coin}: {e}"); continue
            b = out["books"].setdefault(agent, dict(coins={}, rs=[]))
            b["coins"][coin] = dict(_stats(r["rs"]), days=r["days"])
            b["rs"] += r["rs"]
            if agent == "entry":
                out["hold"][coin] = r["hold"]
        for agent, b in out["books"].items():
            b.update(_stats(b.pop("rs")))
            b["up"] = sum(1 for c in b["coins"].values() if c["sum"] > 0)
            b["rule"] = LG.RULES[agent].get("say", "")
            if agent == "alpha":
                b["params"] = AL.params()
        out["took"] = round(time.time() - _state["started"])
        db.put("bt_last", out)
        hist = db.get("bt_hist", []) or []
        hist.append(dict(t=out["t"], **{a: dict(sum=b["sum"], n=b["n"], avg=b["avg"]) for a, b in out["books"].items()}))
        db.put("bt_hist", hist[-26:])
        return True
    finally:
        _state.update(running=False, progress="")
        _lock.release()


def due():
    last = db.get("bt_last") or {}
    return not _state["running"] and time.time() - (last.get("t") or 0) >= EVERY


def start():
    """Kick off a run in the background (no-op if one is already going)."""
    if _state["running"]:
        return False
    threading.Thread(target=run, daemon=True, name="backtest").start()
    return True


def status():
    return dict(running=_state["running"], progress=_state["progress"], started=_state["started"],
                last=db.get("bt_last"), opt=OPT.status(), opt_err=db.get("opt_err"), hist=db.get("bt_hist", []) or [], every_days=EVERY // 86400)
