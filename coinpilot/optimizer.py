"""Fair optimizer (vectorbt): picks the AlphaTrend agent's settings without fooling itself.

  1. LEARN  — try a grid of period × coeff on the OLDER 90 days (10 coins, 1h, daily-trend filter on).
  2. CHECK  — take the best one and run it on the NEWER 90 days it never saw.
  3. ADOPT  — only if it is profitable there AND at least as good as the default (alpha.DEFAULT). Otherwise keep the default.

vectorbt runs all 25 settings at once per coin. Its stops are the same 1.5 ATR stop / 2.5R target as the room;
the 72h expiry and break-even move aren't modelled here, so this ranks settings — the weekly backtest (backtest.py)
then measures the adopted one with the room's exact rules.

vectorbt is optional ("Apache 2.0 with Commons Clause": free to use, not to sell). Without it, the agent keeps its
default settings and the app works the same.
"""
import time
import numpy as np, pandas as pd
from . import alpha as AL, store as db

PERIODS = (7, 10, 14, 20, 28)
COEFFS = (0.5, 1.0, 1.5, 2.0, 3.0)
DAYS = 90
FEE = 0.00055 + 0.0002            # taker fee + slippage per side, same as the live room


def available():
    try:
        import vectorbt  # noqa: F401
        return True
    except Exception:
        return False


def _coin_grid(h1, d1, t0, t1, vbt):
    """Mean return (%) and trade count of every grid setting for one coin over [t0, t1)."""
    dside = AL.daily_side(d1)
    dt = pd.Series(dside.values, index=d1.ts.values).reindex(h1.ts.values, method="ffill").values
    win = (h1.ts.values >= t0) & (h1.ts.values < t1)
    cols, L, S = [], {}, {}
    for p in PERIODS:
        for k in COEFFS:
            s = AL.signals(h1, p, k).values
            ok = win & (s == dt)
            L[(p, k)] = ok & (s > 0); S[(p, k)] = ok & (s < 0); cols.append((p, k))
    idx = h1.index
    entries = pd.DataFrame({c: L[c] for c in cols}, index=idx)
    shorts = pd.DataFrame({c: S[c] for c in cols}, index=idx)
    atr = AL.rma(AL.true_range(h1), 14)
    sl = np.maximum(AL.SL_ATR * atr / h1.close, AL.MIN_STOP).values
    close = pd.DataFrame({c: h1.close.values for c in cols}, index=idx)
    slx = pd.DataFrame({c: sl for c in cols}, index=idx)
    pf = vbt.Portfolio.from_signals(close, entries=entries, short_entries=shorts, sl_stop=slx, tp_stop=slx * AL.TP_R,
                                    fees=FEE, freq="1h", upon_opposite_entry="Ignore", accumulate=False)
    ret = pf.total_return() * 100; n = pf.trades.count()
    return {c: (float(ret[c]), int(n[c])) for c in cols}


def run(coins, hist):
    """hist(coin, tf, t0, t1) -> DataFrame with a ts column (backtest._hist)."""
    import vectorbt as vbt
    end = int(time.time()) // 3600 * 3600
    mid, start = end - DAYS * 86400, end - 2 * DAYS * 86400
    tot = {}
    used = []
    for coin in coins:
        try:
            h1 = hist(coin, "1h", start - 300 * 3600, end)
            d1 = hist(coin, "1d", start - 300 * 86400, end)
        except Exception:
            continue
        tr = _coin_grid(h1, d1, start, mid, vbt); te = _coin_grid(h1, d1, mid, end, vbt)
        for c in tr:
            t = tot.setdefault(c, dict(train=0.0, test=0.0, n_train=0, n_test=0))
            t["train"] += tr[c][0]; t["test"] += te[c][0]; t["n_train"] += tr[c][1]; t["n_test"] += te[c][1]
        used.append(coin)
    if not used:
        raise RuntimeError("no data")
    k = len(used)
    grid = [dict(period=p, coeff=c, train=round(v["train"] / k, 2), test=round(v["test"] / k, 2),
                 n_train=v["n_train"], n_test=v["n_test"]) for (p, c), v in tot.items()]
    best = max(grid, key=lambda g: g["train"])
    dflt = next(g for g in grid if g["period"] == AL.DEFAULT["period"] and g["coeff"] == AL.DEFAULT["coeff"])
    adopt = best["test"] > 0 and best["test"] >= dflt["test"]
    if adopt:
        why = "ההגדרה הכי טובה בתקופת הלימוד החזיקה גם בתקופה שלא ראתה — אומצה"
    elif best["test"] <= 0:
        why = "ההגדרה הכי טובה בתקופת הלימוד הפסידה בתקופה החדשה — נשארים עם ברירת המחדל"
    else:
        why = "ההגדרה הכי טובה לא ניצחה את ברירת המחדל בתקופה החדשה — נשארים עם ברירת המחדל"
    use = dict(period=best["period"], coeff=best["coeff"]) if adopt else dict(AL.DEFAULT)
    out = dict(t=time.time(), coins=used, train=[start, mid], test=[mid, end], grid=grid, best=best, default=dflt,
               adopted=adopt, use=use, why=why, engine=f"vectorbt {vbt.__version__}")
    db.put("opt_alpha", out)
    return out


def status():
    return dict(available=available(), last=db.get("opt_alpha"))
