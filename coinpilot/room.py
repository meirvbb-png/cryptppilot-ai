"""The live agent room. Role-agents (Entry, Scalper, Hedge, Risk, Exit, News) act on the watchlist in real time:
Entry opens demo trades on the analyst consensus, Risk trails stops to break-even, Exit closes on target or a
stalled move, Scalper/Hedge/News colour the tape. Every move is written to the action feed — the honest, data-backed
version of the reference video. No real broker: these are demo trades on live prices."""
import json, os, time
import numpy as np
from . import agents as AG, config as C, data as X, store as db, news_llm as NEWS

RISK_PCT = 0.03            # demo risk per trade, fraction of equity
LEV = 5
MAX_OPEN = 8               # slots for the agents
AGENT_TRADE_PCT = 0.06     # max margin per agent trade (of equity)
AGENT_BOOK_PCT = 0.50      # max margin for all agent trades together
MAX_MINE = 6               # separate slots for the user's own trades (agents can't use them up)
LAST_ERR = {"msg": ""}
STALL_BARS = 0             # exit-on-stall handled via momentum flip in track()
_verdicts = {}             # coin -> (ts, verdict)
_last = {"scalp": {}, "hedge": 0.0, "news": 0.0}

ROLES = [
    dict(key="entry",   name="Entry",   he="כניסה",   emoji="🎯", color="#3b82f6"),
    dict(key="scalper", name="Scalper", he="סקאלפר",  emoji="⚡", color="#a855f7"),
    dict(key="hedge",   name="Hedge",   he="גידור",   emoji="🛡️", color="#06b6d4"),
    dict(key="risk",    name="Risk",    he="סיכון",   emoji="📏", color="#f59e0b"),
    dict(key="exit",    name="Exit",    he="יציאה",   emoji="🎁", color="#22c55e"),
    dict(key="news",    name="News",    he="חדשות",   emoji="📰", color="#eab308"),
]


# ---------------- demo portfolio -------------------------------------------
def portfolios():
    return db.q("SELECT * FROM portfolios ORDER BY id")


def pf_row(pf=1):
    r = db.q("SELECT * FROM portfolios WHERE id=?", (int(pf or 1),))
    return r[0] if r else (db.q("SELECT * FROM portfolios WHERE id=1") or [dict(id=1, name="ראשי", style=None, start=100.0, agents=1)])[0]


def pf_style(pf=1):
    return pf_row(pf)["style"] or db.get("style", C.DEFAULT_STYLE)


def start_balance(pf=1):
    return float(pf_row(pf)["start"])


def watchlist():
    return db.get("watchlist") or list(C.WATCHLIST)


def set_watchlist(coins):
    out = []
    for c in coins:
        c = X.norm(str(c))
        if c and c.isalnum() and len(c) <= 15 and c not in out:
            out.append(c)
    if not out:
        return "הרשימה ריקה"
    new = [c for c in out if c not in watchlist()]
    for c in new:                                          # a new coin must have a live price on our exchanges
        if not X.context(c).get("price"):
            return f"לא נמצא מחיר חי ל-{c} — בדוק את השם"
    db.put("watchlist", out[:40])
    return None


def analysts_off():
    return db.get("analysts_off", [])


def account(pf=1):
    closed = db.q("SELECT COALESCE(SUM(pnl),0) s, COUNT(*) n, COALESCE(SUM(pnl>0),0) w FROM positions WHERE status='closed' AND pf=?", (pf,))[0]
    opn = db.q("SELECT * FROM positions WHERE status='open' AND pf=?", (pf,))
    pend = db.q("SELECT * FROM positions WHERE status='pending' AND pf=?", (pf,))
    upnl = sum(t["side"] * t["qty"] * ((t["last_px"] or t["entry"]) - t["entry"]) for t in opn)
    used = sum((t.get("margin") or t["notional"] / LEV) for t in opn + pend)
    bal = start_balance(pf) + (closed["s"] or 0)
    n = closed["n"] or 0
    return dict(pf=pf, start=start_balance(pf), balance=round(bal, 2), equity=round(bal + upnl, 2), upnl=round(upnl, 2),
                free=round(bal - used, 2), used=round(used, 2), open=len(opn), closed=n,
                win=round(100 * closed["w"] / n) if n else None)


def _log(agent, verb, coin, detail="", tag="", pos_id=None):
    db.x("INSERT INTO actions(ts,agent,verb,coin,detail,tag,pos_id) VALUES(?,?,?,?,?,?,?)",
         (time.time(), agent, verb, coin, detail, tag, pos_id))


def _walk(pos, bars, now):
    """Stop-first 1m walk. Returns (reason, px, ts) or None, and the best R reached."""
    side, e, sl, tp = pos["side"], pos["entry"], pos["sl"], pos["tp"]
    risk = abs(e - sl) or 1e-9
    best = pos.get("best_r") or 0.0
    for b in bars:
        t, hi, lo, cl = b[0] / 1000, b[2], b[3], b[4]
        fav = (hi - e) / risk if side > 0 else (e - lo) / risk
        best = max(best, fav)
        hit_sl = lo <= sl if side > 0 else hi >= sl
        hit_tp = hi >= tp if side > 0 else lo <= tp
        if hit_sl and hit_tp:
            return ("sl", sl, t), best                      # stop first if both in one minute
        if hit_sl:
            return ("sl", sl, t), best
        if hit_tp:
            return ("tp", tp, t), best
    if now >= pos["expires"]:
        return ("expired", bars[-1][4] if len(bars) else pos["last_px"] or e, now), best
    return None, best


def open_position(coin, v, opened_by="entry", now=None, pf=1):
    now = now or time.time()
    acc = account(pf)
    mine = opened_by == "you"
    who = ("opened_by='you'" if mine else "COALESCE(opened_by,'')!='you'") + f" AND pf={int(pf)}"
    n = db.q("SELECT COUNT(*) n FROM positions WHERE status IN ('open','pending') AND " + who)[0]["n"]
    if db.q("SELECT id FROM positions WHERE coin=? AND status IN ('open','pending') AND " + who, (coin,)):
        LAST_ERR["msg"] = f"כבר יש פוזיציה פתוחה על {coin} — סגור אותה (✕) קודם"
        return None
    if n >= (MAX_MINE if mine else MAX_OPEN):
        LAST_ERR["msg"] = f"הגעת למקסימום {MAX_MINE} עסקאות פתוחות שלך" if mine else "הסוכנים במקסימום פוזיציות"
        return None
    price, sl, tp, side = v["entry"], v["sl"], v["tp"], v["side"]
    if v.get("amount"):                                    # the user chose how much money to put in
        margin, lev = float(v["amount"]), float(v.get("lev") or LEV)
        if margin > acc["free"] + 1e-6:
            LAST_ERR["msg"] = f"אין מספיק כסף פנוי: ביקשת ${margin:,.2f} ויש פנוי ${max(0, acc['free']):,.2f}"
            return None
        notional = margin * lev
    else:
        risk_usd = max(0.5, acc["equity"] * RISK_PCT)
        qty = risk_usd / (abs(price - sl) or 1e-9)
        # agents get at most 6% of equity per trade and 50% of equity in total — the rest stays free for you
        agent_used = sum((t.get("margin") or t["notional"] / LEV) for t in
                         db.q("SELECT * FROM positions WHERE status='open' AND COALESCE(opened_by,'')!='you' AND pf=?", (pf,)))
        cap = min(acc["equity"] * AGENT_TRADE_PCT, acc["equity"] * AGENT_BOOK_PCT - agent_used, acc["free"])
        notional = min(qty * price, max(0.0, cap) * LEV)
        lev = LEV; margin = notional / LEV
    if notional <= 0.5:
        LAST_ERR["msg"] = "אין מספיק יתרה פנויה בתיק הדמו — סגור עסקה או אפס את התיק"
        return None
    qty = notional / price
    risk_usd = qty * abs(price - sl)
    limit = bool(v.get("limit"))
    fee = 0.0 if limit else notional * (C.FEES["futures"]["taker"] + C.SLIP)
    trail = abs(price - sl) if v.get("trail") else None
    votes = json.dumps({a["name"]: a["bias"] for a in v.get("agents", []) if a.get("veto") is None}, ensure_ascii=False) if v.get("agents") else None
    pid = db.x("""INSERT INTO positions(coin,symbol,side,style,entry,sl,sl0,tp,qty,notional,risk_usd,ts,expires,fees,last_px,
                  last_check,opened_by,margin,lev,status,order_type,trail,orig_qty,placed_ts,coach_at_open,pf,votes)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (coin, v["symbol"], side, v.get("style", "day"), price, sl, sl, tp, qty, notional, risk_usd, now,
                now + (24 * 3600 if limit else v.get("exp_h", 72) * 3600), fee, v.get("mkt") or price, now, opened_by,
                margin, lev, "pending" if limit else "open", "limit" if limit else "market", trail, qty, now, None, int(pf), votes))
    if limit:
        _log(opened_by, "הגדיר לימיט", coin, ("BUY" if side > 0 else "SELL") + f" @ {price:.6g}", "", pid)
    else:
        _log(opened_by, "לחץ BUY" if side > 0 else "לחץ SELL", coin,
             ("לונג" if side > 0 else "שורט") + f" @ {price:.6g}", "", pid)
    return pid


def _manual_levels(coin, style):
    """Live price + stop / target distances for a hand-made trade (same ATR yardstick as the analysts)."""
    st = AG.STYLES.get(style, AG.STYLES["day"])
    price = X.context(coin).get("price")
    if not price:
        return None
    df = X.candles(coin, "4h" if "4h" in st["tfs"] else st["tfs"][-1], 150)
    atr = float(AG.atr(df).iloc[-1]) if df is not None and len(df) > 20 else price * 0.01
    sl_d = max(st["atr"] * atr, 0.004 * price)
    return dict(price=float(price), sl_d=sl_d, tp_d=(st["tp"] + 0.3) * sl_d, st=st)


def size(coin, side=1, risk_pct=1.0, lev=5, pf=1, limit=None):
    """Position-size calculator: how much to put in so that hitting the stop loses exactly risk_pct of equity."""
    lv = _manual_levels(coin, pf_style(pf))
    if not lv:
        return None
    acc = account(pf)
    price = float(limit) if limit else lv["price"]
    sl = price - side * lv["sl_d"]; tp = price + side * lv["tp_d"]
    risk_usd = acc["equity"] * risk_pct / 100
    qty = risk_usd / lv["sl_d"]; notional = qty * price; margin = notional / lev
    capped = margin > acc["free"]
    if capped:
        margin = max(0.0, acc["free"]); notional = margin * lev; qty = notional / price; risk_usd = qty * lv["sl_d"]
    liq = price * (1 - side * 0.9 / lev)
    return dict(coin=coin, side=side, price=price, sl=sl, tp=tp, sl_pct=round(100 * lv["sl_d"] / price, 2),
                rr=round(lv["tp_d"] / lv["sl_d"], 2), risk_pct=risk_pct, risk_usd=round(risk_usd, 2),
                gain_usd=round(qty * lv["tp_d"], 2), qty=qty, notional=round(notional, 2), margin=round(margin, 2),
                lev=lev, liq=liq, liq_before_stop=bool(side > 0 and liq >= sl or side < 0 and liq <= sl),
                equity=acc["equity"], free=acc["free"], capped=capped)


def manual_open(coin, side, style=None, now=None, amount=None, lev=None, limit=None, trail=False, pf=1, risk=None):
    """Open a demo trade by hand (the BUY/SELL button on a chart). SL/TP from current ATR.
    risk = % of equity to lose at the stop (the size calculator); otherwise `amount` dollars of margin."""
    style = style or pf_style(pf)
    lv = _manual_levels(coin, style)
    if not lv:
        LAST_ERR["msg"] = "אין מחיר חי למטבע הזה כרגע"
        return None
    st, price, sl_d, tp_d = lv["st"], lv["price"], lv["sl_d"], lv["tp_d"]
    if risk:
        z = size(coin, side, risk, lev or LEV, pf, limit)
        if not z or z["margin"] < 0.5:
            LAST_ERR["msg"] = "אין מספיק כסף פנוי לגודל הזה"
            return None
        amount = z["margin"]
    mkt = float(price)
    if limit:                                              # limit order: levels are measured from the limit price
        if side > 0 and limit >= price or side < 0 and limit <= price:
            LAST_ERR["msg"] = "מחיר לימיט ל-BUY חייב להיות מתחת למחיר הנוכחי, ול-SELL מעליו (אחרת זו פקודת שוק)"
            return None
        price = float(limit)
    v = dict(symbol=coin + "USDT", side=side, entry=float(price), sl=float(price - side * sl_d),
             tp=float(price + side * tp_d), rr=round(tp_d / sl_d, 2), style=style, exp_h=st["exp_h"],
             amount=amount, lev=lev, limit=bool(limit), trail=trail, mkt=mkt)
    return open_position(coin, v, "you", now, pf)


def close_position(pos, px, reason, now):
    f = C.FEES["futures"]
    fee_out = pos["qty"] * px * (f["maker"] if reason == "tp" else f["taker"] + C.SLIP)
    fund = pos["notional"] * C.FUNDING_8H * max(0.0, now - pos["ts"]) / 3600 / 8
    fees = (pos["fees"] or 0) + fee_out + fund
    pnl = pos["side"] * pos["qty"] * (px - pos["entry"]) - fees
    db.x("UPDATE positions SET status='closed', exit_px=?, exit_ts=?, exit_reason=?, fees=?, pnl=?, last_px=? WHERE id=?",
         (px, now, reason, fees, pnl, px, pos["id"]))
    tag = {"tp": "TP", "sl": "SL", "stall": "", "expired": ""}.get(reason, "")
    detail = {"tp": "לקח רווח", "sl": "נעצר", "stall": "המומנטום נעצר", "expired": "פג תוקף", "manual": "נסגר ידנית", "partial": "סגירה חלקית"}.get(reason, reason)
    _log("exit", "סגר", pos["coin"], detail + f" · {'+' if pnl>=0 else ''}{pnl:.2f}$", tag, pos["id"])
    if (pos.get("opened_by") or "").startswith("you"):
        try:
            from . import review as RV
            RV.journal_and_store(pos["id"])
        except Exception:
            pass
    return pnl


def partial_close(pid, frac=0.5, now=None):
    """Close part of an open trade at the last price: a closed slice is booked, the rest stays open."""
    now = now or time.time()
    rows = db.q("SELECT * FROM positions WHERE id=? AND status='open'", (pid,))
    if not rows:
        return "העסקה לא פתוחה"
    p = rows[0]; frac = max(0.05, min(0.95, float(frac)))
    px = p["last_px"] or p["entry"]
    part = dict(p)
    for k in ("qty", "notional", "risk_usd", "fees", "margin"):
        part[k] = (p.get(k) or 0) * frac
    cols = [k for k in p.keys() if k != "id"]
    part_id = db.x(f"INSERT INTO positions({','.join(cols)}) VALUES({','.join('?' * len(cols))})", [part[k] for k in cols])
    keep = 1 - frac
    db.x("UPDATE positions SET qty=qty*?, notional=notional*?, risk_usd=risk_usd*?, fees=fees*?, margin=margin*? WHERE id=?",
         (keep, keep, keep, keep, keep, pid))
    part["id"] = part_id
    part["opened_by"] = "you-part" if p.get("opened_by") == "you" else p.get("opened_by")
    db.x("UPDATE positions SET opened_by=? WHERE id=?", (part["opened_by"], part_id))
    pnl = close_position(part, px, "partial", now)
    return None


def cancel_order(pid):
    rows = db.q("SELECT * FROM positions WHERE id=? AND status='pending'", (pid,))
    if not rows:
        return "אין פקודה ממתינה כזו"
    db.x("UPDATE positions SET status='cancelled', exit_ts=?, exit_reason='cancelled', pnl=0 WHERE id=?", (time.time(), pid))
    _log("you", "ביטל לימיט", rows[0]["coin"], "", "", pid)
    return None


# ---------------- price alerts ----------------------------------------------
def add_alert(coin, price, note=""):
    ctx = X.context(coin); now_px = ctx.get("price")
    if not now_px:
        return None, "אין מחיר חי למטבע"
    d = 1 if price > now_px else -1
    aid = db.x("INSERT INTO alerts(coin,price,dir,note,ts) VALUES(?,?,?,?,?)", (coin, float(price), d, note[:80], time.time()))
    return aid, None


def _check_alerts(now):
    for a in db.q("SELECT * FROM alerts WHERE status='active'"):
        try:
            bars = X.minute_bars(a["coin"], (max(a["ts"], now - 600) - 60) * 1000)
            if bars is None or not len(bars):
                continue
            hit = (bars[:, 2].max() >= a["price"]) if a["dir"] > 0 else (bars[:, 3].min() <= a["price"])
            if hit:
                db.x("UPDATE alerts SET status='hit', hit_ts=? WHERE id=?", (now, a["id"]))
                _log("alert", "התראת מחיר", a["coin"], f"{'עלה מעל' if a['dir'] > 0 else 'ירד מתחת'} {a['price']:.6g}", "", None)
        except Exception:
            pass


def _fill_pending(now):
    for o in db.q("SELECT * FROM positions WHERE status='pending'"):
        try:
            if now >= o["expires"]:
                db.x("UPDATE positions SET status='cancelled', exit_ts=?, exit_reason='expired', pnl=0 WHERE id=?", (now, o["id"]))
                _log("you", "לימיט פג", o["coin"], "", "", o["id"])
                continue
            bars = X.minute_bars(o["coin"], ((o["last_check"] or o["ts"]) - 60) * 1000)
            if bars is None or not len(bars):
                continue
            hit = [b for b in bars if (b[3] <= o["entry"] if o["side"] > 0 else b[2] >= o["entry"])]
            db.x("UPDATE positions SET last_px=?, last_check=? WHERE id=?", (float(bars[-1][4]), now, o["id"]))
            if hit:
                t = hit[0][0] / 1000
                fee = o["notional"] * C.FEES["futures"]["maker"]
                db.x("UPDATE positions SET status='open', ts=?, last_check=?, fees=?, expires=? WHERE id=?",
                     (t, t, fee, t + 72 * 3600, o["id"]))
                _log("you", "לימיט מולא", o["coin"], ("BUY" if o["side"] > 0 else "SELL") + f" @ {o['entry']:.6g}", "", o["id"])
                try:
                    from . import review as RV
                    db.x("UPDATE positions SET review_ts=0 WHERE id=?", (o["id"],))
                except Exception:
                    pass
        except Exception:
            pass


def _trail(pos, bars):
    """Trailing stop: keep the stop `trail` away from the best price since entry; it only ever tightens."""
    if not pos.get("trail"):
        return pos
    side, d = pos["side"], pos["trail"]
    best = float(bars[:, 2].max()) if side > 0 else float(bars[:, 3].min())
    new = best - side * d
    if side > 0 and new > pos["sl"] + 1e-12 or side < 0 and new < pos["sl"] - 1e-12:
        db.x("UPDATE positions SET sl=? WHERE id=?", (new, pos["id"]))
        if abs(new - pos["sl"]) > d * 0.25:
            _log("risk", "סטופ נגרר", pos["coin"], f"{pos['sl']:.6g} → {new:.6g}", "", pos["id"])
        pos = dict(pos, sl=new)
    return pos


def track(now=None):
    now = now or time.time()
    _fill_pending(now)
    _check_alerts(now)
    try:
        db.backup()
    except Exception:
        pass
    for pos in db.q("SELECT * FROM positions WHERE status='open'"):
        try:
            bars = X.minute_bars(pos["coin"], ((pos["last_check"] or pos["ts"]) - 120) * 1000)
            if bars is None or not len(bars):
                continue
            pos = _trail(pos, bars)
            res, best = _walk(pos, bars, now)
            last = float(bars[-1][4])
            db.x("UPDATE positions SET last_px=?, last_check=?, best_r=? WHERE id=?", (last, now, best, pos["id"]))
            # Risk: trail the stop to break-even once the trade is +1R in profit
            if not pos["be"] and not pos.get("trail") and best >= 1.0 and res is None:
                db.x("UPDATE positions SET sl=?, be=1 WHERE id=?", (pos["entry"], pos["id"]))
                _log("risk", "גרר סטופ לכניסה", pos["coin"], "הגן על הרווח", "", pos["id"])
            if res:
                close_position(dict(pos, last_px=last), res[1], res[0], res[2])
        except Exception:
            pass


def _coach():
    """The trade coach re-checks each of your open trades every 5 minutes."""
    from . import review as RV
    for pid in RV.due(300)[:3]:
        try:
            RV.review_and_store(pid)
        except Exception:
            pass


def adjust(pid, sl=None, tp=None):
    rows = db.q("SELECT * FROM positions WHERE id=? AND status IN ('open','pending')", (pid,))
    if not rows:
        return "העסקה לא פתוחה"
    p = rows[0]; side = p["side"]
    px = p["entry"] if p["status"] == "pending" else (p["last_px"] or p["entry"])
    if sl is not None and not (side > 0 and sl < px or side < 0 and sl > px):
        return "הסטופ חייב להיות " + ("מתחת" if side > 0 else "מעל") + " למחיר הנוכחי"
    if tp is not None and not (side > 0 and tp > px or side < 0 and tp < px):
        return "היעד חייב להיות " + ("מעל" if side > 0 else "מתחת") + " למחיר הנוכחי"
    if sl is not None:
        if p.get("opened_by") == "you" and abs(sl - p["entry"]) > abs(p["sl"] - p["entry"]) * 1.001:
            db.x("UPDATE positions SET stop_moves=COALESCE(stop_moves,0)+1 WHERE id=?", (pid,))   # widened the risk
        db.x("UPDATE positions SET sl=?, be=? WHERE id=?", (sl, int(abs(sl - p["entry"]) < 1e-12), pid))
        if p.get("trail"):
            db.x("UPDATE positions SET trail=? WHERE id=?", (abs(px - sl), pid))
    if tp is not None:
        db.x("UPDATE positions SET tp=? WHERE id=?", (tp, pid))
    _log("you", "עדכן עסקה", p["coin"], " · ".join(x for x in (f"SL {sl:.6g}" if sl else "", f"TP {tp:.6g}" if tp else "") if x), "", pid)
    db.x("UPDATE positions SET review_ts=0 WHERE id=?", (pid,))   # coach re-checks on the next tick
    return None


def _verdict(coin, style):
    hit = _verdicts.get((coin, style))
    if hit and time.time() - hit[0] < 30:
        return hit[1]
    try:
        v = AG.analyze(coin, style, off=analysts_off(), weights=analyst_weights())
    except Exception as e:
        v = dict(error=str(e))
    _verdicts[(coin, style)] = (time.time(), v)
    return v


def tick(style=None, now=None):
    """One step of the room: refresh verdicts, let the agents act, track open trades."""
    _coach()
    if not db.get("running", False):
        track(now)
        return
    now = now or time.time()
    # the main book trades every tick; the strategy books take turns (one per tick) to keep the server light
    books = [p for p in portfolios() if p["agents"] and p["id"] not in (5, 6, 7, 8, 9, 10)]   # 5 = scanner.py, 6-10 = league.py
    others = [p for p in books if p["id"] != 1]
    _last["rr"] = (_last.get("rr", -1) + 1) % max(1, len(others))
    turn = [p for p in books if p["id"] == 1] + (others[_last["rr"]:_last["rr"] + 1] if others else [])
    for book in turn:
        _agents_trade(book["id"], style if book["id"] == 1 and style else pf_style(book["id"]), now)
    try:
        from . import league
        league.trade(now)                                                  # each trading agent's own book
    except Exception as e:
        _last["league_err"] = str(e)[:200]
    track(now)


def _agents_trade(pf, style, now):
    from . import league                              # v20: same entry rules as the 🎯 entry book (deep-test winner)
    for coin in watchlist():
        v = _verdict(coin, style)
        if v.get("error") or v.get("action") != "trade":
            continue
        has = db.q("SELECT id FROM positions WHERE coin=? AND status='open' AND COALESCE(opened_by,'')!='you' AND pf=?", (coin, pf))
        if not has:
            if league.team_ok(v):
                open_position(coin, v, "entry", now, pf)
        elif pf != 1:
            continue
        else:
            # Scalper: strong fresh momentum on an existing winner -> note a stack (throttled, cosmetic)
            mom = next((a for a in v["agents"] if a["name"] == "מומנטום"), None)
            if mom and mom["conf"] >= 80 and mom["bias"] == v["side"] and now - _last["scalp"].get(coin, 0) > 600:
                _last["scalp"][coin] = now
                _log("scalper", "לחץ BUY" if v["side"] > 0 else "לחץ SELL", coin, "מגדיל חשיפה — מומנטום חזק")


def _spark(coin, style):
    tf = AG.STYLES.get(style, AG.STYLES["day"])["tfs"][0]
    df = X.candles(coin, tf, 80)
    if df is None:
        return []
    vol = df["volume"] if "volume" in df else df.close * 0
    return [[int(i.value // 1_000_000_000), float(o), float(h), float(l), float(c), float(vv or 0)]
            for i, o, h, l, c, vv in zip(df.index[-60:], df.open[-60:], df.high[-60:], df.low[-60:], df.close[-60:], vol[-60:])]


def _coin_card(coin, style, pf=1):
    hit = _verdicts.get((coin, style))              # the tick loop keeps these fresh; don't re-run 9 agents per poll
    v = hit[1] if hit else _verdict(coin, style); ctx = v.get("ctx") or X.context(coin)
    pos = db.q("SELECT * FROM positions WHERE coin=? AND status='open' AND pf=? ORDER BY (opened_by='you') DESC, id", (coin, pf))
    pos = pos[0] if pos else None
    long_n = sum(1 for a in v.get("agents", []) if a.get("bias", 0) > 0)
    short_n = sum(1 for a in v.get("agents", []) if a.get("bias", 0) < 0)
    return dict(coin=coin, symbol=coin + "USDT", price=ctx.get("price"), chg24=ctx.get("chg24"),
                source=ctx.get("source"), candles=_spark(coin, style),
                action=v.get("action"), side=v.get("side"), entry=v.get("entry"), sl=v.get("sl"),
                tp=v.get("tp"), rr=v.get("rr"), strength=v.get("strength"), score=v.get("score"),
                longs=long_n, shorts=short_n,
                position=None if not pos else dict(side=pos["side"], entry=pos["entry"], sl=pos["sl"], tp=pos["tp"],
                                                   be=pos["be"], last=pos["last_px"], best_r=round(pos["best_r"] or 0, 2),
                                                   upnl=round(pos["side"] * pos["qty"] * ((pos["last_px"] or pos["entry"]) - pos["entry"]), 2)))


def _agent_statuses(cards, fg, pf=1):
    opn = db.q("SELECT * FROM positions WHERE status='open' AND pf=?", (pf,))
    net = sum(p["side"] for p in opn)
    best = max(cards, key=lambda c: (c.get("strength") or 0) if c.get("action") == "trade" else -1, default=None)
    winner = next((c for c in cards if c.get("position")), None)
    def st(key):
        if key == "entry":
            if best and best.get("action") == "trade":
                return dict(status=f"{'לונג' if best['side']>0 else 'שורט'} · {best['coin']}", en=f"{'BUY' if best['side']>0 else 'SELL'} · {best['coin']}", live=True)
            return dict(status="סורק כניסות", en="scanning entries", live=False)
        if key == "scalper":
            hot = [c for c in cards if (c.get("strength") or 0) >= 40 and c.get("action") == "trade"]
            return dict(status=f"עוקב {len(hot)} מומנטום" if hot else "ממתין לפריצה", en=(f"stacking {hot[0]['coin']}" if hot else "waiting for breakout"), live=bool(hot))
        if key == "hedge":
            return dict(status=("חשיפה מאוזנת" if abs(net) <= 1 else f"נטו {'לונג' if net>0 else 'שורט'} ×{abs(net)}"), en=("book balanced" if abs(net) <= 1 else f"net {'long' if net>0 else 'short'} x{abs(net)} · hedging"), live=abs(net) > 1)
        if key == "risk":
            armed = len(opn)
            be = sum(1 for p in opn if p["be"])
            return dict(status=f"{armed} סטופים דרוכים" + (f" · {be} בכניסה" if be else ""), en=(f"{armed} stops armed" + (f" · {be} at entry" if be else "")) if armed else "no stops armed", live=armed > 0)
        if key == "exit":
            return dict(status=(f"מחזיק {winner['coin']} +{winner['position']['best_r']}R" if winner else "אין פוזיציות פתוחות"), en=(f"holding {winner['coin']} +{winner['position']['best_r']}R" if winner else "no open positions"), live=bool(winner))
        if key == "news":
            v = (fg or {}).get("value")
            llm = NEWS.sentiment(dict(fng=v, moves=[(c["coin"], c.get("chg24")) for c in cards]))
            if llm and llm.get("say"):
                arrow = "▲" if llm.get("bias", 0) > 0 else "▼" if llm.get("bias", 0) < 0 else "•"
                return dict(status=f"{arrow} {llm['say'][:42]}", en=("tape bullish" if llm.get("bias", 0) > 0 else "tape bearish" if llm.get("bias", 0) < 0 else "tape quiet") + " · AI", say=llm["say"], live=True)
            mood = "פחד" if v is not None and v < 45 else "חמדנות" if v is not None and v > 55 else "מאוזן"
            return dict(status=(f"פחד/חמדנות {v} · {mood}" if v is not None else "סורק חדשות"), en=(f"fear&greed {v} · tape " + ("fearful" if v < 45 else "greedy" if v > 55 else "quiet") if v is not None else "scanning news"), live=v is not None)
        return dict(status="", live=False)
    out = []
    for r in ROLES:
        s = st(r["key"]); out.append(dict(**r, **s))
    return out


def snapshot(style=None, pf=1):
    pf = int(pf or 1)
    style = pf_style(pf) if pf != 1 else (style or db.get("style", C.DEFAULT_STYLE))
    fg = X.fear_greed()
    wl = watchlist()
    extra = [r["coin"] for r in db.q("SELECT DISTINCT coin FROM positions WHERE status IN ('open','pending') AND pf=?", (pf,)) if r["coin"] not in wl]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as ex:          # 18+ coins: fetch them side by side, not one by one
        cards = list(ex.map(lambda c: _coin_card(c, style, pf), wl + extra))
    acts = db.q("""SELECT a.*, p.opened_by owner FROM actions a LEFT JOIN positions p ON p.id=a.pos_id
                   ORDER BY a.id DESC LIMIT 40""")
    return dict(running=db.get("running", False), style=style, watchlist=wl, pf=pf, portfolios=portfolios_summary(),
                account=account(pf), fng=fg, agents=_agent_statuses(cards, fg, pf), coins=cards,
                actions=[dict(id=a["id"], ts=a["ts"], agent=a["agent"], verb=a["verb"], coin=a["coin"],
                              detail=a["detail"], tag=a["tag"], mine=(a.get("owner") or "").startswith("you") or a["agent"] in ("you", "alert", "coach")) for a in acts],
                positions=_positions(pf), history=_history(pf), totals=_totals(pf), pending=_pending(pf), alerts=_alerts(),
                llm=(os.environ.get("CP_LLM_MODEL", "gpt-4o-mini") if NEWS.enabled() else None))


def _positions(pf=1):
    out = []
    for p in db.q("SELECT * FROM positions WHERE status='open' AND pf=? ORDER BY id", (pf,)):
        last = p["last_px"] or p["entry"]
        out.append(dict(id=p["id"], coin=p["coin"], symbol=p["symbol"], side=p["side"], qty=p["qty"],
                        notional=round(p["notional"], 2), entry=p["entry"], tp=p["tp"], sl=p["sl"], be=p["be"],
                        last=last, upnl=round(p["side"] * p["qty"] * (last - p["entry"]), 2),
                        fees=round(p["fees"] or 0, 4), agent=p["opened_by"] or "entry", ts=p["ts"],
                        margin=round(p.get("margin") or p["notional"] / LEV, 2), lev=p.get("lev") or LEV,
                        review=json.loads(p["review"]) if p.get("review") else None, trail=p.get("trail"),
                        order=p.get("order_type") or "market"))
    return out


def _pending(pf=1):
    return [dict(id=p["id"], coin=p["coin"], side=p["side"], price=p["entry"], sl=p["sl"], tp=p["tp"], qty=p["qty"],
                 margin=round(p.get("margin") or 0, 2), lev=p.get("lev"), ts=p["ts"], expires=p["expires"],
                 last=p["last_px"], trail=p.get("trail"))
            for p in db.q("SELECT * FROM positions WHERE status='pending' AND pf=? ORDER BY id", (pf,))]


def _alerts():
    return [dict(id=a["id"], coin=a["coin"], price=a["price"], dir=a["dir"], note=a["note"], status=a["status"],
                 ts=a["ts"], hit_ts=a["hit_ts"])
            for a in db.q("SELECT * FROM alerts WHERE status='active' OR hit_ts>? ORDER BY id DESC LIMIT 40", (time.time() - 86400,))]


def _history(pf=1, n=60):
    return [dict(id=p["id"], coin=p["coin"], side=p["side"], qty=p["qty"], entry=p["entry"], exit=p["exit_px"],
                 pnl=round(p["pnl"] or 0, 2), fees=round(p["fees"] or 0, 4), reason=p["exit_reason"],
                 ts=p["ts"], exit_ts=p["exit_ts"], agent=p["opened_by"] or "entry", margin=p.get("margin"), lev=p.get("lev"),
                 journal=json.loads(p["journal"]) if p.get("journal") else None)
            for p in db.q("SELECT * FROM positions WHERE status='closed' AND pf=? ORDER BY exit_ts DESC LIMIT ?", (pf, n))]


def _totals(pf=1):
    r = db.q("SELECT COUNT(*) n, COALESCE(SUM(pnl),0) pnl, COALESCE(SUM(fees),0) fees FROM positions WHERE status='closed' AND pf=?", (pf,))[0]
    o = db.q("SELECT COUNT(*) n, COALESCE(SUM(fees),0) fees FROM positions WHERE status='open' AND pf=?", (pf,))[0]
    return dict(trades=(r["n"] or 0) + (o["n"] or 0), realized=round(r["pnl"] or 0, 2),
                fees=round((r["fees"] or 0) + (o["fees"] or 0), 2))


def set_running(on):
    db.put("running", bool(on))
    _log("entry", "התחיל" if on else "עצר", "", "החדר פעיל" if on else "החדר בהשהיה")


def set_style(style):
    if style in AG.STYLES:
        db.put("style", style); _verdicts.clear()


def reset(balance=100.0):
    try:                                                   # keep a copy of the old book before wiping it
        db.backup_now("before-reset")
    except Exception:
        pass
    db.x("DELETE FROM positions"); db.x("DELETE FROM actions"); db.x("DELETE FROM alerts")
    db.x("UPDATE portfolios SET start=?, created=?", (float(balance), time.time()))
    db.put("start_balance", float(balance)); _verdicts.clear()



# ---------------- performance ----------------------------------------------
def _grp(rows):
    n = len(rows); wins = [r for r in rows if (r["pnl"] or 0) > 0]
    pnl = sum(r["pnl"] or 0 for r in rows)
    eq = peak = dd = 0.0
    for r in rows:
        eq += r["pnl"] or 0; peak = max(peak, eq); dd = max(dd, peak - eq)
    rs = []
    for r in rows:
        d = abs(r["entry"] - (r["sl0"] or r["sl"]))
        if d and r.get("exit_px"):
            rs.append(r["side"] * (r["exit_px"] - r["entry"]) / d)
    gw = sum(r["pnl"] for r in wins); gl = -sum(r["pnl"] or 0 for r in rows if (r["pnl"] or 0) < 0)
    return dict(n=n, wins=len(wins), win=round(100 * len(wins) / n, 1) if n else 0, pnl=round(pnl, 2),
                avg_r=round(sum(rs) / len(rs), 2) if rs else 0, max_dd=round(dd, 2),
                pf=round(gw / gl, 2) if gl else None,
                best=round(max((r["pnl"] or 0) for r in rows), 2) if n else 0,
                worst=round(min((r["pnl"] or 0) for r in rows), 2) if n else 0)


def stats(pf=1):
    rows = db.q("SELECT * FROM positions WHERE status='closed' AND pf=? ORDER BY exit_ts", (pf,))
    start = start_balance(pf)
    curve, eq, peak, dd_pct = [], float(start), float(start), 0.0
    for r in rows:
        eq += r["pnl"] or 0; peak = max(peak, eq); dd_pct = max(dd_pct, (peak - eq) / peak * 100 if peak else 0)
        curve.append([r["exit_ts"], round(eq, 2)])
    def owner(r):
        o = r.get("opened_by") or "entry"
        return "you" if o.startswith("you") else "agents"
    by_owner, by_coin, by_agent = {}, {}, {}
    for r in rows:
        by_owner.setdefault(owner(r), []).append(r)
        by_coin.setdefault(r["coin"], []).append(r)
        if owner(r) != "you":
            by_agent.setdefault(r.get("opened_by") or "entry", []).append(r)
    allg = _grp(rows); allg["max_dd_pct"] = round(dd_pct, 1)
    return dict(start=start, all=allg, curve=curve,
                owners={k: _grp(v) for k, v in by_owner.items()},
                agents={k: _grp(v) for k, v in by_agent.items()},
                coins=sorted(({"coin": k, **_grp(v)} for k, v in by_coin.items()), key=lambda x: -x["pnl"]))



# ---------------- portfolios side by side -------------------------------------
def portfolios_summary():
    out = []
    for p in portfolios():
        a = account(p["id"]); g = _grp(db.q("SELECT * FROM positions WHERE status='closed' AND pf=? ORDER BY exit_ts", (p["id"],)))
        out.append(dict(id=p["id"], name=p["name"], style=p["style"] or db.get("style", C.DEFAULT_STYLE), fixed=bool(p["style"]),
                        agents=bool(p["agents"]), start=a["start"], equity=a["equity"], balance=a["balance"], upnl=a["upnl"],
                        ret=round(100 * (a["equity"] / a["start"] - 1), 2) if a["start"] else 0, open=a["open"],
                        n=g["n"], win=g["win"], pnl=g["pnl"], max_dd=g["max_dd"], pf_ratio=g["pf"]))
    return out


def set_pf_agents(pf, on):
    db.x("UPDATE portfolios SET agents=? WHERE id=?", (1 if on else 0, int(pf)))


# ---------------- analysts leaderboard ----------------------------------------
def analysts_board(pf=None, weights=True):
    """Who was right? For every closed agent trade we stored each analyst's vote at entry.
    An analyst is 'right' when it voted with the trade and the trade won, or against it and the trade lost."""
    sql = "SELECT side, pnl, votes FROM positions WHERE status='closed' AND votes IS NOT NULL"
    rows = db.q(sql + (" AND pf=?" if pf else ""), (pf,) if pf else ())
    names = ["רוכב המגמה", "מבנה שוק SMC", "מומנטום", "זרימת פקודות", "מיצוב ההמון", "חזרה לממוצע", "סנטימנט", "רמות מחיר", "חדשות AI"]
    board = {n: dict(name=n, votes=0, right=0, with_n=0, with_win=0, pnl=0.0) for n in names}
    for r in rows:
        try:
            vs = json.loads(r["votes"])
        except Exception:
            continue
        pnl = r["pnl"] or 0
        for n, b in vs.items():
            if not b:
                continue
            a = board.setdefault(n, dict(name=n, votes=0, right=0, with_n=0, with_win=0, pnl=0.0))
            a["votes"] += 1
            agree = b == r["side"]
            a["right"] += (agree and pnl > 0) or (not agree and pnl <= 0)
            a["pnl"] += pnl if agree else -pnl              # P&L if you had followed this analyst alone
            if agree:
                a["with_n"] += 1; a["with_win"] += pnl > 0
    off = analysts_off()
    out = []
    for a in board.values():
        a["acc"] = round(100 * a["right"] / a["votes"], 1) if a["votes"] else None
        a["pnl"] = round(a["pnl"], 2); a["off"] = a["name"] in off
        out.append(a)
    out.sort(key=lambda a: (a["acc"] is None, -(a["acc"] or 0)))
    if weights:
        W = analyst_weights()
        for a in out:
            a["w"] = W.get(a["name"], 1.0)
    return dict(board=out, trades=len(rows), off=off, auto=db.get("analysts_auto", True), min_votes=MIN_VOTES)


_W = {"t": 0, "w": {}}
MIN_VOTES = 8          # an analyst needs this many scored votes before its weight moves away from 1.0


def analyst_weights(force=False):
    """Automatic weights from the leaderboard: accuracy 50% -> 1.0, 75% -> 1.5, 30% -> 0.6 (clamped 0.4-1.6).
    Too few votes = neutral 1.0. Switched off with the 'auto' toggle = all 1.0."""
    if not force and time.time() - _W["t"] < 120:
        return _W["w"]
    w = {}
    if db.get("analysts_auto", True):
        for a in analysts_board(None, weights=False)["board"]:
            if a["votes"] >= MIN_VOTES and a["acc"] is not None:
                w[a["name"]] = round(max(0.4, min(1.6, 1 + (a["acc"] - 50) / 50)), 2)
    _W.update(t=time.time(), w=w)
    return w


def set_analysts_auto(on):
    db.put("analysts_auto", bool(on)); _verdicts.clear(); analyst_weights(force=True)


def toggle_analyst(name, on):
    off = [n for n in analysts_off() if n != name]
    if not on:
        off.append(name)
    if len(off) > 6:
        return "חייבים להשאיר לפחות 3 אנליסטים פעילים"
    db.put("analysts_off", off); _verdicts.clear()
    _log("entry", "עדכן אנליסטים", "", ("כיבה " if not on else "הפעיל ") + name)
    return None


# ---------------- daily summary -------------------------------------------------
def daily(pf=1, day=None):
    """Yesterday (Israel time) in one card: P&L, trades, best / worst, what the coach suggests."""
    from datetime import datetime, timedelta
    try:
        from zoneinfo import ZoneInfo
        tz = ZoneInfo("Asia/Jerusalem")
    except Exception:
        tz = None
    now = datetime.now(tz)
    d = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=tz) if day else (now - timedelta(days=1))
    a = d.replace(hour=0, minute=0, second=0, microsecond=0); b = a + timedelta(days=1)
    rows = db.q("SELECT * FROM positions WHERE status='closed' AND pf=? AND exit_ts>=? AND exit_ts<? ORDER BY exit_ts",
                (pf, a.timestamp(), b.timestamp()))
    opened = db.q("SELECT COUNT(*) n FROM positions WHERE pf=? AND ts>=? AND ts<?", (pf, a.timestamp(), b.timestamp()))[0]["n"]
    g = _grp(rows)
    you = [r for r in rows if (r.get("opened_by") or "").startswith("you")]; ag = [r for r in rows if r not in you]
    best = max(rows, key=lambda r: r["pnl"] or 0) if rows else None
    worst = min(rows, key=lambda r: r["pnl"] or 0) if rows else None
    acc = account(pf)
    eq_before = acc["balance"] - sum(r["pnl"] or 0 for r in db.q("SELECT pnl FROM positions WHERE status='closed' AND pf=? AND exit_ts>=?", (pf, a.timestamp())))
    tips = []
    if g["n"]:
        if g["win"] < 40:
            tips.append("אחוז הצלחה נמוך אתמול — שקול לחכות להסכמה חזקה יותר של הסוכנים לפני כניסה")
        if you and sum(r["pnl"] or 0 for r in you) < 0:
            bad = [json.loads(r["journal"]) for r in you if r.get("journal")]
            tags = {}
            for j in bad:
                for t in j.get("tags", []):
                    if t != "followed_plan":
                        tags[t] = tags.get(t, 0) + 1
            if tags:
                from . import review as RV
                t = max(tags, key=tags.get)
                tips.append(f"הטעות שחזרה אצלך: {RV.TAGS.get(t, t)} (×{tags[t]})")
        if g["pnl"] > 0:
            tips.append("יום ירוק — אל תגדיל סיכון רק בגלל רווח, תמשיך באותו גודל")
    else:
        tips.append("לא נסגרו עסקאות אתמול")
    if acc["open"]:
        tips.append(f"יש {acc['open']} עסקאות פתוחות עכשיו ({'+' if acc['upnl'] >= 0 else ''}{acc['upnl']:.2f}$ לא ממומש)")
    from . import review as RV
    disc = RV.discipline(pf)
    yd = [RV.trade_score(json.loads(r["journal"])["tags"]) for r in you if r.get("journal")]
    pick = lambda r: dict(coin=r["coin"], side=r["side"], pnl=round(r["pnl"] or 0, 2), agent=r.get("opened_by") or "entry") if r else None
    return dict(day=a.strftime("%Y-%m-%d"), pf=pf, pnl=g["pnl"], n=g["n"], win=g["win"], opened=opened,
                you=dict(n=len(you), pnl=round(sum(r["pnl"] or 0 for r in you), 2)),
                agents=dict(n=len(ag), pnl=round(sum(r["pnl"] or 0 for r in ag), 2)),
                best=pick(best), worst=pick(worst), equity=acc["equity"],
                discipline=dict(score=disc["score"], grade=disc["grade"], yesterday=round(sum(yd) / len(yd)) if yd else None),
                change_pct=round(100 * g["pnl"] / eq_before, 2) if eq_before else 0, tips=tips)
