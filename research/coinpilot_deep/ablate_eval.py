"""Stage 1: which analysts help the entry rule? Remove each one, add flow/sentiment, skeptic veto on/off.
Same exits and costs as the live entry book (day style, BE 1.0), 360 days, 10 coins."""
import sys, json, pickle, math
import numpy as np
sys.argv = [sys.argv[0]]
from deep_eval import COINS, END, T0, Series, side_at, daily_side, stats, monte_carlo, monkey
from coinpilot import agents as AG

TECH = ["trend", "structure", "momentum", "meanrev", "levels"]
st = AG.STYLES["day"]; EXPB = int(st["exp_h"] * 3600 / 900)
P = {c: pickle.load(open(f"deep/abl_{c}_{END}.pkl", "rb")) for c in COINS}
SER = {c: Series(c, "15min", T0) for c in COINS}; DS = {c: daily_side(c) for c in COINS}


def trades(c, names, need, min_str=0.3, skeptic=False, daily=True):
    p = P[c]; b = np.stack([p[f"{n}_b"].values for n in names]); w = np.stack([p[f"{n}_c"].values for n in names]).astype(float)
    score = (b * w).sum(0); ws = w.sum(0); ws[ws == 0] = 1
    d = np.sign(score); strength = np.abs(score) / ws; agree = (b == d).sum(0)
    m = (d != 0) & (agree >= need) & (strength >= min_str)
    if daily:
        m &= d == side_at(DS[c], p.tc.values)
    if skeptic:
        nb = (b != 0).sum(0); longs = (b > 0).sum(0); shorts = (b < 0).sum(0)
        split = (longs > 0) & (shorts > 0) & (np.minimum(longs, shorts) / np.maximum(nb, 1) >= 0.4)
        block = 30 * split + 30 * (np.abs(p.fund.values) > 0.1) + 25 * ((p.rsi.values > 78) | (p.rsi.values < 22)) + 20 * (p.far.values > 0.25)
        m &= block < 60
    q = np.nonzero(m)[0]
    cand = list(zip(p.i.values[q], d[q].astype(int), strength[q], p.atr.values[q]))
    return SER[c].run(cand, lambda e, a: max(st["atr"] * a, 0.004 * e), lambda s: st["tp"] + s, EXPB, 1.0)


def test(name, deep=False, **kw):
    by = {c: trades(c, **kw) for c in COINS}; tr = [t for v in by.values() for t in v]; s = stats(tr)
    res = dict(stats=s)
    if deep and tr:
        res["mc"] = monte_carlo(tr)
        for mode in ("random", "trend"):
            mk = monkey(by, SER, DS, EXPB, 1.0, runs=200, mode=mode)
            res["monkey_" + mode] = round(100 * float((mk < s["net"]).mean()), 1)
    print(f"{name:42s}", s.get("n"), s.get("net"), "win", s.get("win"), "dd", s.get("dd"), res.get("mc", {}).get("p_profit", ""),
          res.get("monkey_random", ""), res.get("monkey_trend", ""), flush=True)
    return res


if __name__ == "__main__":
    R = {}
    R["base 5 tech 4/5"] = test("base: 5 tech, 4 agree", deep=True, names=TECH, need=4)
    for n in TECH:
        rest = [x for x in TECH if x != n]
        R[f"-{n} 4/4"] = test(f"without {n} (4 of 4)", names=rest, need=4)
        R[f"-{n} 3/4"] = test(f"without {n} (3 of 4)", names=rest, need=3)
    for extra in ("flow", "sentiment"):
        R[f"+{extra} 5/6"] = test(f"+{extra} (5 of 6)", names=TECH + [extra], need=5)
        R[f"+{extra} 4/6"] = test(f"+{extra} (4 of 6)", names=TECH + [extra], need=4)
    R["base + skeptic"] = test("base + skeptic veto", names=TECH, need=4, skeptic=True)
    json.dump(R, open("deep/ablate.json", "w"))
