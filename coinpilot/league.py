"""Agents league: each trading agent gets its own demo book, so you can see which one actually makes money.
The team book (1) keeps trading as before; these books run next to it with the same risk/exit management
(track() handles every open position), but each one only takes the trades its own agent would take:

  6 · entry    the analyst panel's agreed setups, day style (the classic team entry)
  7 · scalper  scalp style, only with strong momentum in the same direction
  8 · hedge    swing style, only trades that go against the team book's net direction (diversifies it)
"""
import time
from . import room as R, store as db

BOOKS = {6: ("entry", "day", "🎯 entry"), 7: ("scalper", "scalp", "⚡ scalper"), 8: ("hedge", "swing", "🛡️ hedge")}
MIN_MOM = 70            # scalper: momentum analyst confidence needed
MIN_HEDGE = 55          # hedge: strength needed when the team book is flat


def init():
    start = float(R.start_balance(1))
    for pf, (_, style, name) in BOOKS.items():
        if not db.q("SELECT 1 FROM portfolios WHERE id=?", (pf,)):
            db.x("INSERT INTO portfolios(id,name,style,start,agents,created) VALUES(?,?,?,?,1,?)",
                 (pf, name, style, start, time.time()))


def _team_net():
    return sum(p["side"] for p in db.q("SELECT side FROM positions WHERE status='open' AND pf=1"))


def _wants(agent, v, net):
    if v.get("error") or v.get("action") != "trade":
        return False
    if agent == "scalper":
        mom = next((a for a in v.get("agents", []) if a.get("name") == "מומנטום"), None)
        return bool(mom and mom.get("bias") == v["side"] and mom.get("conf", 0) >= MIN_MOM)
    if agent == "hedge":
        return v["side"] * net < 0 if net else (v.get("strength") or 0) >= MIN_HEDGE
    return True


def trade(now=None):
    """One turn for every agent book whose agents are on (verdicts are cached, so this is cheap)."""
    now = now or time.time()
    net = _team_net()
    for pf, (agent, style, _) in BOOKS.items():
        row = R.pf_row(pf)
        if row["id"] != pf or not row["agents"]:
            continue
        for coin in R.watchlist():
            if db.q("SELECT 1 FROM positions WHERE coin=? AND status IN ('open','pending') AND COALESCE(opened_by,'')!='you' AND pf=?", (coin, pf)):
                continue
            v = R._verdict(coin, style)
            if _wants(agent, v, net):
                R.open_position(coin, v, agent, now, pf)
