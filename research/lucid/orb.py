"""Opening-range breakout (the trader-entry/exit/risk skills) tested for a Lucid 25K evaluation.
Data: Yahoo (QQQ 1h ~2y as NQ proxy; NQ=F + QQQ 5m last 60d). Pure python. Run where Yahoo is reachable."""
import json, os, urllib.request, datetime as dt, itertools
from zoneinfo import ZoneInfo
ET = ZoneInfo("America/New_York"); D = "/tmp/lucid"; os.makedirs(D, exist_ok=True)
NQ_PER_QQQ = 41.3            # NQ index points per QQQ dollar (approx.)
COST_PTS = 1.1               # round trip per contract: 1 tick slippage each side + ~$1.24 micro commission
MICRO = 2.0                  # $ per NQ point per micro (MNQ)

def yahoo(sym, interval, rng):
    f = f"{D}/{sym}_{interval}.json"
    if not os.path.exists(f):
        u = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval={interval}&range={rng}"
        open(f, "wb").write(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
    r = json.load(open(f))["chart"]["result"][0]; q = r["indicators"]["quote"][0]
    days = {}
    for i, t in enumerate(r["timestamp"]):
        if None in (q["open"][i], q["high"][i], q["low"][i], q["close"][i]): continue
        x = dt.datetime.fromtimestamp(t, ET)
        if not (dt.time(9, 30) <= x.time() < dt.time(16, 0)): continue
        days.setdefault(x.date(), []).append((x, q["open"][i], q["high"][i], q["low"][i], q["close"][i], q["volume"][i] or 0))
    return dict(sorted(days.items()))

def orb(days, n_or, stop="mid", tgt=2.0, sides="both", trend=0, mult=NQ_PER_QQQ, cost=COST_PTS, last_entry=dt.time(15, 30)):
    """One trade a day. Returns [(date, R_net, stop_pts, R_gross)]."""
    out, prev = [], None
    for d, b in days.items():
        if len(b) <= n_or: prev = b[-1][4]; continue
        hi = max(x[2] for x in b[:n_or]); lo = min(x[3] for x in b[:n_or]); mid = (hi + lo) / 2
        for i in range(n_or, len(b)):
            t, o, h, l, c, v = b[i]
            close_t = (t + (b[1][0] - b[0][0])).time()
            if close_t > last_entry: break
            side = 1 if c > hi else -1 if c < lo else 0
            if not side or (sides == "long" and side < 0): continue
            if trend and prev is not None and (b[0][1] - prev) * side < 0: break   # only with the gap direction
            sl = (mid if stop == "mid" else (lo if side > 0 else hi))
            risk = abs(c - sl)
            if risk <= 0 or risk / c < 0.0005: break
            tp = c + side * tgt * risk; px = None
            for x in b[i + 1:]:
                if (x[3] <= sl if side > 0 else x[2] >= sl): px = sl; break
                if (x[2] >= tp if side > 0 else x[3] <= tp): px = tp; break
            if px is None: px = b[-1][4]                     # flat by the close
            g = side * (px - c) / risk; sp = risk * mult
            out.append((d, g - cost / sp, sp, g)); break
        prev = b[-1][4]
    return out

def lucid(trades, risk_usd, cost=COST_PTS, max_mic=20, target=1250, mll=1000, cons=0.40):
    """Sequential 25K evaluations. Fail if the stop takes equity under the EOD-trailing floor."""
    res, i = [], 0
    while i < len(trades):
        bal, peak, start, days_pnl, n = 25000.0, 25000.0, i, [], 0
        status = "open"
        while i < len(trades):
            d, Rn, sp, g = trades[i]; i += 1
            mic = min(max_mic, int(risk_usd // (sp * MICRO)))
            if mic == 0: continue
            floor = max(peak - mll, 25000 - mll) if peak < 25000 + mll + 100 else 25100
            worst = bal - mic * sp * MICRO - mic * cost * MICRO
            pnl = mic * (g * sp - cost) * MICRO
            if worst <= floor and g <= -1: status = "fail"; bal += pnl; break
            bal += pnl; peak = max(peak, bal); days_pnl.append(pnl)
            if bal <= floor: status = "fail"; break
            prof = bal - 25000
            if prof >= target and max(days_pnl) <= cons * prof: status = "pass"; break
        res.append((status, len(days_pnl)))
    return res

def summ(tr):
    if not tr: return "0 trades"
    R = [t[1] for t in tr]; w = sum(r > 0 for r in R)
    return f"{len(tr)} trades, win {100*w/len(tr):.0f}%, total {sum(R):+.1f}R, avg {sum(R)/len(tr):+.3f}R"

if __name__ == "__main__":
    h1 = yahoo("QQQ", "60m", "730d"); ds = list(h1)
    cut = ds[-1] - dt.timedelta(days=365); A = {d: v for d, v in h1.items() if d <= cut}; B = {d: v for d, v in h1.items() if d > cut}
    print(f"QQQ 1h: {ds[0]}..{ds[-1]}  A={len(A)} days  B={len(B)} days")
    grid = list(itertools.product(["mid", "far"], [1.0, 1.5, 2.0, 3.0], ["long", "both"], [0, 1]))
    rows = []
    for g in grid:
        a = orb(A, 1, *g); b = orb(B, 1, *g); b2 = orb(B, 1, *g, cost=2 * COST_PTS)
        rows.append((sum(t[1] for t in a), g, a, b, b2))
    pos = sum(sum(t[1] for t in r[3]) > 0 for r in rows)
    rows.sort(key=lambda r: -r[0]); best = rows[0]
    print("BEST on A:", best[1], "| A:", summ(best[2]))
    print("  B (out of sample):", summ(best[3]))
    print("  B x2 costs:", summ(best[4]))
    print(f"  grid positive in B: {pos}/{len(rows)}")
    print("default skill (mid stop, 2R, both, no filter) B:", summ(orb(B, 1, "mid", 2.0, "both", 0)))
    for g in [best[1], ("mid", 2.0, "both", 0)]:
        tr = orb(B, 1, *g)
        for r in (100, 150, 200, 300):
            res = lucid(tr, r); p = sum(s == "pass" for s, _ in res); f = sum(s == "fail" for s, _ in res)
            dd = [n for s, n in res if s == "pass"]
            print(f"  Lucid B {g} risk ${r}: pass {p}, fail {f}, open {len(res)-p-f}, avg days to pass {sum(dd)/max(1,len(dd)):.0f}")
    # exact skill version: 15-minute range on 5m bars, last 60 days
    for sym, mult in (("NQ%3DF", 1.0), ("QQQ", NQ_PER_QQQ)):
        m5 = yahoo(sym, "5m", "60d")
        print(f"5m {sym} {len(m5)} days, 15-min OR, mid stop 2R both:", summ(orb(m5, 3, "mid", 2.0, "both", 0, mult=mult)),
              "| 1R:", summ(orb(m5, 3, "mid", 1.0, "both", 0, mult=mult)))
