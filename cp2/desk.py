"""JSON snapshot for the paper desk: books, charts, agent status, action feed.

Agents are deterministic reads of the Trend Rider and the risk layer. They do not place orders.
"""
import os, time
from . import book as B, charts, db, risk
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
    cap = risk.limits()["max_heat_pct"]
    pulse = db.get("rider_pulse") or {}
    deep = S._state.get("deep") or {}
    enters = [c for c, d in deep.items() if d.get("tag") == "enter"]
    trailed = [p for b in books for p in b["positions"] if p.get("sl") != p.get("sl0") or p.get("be_armed")]
    why = killed[0]["risk"]["reason"] if killed else ""
    return [
        dict(id="entry", name="Entry", signal="BLOCKED" if killed else ("WATCH" if bot.enabled("swing") or bot.enabled("quick") else "OFF"),
             tone="bad" if killed else ("ok" if bot.enabled("swing") or bot.enabled("quick") else "info"),
             reason=("Kill switch is on, so Entry will not open anything. " + why) if killed else (
                 "Watching the daily close against the prior 30-day high/low and EMA50." if bot.enabled("swing") or bot.enabled("quick")
                 else "Both bots are switched off."),
             status="חסום על ידי מתג החירום" if killed else ("מחפש איתות יומי ואת הכלל המהיר" if bot.enabled("swing") or bot.enabled("quick") else "הבוטים כבויים"),
             detail=dict(swing=bot.enabled("swing"), quick=bot.enabled("quick"))),
        dict(id="exit", name="Exit", signal="TRAIL" if trailed else "HOLD",
             tone="ok" if trailed else "info",
             reason=(f"{len(trailed)} open trade(s) have a stop tighter than the original: break-even after +1R, or the 20-day channel."
                     if trailed else "Every open stop is still the stop from entry. Exit checks that level before any target."),
             status=f"{len(trailed)} עסקאות עם סטופ שהוזז" if trailed else "סטופ ראשוני על כל העסקאות הפתוחות",
             detail=dict(trailed=len(trailed))),
        dict(id="risk", name="Risk", signal="HALT" if killed else ("HEAT" if heat >= cap else "OK"),
             tone="bad" if killed else ("warn" if heat >= cap else "ok"),
             reason=(why or "Kill switch is on.") if killed else f"Open heat is {heat:.1f}% of equity. New entries stop at {cap:g}%.",
             status=why if killed else f"חום פתוח {heat:.1f}%",
             detail=dict(heat_pct=round(heat, 2), limits=risk.limits(), killed=[b["book"] for b in killed])),
        dict(id="trend", name="Trend", signal=("LONG" if pulse.get("long") and not pulse.get("short") else "SHORT" if pulse.get("short") and not pulse.get("long") else "MIXED" if pulse.get("long") or pulse.get("short") else "FLAT"),
             tone="ok" if pulse.get("long") or pulse.get("short") else "info",
             reason=(f"Trend Rider sees {pulse.get('long', 0)} long and {pulse.get('short', 0)} short daily breakouts in the universe."
                     if pulse else "The daily scan has not run yet."),
             status=(f"{pulse.get('long', 0)} לונג · {pulse.get('short', 0)} שורט ברוכב היומי" if pulse else "עדיין לא נסרק"),
             detail=pulse),
        dict(id="momentum", name="Momentum", signal="ENTER" if enters else "FLAT",
             tone="warn" if enters else "info",
             reason=(("Experimental 1-hour rule is lit for " + ", ".join(enters[:6]) + ". It failed the doubled-fee test, so it stays in its own book.")
                     if enters else "No top-mover 24h break with the volume filter. Momentum does not override Trend Rider."),
             status=("ניסוי: " + ", ".join(enters[:6])) if enters else "אין פריצת 24 שעות שעומדת בכלל",
             detail=dict(enter=enters[:12], experimental=True)),
        dict(id="news", name="News", signal="EXPLAIN", tone="info",
             reason="News only explains the other five agents. It cannot place, change, or close an order.",
             status="מחובר למודל" if os.environ.get("CP_LLM_KEY") else "בלי מפתח מודל — תשובות לפי הכללים בלבד",
             detail=dict(llm=bool(os.environ.get("CP_LLM_KEY")), can_trade=False)),
    ]


def _books():
    books = []
    for name in B.BOOKS:
        acc = B.account(name)
        books.append(dict(acc, positions=B.positions(name), curve=B.curve(name)))
    return books


def payload(events=80, replay=False, candle_fn=None):
    if replay:
        fix = charts.replay_fixture()
        real = db.recent_events(events)
        fix["events"] = fix["events"] + real
        fix["books"] = _books()
        return fix
    books = _books()
    closed = db.q("SELECT coin, side, ts, exit_ts, reason FROM trades WHERE status='closed' ORDER BY exit_ts DESC LIMIT 40")
    return dict(ts=time.time(), replay=False, books=books, agents=agents(books), events=db.recent_events(events),
                positions=charts.flat_positions(books), summary=charts.summary(books),
                charts=charts.for_books(books, candle_fn or charts.synthetic, closed))
