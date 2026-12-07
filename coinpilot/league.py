"""Agents league: each trading agent gets its own demo book, so you can see which one actually makes money.
The team book (1) keeps trading as before; these books run next to it with the same risk/exit management
(track() handles every open position), but each one only takes the trades its own agent would take:

  6 · entry    the analyst panel's agreed setups, day style, only with the daily trend and 4 of 5 technical analysts
  7 · scalper  scalp style, only with strong momentum in the same direction and the daily trend
  8 · hedge    swing style, only trades that go against the team book's net direction (diversifies it)
  9 · alpha    the TradingView AlphaTrend strategy on 1h bars, with the daily-trend filter (see alpha.py)
 10 · rider    20-day breakout on daily candles with the daily trend, stop pulled along the 10-day channel (rider.py)
"""
import time
from . import agents as AG, alpha as AL, data as X, rider as RD, room as R, store as db

BOOKS = {6: ("entry", "day", "🎯 entry"), 7: ("scalper", "scalp", "⚡ scalper"), 8: ("hedge", "swing", "🛡️ hedge"),
         9: ("alpha", "day", "📐 AlphaTrend"), 10: ("rider", "swing", "📅 רוכב יומי")}
STYLE = {a: st for a, st, _ in BOOKS.values()}
# Entry rules, shared with the weekly backtest (backtest.py) so what is tested is what trades.
# min_str: panel strength 0..1 · min_agree: analysts on the same side · trend_tf: higher-timeframe trend must agree
RULES = {
    # backtest 2×90d, 10 coins: no filters −22R / −21R → daily trend + 4 of 5 + strength 0.3: +48R / +22R
    "entry": dict(min_str=0.3, min_agree=4, trend_tf="1d", say="מסחר יומי · רק עם המגמה היומית · 4 מתוך 5 אנליסטים טכניים מסכימים"),
    # scalper 2×45d looked good (+45R/+62R), but the deep test (360 days, full costs) says no: −125R, P(profit) 2%.
    # On 5m bars the fees eat the edge (240R of fees on 2,275 trades). Retired: its book is paused, still backtested weekly.
    "scalper": dict(min_mom=70, trend_tf="1d", retired=True, say="מושבת · הפסיד בבדיקה העמוקה (שנה, עלויות מלאות) — העמלות אוכלות את הרווח בנרות של 5 דקות"),
    "hedge": dict(flat_str=55, say="מסחר ארוך · רק נגד הכיוון של תיק הצוות (ביטוח)"),
    # community strategy (TradingView AlphaTrend), own signal on 1h + the daily filter; settings from the fair optimizer
    "alpha": dict(say="אסטרטגיית AlphaTrend מ-TradingView · נר שעה · רק עם המגמה היומית"),
    # v21 candidate test (730 days, full costs): the only one of four new agents that passed — +24.7R, P(profit) 89%
    "rider": dict(say="פריצה של 20 יום בנר יומי · רק עם המגמה היומית · הסטופ נגרר לפי ערוץ 10 הימים"),
}
_alpha_bar = {}
_rider_bar = {}


def init():
    start = float(R.start_balance(1))
    for pf, (_, style, name) in BOOKS.items():
        if not db.q("SELECT 1 FROM portfolios WHERE id=?", (pf,)):
            db.x("INSERT INTO portfolios(id,name,style,start,agents,created) VALUES(?,?,?,?,1,?)",
                 (pf, name, style, start, time.time()))
    if not db.get("mig_v20"):
        # deep test (v20): the scalper book and the scalp-style strategy book lose after costs -> pause them once.
        # You can switch them back on from the League / book menu.
        db.x("UPDATE portfolios SET agents=0 WHERE id IN (2, 7)")
        db.put("mig_v20", True)
    if not db.get("mig_v21"):
        # v21 ablation (360 days, 10 coins, full costs): adding Fear&Greed sentiment (real history) or the order-flow
        # analyst's volume part to the vote lowers the result (+44R -> +41R / +13R). Switch them off once; you can
        # switch them back on from the analysts screen. The five technical analysts all stay — none of them hurts.
        off = list(R.analysts_off())
        for n in ("סנטימנט", "זרימת פקודות"):
            if n not in off:
                off.append(n)
        db.put("analysts_off", off); db.put("mig_v21", True)


# Gate for the team book and the style books (room._agents_trade): the deep test showed the old team rules lose
# (−147R over 360 days, P(profit) 1%) and the entry agent's rules win (+44R, beats random entries 99.7% of the time).
TEAM_RULE = dict(min_str=0.3, min_agree=4, trend_tf="1d")


def team_ok(v):
    if v.get("error") or v.get("action") != "trade":
        return False
    agree, strength = _tech(v)
    return strength >= TEAM_RULE["min_str"] and agree >= TEAM_RULE["min_agree"] and _trend_ok(v, TEAM_RULE["trend_tf"])


def _team_net():
    return sum(p["side"] for p in db.q("SELECT side FROM positions WHERE status='open' AND pf=1"))


def _wants(agent, v, net):
    if v.get("error") or v.get("action") != "trade":
        return False
    rule = RULES[agent]
    if rule.get("min_str") or rule.get("min_agree"):
        agree, strength = _tech(v)
        if strength < rule.get("min_str", 0) or agree < rule.get("min_agree", 0):
            return False
    if agent == "scalper":
        mom = next((a for a in v.get("agents", []) if a.get("name") == "מומנטום"), None)
        if not (mom and mom.get("bias") == v["side"] and mom.get("conf", 0) >= rule["min_mom"]):
            return False
    if agent == "hedge":
        return v["side"] * net < 0 if net else (v.get("strength") or 0) >= rule["flat_str"]
    return _trend_ok(v, rule.get("trend_tf"))


def _rider_trail():
    """The daily rider's exit: pull its stop to the 10-day opposite channel (only ever tightens)."""
    for p in db.q("SELECT * FROM positions WHERE status='open' AND pf=10 AND COALESCE(opened_by,'')!='you'"):
        try:
            ch = RD.channel(p["coin"], p["side"])
        except Exception:
            continue
        if ch and (p["side"] > 0 and ch > p["sl"] or p["side"] < 0 and ch < p["sl"]):
            db.x("UPDATE positions SET sl=? WHERE id=?", (ch, p["id"]))


TECH = ("רוכב המגמה", "מבנה שוק SMC", "מומנטום", "חזרה לממוצע", "רמות מחיר")


def _tech(v):
    """Agreement and strength of the technical analysts only — the same panel the backtest replays."""
    ts = [a for a in v.get("agents", []) if a.get("name") in TECH]
    score = sum(a["bias"] * a["conf"] for a in ts); w = sum(a["conf"] for a in ts) or 1
    return sum(1 for a in ts if a["bias"] == v["side"]), (score * v["side"]) / w


def _trend_ok(v, tf):
    """Higher-timeframe filter: only trade in the direction of the bigger trend."""
    if not tf:
        return True
    df = X.candles(v.get("coin") or v.get("symbol"), tf, 300)
    if df is None or len(df) < 60:
        return False
    return AG.agent_trend({tf: df})["bias"] == v["side"]


def trade(now=None):
    """One turn for every agent book whose agents are on (verdicts are cached, so this is cheap)."""
    now = now or time.time()
    net = _team_net()
    _rider_trail()
    for pf, (agent, style, _) in BOOKS.items():
        row = R.pf_row(pf)
        if row["id"] != pf or not row["agents"]:
            continue
        for coin in R.watchlist():
            if db.q("SELECT 1 FROM positions WHERE coin=? AND status IN ('open','pending') AND COALESCE(opened_by,'')!='you' AND pf=?", (coin, pf)):
                continue
            if agent == "rider":
                try:
                    v = RD.verdict(coin)
                except Exception:
                    continue
                if v.get("action") == "trade" and _rider_bar.get(coin) != v["bar"]:
                    _rider_bar[coin] = v["bar"]                  # one entry per daily breakout
                    R.open_position(coin, v, agent, now, pf)
                continue
            if agent == "alpha":
                try:
                    v = AL.verdict(coin)
                except Exception:
                    continue
                if v.get("action") == "trade" and _alpha_bar.get(coin) != v["bar"]:
                    _alpha_bar[coin] = v["bar"]                  # one entry per signal bar
                    R.open_position(coin, v, agent, now, pf)
                continue
            v = R._verdict(coin, style)
            if _wants(agent, v, net):
                R.open_position(coin, v, agent, now, pf)
