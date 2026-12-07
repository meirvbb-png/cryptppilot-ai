"""Stage 2: four candidate agents, textbook parameters (no fitting), 730 days, 10 coins, full costs + funding.
Each: stats, Monte Carlo, monkey (random side) and smart monkey (daily-trend side), first-year vs second-year split."""
import os, sys, json, time
import numpy as np, pandas as pd
from numba import njit
sys.argv = [sys.argv[0]]
import bt
from deep_eval import (COINS, END, SEC, SIDE_COST, RNG, funding, cum_funding, daily_side, side_at, stats, monte_carlo)

DAYS = 730; T0 = END - DAYS * 86400; MID = END - 365 * 86400


@njit(cache=True)
def sim(hi, lo, cl, i0, side, entry, risk, tpm, expb, trl, trs, last):
    """Stop / target / expiry; optional trailing channel exit on close (trl for longs, trs for shorts; nan = off)."""
    n = len(i0); xi = np.empty(n, np.int64); xp = np.empty(n)
    for k in range(n):
        i = i0[k]; s = side[k]; e = entry[k]; r = risk[k]; sl = e - s * r; tp = e + s * tpm[k] * r; done = False
        for j in range(i + 1, last):
            if (s > 0 and lo[j] <= sl) or (s < 0 and hi[j] >= sl):
                xi[k] = j; xp[k] = sl; done = True; break
            if (s > 0 and hi[j] >= tp) or (s < 0 and lo[j] <= tp):
                xi[k] = j; xp[k] = tp; done = True; break
            if j - i >= expb:
                xi[k] = j; xp[k] = cl[j]; done = True; break
            if s > 0 and not np.isnan(trl[j]) and cl[j] < trl[j]:
                xi[k] = j; xp[k] = cl[j]; done = True; break
            if s < 0 and not np.isnan(trs[j]) and cl[j] > trs[j]:
                xi[k] = j; xp[k] = cl[j]; done = True; break
        if not done:
            xi[k] = last - 1; xp[k] = cl[last - 1]
    return xi, xp


class S:
    def __init__(self, coin, tf):
        df = bt.hist(coin, tf, T0 - 300 * SEC[tf], END)
        self.df = df; self.ts = df.ts.values.astype(np.int64); self.hi = df.high.values; self.lo = df.low.values
        self.cl = df.close.values; self.cf = cum_funding(self.ts, funding(coin)); self.fsec = SEC[tf]
        self.i0 = int(np.searchsorted(self.ts, T0)); n = len(df)
        self.trl = np.full(n, np.nan); self.trs = np.full(n, np.nan)
        tr = pd.concat([df.high - df.low, (df.high - df.close.shift()).abs(), (df.low - df.close.shift()).abs()], axis=1).max(axis=1)
        self.atr = tr.ewm(alpha=1 / 14, adjust=False).mean().values
        self.ds = side_at(daily_side(coin), self.ts + self.fsec)

    def run(self, cand, tpm, expb, one_at_a_time=True):
        out, busy = [], -1
        for (i, s, r) in cand:
            if (one_at_a_time and i <= busy) or i >= len(self.cl) - 1:
                continue
            e = self.cl[i]
            xi, xp = sim(self.hi, self.lo, self.cl, np.array([i]), np.array([s]), np.array([e]), np.array([r]),
                         np.array([tpm]), expb, self.trl, self.trs, len(self.cl))
            xi, xp = int(xi[0]), float(xp[0]); busy = xi
            out.append(self.trade(i, xi, s, e, xp, r, tpm))
        return out

    def trade(self, i, xi, s, e, xp, r, tpm):
        gross = s * (xp - e) / r; fee = SIDE_COST * (e + xp) / r; fund = s * (self.cf[xi] - self.cf[i]) * e / r
        return dict(i=i, xi=xi, t=int(self.ts[i]), side=int(s), gross=gross, net=gross - fee - fund, fee=fee, fund=fund,
                    rp=r / e, tpm=tpm)


def monkey(bycoin, ser, tpm, expb, runs=300, mode="random"):
    tot = np.zeros(runs)
    for c, trs in bycoin.items():
        if not trs:
            continue
        s_ = ser[c]; n = len(trs); rps = np.array([t["rp"] for t in trs])
        for k in range(runs):
            i0 = RNG.integers(s_.i0, len(s_.cl) - 2, n).astype(np.int64)
            side = (s_.ds[i0].astype(np.int64) if mode == "trend" else RNG.choice(np.array([-1, 1]), n))
            side[side == 0] = 1
            e = s_.cl[i0]; r = RNG.choice(rps, n) * e
            xi, xp = sim(s_.hi, s_.lo, s_.cl, i0, side, e, r, np.full(n, tpm), expb, s_.trl, s_.trs, len(s_.cl))
            tot[k] += float((side * (xp - e) / r - SIDE_COST * (e + xp) / r - side * (s_.cf[xi] - s_.cf[i0]) * e / r).sum())
    return tot


def report(name, bycoin, ser, tpm, expb):
    trs = [t for v in bycoin.values() for t in v]
    res = dict(stats=stats(trs), coins={c: round(sum(x["net"] for x in v), 1) for c, v in bycoin.items()})
    if trs:
        res["y1"] = round(sum(t["net"] for t in trs if t["t"] < MID), 1); res["y2"] = round(sum(t["net"] for t in trs if t["t"] >= MID), 1)
        res["mc"] = monte_carlo(trs)
        for mode in ("random", "trend"):
            mk = monkey(bycoin, ser, tpm, expb, mode=mode)
            res["monkey_" + mode] = dict(mean=round(float(mk.mean()), 1), beat=round(100 * float((mk < res["stats"]["net"]).mean()), 1))
    print(name, res["stats"], "y1", res.get("y1"), "y2", res.get("y2"), res.get("mc", ""), res.get("monkey_random", ""),
          res.get("monkey_trend", ""), flush=True)
    return res


# ---------------- candidates ----------------
def donchian(daily_filter=False, n_in=20, n_out=10):
    """Turtle-style: close breaks the 20-day high/low → enter; exit on close through the 10-day opposite channel; stop 2×ATR."""
    bycoin, ser = {}, {}
    for c in COINS:
        s_ = S(c, "1d"); df = s_.df
        hh = df.high.rolling(n_in).max().shift().values; ll = df.low.rolling(n_in).min().shift().values
        s_.trl = df.low.rolling(n_out).min().shift().values; s_.trs = df.high.rolling(n_out).max().shift().values
        cand = []
        for i in range(s_.i0, len(df) - 1):
            sd = 1 if s_.cl[i] > hh[i] else (-1 if s_.cl[i] < ll[i] else 0)
            if sd and (not daily_filter or sd == s_.ds[i]):
                cand.append((i, sd, max(2 * s_.atr[i], 0.004 * s_.cl[i])))
        bycoin[c] = s_.run(cand, 99.0, 60); ser[c] = s_
    return bycoin, ser, 99.0, 60


def xsmom(k=2, look=7, hold=7):
    """Weekly: rank coins by 7-day return; long the top 2, short the bottom 2; hold 7 days; stop 2×ATR(daily) on 1h bars."""
    ser = {c: S(c, "1h") for c in COINS}; dser = {c: S(c, "1d") for c in COINS}
    bycoin = {c: [] for c in COINS}
    t = T0 - T0 % 86400 + 86400
    while t < END - 86400:
        rets = {}
        for c in COINS:
            d = dser[c]; j = np.searchsorted(d.ts, t, side="right") - 1 - 1   # last *closed* day
            if j - look >= 0:
                rets[c] = d.cl[j] / d.cl[j - look] - 1
        rk = sorted(rets, key=rets.get)
        for c, sd in [(c, -1) for c in rk[:k]] + [(c, 1) for c in rk[-k:]]:
            s_ = ser[c]; i = int(np.searchsorted(s_.ts, t)) - 1; d = dser[c]; j = np.searchsorted(d.ts, t, side="right") - 2
            if i < s_.i0:
                continue
            bycoin[c] += s_.run([(i, sd, max(2 * d.atr[j], 0.004 * s_.cl[i]))], 99.0, hold * 24)
        t += hold * 86400
    return bycoin, ser, 99.0, hold * 24


def fundhunt(q=0.95, daily_filter=False):
    """Fade crowded positioning: funding in the coin's top 5% (trailing 90 days) → short; bottom 5% → long.
    Enter at the first 1h bar after settlement; stop 1.5×ATR(4h-equivalent), target 2R, 72h."""
    bycoin, ser = {}, {}
    for c in COINS:
        s_ = S(c, "1h"); f = sorted(funding(c)); ft = np.array([x for x, _ in f]); fr = np.array([x for _, x in f])
        cand = []
        for k in range(270, len(f)):
            if ft[k] < T0:
                continue
            w = fr[k - 270:k]; hi_, lo_ = np.quantile(w, q), np.quantile(w, 1 - q)
            sd = -1 if fr[k] > hi_ and fr[k] > 0 else (1 if fr[k] < lo_ and fr[k] < 0 else 0)
            if not sd:
                continue
            i = int(np.searchsorted(s_.ts, ft[k]))
            if i >= len(s_.cl) - 1 or (daily_filter and sd != s_.ds[i]):
                continue
            cand.append((i, sd, max(1.5 * 2 * s_.atr[i], 0.004 * s_.cl[i])))
        bycoin[c] = s_.run(cand, 2.0, 72); ser[c] = s_
    return bycoin, ser, 2.0, 72


def squeeze(daily_filter=False):
    """4h TTM-style squeeze: Bollinger(20,2) inside Keltner(20,1.5) → on release, enter in the direction of the close
    beyond the band. Stop 1.5×ATR, target 2.5R, 72h."""
    bycoin, ser = {}, {}
    for c in COINS:
        s_ = S(c, "4h"); df = s_.df; m = df.close.rolling(20).mean(); sd_ = df.close.rolling(20).std()
        bu, bl = m + 2 * sd_, m - 2 * sd_; ku, kl = m + 1.5 * s_.atr, m - 1.5 * s_.atr
        sq = ((bu < ku) & (bl > kl)).values; bu, bl = bu.values, bl.values
        cand = []
        for i in range(max(s_.i0, 1), len(df) - 1):
            if sq[i - 1] and not sq[i]:
                sd = 1 if s_.cl[i] > bu[i] else (-1 if s_.cl[i] < bl[i] else 0)
                if sd and (not daily_filter or sd == s_.ds[i]):
                    cand.append((i, sd, max(1.5 * s_.atr[i], 0.004 * s_.cl[i])))
        bycoin[c] = s_.run(cand, 2.5, 18); ser[c] = s_
    return bycoin, ser, 2.5, 18


if __name__ == "__main__":
    t = time.time(); R = {}
    for name, fn in [("donchian 20/10", lambda: donchian()), ("donchian 20/10 + daily", lambda: donchian(True)),
                     ("xs momentum 2x2 weekly", lambda: xsmom()),
                     ("funding hunter", lambda: fundhunt()), ("funding hunter + daily", lambda: fundhunt(daily_filter=True)),
                     ("squeeze 4h", lambda: squeeze()), ("squeeze 4h + daily", lambda: squeeze(True))]:
        bycoin, ser, tpm, expb = fn()
        R[name] = report(name, bycoin, ser, tpm, expb)
        print("  ", round(time.time() - t), "s", flush=True)
    json.dump(R, open("deep/cand.json", "w"))
