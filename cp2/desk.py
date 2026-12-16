"""JSON snapshot for a future dashboard: books, positions, agent status, action feed.

Nothing here renders UI. Agents are the paper bot's own modules, colour-coded by `tone`:
ok (working), info (idle or experimental), warn (heat or a data gap), bad (kill switch).
"""
import os, time
from . import book as B, db, risk
from . import bot, scanner as S


def _tone_heat(view):
    if view["killed"]:
        return "bad"
    cap = view["limits"]["max_heat_pct"] or 1
    if view["heat_pct"] >= cap:
        return "warn"
    if view["heat_pct"] > 0:
        return "ok"
    return "info"


def agents(books):
    killed = [b for b in books if b["risk"]["killed"]]
    heat = max((b["risk"]["heat_pct"] for b in books), default=0)
    pulse = db.get("rider_pulse") or {}
    deep = S._state.get("deep") or {}
    enters = [c for c, d in deep.items() if d.get("tag") == "enter"]
    trailed = [p for b in books for p in b["positions"] if p.get("sl") != p.get("sl0") or p.get("be_armed")]
    return [
        dict(id="entry", name="כניסה", tone="bad" if killed else ("ok" if bot.enabled("swing") or bot.enabled("quick") else "info"),
             status="חסום על ידי מתג החירום" if killed else ("מחפש איתות יומי ואת הכלל המהיר" if bot.enabled("swing") or bot.enabled("quick") else "הבוטים כבויים"),
             detail=dict(swing=bot.enabled("swing"), quick=bot.enabled("quick"))),
        dict(id="exit", name="יציאה", tone="ok" if trailed else "info",
             status=f"{len(trailed)} עסקאות עם סטופ שהוזז" if trailed else "סטופ ראשוני על כל העסקאות הפתוחות",
             detail=dict(trailed=len(trailed))),
        dict(id="risk", name="סיכון", tone="bad" if killed else ("warn" if heat >= risk.limits()["max_heat_pct"] else "ok"),
             status=killed[0]["risk"]["reason"] if killed else f"חום פתוח {heat:.1f}%",
             detail=dict(heat_pct=round(heat, 2), limits=risk.limits(), killed=[b["book"] for b in killed])),
        dict(id="trend", name="מגמה", tone="ok" if pulse.get("long") or pulse.get("short") else "info",
             status=(f"{pulse.get('long', 0)} לונג · {pulse.get('short', 0)} שורט ברוכב היומי" if pulse else "עדיין לא נסרק"),
             detail=pulse),
        dict(id="momentum", name="מומנטום", tone="warn" if enters else "info",
             status=("ניסוי: " + ", ".join(enters[:6])) if enters else "אין פריצת 24 שעות שעומדת בכלל",
             detail=dict(enter=enters[:12], experimental=True)),
        dict(id="news", name="חדשות", tone="ok" if os.environ.get("CP_LLM_KEY") else "info",
             status="מחובר למודל" if os.environ.get("CP_LLM_KEY") else "בלי מפתח מודל — תשובות לפי הכללים בלבד",
             detail=dict(llm=bool(os.environ.get("CP_LLM_KEY")))),
    ]


def payload(events=80):
    books = []
    for name in B.BOOKS:
        acc = B.account(name)
        books.append(dict(acc, positions=B.positions(name), curve=B.curve(name)))
    return dict(ts=time.time(), books=books, agents=agents(books), events=db.recent_events(events))
