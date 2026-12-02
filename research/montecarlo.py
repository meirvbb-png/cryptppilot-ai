"""Monte Carlo robustness for the live bots: bootstrap the 2026 out-of-sample trades (per-trade return on
equity, all 3 coins pooled) 10,000 times over one year of trading and report the spread of outcomes.
Usage: python montecarlo.py   ->  results/montecarlo.csv"""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from bt import data, engine, strategies as S
from app.strategies import BOTS

IS_END = "2026-01-01"; N = 10_000; rng = np.random.default_rng(7)
rows = []
cache = {s: data.load_1m(s) for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT")}
for b in BOTS:
    if b["strategy"] not in S.REGISTRY or b["strategy"] == "FreqAI_LGBM_Clf":
        continue
    f, _ = S.REGISTRY[b["strategy"]]
    rets, years = [], 0.0
    for sym, d in cache.items():
        d = d.loc[IS_END:]
        dft = data.resample(d, b["tf"]); a = f(dft, b["tf"], **b["params"])
        m = data.map_signals(d, dft, b["tf"], **a)
        tr, eq = engine.run(d, m["sig"], m["sl_d"], m["tp_d"], m["hold"], m["exit_l"], m["exit_s"], tick=data.TICK[sym])
        eq_before = np.r_[500.0, 500.0 + np.cumsum(tr[:, 8])][:len(tr)]
        rets += list(tr[:, 8] / eq_before)                # each trade as a fraction of equity
        years = (d.index[-1] - d.index[0]).days / 365
    rets = np.array(rets); per_year = len(rets) / years / 3  # trades per coin-portfolio per year
    k = max(1, int(round(per_year)))
    sims = rng.choice(rets, size=(N, k * 3), replace=True)   # one year, 3 coins (risk is split per coin)
    curve = np.cumprod(1 + sims / 3, axis=1)                   # 1/3 of equity at risk per coin
    final = 100 * (curve[:, -1] - 1)
    peak = np.maximum.accumulate(np.c_[np.ones(N), curve], axis=1)
    mdd = 100 * ((np.c_[np.ones(N), curve] - peak) / peak).min(1)
    rows.append(dict(bot=b["id"], name=b["name"], trades_2026=len(rets), trades_year=k * 3,
                     p_profit=round(100 * (final > 0).mean(), 1), median_pct=round(np.median(final), 1),
                     p5_pct=round(np.percentile(final, 5), 1), p95_pct=round(np.percentile(final, 95), 1),
                     mdd_median=round(np.median(mdd), 1), mdd_p95=round(np.percentile(mdd, 5), 1),
                     p_hit_kill20=round(100 * (mdd <= -20).mean(), 1)))
    print(rows[-1], flush=True)
pd.DataFrame(rows).to_csv(os.path.join(os.path.dirname(__file__), "results", "montecarlo.csv"), index=False)
