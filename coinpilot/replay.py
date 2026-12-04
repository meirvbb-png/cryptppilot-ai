"""Replay: rewind the market to a past date and let the technical analysts trade it bar by bar.
Only the analysts that can be rebuilt from candles take part (trend, SMC structure, momentum, mean
reversion, levels + the skeptic). Order book, funding, sentiment and news have no history here, so
they sit out - the replay says so. Every decision only sees candles that had closed by then."""
import time
from datetime import datetime, timezone
import numpy as np
import pandas as pd
from . import agents as AG, data as X

TF_MAP = {"5min": "5m", "15min": "15m", "1h": "1h", "4h": "4h", "1d": "1D"}
TF_SEC = {"5min": 300, "15min": 900, "1h": 3600, "4h": 14400, "1d": 86400}
DAYS = {"scalp": 2, "day": 7, "swing": 30}
WARM = 260                      # bars of history before the start so EMA200 etc. are warmed up
FEE = 0.0006                    # per side, taker
START_EQ = 100.0
RISK = 0.03
LEV = 5


def _df(rows):
    if not rows:
        return None
    a = np.array(rows, dtype=float)
    df = pd.DataFrame(a[:, 1:6], columns=["open", "high", "low", "close", "volume"],
                      index=pd.to_datetime(a[:, 0].astype("int64"), unit="s"))
    df["ts"] = a[:, 0].astype("int64")
    return df[~df.index.duplicated()].sort_index()


def replay(coin, date, style="day", days=None, off=None):
    st = AG.STYLES.get(style, AG.STYLES["day"])
    try:
        t0 = int(datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
    except Exception:
        return dict(error="תאריך לא תקין (YYYY-MM-DD)")
    days = float(days or DAYS.get(style, 7))
    days = max(0.5, min(days, 60))
    t1 = min(int(time.time()), t0 + int(days * 86400))
    if t1 - t0 < 3600 * 6:
        return dict(error="התאריך קרוב מדי להיום — בחר תאריך מוקדם יותר")
    frames = {}
    for tf in st["tfs"]:
        sec = TF_SEC[tf]
        bars = min(1500, int((t1 - t0) / sec) + WARM)
        rows, _ = X.chart_history(coin, TF_MAP[tf], t1, bars)
        df = _df(rows)
        if df is None or len(df) < 60:
            return dict(error=f"אין מספיק היסטוריה ל-{coin} בטווח הזה")
        frames[tf] = df
    fast = frames[st["tfs"][0]]
    fsec = TF_SEC[st["tfs"][0]]
    idx = np.searchsorted(fast.ts.values, t0)
    if idx < 60 or idx >= len(fast) - 2:
        return dict(error="אין מספיק נרות לפני/אחרי התאריך הזה")
    off = set(off or [])
    n_bars = len(fast) - idx
    every = max(1, n_bars // 450)                 # keep the walk around ~450 decisions
    eq = START_EQ; peak = eq; mdd = 0.0
    pos = None; trades = []; decisions = 0; vetoes = 0
    hi, lo, cl, op, ts = (fast[k].values for k in ("high", "low", "close", "open", "ts"))

    def view(t):
        out = {}
        for tf, df in frames.items():
            j = np.searchsorted(df.ts.values, t - TF_SEC[tf] + 1, side="right")   # only fully closed bars
            if j >= 30:
                out[tf] = df.iloc[max(0, j - 300):j]
        return out

    for i in range(idx, len(fast)):
        t_close = int(ts[i]) + fsec
        if pos:                                      # manage the open trade on this bar
            s = pos["side"]; ex = None
            if (s > 0 and lo[i] <= pos["sl"]) or (s < 0 and hi[i] >= pos["sl"]):
                ex, why = pos["sl"], "סטופ"
            elif (s > 0 and hi[i] >= pos["tp"]) or (s < 0 and lo[i] <= pos["tp"]):
                ex, why = pos["tp"], "יעד"
            elif t_close >= pos["exp"]:
                ex, why = cl[i], "פג תוקף"
            if ex is not None:
                gross = s * (ex - pos["entry"]) * pos["qty"]
                fees = FEE * pos["qty"] * (pos["entry"] + ex)
                pnl = gross - fees
                eq += pnl; peak = max(peak, eq); mdd = max(mdd, (peak - eq) / peak * 100)
                r = s * (ex - pos["entry"]) / abs(pos["entry"] - pos["sl0"])
                trades.append(dict(side=s, entry=pos["entry"], exit=ex, ts=pos["ts"], exit_ts=t_close, why=why,
                                   pnl=round(pnl, 3), r=round(r, 2), sl=pos["sl0"], tp=pos["tp"],
                                   votes=pos["votes"], agree=pos["agree"]))
                pos = None
            continue
        if (i - idx) % every or i >= len(fast) - 1:
            continue
        fr = view(t_close)
        if len(fr) < len(frames):
            continue
        decisions += 1
        try:
            every_a = [AG.agent_trend(fr), AG.agent_structure(fr), AG.agent_momentum(fr, {}),
                       AG.agent_meanrev(fr), AG.agent_levels(fr)]
        except Exception:
            continue
        core = [a for a in every_a if a["name"] not in off]
        if len(core) < 3:
            continue
        sk = AG.agent_skeptic(fr, {}, core)
        score = sum(a["bias"] * a["conf"] for a in core); w = sum(a["conf"] for a in core) or 1
        d = int(np.sign(score)); strength = abs(score) / w
        agree = sum(1 for a in core if a["bias"] == d and d)
        if sk["veto"]:
            vetoes += 1
            continue
        if d == 0 or agree < 3 or strength < 0.22:
            continue
        lv = every_a[4]["levels"]
        price = float(cl[i])
        sl_d = max(st["atr"] * lv["atr"], 0.004 * price)
        tp_d = (st["tp"] + strength) * sl_d
        qty = (eq * RISK) / sl_d
        qty = min(qty, eq * LEV / price)                 # can't exceed the margin we have
        if qty <= 0:
            continue
        pos = dict(side=d, entry=price, sl=price - d * sl_d, sl0=price - d * sl_d, tp=price + d * tp_d, qty=qty,
                   ts=t_close, exp=t_close + st["exp_h"] * 3600, agree=agree,
                   votes={a["name"]: a["bias"] for a in core})
    if pos:                                              # still open at the end: mark it at the last close
        ex = float(cl[-1]); s = pos["side"]
        pnl = s * (ex - pos["entry"]) * pos["qty"] - FEE * pos["qty"] * (pos["entry"] + ex)
        eq += pnl
        trades.append(dict(side=s, entry=pos["entry"], exit=ex, ts=pos["ts"], exit_ts=int(ts[-1]) + fsec, why="עדיין פתוחה",
                           pnl=round(pnl, 3), r=round(s * (ex - pos["entry"]) / abs(pos["entry"] - pos["sl0"]), 2),
                           sl=pos["sl0"], tp=pos["tp"], votes=pos["votes"], agree=pos["agree"]))
    n = len(trades); wins = sum(1 for t in trades if t["pnl"] > 0)
    hold = (float(cl[-1]) / float(op[idx]) - 1) * 100
    chart = [[int(ts[k]), float(op[k]), float(hi[k]), float(lo[k]), float(cl[k]), float(fast.volume.values[k])]
             for k in range(max(0, idx - 40), len(fast))]
    if len(chart) > 900:                                  # thin the drawing, never the simulation
        step = len(chart) // 900 + 1
        chart = [[c[0], c[1], max(x[2] for x in chart[k:k + step]), min(x[3] for x in chart[k:k + step]),
                  chart[min(k + step, len(chart)) - 1][4], sum(x[5] for x in chart[k:k + step])]
                 for k, c in enumerate(chart) if k % step == 0]
    return dict(coin=coin, style=style, style_he=st["he"], tf=TF_MAP[st["tfs"][0]], start=t0, end=t1, days=days,
                trades=trades, candles=chart, decisions=decisions, vetoes=vetoes,
                summary=dict(n=n, wins=wins, win=round(100 * wins / n, 1) if n else 0,
                             pnl=round(eq - START_EQ, 2), ret=round(eq - START_EQ, 2), equity=round(eq, 2),
                             avg_r=round(sum(t["r"] for t in trades) / n, 2) if n else 0,
                             max_dd=round(mdd, 1), hold=round(hold, 2)),
                note="ברי-פליי משתתפים רק אנליסטים טכניים (מגמה, SMC, מומנטום, חזרה לממוצע, רמות + הספקן). "
                     "ספר פקודות, מימון, סנטימנט וחדשות אין להם היסטוריה ולכן לא מצביעים.")
