"""Quick 1:2 / 1:3 scanner trades — do any survive the fair A/B test with costs?
python -m research.cp2_quick <data.pkl>"""
import itertools, pickle, sys
import numpy as np, pandas as pd
from research import cp2_methods as M
from research.cp2_eval import summarize


def ranks(F):
    """24h return of every coin at every hour, ranked across the universe (1 = strongest)."""
    R = pd.DataFrame({c: pd.Series(f["h1"].close.values, index=f["h1"].ts.values).pct_change(24) for c, f in F.items()})
    return R, R.rank(axis=1, ascending=False), R.rank(axis=1, ascending=True)


def q_mom(h1, d1, rk_up, rk_dn, top=3, sl_atr=1.5, tp_r=2.0, max_h=24, vol_x=2.0, trend=True):
    """Scanner momentum: coin among the top-N 24h gainers (losers), this hour closes at a new 24h high (low),
    volume > vol_x × 20h average, with the daily trend. Stop sl_atr×ATR(1h), target tp_r×R."""
    c, h, l, v = h1.close.values, h1.high.values, h1.low.values, h1.volume.values
    a = M.atr(h1); hh = h1.high.rolling(24).max().shift().values; ll = h1.low.rolling(24).min().shift().values
    va = h1.volume.rolling(20).mean().shift().values
    dside = np.sign(d1.close - d1.close.ewm(span=50, adjust=False).mean())
    dt = pd.Series(dside.values, index=d1.ts.values).shift(1).reindex(h1.ts.values, method="ffill").fillna(0).values
    ru = rk_up.reindex(h1.ts.values).values; rd = rk_dn.reindex(h1.ts.values).values
    ent = []
    for i in range(60, len(c)):
        if v[i] < vol_x * va[i]: continue
        if ru[i] <= top and c[i] > hh[i] and (not trend or dt[i] > 0):
            r = max(sl_atr * a[i], 0.006 * c[i]); ent.append((i, 1, r, c[i] + tp_r * r))
        elif rd[i] <= top and c[i] < ll[i] and (not trend or dt[i] < 0):
            r = max(sl_atr * a[i], 0.006 * c[i]); ent.append((i, -1, r, c[i] - tp_r * r))
    return M.walk(h1, ent, 3600, max_bars=max_h, be=False)


def q_fade(h1, d1, rk_up, rk_dn, top=3, sl_atr=1.5, tp_r=2.0, max_h=24, vol_x=2.0, trend=True):
    """Opposite: fade the extreme mover (short the top gainer after a blow-off hour, long the top loser)."""
    c, h, l, v = h1.close.values, h1.high.values, h1.low.values, h1.volume.values
    a = M.atr(h1); va = h1.volume.rolling(20).mean().shift().values
    ru = rk_up.reindex(h1.ts.values).values; rd = rk_dn.reindex(h1.ts.values).values
    ent = []
    for i in range(60, len(c)):
        if v[i] < vol_x * va[i]: continue
        wick_up = h[i] - max(c[i], h1.open.values[i]); wick_dn = min(c[i], h1.open.values[i]) - l[i]; rng = h[i] - l[i] + 1e-12
        if ru[i] <= top and wick_up / rng > 0.5:
            r = max(sl_atr * a[i], 0.006 * c[i]); ent.append((i, -1, r, c[i] - tp_r * r))
        elif rd[i] <= top and wick_dn / rng > 0.5:
            r = max(sl_atr * a[i], 0.006 * c[i]); ent.append((i, 1, r, c[i] + tp_r * r))
    return M.walk(h1, ent, 3600, max_bars=max_h, be=False)


def q_rs_pull(h1, d1, rk_up, rk_dn, top=5, sl_atr=1.5, tp_r=2.0, max_h=48, vol_x=0.0, trend=True):
    """Leader pullback: coin is a top-N 24h gainer with the daily trend; 1h low dips to EMA20 and closes above → long.
    Mirror for top losers."""
    c, h, l = h1.close.values, h1.high.values, h1.low.values; a = M.atr(h1); e = M.ema(c, 20)
    dside = np.sign(d1.close - d1.close.ewm(span=50, adjust=False).mean())
    dt = pd.Series(dside.values, index=d1.ts.values).shift(1).reindex(h1.ts.values, method="ffill").fillna(0).values
    ru = rk_up.reindex(h1.ts.values).values; rd = rk_dn.reindex(h1.ts.values).values
    ent = []
    for i in range(60, len(c)):
        if ru[i] <= top and dt[i] > 0 and l[i] <= e[i] < c[i]:
            r = max(sl_atr * a[i], 0.006 * c[i]); ent.append((i, 1, r, c[i] + tp_r * r))
        elif rd[i] <= top and dt[i] < 0 and h[i] >= e[i] > c[i]:
            r = max(sl_atr * a[i], 0.006 * c[i]); ent.append((i, -1, r, c[i] - tp_r * r))
    return M.walk(h1, ent, 3600, max_bars=max_h, be=False)


GRID = {
    "mom": (q_mom, dict(top=[3, 5], sl_atr=[1.0, 2.0], tp_r=[2.0, 3.0], vol_x=[1.5, 3.0])),
    "fade": (q_fade, dict(top=[3], sl_atr=[1.0, 2.0], tp_r=[1.0, 2.0, 3.0], vol_x=[2.0, 3.0])),
    "rspull": (q_rs_pull, dict(top=[3, 5], sl_atr=[1.0, 2.0], tp_r=[2.0, 3.0])),
}

if __name__ == "__main__":
    P = pickle.load(open(sys.argv[1], "rb")); end = P["end"]
    F = {c: dict(h1=v["h1"], d1=v["d1"]) for c, v in P["data"].items() if len(v["h1"]) > 20000}
    t_b0 = end - 365 * 86400; t_a0 = end - 900 * 86400
    _, RU, RD = ranks(F)
    for name, (fn, g) in GRID.items():
        rows = []
        for vals in itertools.product(*g.values()):
            kw = dict(zip(g, vals))
            per = {c: fn(f["h1"], f["d1"], RU[c], RD[c], **kw) for c, f in F.items()}
            s = summarize(per, t_a0, t_b0, end); rows.append((kw, s))
            print(name, kw, "A", s["A"]["sum"], s["A"]["n"], s["A"]["win"], "B", s["B"]["sum"], s["B"]["n"], s["B"]["win"], flush=True)
        kw, s = max(rows, key=lambda r: r[1]["A"]["sum"])
        old = M.FEE; M.FEE = 2 * old
        x2 = summarize({c: fn(f["h1"], f["d1"], RU[c], RD[c], **kw) for c, f in F.items()}, t_a0, t_b0, end); M.FEE = old
        print("BEST", name, kw, "A", s["A"], "B", s["B"], "x2B", x2["B"], "gridB>0", round(100 * np.mean([r[1]["B"]["sum"] > 0 for r in rows])), flush=True)
