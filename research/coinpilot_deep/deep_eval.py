"""Deep test, step 2: rule variants with full costs, monkey test, Monte Carlo, AlphaTrend walk-forward.
Costs: taker 0.055% + slippage 0.02% per side (the room's own numbers) + real MEXC funding while the trade is open."""
import os, sys, json, pickle, time
import numpy as np, pandas as pd, httpx
from numba import njit
sys.argv = [sys.argv[0]]
import bt
from coinpilot import agents as AG, alpha as AL

COINS = "BTC,ETH,SOL,XRP,DOGE,BNB,ADA,LINK,AVAX,LTC".split(",")
END = int(open("deep/END").read()); DAYS = 360; T0 = END - DAYS * 86400
SEC = bt.SEC; SIDE_COST = 0.00055 + 0.0002
RNG = np.random.default_rng(7)


# ---------------- data ----------------
def funding(coin):
    fn = f"deep/funding_{coin}.json"
    if os.path.exists(fn):
        return json.load(open(fn))
    out, page = [], 1
    while True:
        r = httpx.get("https://contract.mexc.com/api/v1/contract/funding_rate/history",
                      params=dict(symbol=f"{coin}_USDT", page_num=page, page_size=100), timeout=20).json()["data"]
        out += [(x["settleTime"] // 1000, x["fundingRate"]) for x in r["resultList"]]
        if page >= r["totalPage"]:
            break
        page += 1; time.sleep(0.15)
    json.dump(out, open(fn, "w")); return out


def cum_funding(ts, fund):
    """Cumulative funding rate aligned to bar times (a settle counts from the first bar at/after it).
    Before MEXC's history starts, the median rate is assumed."""
    f = sorted(fund); med = float(np.median([r for _, r in f])) if f else 0.0001
    first = f[0][0] if f else ts[-1] + 1
    settles = list(range(int(ts[0]) - int(ts[0]) % 28800, first, 28800))
    allf = [(s, med) for s in settles] + f
    st = np.array([s for s, _ in allf]); rt = np.array([r for _, r in allf])
    c = np.concatenate([[0.0], np.cumsum(rt)])
    return c[np.searchsorted(st, ts, side="right")]


def daily_side(coin):
    d1 = bt.hist(coin, "1d", END - 730 * 86400 - 300 * 86400, END)
    s = np.sign(d1.close - d1.close.ewm(span=50, adjust=False).mean()).values
    valid_from = d1.ts.values + 86400               # known once the day has closed
    return valid_from, s


def side_at(ds, tcs):
    vf, s = ds; j = np.searchsorted(vf, tcs, side="right") - 1
    return np.where(j >= 0, s[np.clip(j, 0, None)], 0)


# ---------------- exits (numba) ----------------
@njit(cache=True)
def sim_exits(hi, lo, cl, i0, side, entry, risk, tpm, expb, be, last):
    n = len(i0); xi = np.empty(n, np.int64); xp = np.empty(n)
    for k in range(n):
        i = i0[k]; s = side[k]; e = entry[k]; r = risk[k]
        sl = e - s * r; tp = e + s * tpm[k] * r; done = False
        for j in range(i + 1, last[k]):
            if (s > 0 and lo[j] <= sl) or (s < 0 and hi[j] >= sl):
                xi[k] = j; xp[k] = sl; done = True; break
            if (s > 0 and hi[j] >= tp) or (s < 0 and lo[j] <= tp):
                xi[k] = j; xp[k] = tp; done = True; break
            if j - i >= expb:
                xi[k] = j; xp[k] = cl[j]; done = True; break
            if be > 0:
                fav = (hi[j] - e) if s > 0 else (e - lo[j])
                if fav >= be * r:
                    sl = e
        if not done:
            xi[k] = last[k] - 1; xp[k] = cl[last[k] - 1]
    return xi, xp


class Series:
    """One coin's fast-timeframe arrays + costs helpers."""
    def __init__(self, coin, tf, t0):
        df = bt.hist(coin, tf, t0 - 300 * SEC[tf], END)
        self.ts = df.ts.values.astype(np.int64); self.hi = df.high.values; self.lo = df.low.values; self.cl = df.close.values
        self.cf = cum_funding(self.ts, funding(coin)); self.fsec = SEC[tf]
        self.i0 = int(np.searchsorted(self.ts, t0))

    def run(self, cand, risk_of, tpm_of, expb, be):
        """cand: list of (i, side, strength, atr); one position at a time. Returns trade dicts."""
        out, busy = [], -1
        for (i, s, stg, a) in cand:
            if i <= busy or i >= len(self.cl) - 1:
                continue
            e = self.cl[i]; r = risk_of(e, a); tpm = tpm_of(stg)
            xi, xp = sim_exits(self.hi, self.lo, self.cl, np.array([i]), np.array([s]), np.array([e]), np.array([r]),
                               np.array([tpm]), expb, be, np.array([len(self.cl)]))
            xi, xp = int(xi[0]), float(xp[0]); busy = xi
            out.append(self.trade(i, xi, s, e, xp, r, tpm))
        return out

    def trade(self, i, xi, s, e, xp, r, tpm):
        gross = s * (xp - e) / r
        fee = SIDE_COST * (e + xp) / r
        fund = s * (self.cf[xi] - self.cf[i]) * e / r
        return dict(i=i, xi=xi, t=int(self.ts[i]), side=int(s), gross=gross, net=gross - fee - fund,
                    fee=fee, fund=fund, rp=r / e, tpm=tpm)


# ---------------- agents on cached panels ----------------
def load_panel(coin, style):
    return pickle.load(open(f"deep/panel_{coin}_{style}_{END}.pkl", "rb"))


def agent_trades(coin, agent, rule, be=1.0, S=None, P=None, DSIDE=None, DAYP=None):
    style = {"entry": "day", "team": "day", "scalper": "scalp", "hedge": "swing"}[agent]
    st = AG.STYLES[style]; fast = st["tfs"][0]
    S = S or Series(coin, fast, T0); P = P if P is not None else load_panel(coin, style)
    p = P[P.ok]
    ds = side_at(DSIDE, p.tc.values)
    m = np.ones(len(p), bool)
    if rule.get("min_str"): m &= p.strength.values >= rule["min_str"]
    if rule.get("min_agree"): m &= p.agree.values >= rule["min_agree"]
    if rule.get("daily"): m &= p.d.values == ds
    if agent == "scalper": m &= (p.mom_b.values == p.d.values) & (p.mom_c.values >= rule.get("min_mom", 70))
    if agent == "hedge":
        dp = DAYP; j = np.searchsorted(dp.tc.values, p.tc.values, side="right") - 1
        tdir = np.where(j >= 0, np.where(dp.ok.values[np.clip(j, 0, None)], dp.d.values[np.clip(j, 0, None)], 0), 0)
        m &= ((tdir != 0) & (p.d.values * tdir < 0)) | ((tdir == 0) & (p.strength.values >= 0.55))
    q = p[m]
    cand = list(zip(q.i.values, q.d.values, q.strength.values, q.atr.values))
    expb = int(st["exp_h"] * 3600 / S.fsec)
    mrp = rule.get("min_rp", 0.004); am = rule.get("atr_mult", 1.0)
    return S.run(cand, lambda e, a: max(st["atr"] * am * a, mrp * e), lambda s: st["tp"] + s, expb, be), S


def alpha_trades(coin, period, coeff, t0, t1, be=1.0, cache={}):
    key = (coin, "1h")
    if key not in cache:
        df = bt.hist(coin, "1h", END - 730 * 86400 - 300 * 3600, END)
        S = Series.__new__(Series)
        S.ts = df.ts.values.astype(np.int64); S.hi = df.high.values; S.lo = df.low.values; S.cl = df.close.values
        S.cf = cum_funding(S.ts, funding(coin)); S.fsec = 3600
        a = AL.rma(AL.true_range(df), 14).values
        cache[key] = (df, S, a, side_at(daily_side(coin), S.ts + 3600))
    df, S, a, ds = cache[key]
    sk = (coin, period, coeff)
    if sk not in cache:
        cache[sk] = AL.signals(df, period, coeff).values
    sig = cache[sk]
    win = (S.ts >= t0) & (S.ts < t1)
    ii = np.nonzero(win & (sig != 0) & (sig == ds))[0]
    cand = [(i, int(sig[i]), 0.5, a[i]) for i in ii]
    return S.run(cand, lambda e, aa: max(AL.SL_ATR * aa, 0.004 * e), lambda s: AL.TP_R, AL.EXP_H, be), S


# ---------------- statistics ----------------
def stats(tr):
    r = np.array([t["net"] for t in tr]) if tr else np.zeros(0)
    if not len(r):
        return dict(n=0)
    order = np.argsort([t["t"] for t in tr]); eq = np.cumsum(r[order]); dd = float(np.max(np.maximum.accumulate(eq) - eq))
    g = np.array([t["gross"] for t in tr])
    return dict(n=len(r), net=round(float(r.sum()), 1), gross=round(float(g.sum()), 1), avg=round(float(r.mean()), 3),
                win=round(100 * float((r > 0).mean())), dd=round(dd, 1),
                fees=round(float(sum(t["fee"] for t in tr)), 1), funding=round(float(sum(t["fund"] for t in tr)), 1))


def monte_carlo(tr, n=5000):
    r = np.array([t["net"] for t in tr])
    boot = RNG.choice(r, size=(n, len(r)), replace=True).sum(axis=1)
    dds = []
    for _ in range(2000):
        eq = np.cumsum(RNG.permutation(r)); dds.append(np.max(np.maximum.accumulate(eq) - eq))
    return dict(p_profit=round(100 * float((boot > 0).mean()), 1), p5=round(float(np.percentile(boot, 5)), 1),
                p50=round(float(np.percentile(boot, 50)), 1), p95=round(float(np.percentile(boot, 95)), 1),
                dd50=round(float(np.percentile(dds, 50)), 1), dd95=round(float(np.percentile(dds, 95)), 1))


def monkey(tr_by_coin, series, ds_by_coin, expb, be, runs=300, mode="random"):
    """Same coins, same number of trades, same stop/target geometry — random entry times.
    mode random: random side · mode trend: side = daily trend at that moment (tests the analysts beyond the filter)."""
    totals = []
    for _ in range(runs):
        tot = 0.0
        for coin, trs in tr_by_coin.items():
            if not trs:
                continue
            S = series[coin]; n = len(trs); lo_i, hi_i = S.i0, len(S.cl) - 2
            i0 = RNG.integers(lo_i, hi_i, n)
            if mode == "trend":
                side = side_at(ds_by_coin[coin], S.ts[i0] + S.fsec).astype(np.int64)
                side[side == 0] = 1
            else:
                side = RNG.choice(np.array([-1, 1]), n)
            pick = RNG.integers(0, n, n)
            rp = np.array([trs[k]["rp"] for k in pick]); tpm = np.array([trs[k]["tpm"] for k in pick])
            e = S.cl[i0]; r = rp * e
            xi, xp = sim_exits(S.hi, S.lo, S.cl, i0.astype(np.int64), side, e, r, tpm, expb, be,
                               np.full(n, len(S.cl), np.int64))
            gross = side * (xp - e) / r; fee = SIDE_COST * (e + xp) / r; fund = side * (S.cf[xi] - S.cf[i0]) * e / r
            tot += float((gross - fee - fund).sum())
        totals.append(tot)
    return np.array(totals)


if __name__ == "__main__":
    t = time.time(); R = {}
    ONLY = os.environ.get("ONLY", "")
    DS = {c: daily_side(c) for c in COINS}
    DAYP = {c: load_panel(c, "day") for c in COINS} if ONLY != "alpha" else {}
    VARIANTS = {
        "team (old entry rules)": ("team", dict()),
        "entry NEW (daily+4of5+0.3)": ("entry", dict(daily=1, min_agree=4, min_str=0.3)),
        "entry daily only": ("entry", dict(daily=1)),
        "scalper old": ("scalper", dict()),
        "scalper NEW (daily)": ("scalper", dict(daily=1)),
        "hedge": ("hedge", dict()),
        "hedge + daily": ("hedge", dict(daily=1)),
        "entry NEW, min stop 1%": ("entry", dict(daily=1, min_agree=4, min_str=0.3, min_rp=0.01)),
        "entry NEW, stop x2 ATR": ("entry", dict(daily=1, min_agree=4, min_str=0.3, atr_mult=2.0)),
        "scalper NEW, min stop 0.8%": ("scalper", dict(daily=1, min_rp=0.008)),
        "scalper NEW, stop x2 ATR": ("scalper", dict(daily=1, atr_mult=2.0)),
        "team + daily filter": ("team", dict(daily=1)),
        "team + daily, min stop 1%": ("team", dict(daily=1, min_rp=0.01)),
    }
    allres = {}
    for name, (agent, rule) in (VARIANTS.items() if ONLY != "alpha" else []):
        for be in (1.0, 0.0, 1.5):
            trs, ser, bycoin = [], {}, {}
            for c in COINS:
                tr, S = agent_trades(c, agent, rule, be=be, DSIDE=DS[c], DAYP=DAYP[c]); ser[c] = S; bycoin[c] = tr; trs += tr
            key = f"{name} | BE {be}"
            res = dict(stats=stats(trs), coins={c: round(sum(x["net"] for x in v), 1) for c, v in bycoin.items()})
            if be == 1.0 and trs:
                st = AG.STYLES[{"entry": "day", "team": "day", "scalper": "scalp", "hedge": "swing"}[agent]]
                expb = int(st["exp_h"] * 3600 / ser[COINS[0]].fsec)
                res["mc"] = monte_carlo(trs)
                for mode in ("random", "trend"):
                    mk = monkey(bycoin, ser, DS, expb, be, mode=mode)
                    res["monkey_" + mode] = dict(mean=round(float(mk.mean()), 1), p95=round(float(np.percentile(mk, 95)), 1),
                                                 beat=round(100 * float((mk < res["stats"]["net"]).mean()), 1))
            allres[key] = res
            print(key, res["stats"], res.get("mc", ""), res.get("monkey_random", ""), res.get("monkey_trend", ""), round(time.time() - t), "s", flush=True)
    if ONLY != "alpha":
        json.dump(allres, open("deep/agents.json", "w"))
    if ONLY == "agents":
        sys.exit(0)

    # ---- AlphaTrend: fixed settings over 360 and 730 days, then a walk-forward over 540 OOS days ----
    GRID = [(p, k) for p in (7, 10, 14, 20, 28) for k in (0.5, 1.0, 1.5, 2.0, 3.0)]
    A = {}
    for (p, k) in ((14, 1.0), (7, 3.0)):
        for days in (360, 730):
            for be in ((1.0, 0.0, 1.5) if days == 360 else (1.0,)):
                trs, bycoin, ser = [], {}, {}
                for c in COINS:
                    tr, S = alpha_trades(c, p, k, END - days * 86400, END, be=be); trs += tr; bycoin[c] = tr; ser[c] = S
                key = f"alpha {p}/{k} {days}d BE {be}"
                res = dict(stats=stats(trs), coins={c: round(sum(x["net"] for x in v), 1) for c, v in bycoin.items()})
                if be == 1.0:
                    res["mc"] = monte_carlo(trs)
                    for c in COINS:
                        ser[c].i0 = int(np.searchsorted(ser[c].ts, END - days * 86400))
                    for mode in ("random", "trend"):
                        mk = monkey(bycoin, ser, DS, AL.EXP_H, be, mode=mode)
                        res["monkey_" + mode] = dict(mean=round(float(mk.mean()), 1), p95=round(float(np.percentile(mk, 95)), 1),
                                                     beat=round(100 * float((mk < res["stats"]["net"]).mean()), 1))
                A[key] = res
                print(key, res["stats"], res.get("mc", ""), res.get("monkey_random", ""), res.get("monkey_trend", ""), flush=True)
    # walk-forward: learn 180 days, trade the next 90, roll
    wf, picks = [], []
    for k in range(6):
        s = END - 540 * 86400 + k * 90 * 86400; e = min(s + 90 * 86400, END)
        best = max(GRID, key=lambda g: sum(sum(x["net"] for x in alpha_trades(c, g[0], g[1], s - 180 * 86400, s)[0]) for c in COINS))
        tr = [x for c in COINS for x in alpha_trades(c, best[0], best[1], s, e)[0]]
        dflt = [x for c in COINS for x in alpha_trades(c, 14, 1.0, s, e)[0]]
        picks.append(dict(window=k, pick=best, oos=stats(tr)["net"] if tr else 0, default=stats(dflt)["net"] if dflt else 0))
        wf += tr
        print("WF", picks[-1], flush=True)
    A["walk_forward"] = dict(stats=stats(wf), mc=monte_carlo(wf) if wf else {}, picks=picks)
    print("WF total", A["walk_forward"]["stats"], A["walk_forward"]["mc"], flush=True)
    json.dump(A, open("deep/alpha.json", "w"), default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    print("done", round(time.time() - t), "s")
