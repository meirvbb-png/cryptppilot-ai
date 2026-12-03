"""Pine Lab inside the signals app: test a TradingView Pine Script on live Bybit history (PineTS + research engine
+ jesse luck test), and run activated scripts as live signal strategies."""
import json, sys, threading, time, uuid
from . import bybit as B, config as C, store as db

def _lab():
    """Load the Pine Lab engine lazily — it needs the pinelab/ dir (PineTS + Node). Where that is absent
    (e.g. a cloud host running only the analyzer), importing it would crash the whole app, so defer it."""
    global L
    if L is None:
        sys.path.insert(0, str(C.ROOT / "pinelab"))
        import lab as _L
        L = _L
    return L


L = None

BARS = {"4h": 2190, "1h": 8760, "15min": 11520, "5min": 17280}      # ~1y, 1y, 120d, 60d
STYLE = {"4h": "swing", "1h": "day", "15min": "day", "5min": "scalp"}
JOBS = {}


def _frames(market, tf, coins):
    from . import engine as E
    uni = E.STATE["universe"].get(market) or B.universe(market)
    out, ticks = {}, {}
    for u in uni[:coins]:
        try:
            df = B.history(market, u["symbol"], tf, BARS[tf])
            if df is not None and len(df) > 300:
                out[u["symbol"]] = df; ticks[u["symbol"]] = u.get("tick")
        except Exception:
            pass
    return out, ticks


def _run(job_id, req):
    try:
        db.x("UPDATE lab_runs SET status='data' WHERE id=?", (job_id,))
        frames, ticks = _frames(req["market"], req["tf"], req["coins"])
        if not frames:
            raise RuntimeError("לא התקבלו נתונים מ-Bybit")
        db.x("UPDATE lab_runs SET status='testing' WHERE id=?", (job_id,))
        res = _lab().lab(req["source"], frames, req["tf"], req["market"], req["sl_atr"], req["tp_atr"], req["hold"], ticks=ticks)
        db.x("UPDATE lab_runs SET status='done', result=? WHERE id=?", (json.dumps(res), job_id))
    except Exception as e:
        db.x("UPDATE lab_runs SET status='error', error=? WHERE id=?", (str(e)[:500], job_id))


def start(req):
    req = dict(source=str(req["source"])[:60000], name=str(req.get("name") or "סקריפט Pine")[:60],
               tf=req.get("tf") if req.get("tf") in BARS else "4h",
               market="spot" if req.get("market") == "spot" else "futures",
               sl_atr=max(0.3, min(20, float(req.get("sl_atr", 2)))), tp_atr=max(0.3, min(50, float(req.get("tp_atr", 6)))),
               hold=max(1, min(2000, int(req.get("hold", 100)))), coins=max(3, min(40, int(req.get("coins", 20)))))
    jid = db.x("INSERT INTO lab_runs(ts,status,name,request) VALUES(?,?,?,?)", (time.time(), "queued", req["name"], json.dumps(req)))
    threading.Thread(target=_run, args=(jid, req), daemon=True).start()
    return jid


def run_view(r):
    v = dict(r); v["request"] = json.loads(r["request"] or "{}"); v["result"] = json.loads(r["result"]) if r["result"] else None
    return v


# ---------------- activated Pine scripts as live strategies ----------------
def specs():
    return db.get_setting("pine_specs", []) or []


def activate(run_id):
    r = db.q("SELECT * FROM lab_runs WHERE id=? AND status='done'", (run_id,))
    if not r:
        raise ValueError("run not finished")
    v = run_view(r[0]); q = v["request"]; s = v["result"]["summary"]
    if s["verdict"] not in ("pass", "marginal"):
        raise ValueError("only scripts that passed or were marginal can be activated")
    sp = dict(id="pine_" + uuid.uuid4().hex[:8], style=STYLE[q["tf"]], strategy="PINE", name=q["name"], tf=q["tf"],
              markets=[q["market"]], source=q["source"], params=dict(sl_atr=q["sl_atr"], tp_atr=q["tp_atr"], hold=q["hold"]),
              verdict=s["verdict"], lab_run=run_id,
              bench=dict(coins=s["coins"], trades=s["oos_trades"], oos_avg_r=s["oos_avg_r"], pct_coins_profit=s["pct_coins_profit"],
                         is_pct=s["is_mean"], oos_pct=s["oos_mean"], luck_p=(s.get("luck") or {}).get("p_value")),
              desc=f"Pine Script שלך: {q['name']} · סטופ {q['sl_atr']}×ATR, יעד {q['tp_atr']}×ATR")
    db.set_setting("pine_specs", specs() + [sp])
    return sp


def remove(spec_id):
    db.set_setting("pine_specs", [s for s in specs() if s["id"] != spec_id])


def evaluate_many(spec, frames):
    """Last closed candle of every coin in one PineTS run -> {symbol: evaluate()-style dict}."""
    L = _lab()
    res = L.run_pine(spec["source"], frames, spec["tf"])
    out = {}
    p = spec["params"]
    for sym, df in frames.items():
        r = res.get(sym)
        if not isinstance(r, dict) or "error" in r:
            continue
        sig, sl_d, tp_d, hold = L.to_arrays(df, r, p["sl_atr"], p["tp_atr"], p["hold"])
        i = len(df) - 1
        out[sym] = dict(sig=int(sig[i]), sl_d=float(sl_d[i]), tp_d=float(tp_d[i]), hold_min=int(hold[i] * L.TF_MIN[spec["tf"]]),
                        bar_time=str(df.index[i]), exit_l=False, exit_s=False)
    return out
