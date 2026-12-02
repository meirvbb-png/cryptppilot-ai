"""Scalping research round 2: short-term ideas that published/practitioner work says can survive costs,
tested on 59 Bybit coins, 5-minute bars, 1 year, first half = choose parameters, second half = report.

Execution: entries are LIMIT (maker 0.02%) at the signal candle's close, filled only if price trades through
within `wait` candles (else cancelled); take-profit = maker limit; stop = taker 0.055% + 2 bps. Funding included.
Risk per trade = 1% of equity (the user's $10-15 risk on $1,000-1,500); targets 2R-3R (= $20-45).

Ideas:
  night_long   - Bitcoin-style seasonality (Padysak & Vojtko 2022): long at 21:00 UTC, out by 23:00 UTC
  capitulation - liquidation-cascade proxy: a 5m candle falling > k x ATR on > v x volume -> buy the flush (mirror for shorts)
  vwap_revert  - price stretched > k x ATR from the day's VWAP, in the direction of the 1h trend -> fade back toward VWAP
  orb_ny       - New York open (13:30 UTC) 30-minute range breakout in the 4h trend direction
  squeeze      - Bollinger bands inside Keltner (volatility squeeze) on 15m, breakout in the trend direction
"""
import itertools, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pinelab"))
from bt import engine, ind
import lab as L

KD = os.path.join(os.path.dirname(__file__), "data", "klines")
COST = engine.Costs(taker=0.00055, maker=0.0002, slip=0.0002, funding_8h=0.0001 * 5)


def load(sym):
    z = np.load(f"{KD}/{sym}_5.npz")
    d = pd.DataFrame(dict(open=z["o"], high=z["h"], low=z["l"], close=z["c"], volume=z["v"]), index=pd.to_datetime(z["t"], unit="ms"))
    return d[~d.index.duplicated()].sort_index()


def ema_htf(d, rule, n):
    return d.close.resample(rule).last().ewm(span=n, adjust=False).mean().shift(1).reindex(d.index, method="ffill")


def signals(d, name, p):
    c, h, l, v = d.close, d.high, d.low, d.volume
    a = ind.atr(d, 14); n = len(d); sig = np.zeros(n, np.int8); sl = a * p.get("sl_atr", 1.5)
    hr, mn = d.index.hour, d.index.minute
    if name == "night_long":
        sig[(hr == 20) & (mn == 55)] = 1                               # enter at 21:00, max 2h
        sl = a * p["sl_atr"]
    elif name == "capitulation":
        rng = (d.open - c); vz = v / v.rolling(288).mean()
        dn = (rng > p["k"] * a) & (vz > p["vol"]); up = ((c - d.open) > p["k"] * a) & (vz > p["vol"])
        sig[dn.to_numpy()] = 1; sig[up.to_numpy() & (p.get("both", 1) == 1)] = -1
        sl = (c - l).clip(lower=a * 0.5) + a * 0.3                    # behind the flush candle's extreme
        sl = np.where(sig < 0, (h - c).clip(lower=a * 0.5) + a * 0.3, sl)
    elif name == "vwap_revert":
        day = d.index.floor("D"); pv = (c * v).groupby(day).cumsum(); vv = v.groupby(day).cumsum()
        vw = pv / vv.replace(0, np.nan); tr = ema_htf(d, "1h", 50)
        lo = (c < vw - p["k"] * a) & (c > tr); hi = (c > vw + p["k"] * a) & (c < tr)
        sig[lo.to_numpy()] = 1; sig[hi.to_numpy()] = -1
    elif name == "orb_ny":
        day = d.index.floor("D"); win = (hr == 13) & (mn >= 30) | (hr == 13) & False
        rng_hi = h.where((hr == 13) & (mn >= 30)).groupby(day).transform("max")
        rng_lo = l.where((hr == 13) & (mn >= 30)).groupby(day).transform("min")
        tr = ema_htf(d, "4h", 50); t = (hr == 14) | ((hr == 15) & (mn < 30))
        first = lambda x: x & ~x.groupby(day).cumsum().shift(1, fill_value=0).astype(bool)
        lo = first(pd.Series(t & (c > rng_hi) & (c > tr), index=d.index)); sh = first(pd.Series(t & (c < rng_lo) & (c < tr), index=d.index))
        sig[lo.to_numpy()] = 1; sig[sh.to_numpy()] = -1
        sl = (rng_hi - rng_lo).clip(lower=a * 0.8)
    elif name == "squeeze":
        d15 = d.resample("15min").agg(dict(open="first", high="max", low="min", close="last", volume="sum")).dropna()
        m = d15.close.rolling(20).mean(); sd = d15.close.rolling(20).std(); a15 = ind.atr(d15, 20)
        sq = ((m + 2 * sd) < (m + 1.5 * a15)) & ((m - 2 * sd) > (m - 1.5 * a15))
        e = d15.close.ewm(span=100, adjust=False).mean()
        lo = sq.shift(1) & ~sq & (d15.close > m + 2 * sd) & (d15.close > e); sh = sq.shift(1) & ~sq & (d15.close < m - 2 * sd) & (d15.close < e)
        idx = d.index.get_indexer(d15.index + pd.Timedelta("10min"))        # last 5m candle of the 15m bar
        ok = idx >= 0
        s15 = np.where(lo, 1, np.where(sh, -1, 0)).astype(np.int8)
        sig[idx[ok]] = s15[ok]
    sl = np.asarray(sl, float)
    tp = sl * p["rr"]
    good = np.isfinite(sl) & (sl > 0.0025 * c.to_numpy())               # stop >= 0.25% so fees stay small vs 1R
    sig[~good] = 0
    hold = np.full(n, p.get("hold", 24), np.int64)
    if name == "night_long":
        hold[:] = 24
    return sig, np.nan_to_num(sl), np.nan_to_num(tp), hold


GRID = {
    "night_long": dict(sl_atr=[3.0, 5.0], rr=[1.5, 3.0]),
    "capitulation": dict(k=[2.5, 4.0], vol=[3.0], rr=[2.0, 3.0], both=[0, 1], hold=[24]),
    "vwap_revert": dict(k=[2.5, 4.0], sl_atr=[1.5, 2.5], rr=[2.0, 3.0], hold=[24]),
    "orb_ny": dict(rr=[2.0, 3.0], hold=[48]),
    "squeeze": dict(sl_atr=[1.5, 2.5], rr=[2.0, 3.0], hold=[48]),
}


def run_symbol(sym):
    d = load(sym); d["t"] = d.index.as_unit("ms").asi8
    tick = float(np.nanmin(np.diff(np.unique(np.round(d.close.to_numpy()[-5000:], 10))))) or 1e-8
    cut = len(d) // 2; out = []
    for name, grid in GRID.items():
        for combo in itertools.product(*grid.values()):
            p = dict(zip(grid, combo)); sig, sl, tp, hold = signals(d, name, p)
            row = dict(symbol=sym, strategy=name, params=json.dumps(p))
            for seg, s_ in (("is", slice(0, cut)), ("oos", slice(cut, len(d)))):
                tr, eq = engine.run(d.iloc[s_], sig[s_], sl[s_], tp[s_], hold[s_], tick=tick, costs=COST, limit_entry=True, limit_wait=3)
                row[f"{seg}_net"] = 100 * (eq[-1] / 500 - 1); row[f"{seg}_tr"] = len(tr)
                if seg == "oos":
                    row["oos_win"] = float((tr[:, 8] > 0).mean() * 100) if len(tr) else 0
            out.append(row)
    return out


if __name__ == "__main__":
    syms = [s for s in json.load(open(f"{KD}/universe.json"))["symbols"] if s != "XAUTUSDT"]
    t0 = time.time(); rows = []
    with ProcessPoolExecutor(4) as ex:
        for r in ex.map(run_symbol, syms):
            rows += r
    df = pd.DataFrame(rows); df.to_csv(os.path.join(os.path.dirname(__file__), "results", "scalp_lab.csv"), index=False)
    g = df.groupby(["strategy", "params"]).agg(is_mean=("is_net", "mean"), oos_mean=("oos_net", "mean"),
                                               oos_prof=("oos_net", lambda x: 100 * (x > 0).mean()), oos_tr=("oos_tr", "sum"),
                                               win=("oos_win", "mean")).reset_index()
    best = g.sort_values("is_mean", ascending=False).groupby("strategy").head(1)
    best["avg_r"] = best.oos_mean / (best.oos_tr / len(syms)).clip(lower=1)
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 80)
    print(best.round(2).to_string(index=False)); print(f"{time.time() - t0:.0f}s")
