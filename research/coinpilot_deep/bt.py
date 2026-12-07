"""Backtest of the league strategies on MEXC history, with the app's own analysts (technical ones only).
entry  = day style, panel agreement (same as the team core)
scalper= scalp style, panel agreement + momentum analyst same side with conf >= 70
hedge  = swing style, only against the team's (day panel) direction; when the team is flat needs strength >= 0.55
Exits like the live room: stop first, target, expiry; stop moves to break-even at +1R. Fees 0.06% per side."""
import sys, json, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, "/home/user/cryptppilot-ai")
from coinpilot import agents as AG, data as X

TF_MAP = {"5min": "5m", "15min": "15m", "1h": "1h", "4h": "4h", "1d": "1D"}
SEC = {"5min": 300, "15min": 900, "1h": 3600, "4h": 14400, "1d": 86400}
FEE = 0.0006
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 90
COINS = (sys.argv[2] if len(sys.argv) > 2 else "BTC,ETH,SOL,XRP,DOGE,BNB,ADA,LINK,AVAX,LTC").split(",")
import os
END = int(time.time()) // 3600 * 3600 - int(os.environ.get("BT_SHIFT_DAYS", "0")) * 86400
WARM = 300
VAR = json.loads(os.environ.get("BT_VAR", "{}"))   # {"strats":[..], "min_str":x, "min_agree":n, "trend_tf":"4h"|"1d", "scalp_trend_tf":...}


def hist(coin, tf, t0, t1):
    import pickle, os.path
    fn = f"cache/{coin}_{tf}_{t0}_{t1}.pkl"
    if os.path.exists(fn):
        return pickle.load(open(fn, "rb"))
    df = _hist(coin, tf, t0, t1)
    os.makedirs("cache", exist_ok=True); pickle.dump(df, open(fn, "wb"))
    return df


def _hist(coin, tf, t0, t1):
    rows, end = [], t1
    while True:
        r, _ = X.chart_history(coin, TF_MAP[tf], end, 1500)
        r = [k for k in r if k[0] < end] if rows else r
        if not r:
            break
        rows = r + rows
        if r[0][0] <= t0 or len(r) < 50:
            break
        end = r[0][0]
    a = np.array([k for k in rows if k[0] >= t0], dtype=float)
    df = pd.DataFrame(a[:, 1:6], columns=["open", "high", "low", "close", "volume"], index=pd.to_datetime(a[:, 0].astype("int64"), unit="s"))
    df["ts"] = a[:, 0].astype("int64")
    return df[~df.index.duplicated()].sort_index()


def panel(fr):
    core = [AG.agent_trend(fr), AG.agent_structure(fr), AG.agent_momentum(fr, {}), AG.agent_meanrev(fr), AG.agent_levels(fr)]
    sk = AG.agent_skeptic(fr, {}, core)
    score = sum(a["bias"] * a["conf"] for a in core); w = sum(a["conf"] for a in core) or 1
    d = int(np.sign(score)); strength = abs(score) / w
    agree = sum(1 for a in core if a["bias"] == d and d)
    ok = not sk["veto"] and d != 0 and agree >= 3 and strength >= 0.22
    return dict(d=d, ok=ok, strength=strength, agree=agree, mom=core[2], atr=core[4]["levels"]["atr"])


def run(args):
    coin, strat = args
    style = {"entry": "day", "scalper": "scalp", "hedge": "swing"}[strat]
    st = AG.STYLES[style]
    days = DAYS if strat != "scalper" else min(DAYS, 45)
    t0 = END - days * 86400
    try:
        ttf = VAR.get("trend_tf") if strat == "entry" else VAR.get("scalp_trend_tf") if strat == "scalper" else None
        tfs = list(st["tfs"]) + (["15min"] if strat == "hedge" else []) + ([ttf] if ttf else [])
        frames = {tf: hist(coin, tf, t0 - WARM * SEC[tf], END) for tf in set(tfs)}
    except Exception as e:
        return dict(coin=coin, strat=strat, err=str(e))
    fast_tf = st["tfs"][0]; fast = frames[fast_tf]; fsec = SEC[fast_tf]
    idx = int(np.searchsorted(fast.ts.values, t0))
    hi, lo, cl, ts = (fast[k].values for k in ("high", "low", "close", "ts"))
    step = 2 if strat == "scalper" else 1

    def view(t, keys):
        out = {}
        for tf in keys:
            df = frames[tf]; j = np.searchsorted(df.ts.values, t - SEC[tf] + 1, side="right")
            if j >= 60:
                out[tf] = df.iloc[max(0, j - 300):j]
        return out
    R = []; pos = None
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
                risk = abs(pos["entry"] - pos["sl0"])
                r = s * (ex - pos["entry"]) / risk - FEE * (pos["entry"] + ex) / risk
                R.append(dict(r=r, ts=pos["ts"], side=s))
                pos = None
            else:
                fav = (hi[i] - pos["entry"]) if s > 0 else (pos["entry"] - lo[i])
                if fav >= abs(pos["entry"] - pos["sl0"]):
                    pos["sl"] = pos["entry"]                 # risk agent: break-even at +1R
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
        if not p["ok"]:
            continue
        if strat in ("entry", "scalper"):
            if p["strength"] < VAR.get("min_str" if strat == "entry" else "s_min_str", 0):
                continue
            if strat == "entry" and p["agree"] < VAR.get("min_agree", 0):
                continue
            if ttf:
                tv = view(tc, [ttf])
                if ttf not in tv or AG.agent_trend({ttf: tv[ttf]})["bias"] != p["d"]:
                    continue
        if strat == "scalper" and not (p["mom"]["bias"] == p["d"] and p["mom"]["conf"] >= 70):
            continue
        if strat == "hedge":
            try:
                team = panel(view(tc, AG.STYLES["day"]["tfs"]))
            except Exception:
                continue
            tdir = team["d"] if team["ok"] else 0
            if not ((tdir and p["d"] * tdir < 0) or (not tdir and p["strength"] >= 0.55)):
                continue
        price = float(cl[i]); sl_d = max(st["atr"] * p["atr"], 0.004 * price); tp_d = (st["tp"] + p["strength"]) * sl_d
        pos = dict(side=p["d"], entry=price, sl=price - p["d"] * sl_d, sl0=price - p["d"] * sl_d, tp=price + p["d"] * tp_d,
                   ts=tc, exp=tc + st["exp_h"] * 3600)
    hold = (cl[-1] / cl[idx] - 1) * 100
    return dict(coin=coin, strat=strat, days=days, rs=[x["r"] for x in R], hold=round(hold, 1))


if __name__ == "__main__":
    jobs = [(c, s) for s in VAR.get("strats", ["entry", "scalper", "hedge"]) for c in COINS]
    t = time.time()
    with ProcessPoolExecutor(4) as ex:
        res = list(ex.map(run, jobs))
    json.dump(res, open(sys.argv[3] if len(sys.argv) > 3 else "bt.json", "w"))
    print("done", round(time.time() - t), "s")
