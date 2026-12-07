"""Stage 3: money management on real trade lists of the surviving books (last 360 days).
(a) cap of N open positions in the same direction per book  (b) league manager: size by trailing 60-day results."""
import sys, json
import numpy as np
sys.argv = [sys.argv[0]]
import deep_eval as D
import cand as C

T0 = D.T0; END = D.END


def tag(tr, ser, book):
    for t in tr:
        t["tx"] = int(ser.ts[t["xi"]]) + ser.fsec; t["book"] = book
    return tr


def books():
    B = {}
    DS = {c: D.daily_side(c) for c in D.COINS}; DAYP = {c: D.load_panel(c, "day") for c in D.COINS}
    out = []
    for c in D.COINS:
        tr, S = D.agent_trades(c, "entry", dict(daily=1, min_agree=4, min_str=0.3), be=1.0, DSIDE=DS[c], DAYP=DAYP[c])
        out += tag(tr, S, "entry")
    B["entry"] = out
    out = []
    for c in D.COINS:
        tr, S = D.alpha_trades(c, 7, 3.0, T0, END); out += tag(tr, S, "alpha")
    B["alpha"] = out
    out = []
    for c in D.COINS:
        tr, S = D.agent_trades(c, "hedge", {}, be=1.0, DSIDE=D.daily_side(c), DAYP=DAYP[c]); out += tag(tr, S, "hedge")
    B["hedge"] = out
    by, ser, _, _ = C.donchian(True); out = []
    for c, tr in by.items():
        out += [t for t in tag(tr, ser[c], "donchian") if t["t"] >= T0]
    B["donchian"] = out
    return B


def cap(tr, n):
    """Skip a new entry while n positions of the same side are already open in this book."""
    kept, open_ = [], []
    for t in sorted(tr, key=lambda x: x["t"]):
        open_ = [o for o in open_ if o["tx"] > t["t"]]
        if sum(1 for o in open_ if o["side"] == t["side"]) >= n:
            continue
        kept.append(t); open_.append(t)
    return kept


def curve(tr, w=None):
    o = sorted(range(len(tr)), key=lambda k: tr[k]["t"]); r = np.array([tr[k]["net"] * (w[k] if w is not None else 1) for k in o])
    eq = np.cumsum(r); return round(float(r.sum()), 1), round(float(np.max(np.maximum.accumulate(eq) - eq)), 1)


def manager(all_tr, look=60 * 86400, hi=1.5, lo=0.5):
    """Weight of a trade = hi if its book made money on trades CLOSED in the previous 60 days, else lo (1 while no history)."""
    w = []
    for t in all_tr:
        past = [x["net"] for x in all_tr if x["book"] == t["book"] and t["t"] - look <= x["tx"] <= t["t"]]
        w.append(1.0 if not past else (hi if sum(past) > 0 else lo))
    return np.array(w)


if __name__ == "__main__":
    B = books(); R = {}
    for b, tr in B.items():
        row = {}
        for n in (99, 6, 4, 3, 2):
            k = cap(tr, n); net, dd = curve(k); row[n] = dict(n=len(k), net=net, dd=dd)
        R[b] = row; print(b, row, flush=True)
    for n in (99, 4):
        allt = [t for tr in B.values() for t in cap(tr, n)]
        eq = curve(allt); w = manager(allt); mg = curve(allt, w)
        w2 = manager(allt, hi=2.0, lo=0.0); mg2 = curve(allt, w2)
        # scale-neutral comparison: return per unit of drawdown
        R[f"league cap{n}"] = dict(equal=eq, manager=mg, manager_mean_w=round(float(w.mean()), 2), strict=mg2,
                                   strict_mean_w=round(float(w2.mean()), 2))
        print("league cap", n, "equal", eq, "manager 1.5/0.5", mg, "w", round(float(w.mean()), 2), "strict 2/0", mg2,
              "w", round(float(w2.mean()), 2), flush=True)
    json.dump(R, open("deep/money.json", "w"), default=str)
