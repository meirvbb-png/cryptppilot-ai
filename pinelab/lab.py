"""Pine Lab: test any TradingView Pine Script indicator on many Bybit coins before trusting its signals.

  1. PineTS (runner.cjs, Node) runs the script on each coin's candles -> LONG / SHORT (and optional SL / TP) plots.
  2. The research engine (research/bt/engine.py) trades every signal: entry at the next candle's open, stop and
     target checked inside each candle (stop first if both), Bybit fees + slippage (+ funding on futures).
  3. Walk-forward verdict: first half of the history vs the second half, pooled over all coins.
"""
import json, os, subprocess, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "research"))
from bt import engine, ind  # noqa: E402

RUNNER = Path(__file__).with_name("runner.cjs")
TF_MIN = {"5min": 5, "15min": 15, "1h": 60, "4h": 240, "1d": 1440}
COSTS = {"futures": dict(taker=0.00055, maker=0.0002, slip=0.0002, funding_8h=0.0001),
         "spot": dict(taker=0.001, maker=0.001, slip=0.0002, funding_8h=0.0)}

EXAMPLE = """//@version=6
indicator("Donchian breakout (example)", overlay=true)
len = input.int(55, "Channel")
up = ta.highest(high, len)[1]
dn = ta.lowest(low, len)[1]
trend = ta.ema(close, 200)
plot(close > up and close > trend ? 1 : 0, "LONG")
plot(close < dn and close < trend ? 1 : 0, "SHORT")
"""


def run_pine(source, frames, tf, timeout=600):
    """frames: {symbol: DataFrame(open,high,low,close,volume) indexed by candle open time}."""
    series = [dict(symbol=s, tf=tf, candles=np.c_[df.index.as_unit("ms").asi8, df[["open", "high", "low", "close", "volume"]].to_numpy()].tolist())
              for s, df in frames.items()]
    p = subprocess.run(["node", str(RUNNER)], input=json.dumps(dict(source=source, series=series)),
                       capture_output=True, text=True, timeout=timeout, cwd=str(RUNNER.parent))
    if p.returncode != 0 or not p.stdout:
        raise RuntimeError((p.stderr or "node runner failed")[-400:])
    out = json.loads(p.stdout)
    if "error" in out and isinstance(out["error"], str):
        raise RuntimeError(out["error"])
    return out


def to_arrays(df, r, sl_atr, tp_atr, hold_bars):
    n = len(df)
    lo, sh = np.array(r["long"][:n]) > 0.5, np.array(r["short"][:n]) > 0.5
    sig = np.where(lo & ~sh, 1, np.where(sh & ~lo, -1, 0)).astype(np.int8)
    c = df.close.to_numpy(); a = ind.atr(df, 14).to_numpy()
    sl_d = sl_atr * a; tp_d = tp_atr * a
    if r.get("sl"):
        v = np.array(r["sl"][:n], float); ok = v > 0; sl_d = np.where(ok, np.abs(c - v), sl_d)
    if r.get("tp"):
        v = np.array(r["tp"][:n], float); ok = v > 0; tp_d = np.where(ok, np.abs(v - c), tp_d)
    good = np.isfinite(sl_d) & np.isfinite(tp_d) & (sl_d > 0) & (tp_d > 0)
    sig[~good] = 0
    return sig, np.nan_to_num(sl_d), np.nan_to_num(tp_d), np.full(n, hold_bars, np.int64)


def backtest(df, sig, sl_d, tp_d, hold, tf, market, tick):
    """Trades are walked on the script's own candles (coarser than 1m: stop first when both are inside a candle)."""
    k = COSTS[market]
    costs = engine.Costs(taker=k["taker"], maker=k["maker"], slip=k["slip"], funding_8h=k["funding_8h"] * TF_MIN[tf])
    s = sig if market == "futures" else np.where(sig > 0, 1, 0).astype(np.int8)
    cut = len(df) // 2; t = df.index.as_unit("ms").asi8; out = {}
    for seg, sl in (("is", slice(0, cut)), ("oos", slice(cut, len(df)))):
        tr, eq = engine.run(df.iloc[sl], s[sl], sl_d[sl], tp_d[sl], hold[sl], tick=tick, costs=costs,
                            max_lev=5.0 if market == "futures" else 1.0)
        m = engine.metrics(tr, eq, t[sl])
        out[seg] = dict(trades=m["trades"], net_pct=round(m["net_pct"], 2), win=round(m["win_pct"], 1),
                        pf=None if not np.isfinite(m["pf"]) else round(m["pf"], 2), mdd=round(m["mdd_pct"], 1))
    return out


try:                                   # full jesse if installed, else its MIT bootstrap file copied here
    from jesse.research.rule_significance_testing.bootstrap import run_bootstrap_test
    JESSE = "jesse"
except Exception:
    sys.path.insert(0, str(Path(__file__).parent))
    from jesse_bootstrap import run_bootstrap_test
    JESSE = "jesse (bootstrap file)"


def positions(n, trades):
    """+1 / -1 while a trade is open (entry bar .. bar before exit), else 0."""
    pos = np.zeros(n)
    for t in trades:
        a, b, side = int(t[0]), int(t[1]), t[2]
        pos[a:b] = side
    return pos


def rule_returns(df, pos):
    """jesse's definition: position at bar t x next bar's detrended log return (market drift removed)."""
    lr = np.log(df.close.to_numpy()[1:] / df.close.to_numpy()[:-1])
    ok = np.isfinite(lr)
    lr = np.where(ok, lr, 0.0)
    return pos[:-1] * (lr - lr[ok].mean())


def luck_test(parts, n_sim=2000):
    """Stationary bootstrap (jesse): could the pooled out-of-sample rule returns come from chance?"""
    rr = np.concatenate(parts) if parts else np.zeros(0)
    if len(rr) < 100 or not np.any(rr):
        return None
    obs = float(rr.mean())
    sims = run_bootstrap_test(rule_returns=rr, observed_mean=obs, n_simulations=n_sim, cpu_cores=1, random_seed=7)
    return dict(p_value=round(float(np.mean(sims >= obs)), 4), observed=obs, n=len(rr), engine=JESSE)


def verdict(rows):
    ok = [r for r in rows if "is" in r]
    if not ok:
        return dict(verdict="error", coins=0)
    isn = np.array([r["is"]["net_pct"] for r in ok]); oos = np.array([r["oos"]["net_pct"] for r in ok])
    tr = sum(r["oos"]["trades"] for r in ok)
    s = dict(coins=len(ok), is_mean=round(float(isn.mean()), 2), oos_mean=round(float(oos.mean()), 2),
             oos_median=round(float(np.median(oos)), 2), oos_trades=int(tr),
             pct_coins_profit=round(100 * float((oos > 0).mean()), 1),
             oos_avg_r=round(float(oos.mean() / max(1e-9, tr / len(ok))), 3) if tr else None)
    if tr < 30:
        s["verdict"] = "few"            # not enough trades to judge
    elif s["is_mean"] > 0 and s["oos_mean"] > 0 and s["pct_coins_profit"] >= 55:
        s["verdict"] = "pass"
    elif s["oos_mean"] > 0 and s["pct_coins_profit"] >= 50:
        s["verdict"] = "marginal"
    else:
        s["verdict"] = "fail"
    return s


def lab(source, frames, tf, market="futures", sl_atr=2.0, tp_atr=6.0, hold_bars=100, ticks=None, luck=True):
    t0 = time.time()
    res = run_pine(source, frames, tf)
    rows, parts, trade_rets = [], [], []
    for sym, df in frames.items():
        r = res.get(sym) or {"error": "no result"}
        if "error" in r:
            rows.append(dict(symbol=sym, error=r["error"])); continue
        sig, sl_d, tp_d, hold = to_arrays(df, r, sl_atr, tp_atr, hold_bars)
        tick = (ticks or {}).get(sym) or float(np.nanmin(np.diff(np.unique(df.close.to_numpy()[-3000:])))) or 1e-8
        bt = backtest(df, sig, sl_d, tp_d, hold, tf, market, tick)
        rows.append(dict(symbol=sym, signals=int((sig != 0).sum()), **bt))
        if luck:                                      # out-of-sample half only
            cut = len(df) // 2; o = df.iloc[cut:]
            k = COSTS[market]; s_ = sig[cut:] if market == "futures" else np.where(sig[cut:] > 0, 1, 0).astype(np.int8)
            tr, _ = engine.run(o, s_, sl_d[cut:], tp_d[cut:], hold[cut:], tick=tick,
                               costs=engine.Costs(**{**k, "funding_8h": k["funding_8h"] * TF_MIN[tf]}))
            parts.append(rule_returns(o, positions(len(o), tr)))
            eqb = np.r_[500.0, 500.0 + np.cumsum(tr[:, 8])][:len(tr)]
            trade_rets.extend(np.round(tr[:, 8] / eqb, 5).tolist())
    plots = next((res[s].get("plots") for s in res if isinstance(res.get(s), dict) and "plots" in res[s]), [])
    summary = verdict(rows)
    summary["luck"] = luck_test(parts) if luck else None
    if summary["luck"] and summary["verdict"] == "pass" and summary["luck"]["p_value"] > 0.10:
        summary["verdict"] = "marginal"               # profitable, but not distinguishable from luck
    days = max(((df.index[-1] - df.index[len(df) // 2]).days for df in frames.values()), default=0)
    return dict(summary=summary, rows=rows, trade_returns=trade_rets, oos_days=days, plots=plots, seconds=round(time.time() - t0, 1),
                tf=tf, market=market, sl_atr=sl_atr, tp_atr=tp_atr, hold_bars=hold_bars)


def local_frames(kdir, symbols, tf):
    iv = {"5min": "5", "15min": "15", "1h": "60", "4h": "240"}[tf]; out = {}
    for s in symbols:
        p = Path(kdir) / f"{s}_{iv}.npz"
        if p.exists():
            z = np.load(p)
            out[s] = pd.DataFrame(dict(open=z["o"], high=z["h"], low=z["l"], close=z["c"], volume=z["v"]),
                                  index=pd.to_datetime(z["t"], unit="ms"))
    return out


if __name__ == "__main__":   # python pinelab/lab.py script.pine [tf] [market]  (uses research/data/klines)
    src = Path(sys.argv[1]).read_text() if len(sys.argv) > 1 and sys.argv[1] != "-" else EXAMPLE
    tf = sys.argv[2] if len(sys.argv) > 2 else "4h"; market = sys.argv[3] if len(sys.argv) > 3 else "futures"
    kd = ROOT / "research" / "data" / "klines"
    syms = [s for s in json.load(open(kd / "universe.json"))["symbols"] if s != "XAUTUSDT"]
    r = lab(src, local_frames(kd, syms, tf), tf, market, sl_atr=2.0, tp_atr=10.0, hold_bars=300)
    print(json.dumps(r["summary"], indent=1), r["seconds"], "s")
