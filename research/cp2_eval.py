"""Run every method × parameter set on 30 coins, pick on period A, report on period B (unseen).
python -m research.cp2_eval <data.pkl> <out.json>"""
import itertools, json, pickle, sys, time
import numpy as np
from research import cp2_methods as M

GRIDS = {
    "donchian": dict(fn="h4", grid=dict(n=[20, 40, 55, 80], sl_atr=[2.0, 3.0], tp_atr=[6.0, 10.0, 0.0], min_stop=[0.0, 0.025])),
    "rider": dict(fn="d1", grid=dict(n_in=[20, 30, 55], n_out=[10, 20], sl_atr=[2.0, 3.0])),
    "alpha": dict(fn="h1d1", grid=dict(period=[7, 10, 14], coeff=[2.0, 3.0], min_stop=[0.025], tp_r=[2.0, 2.5, 3.5])),
    "emacross": dict(fn="h4", grid=dict(fast=[10, 20, 50], slow=[100, 200], sl_atr=[2.0, 3.0], tp_atr=[6.0, 10.0])),
    "pullback": dict(fn="h4d1", grid=dict(n_ema=[20, 50], sl_atr=[1.5, 2.5], tp_r=[2.0, 3.0])),
}
FN = dict(donchian=M.m_donchian, rider=M.m_rider, alpha=M.m_alpha, emacross=M.m_emacross, pullback=M.m_pullback)


def frames(D):
    out = {}
    for c, v in D.items():
        h1, d1 = v["h1"], v["d1"]
        out[c] = dict(h1=h1, d1=d1, h4=M.resample(h1, "4h"))
    return out


def trades_for(name, F, kw, fee=M.FEE):
    M.FEE_RUN = fee
    g = GRIDS[name]["fn"]; out = {}
    for c, f in F.items():
        old = M.FEE; M.FEE = fee
        try:
            if g == "h4": t = FN[name](f["h4"], **kw)
            elif g == "d1": t = FN[name](f["d1"], **kw)
            elif g == "h1d1": t = FN[name](f["h1"], f["d1"], **kw)
            else: t = FN[name](f["h4"], f["d1"], **kw)
        finally:
            M.FEE = old
        out[c] = t
    return out


def summarize(per, t_a0, t_b0, t_end):
    def part(lo, hi):
        rs = [x[3] for c in per for x in per[c] if lo <= x[0] < hi]
        byc = {c: sum(x[3] for x in per[c] if lo <= x[0] < hi) for c in per}
        act = [v for c, v in byc.items() if any(lo <= x[0] < hi for x in per[c])]
        return dict(n=len(rs), sum=round(float(np.sum(rs)), 1) if rs else 0.0, avg=round(float(np.mean(rs)), 3) if rs else 0.0,
                    win=round(100 * float(np.mean([r > 0 for r in rs])), 1) if rs else 0, coins_pos=round(100 * float(np.mean([v > 0 for v in act])), 0) if act else 0)
    return dict(A=part(t_a0, t_b0), B=part(t_b0, t_end))


if __name__ == "__main__":
    P = pickle.load(open(sys.argv[1], "rb")); end = P["end"]; F = frames(P["data"])
    t_b0 = end - 365 * 86400; t_a0 = end - 1100 * 86400 + 200 * 86400   # A: after indicator warm-up
    res = {}
    for name, g in GRIDS.items():
        keys = list(g["grid"]); rows = []
        for vals in itertools.product(*g["grid"].values()):
            kw = dict(zip(keys, vals)); T = time.time()
            if name == "donchian" and kw["tp_atr"] == 0.0: kw["tp_atr"] = None
            s = summarize(trades_for(name, F, kw), t_a0, t_b0, end)
            rows.append(dict(kw=kw, **s)); print(name, kw, "A", s["A"]["sum"], s["A"]["n"], "B", s["B"]["sum"], s["B"]["n"], f"{time.time()-T:.1f}s", flush=True)
        best = max(rows, key=lambda r: r["A"]["sum"])
        x2 = summarize(trades_for(name, F, best["kw"], fee=2 * M.FEE), t_a0, t_b0, end)
        posB = round(100 * float(np.mean([r["B"]["sum"] > 0 for r in rows])), 0)
        res[name] = dict(best=best, x2=x2, grid_pos_B=posB, rows=rows)
        print("BEST", name, best["kw"], "A", best["A"], "B", best["B"], "x2", x2, "grid B>0:", posB, "%", flush=True)
    json.dump(dict(end=end, t_a0=t_a0, t_b0=t_b0, coins=list(F), res=res), open(sys.argv[2], "w"))
