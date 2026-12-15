"""Portfolio risk for the three paper books. Every limit is an environment variable.

CP_MAX_HEAT_PCT   sum of open per-trade risk as % of equity (default 6)
CP_KILL_DD_PCT    pause new entries after this drawdown from the peak (default 20)
CP_KILL_DAY_PCT   pause new entries after this loss since the first equity sample of the UTC day (default 5)
CP_MAX_RISK_PCT   largest risk_pct a single new trade may request (default 2)
CP_RIDER_RISK_PCT / CP_QUICK_RISK_PCT   override the per-trade risk used by each bot
"""
import os, time
from . import db

from . import methods as M


def _f(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return float(default)


def limits():
    return dict(
        max_heat_pct=_f("CP_MAX_HEAT_PCT", 6),
        kill_dd_pct=_f("CP_KILL_DD_PCT", 20),
        kill_day_pct=_f("CP_KILL_DAY_PCT", 5),
        max_risk_pct=_f("CP_MAX_RISK_PCT", 2),
    )


def trade_risk(method):
    if method == "rider":
        return _f("CP_RIDER_RISK_PCT", M.RIDER["risk_pct"])
    if method == "quick":
        return _f("CP_QUICK_RISK_PCT", M.QUICK["risk_pct"])
    return _f("CP_MANUAL_RISK_PCT", 1)


def state(book):
    return dict(killed=bool(db.get("killed_" + book, False)),
                reason=db.get("kill_why_" + book, "") or "",
                since=float(db.get("kill_since_" + book, 0) or 0))


def heat_pct(equity, opens):
    if equity <= 0:
        return 100.0
    return 100.0 * sum(float(t["risk_usd"] or 0) for t in opens) / equity


def allow_open(book, equity, opens, risk_pct, new_risk_usd):
    """Return (ok, message). `new_risk_usd` is the risk of the trade about to be added."""
    lim = limits()
    st = state(book)
    if st["killed"]:
        return False, "מתג חירום פעיל: " + (st["reason"] or "הבוט מושהה")
    if float(risk_pct) > lim["max_risk_pct"] + 1e-9:
        return False, f"סיכון לעסקה {float(risk_pct):g}% מעל המקסימום {lim['max_risk_pct']:g}%"
    if equity <= 0:
        return False, "אין הון בתיק"
    now = heat_pct(equity, opens)
    add = 100.0 * float(new_risk_usd) / equity
    if now + add > lim["max_heat_pct"] + 1e-6:
        return False, f"תקרת סיכון {lim['max_heat_pct']:g}% (פתוח {now:.1f}% + עסקה {add:.1f}%)"
    return True, ""


def view(book, equity, opens):
    lim = limits()
    st = state(book)
    h = heat_pct(equity, opens)
    return dict(heat_pct=round(h, 2), killed=st["killed"], reason=st["reason"], limits=lim,
                peak=db.get("peak_" + book), day_start=(db.get("day0_" + book) or {}).get("eq"))


def evaluate(book, equity, now=None):
    """Sample equity and trip the kill switch once. Open trades are left to their stops."""
    now = float(now or time.time())
    equity = float(equity)
    if db.get("kill_since_" + book) is None:
        db.put("kill_since_" + book, now)
    peak = db.get("peak_" + book)
    peak = equity if peak is None else max(float(peak), equity)
    db.put("peak_" + book, peak)
    day = int(now // 86400)
    saved = db.get("day0_" + book)
    if not saved or saved.get("day") != day:
        saved = {"day": day, "eq": equity}
        db.put("day0_" + book, saved)
    day_start = float(saved["eq"]) or equity
    db.note_equity(book, equity, now)
    if state(book)["killed"]:
        return state(book)["reason"]
    lim = limits()
    dd = 100.0 * (1 - equity / peak) if peak > 0 else 0.0
    day_loss = 100.0 * (1 - equity / day_start) if day_start > 0 else 0.0
    why = None
    if dd >= lim["kill_dd_pct"]:
        why = f"ירידה של {dd:.1f}% מהשיא (גבול {lim['kill_dd_pct']:g}%)"
    elif day_loss >= lim["kill_day_pct"]:
        why = f"הפסד של {day_loss:.1f}% היום (גבול {lim['kill_day_pct']:g}%)"
    if why:
        db.put("killed_" + book, True)
        db.put("kill_why_" + book, why)
        db.log_event("risk", "kill", "", f"מתג חירום ב{book}: {why}. אין עסקאות חדשות. פתוחות נשארות עם הסטופ.",
                     book=book, drawdown_pct=round(dd, 2), day_loss_pct=round(day_loss, 2))
    return why


def resume(book, equity, now=None):
    now = float(now or time.time())
    equity = float(equity)
    db.put("killed_" + book, False)
    db.put("kill_why_" + book, "")
    db.put("kill_since_" + book, now)
    db.put("peak_" + book, equity)
    db.put("day0_" + book, {"day": int(now // 86400), "eq": equity})
    db.log_event("risk", "resume", "", f"מתג החירום של {book} אופס. המדידה מתחילה מההון הנוכחי.",
                 book=book, equity=round(equity, 2))
