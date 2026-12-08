"""🧪 Simulation lab — test the bot against thousands of simulated traders and worlds before trusting it.

The idea (from "test a business idea on thousands of AI customers before launch"), done with prices, not opinions:
  1. 🎲 Luck test     — 10,000 re-shuffled years built from the bot's own real trades: how often does it end in profit,
                         and how deep can the drop get just from bad ordering?
  2. 🐒 Random bots    — 1,000 bots trade the same coins with the same stops/targets/rules but enter at random moments
                         (half of them pick a random side, half follow the daily trend). Where does our bot rank?
  3. 🌍 Other worlds   — 200 synthetic markets made by cutting the real hourly history into 3-day blocks and shuffling
                         them. The bot trades each one exactly as it would live.
  4. 💸 Costs          — the same year with fees + slippage doubled and tripled.
  5. 📅 Worst stretch  — the worst 90 days in the real year.

Runs offline (heavy for the 1GB server): python -m coinpilot.lab  → writes static/lab.json, which the app shows.
"""
import json, os, pickle, sys, time
import numpy as np, pandas as pd
from . import alpha as AL, backtest as BT, rider as RD

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "ADA", "LINK", "AVAX", "LTC"]
DAYS, WARM = 365, 300
FEE = BT.FEE
OUT = os.path.join(os.path.dirname(__file__), "static", "lab.json")
rng = np.random.default_rng(7)


# ── data ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def fetch(end, cache=None):
    if cache and os.path.exists(cache):
        return pickle.load(open(cache, "rb"))
    t0 = end - DAYS * 86400; d = {}
    for c in COINS:
        print("fetch", c, flush=True)
        d[c] = dict(h1=BT._hist(c, "1h", t0 - WARM * 3600, end), d1=BT._hist(c, "1d", t0 - WARM * 86400, end))
    if cache:
        pickle.dump(d, open(cache, "wb"))
    return d


# ── the two advisors on arrays (same rules as backtest.py / the live agent) ──────────────────────────────────────────
def prep_alpha(h1, d1, p):
    sig = AL.signals(h1, p["period"], p["coeff"]).values
    dside = AL.daily_side(d1)
    dt = pd.Series(dside.values, index=d1.ts.values).reindex(h1.ts.values, method="ffill").fillna(0).values
    return dict(ts=h1.ts.values, hi=h1.high.values, lo=h1.low.values, cl=h1.close.values,
                atr=AL.rma(AL.true_range(h1), 14).values, sig=sig, dt=dt)


def sim_alpha(a, i0, sig=None, fee=FEE, use_filter=True, floor=None, sl_atr=None, tp_r=None, i1=None):
    sl_atr = sl_atr or AL.SL_ATR; tp_r = tp_r or AL.TP_R; floor = floor or AL.MIN_STOP
    sig = a["sig"] if sig is None else sig
    hi, lo, cl, atr, dt, ts = a["hi"], a["lo"], a["cl"], a["atr"], a["dt"], a["ts"]
    rs, pos, n = [], None, len(cl) if i1 is None else i1
    for i in range(i0, n):
        if pos:
            d = pos[0]; e, r, sl, tp, ii = pos[1], pos[2], pos[3], pos[4], pos[5]; ex = None
            if (d > 0 and lo[i] <= sl) or (d < 0 and hi[i] >= sl): ex = sl
            elif (d > 0 and hi[i] >= tp) or (d < 0 and lo[i] <= tp): ex = tp
            elif i - ii >= AL.EXP_H: ex = cl[i]
            if ex is not None:
                rs.append((int(ts[ii]), int(ts[i]), d, d * (ex - e) / r - fee * (e + ex) / r)); pos = None
            elif ((hi[i] - e) if d > 0 else (e - lo[i])) >= r:
                pos[3] = e
            continue
        s = sig[i]
        if not s or (use_filter and s != dt[i]) or i >= n - 1 or np.isnan(atr[i]):
            continue
        e = cl[i]; r = max(sl_atr * atr[i], floor * e)
        pos = [int(s), e, r, e - s * r, e + s * tp_r * r, i]
    return rs


def prep_rider(d1, end):
    d1 = d1[d1.ts < end - 86400]
    return dict(ts=d1.ts.values, hi=d1.high.values, lo=d1.low.values, cl=d1.close.values,
                hh=d1.high.rolling(RD.N_IN).max().shift().values, ll=d1.low.rolling(RD.N_IN).min().shift().values,
                chl=d1.low.rolling(RD.N_OUT).min().shift().values, chh=d1.high.rolling(RD.N_OUT).max().shift().values,
                trend=np.sign(d1.close.values - d1.close.ewm(span=50, adjust=False).mean().values),
                atr=AL.rma(AL.true_range(d1), 14).values)


def rider_sig(b):
    cl = b["cl"]
    return np.where(cl > b["hh"], 1, np.where(cl < b["ll"], -1, 0))


def sim_rider(b, i0, sig=None, fee=FEE, use_filter=True):
    sig = rider_sig(b) if sig is None else sig
    hi, lo, cl, ts = b["hi"], b["lo"], b["cl"], b["ts"]
    rs, pos, n = [], None, len(cl)
    for i in range(i0, n):
        if pos:
            d = pos["d"]; ch = b["chl"][i] if d > 0 else b["chh"][i]
            if not np.isnan(ch) and (d > 0 and ch > pos["sl"] or d < 0 and ch < pos["sl"]):
                pos["sl"] = ch
            ex = None
            if (d > 0 and lo[i] <= pos["sl"]) or (d < 0 and hi[i] >= pos["sl"]):
                ex = pos["sl"] if (d > 0 and cl[i - 1] > pos["sl"]) or (d < 0 and cl[i - 1] < pos["sl"]) else cl[i]
            elif i - pos["i"] >= RD.EXP_H // 24:
                ex = cl[i]
            if ex is not None:
                rs.append((int(ts[pos["i"]]) + 86400, int(ts[i]) + 86400, d, d * (ex - pos["e"]) / pos["r"] - fee * (pos["e"] + ex) / pos["r"])); pos = None
            elif not pos["be"] and ((hi[i] - pos["e"]) if d > 0 else (pos["e"] - lo[i])) >= pos["r"]:
                pos["be"] = True
                if d > 0 and pos["e"] > pos["sl"] or d < 0 and pos["e"] < pos["sl"]:
                    pos["sl"] = pos["e"]
            continue
        d = int(sig[i])
        if not d or (use_filter and d != b["trend"][i]) or i >= n - 1 or np.isnan(b["atr"][i]):
            continue
        e = cl[i]; r = max(RD.SL_ATR * b["atr"][i], 0.004 * e)
        pos = dict(d=d, e=e, r=r, sl=e - d * r, i=i, be=False)
    return rs


def combine(per):
    """per: {(coin, adv): [(t, tx, side, r)]} → the agent's kept trades (one per coin per advisor, no opposite sides)."""
    allt = [dict(t=t, tx=tx, side=s, r=r, coin=c, adv=a) for (c, a), L in per.items() for (t, tx, s, r) in L]
    return BT.combine(allt)


def stats(rs):
    rs = np.asarray(rs, float)
    if not len(rs):
        return dict(n=0, sum=0.0, win=0, dd=0.0)
    eq = np.cumsum(rs)
    return dict(n=int(len(rs)), sum=round(float(rs.sum()), 1), win=round(100 * float((rs > 0).mean())),
                dd=round(float(np.max(np.maximum.accumulate(np.r_[0, eq]) - np.r_[0, eq])), 1))


def hist(x, bins=24):
    x = np.asarray(x, float)
    c, e = np.histogram(x, bins=bins)
    return dict(counts=c.tolist(), edges=[round(float(v), 1) for v in e])


# ── synthetic worlds: block bootstrap of real hourly bars ────────────────────────────────────────────────────────────
def synth_h1(h1, block=72):
    o, h, l, c, v = (h1[k].values for k in ("open", "high", "low", "close", "volume"))
    pc = np.r_[o[0], c[:-1]]
    rel = np.c_[o / pc, h / pc, l / pc, c / pc]
    n = len(c); idx = []
    while len(idx) < n:
        s = rng.integers(0, n - block); idx.extend(range(s, s + block))
    idx = np.array(idx[:n]); rr = rel[idx]
    cl = c[0] * np.cumprod(rr[:, 3]); prev = np.r_[c[0], cl[:-1]]
    df = pd.DataFrame(dict(open=prev * rr[:, 0], high=prev * rr[:, 1], low=prev * rr[:, 2], close=cl, volume=v[idx]),
                      index=h1.index)
    df["ts"] = h1.ts.values
    return df


def daily_from(h1):
    d = h1.resample("1D").agg(dict(open="first", high="max", low="min", close="last", volume="sum")).dropna()
    d["ts"] = d.index.as_unit("s").astype("int64")
    return d


# ── the lab ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def run(end=None, cache=None, n_mc=10000, n_monkey=1000, n_world=200):
    T = time.time()
    end = end or int(time.time()) // 3600 * 3600
    t0 = end - DAYS * 86400
    data = fetch(end, cache)
    p = AL.params()
    A, R, ia, ir = {}, {}, {}, {}
    for c in COINS:
        A[c] = prep_alpha(data[c]["h1"], data[c]["d1"], p); ia[c] = int(np.searchsorted(A[c]["ts"], t0))
        R[c] = prep_rider(data[c]["d1"], end); ir[c] = int(np.searchsorted(R[c]["ts"], t0))

    def agent(fee=FEE, sa=None, sr=None, filt=True):
        per = {}
        for c in COINS:
            per[(c, "alpha")] = sim_alpha(A[c], ia[c], None if sa is None else sa[c], fee, filt)
            per[(c, "rider")] = sim_rider(R[c], ir[c], None if sr is None else sr[c], fee, filt)
        return combine(per)

    real = agent(); real.sort(key=lambda t: t["tx"]); rr = np.array([t["r"] for t in real])
    base = stats(rr)
    print("real", base, flush=True)
    curve = [[t["tx"], round(float(v), 1)] for t, v in zip(real, np.cumsum(rr))]

    # 1. luck test — bootstrap the real trades
    sums, dds = np.empty(n_mc), np.empty(n_mc)
    for k in range(n_mc):
        s = rng.choice(rr, len(rr)); eq = np.r_[0, np.cumsum(s)]
        sums[k] = eq[-1]; dds[k] = np.max(np.maximum.accumulate(eq) - eq)
    # how long a losing streak can run
    mc = dict(n=n_mc, p_profit=round(100 * float((sums > 0).mean()), 1), p5=round(float(np.percentile(sums, 5)), 1),
              p50=round(float(np.median(sums)), 1), p95=round(float(np.percentile(sums, 95)), 1),
              dd50=round(float(np.median(dds)), 1), dd95=round(float(np.percentile(dds, 95)), 1),
              hist=hist(sums), dd_hist=hist(dds))
    print("mc", {k: v for k, v in mc.items() if "hist" not in k}, flush=True)

    # 2. random bots — same exits and rules, random entries (same entry count per coin/advisor as the real signals)
    def rand_sig(n, i0, k, trend=None):
        s = np.zeros(n, int)
        if k:
            pos = rng.choice(np.arange(i0, n - 1), min(k, n - 1 - i0), replace=False)
            s[pos] = trend[pos] if trend is not None else rng.choice([-1, 1], len(pos))
        return s
    kA = {c: int(((A[c]["sig"] != 0) & (A[c]["sig"] == A[c]["dt"]))[ia[c]:].sum()) for c in COINS}
    rs_ = {c: rider_sig(R[c]) for c in COINS}
    kR = {c: int(((rs_[c] != 0) & (rs_[c] == R[c]["trend"]))[ir[c]:].sum()) for c in COINS}
    mk = {"random": [], "trend": []}
    for k in range(n_monkey):
        kind = "random" if k % 2 == 0 else "trend"
        sa = {c: rand_sig(len(A[c]["cl"]), ia[c], kA[c], A[c]["dt"].astype(int) if kind == "trend" else None) for c in COINS}
        sr = {c: rand_sig(len(R[c]["cl"]), ir[c], kR[c], R[c]["trend"].astype(int) if kind == "trend" else None) for c in COINS}
        mk[kind].append(sum(t["r"] for t in agent(sa=sa, sr=sr, filt=False)))
        if k % 100 == 0:
            print("monkey", k, flush=True)
    allm = np.array(mk["random"] + mk["trend"])
    monkey = dict(n=n_monkey, beat=round(100 * float((allm < base["sum"]).mean()), 1),
                  beat_random=round(100 * float((np.array(mk["random"]) < base["sum"]).mean()), 1),
                  beat_trend=round(100 * float((np.array(mk["trend"]) < base["sum"]).mean()), 1),
                  med_random=round(float(np.median(mk["random"])), 1), med_trend=round(float(np.median(mk["trend"])), 1),
                  best=round(float(allm.max()), 1), p_profit=round(100 * float((allm > 0).mean()), 1),
                  hist=hist(allm, 30))
    print("monkey", {k: v for k, v in monkey.items() if k != "hist"}, flush=True)

    # 3. other worlds — shuffled 3-day blocks of the real hourly market
    ws = []
    for w in range(n_world):
        per = {}
        for c in COINS:
            h = synth_h1(data[c]["h1"]); d = daily_from(h)
            a = prep_alpha(h, d, p); b = prep_rider(d, end)
            per[(c, "alpha")] = sim_alpha(a, ia[c]); per[(c, "rider")] = sim_rider(b, int(np.searchsorted(b["ts"], t0)))
        kept = combine(per); ws.append(stats([t["r"] for t in sorted(kept, key=lambda t: t["tx"])]))
        if w % 20 == 0:
            print("world", w, ws[-1], flush=True)
    wsum = np.array([x["sum"] for x in ws]); wdd = np.array([x["dd"] for x in ws])
    worlds = dict(n=n_world, p_profit=round(100 * float((wsum > 0).mean()), 1), p5=round(float(np.percentile(wsum, 5)), 1),
                  p50=round(float(np.median(wsum)), 1), p95=round(float(np.percentile(wsum, 95)), 1),
                  dd50=round(float(np.median(wdd)), 1), hist=hist(wsum))
    print("worlds", {k: v for k, v in worlds.items() if k != "hist"}, flush=True)

    # 4. costs
    costs = [dict(x=1, **stats([t["r"] for t in sorted(agent(FEE), key=lambda t: t["tx"])]))]
    for m in (2, 3):
        costs.append(dict(x=m, **stats([t["r"] for t in sorted(agent(FEE * m), key=lambda t: t["tx"])])))
    print("costs", costs, flush=True)

    # 5. worst / best 90 days of the real year
    tx = np.array([t["tx"] for t in real]); win90 = []
    for s in range(t0, end - 90 * 86400 + 1, 86400):
        m = (tx >= s) & (tx < s + 90 * 86400); win90.append((float(rr[m].sum()), s))
    worst, best = min(win90), max(win90)
    q = dict(worst=round(worst[0], 1), worst_t=worst[1], best=round(best[0], 1), best_t=best[1],
             p_pos=round(100 * float(np.mean([v > 0 for v, _ in win90])), 1))

    # per advisor in the real year
    adv = {a: stats([t["r"] for t in real if t["adv"] == a]) for a in ("alpha", "rider")}
    out = dict(t=int(time.time()), end=end, days=DAYS, coins=COINS, params=p, real=base, adv=adv, curve=curve[::max(1, len(curve) // 300)],
               mc=mc, monkey=monkey, worlds=worlds, costs=costs, q90=q, took=round(time.time() - T))
    return out


if __name__ == "__main__":
    cache = sys.argv[1] if len(sys.argv) > 1 else None
    nw = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    o = run(cache=cache, n_world=nw)
    json.dump(o, open(OUT, "w"), separators=(",", ":"))
    print("wrote", OUT, "took", o["took"], "s")
