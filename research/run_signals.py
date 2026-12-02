"""Signals system research: which strategy works per trading style, pooled over MANY Bybit coins.

Data: 1 year of Bybit linear klines (5m/15m/1h/4h) for ~60 crypto perps (top 40 by turnover + 20 random
from ranks 41-250), fetched from api.bybit.com. Trades are walked through 5-minute bars (SL first when
both are hit in the same bar), so this is coarser than the 1-minute Stage-1 engine.

Markets:  futures - long + short, taker 0.055% / maker 0.02%, 2 bps slippage, funding 0.01%/8h, max 5x
          spot    - long only, 0.1% / 0.1%, 2 bps slippage, no funding, no leverage
Walk-forward: parameters chosen on the first 6 months (IS), reported on the last 6 months (OOS).
Usage: python run_signals.py <klines dir>   ->  results/signals_*.csv
"""
import glob, itertools, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
from bt import engine, strategies as S

KD = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "data", "klines")
OUT = os.path.join(os.path.dirname(__file__), "results")
TFS = {"5min": "5", "15min": "15", "1h": "60", "4h": "240"}
FUT = engine.Costs(taker=0.00055, maker=0.0002, slip=0.0002, funding_8h=0.0001 * 5)   # x5: one bar = 5 minutes
SPOT = engine.Costs(taker=0.001, maker=0.001, slip=0.0002, funding_8h=0.0)

STYLES = {   # style -> [(strategy, grid)]
    "scalp": [("RSI2_MeanRev", dict(tf=["5min"], lo=[5, 10], hi=[90, 95], trend=[200], sl_atr=[2.0, 3.0], tp_atr=[1.0, 2.0], hold=[24])),
              ("HB_Bollinger", dict(tf=["5min"], bb_len=[50, 100], bb_std=[2.0, 2.5], sl_atr=[2.0, 3.0], tp_atr=[1.5, 3.0], hold=[24])),
              ("Donchian_TSMOM", dict(tf=["5min"], n=[20, 55], sl_atr=[2.0, 3.0], tp_atr=[4.0, 8.0], hold=[100], trend=[200]))],
    "day": [("Donchian_TSMOM", dict(tf=["15min", "1h"], n=[20, 55], sl_atr=[2.0, 3.0], tp_atr=[4.0, 8.0], hold=[100], trend=[200])),
            ("Trend_Pullback", dict(tf=["15min", "1h"], lo=[30, 40], hi=[60, 70], sl_atr=[1.5, 2.5], tp_atr=[3.0, 5.0], hold=[48])),
            ("RSI2_MeanRev", dict(tf=["15min", "1h"], lo=[5, 10], hi=[90, 95], trend=[200], sl_atr=[2.0, 3.0], tp_atr=[1.0, 2.0], hold=[24])),
            ("HB_SuperTrend", dict(tf=["15min", "1h"], length=[20], mult=[3.0, 4.0], dist=[0.01, 0.02], sl_atr=[2.0, 3.0], tp_atr=[6.0], hold=[200]))],
    "swing": [("Donchian_TSMOM", dict(tf=["4h"], n=[20, 55], sl_atr=[2.0, 3.0], tp_atr=[6.0, 10.0], hold=[300], trend=[100, 200])),
              ("EMA_Cross_TSMOM", dict(tf=["4h"], fast=[10, 20], slow=[100, 200], sl_atr=[2.0, 3.0], tp_atr=[6.0, 10.0], hold=[300])),
              ("HB_SuperTrend", dict(tf=["4h"], length=[20], mult=[3.0, 4.0], dist=[0.01, 0.02], sl_atr=[2.0, 3.0], tp_atr=[6.0, 10.0], hold=[200]))],
}


def load(sym, tf):
    z = np.load(f"{KD}/{sym}_{TFS[tf]}.npz")
    df = pd.DataFrame(dict(open=z["o"], high=z["h"], low=z["l"], close=z["c"], volume=z["v"], quote_vol=z["q"]),
                      index=pd.to_datetime(z["t"], unit="ms"))
    df["buy_vol"] = 0.0; df["trades"] = 0
    return df[~df.index.duplicated()].sort_index()


def run_symbol(sym):
    base = load(sym, "5min"); base["t"] = base.index.as_unit("ms").asi8
    tick = float(np.nanmin(np.diff(np.unique(np.round(base.close.to_numpy()[-5000:], 10))))) or 1e-8
    cut = base.index.searchsorted(base.index[0] + (base.index[-1] - base.index[0]) / 2)
    frames = {tf: load(sym, tf) for tf in TFS}
    out = []
    for style, cands in STYLES.items():
        for name, grid in cands:
            f = S.REGISTRY[name][0]
            for combo in itertools.product(*grid.values()):
                p = dict(zip(grid, combo)); tf = p["tf"]; dft = frames[tf]
                a = f(dft, **p)
                pos = base.index.get_indexer(dft.index + pd.Timedelta(tf) - pd.Timedelta("5min"))
                ok = pos >= 0
                m = {}
                for k, v in a.items():
                    o = np.zeros(len(base), dtype=v.dtype); o[pos[ok]] = v[ok]; m[k] = o
                m["hold"] = m["hold"] // 5
                for market, costs, lev in (("futures", FUT, 5.0), ("spot", SPOT, 1.0)):
                    sig = m["sig"] if market == "futures" else np.where(m["sig"] > 0, 1, 0).astype(np.int8)
                    row = dict(symbol=sym, style=style, strategy=name, market=market, params=repr({k: v for k, v in p.items()}))
                    for seg, sl in (("is", slice(0, cut)), ("oos", slice(cut, len(base)))):
                        tr, eq = engine.run(base.iloc[sl], sig[sl], m["sl_d"][sl], m["tp_d"][sl], m["hold"][sl],
                                            m["exit_l"][sl], m["exit_s"][sl], tick=tick, costs=costs, max_lev=lev)
                        mt = engine.metrics(tr, eq, base.t.to_numpy()[sl])
                        row.update({f"{seg}_{k}": v for k, v in mt.items() if k in ("trades", "net_pct", "pf", "win_pct", "mdd_pct", "sharpe")})
                    out.append(row)
    return out


if __name__ == "__main__":
    uni = json.load(open(f"{KD}/universe.json"))["symbols"]
    syms = [s for s in uni if all(os.path.exists(f"{KD}/{s}_{iv}.npz") for iv in TFS.values())]
    print(len(syms), "symbols", flush=True)
    t0 = time.time(); rows = []
    with ProcessPoolExecutor(max(1, os.cpu_count() - 1)) as ex:
        for i, r in enumerate(ex.map(run_symbol, syms)):
            rows += r; print(i + 1, syms[i], f"{time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(rows).to_csv(f"{OUT}/signals_all.csv", index=False)
    print("saved", len(rows), "rows")
