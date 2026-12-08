"""The two bots. swing: Trend Rider on the daily close (proven). quick: the scanner's momentum rule (experimental)."""
import time
from . import methods as M, book as B, scanner as S, db


def enabled(name):
    return bool(db.get("on_" + name, True))


def run_quick():
    if not enabled("quick"):
        return
    q = M.QUICK
    opened = {t["coin"] for t in B.positions("quick")}
    if len(opened) >= 4:
        return
    for c, d in S._state["deep"].items():
        if d.get("tag") != "enter" or not d.get("universe") or c in opened:
            continue
        key = "qdone_" + c
        if db.get(key) == d["ts"]:
            continue
        db.put(key, d["ts"])
        p = d["plan"]
        try:
            B.open_trade("quick", "quick", c, p["side"], p["sl"], p["tp3"], q["risk_pct"], p["lev"], q["max_h"],
                         note="; ".join(d["why"][:3]))
            opened.add(c)
        except Exception as e:
            db.event("info", c, f"בוט מהיר דילג על {c}: {e}")
        if len(opened) >= 4:
            break


def run_swing():
    r = M.RIDER
    open_sw = {t["coin"]: t for t in B.positions("swing")}
    for c in M.UNIVERSE:
        try:
            d1 = M.daily(c)
            if d1 is None or len(d1) < 60:
                continue
            day = int(d1.index[-1].timestamp())
            if db.get("rday_" + c) == day:
                continue
            t = open_sw.get(c)
            if t:                                               # trail the stop along the 20-day channel
                tr = M.rider_trail(c, t["side"], d1)
                if tr and (t["side"] > 0 and tr > t["sl"] or t["side"] < 0 and tr < t["sl"]):
                    B.move_stop(t["id"], tr)
                    db.event("trail", c, f"בוט סווינג: הסטופ של {c} עלה ל-{tr:.6g} (ערוץ 20 יום)" if t["side"] > 0 else
                             f"בוט סווינג: הסטופ של {c} ירד ל-{tr:.6g} (ערוץ 20 יום)")
            elif enabled("swing"):
                s = M.rider(c, d1)
                if s and s["side"]:
                    B.open_trade("swing", "rider", c, s["side"], s["sl"], None, r["risk_pct"], r["lev"], r["max_days"] * 24,
                                 note=("סגירה יומית מעל שיא 30 יום ומעל EMA50" if s["side"] > 0 else "סגירה יומית מתחת לשפל 30 יום ומתחת ל-EMA50"))
            db.put("rday_" + c, day)
        except Exception as e:
            db.event("info", c, f"בוט סווינג: שגיאה ב-{c}: {e}")


def watchlist():
    """How close every coin is to a swing signal (for the methods page)."""
    out = []
    for c in M.UNIVERSE:
        try:
            s = M.rider(c)
            if s:
                out.append(s)
        except Exception:
            pass
    return sorted(out, key=lambda s: min(s["dist_hi"] if s["trend"] > 0 else 99, s["dist_lo"] if s["trend"] < 0 else 99))
