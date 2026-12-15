"""The two bots. swing: Trend Rider (the +63R rule, see rider_exec.py). quick: experimental momentum."""
import time
from . import methods as M, book as B, scanner as S, db
from . import risk


def enabled(name):
    return bool(db.get("on_" + name, True))


def run_quick():
    if not enabled("quick") or risk.state("quick")["killed"]:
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
            B.open_trade("quick", "quick", c, p["side"], p["sl"], p["tp3"], risk.trade_risk("quick"), p["lev"], q["max_h"],
                         note="; ".join(d["why"][:3]))
            opened.add(c)
        except Exception as e:
            db.event("info", c, f"בוט מהיר דילג על {c}: {e}")
        if len(opened) >= 4:
            break


def run_swing():
    """One pass per closed daily bar. The fill is that bar's close; the stop is checked from the next day
    onward (research/cp2_methods.py walk). The channel trail and +1R break-even run inside book.track."""
    r = M.RIDER
    blocked = (not enabled("swing")) or risk.state("swing")["killed"]
    longs = shorts = 0
    for c in M.UNIVERSE:
        try:
            d1 = M.daily(c)
            if d1 is None or len(d1) < 60:
                continue
            db.save_frame_days(c, d1)
            s = M.rider(c, d1)
            if s and s["side"] > 0:
                longs += 1
            elif s and s["side"] < 0:
                shorts += 1
            day = int(d1.index[-1].timestamp())
            if db.get("rday_" + c) == day:
                continue
            held = {t["coin"] for t in B.positions("swing")}
            if s and s["side"] and c not in held:
                if blocked:
                    db.log_event("risk", "skip", c, "איתות רוכב יומי דולג: הבוט כבוי או שמתג החירום פעיל", book="swing")
                else:
                    B.open_trade("swing", "rider", c, s["side"], s["sl"], None, risk.trade_risk("rider"), r["lev"],
                                 r["max_days"] * 24, entry=s["close"], opened_at=s["day"] + 86400,
                                 note=("סגירה יומית מעל שיא 30 יום ומעל EMA50" if s["side"] > 0 else
                                       "סגירה יומית מתחת לשפל 30 יום ומתחת ל-EMA50"))
            db.put("rday_" + c, day)
        except Exception as e:
            db.log_event("system", "error", c, f"בוט סווינג: שגיאה ב-{c}: {e}")
    db.put("rider_pulse", dict(long=longs, short=shorts, ts=time.time()))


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
