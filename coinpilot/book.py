"""The demo trading book: one account, live prices, real fees. The agent (pilot.py) opens trades here,
track() manages them every tick — stop first, then target, then expiry; stop to break-even at +1R."""
import time
from . import config as C, data as X, store as db

RISK_PCT = 0.02            # risk per trade (fraction of equity) — the agent can hold many trades at once
LEV = 5
TRADE_PCT = 0.06           # max margin per trade (of equity)
BOOK_PCT = 0.60            # max margin for all trades together
MAX_OPEN = 20              # deep test: a lower cap cuts the profit more than the risk


def start_balance():
    return float(db.get("start_balance", 1000.0))


def account():
    closed = db.q("SELECT COALESCE(SUM(pnl),0) s, COUNT(*) n, COALESCE(SUM(pnl>0),0) w FROM positions WHERE status='closed'")[0]
    opn = db.q("SELECT * FROM positions WHERE status='open'")
    upnl = sum(t["side"] * t["qty"] * ((t["last_px"] or t["entry"]) - t["entry"]) for t in opn)
    used = sum((t.get("margin") or t["notional"] / LEV) for t in opn)
    bal = start_balance() + (closed["s"] or 0); n = closed["n"] or 0
    return dict(start=start_balance(), balance=round(bal, 2), equity=round(bal + upnl, 2), upnl=round(upnl, 2),
                free=round(bal - used, 2), used=round(used, 2), open=len(opn), closed=n,
                win=round(100 * closed["w"] / n) if n else None, pnl=round(bal + upnl - start_balance(), 2))


def log(kind, coin, text, pos_id=None):
    db.x("INSERT INTO actions(ts,agent,verb,coin,detail,tag,pos_id) VALUES(?,?,?,?,?,?,?)",
         (time.time(), kind, "", coin, text, "", pos_id))


def open_position(coin, v, advisor, why, now=None):
    now = now or time.time(); acc = account()
    if acc["open"] >= MAX_OPEN:
        return None
    price, sl, tp, side = v["entry"], v["sl"], v["tp"], v["side"]
    risk_usd = v.get("risk_usd") or max(0.5, acc["equity"] * RISK_PCT)
    qty = risk_usd / (abs(price - sl) or 1e-9)
    cap = min(acc["equity"] * TRADE_PCT, acc["equity"] * BOOK_PCT - acc["used"], acc["free"])
    notional = min(qty * price, max(0.0, cap) * LEV)
    if notional <= 1:
        return None
    qty = notional / price; margin = notional / LEV
    fee = notional * (C.FEES["futures"]["taker"] + C.SLIP)
    pid = db.x("""INSERT INTO positions(coin,symbol,side,style,entry,sl,sl0,tp,qty,notional,risk_usd,ts,expires,fees,last_px,
                  last_check,opened_by,margin,lev,status,order_type,pf,note) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (coin, coin + "USDT", side, advisor, price, sl, sl, tp, qty, notional, qty * abs(price - sl), now,
                now + v.get("exp_h", 72) * 3600, fee, price, now, advisor, margin, LEV, "open", "market", 1, why))
    log("open", coin, why, pid)
    return pid


def close_position(pos, px, reason, now):
    f = C.FEES["futures"]
    fee_out = pos["qty"] * px * (f["maker"] if reason == "tp" else f["taker"] + C.SLIP)
    fund = pos["notional"] * C.FUNDING_8H * max(0.0, now - pos["ts"]) / 3600 / 8
    fees = (pos["fees"] or 0) + fee_out + fund
    pnl = pos["side"] * pos["qty"] * (px - pos["entry"]) - fees
    db.x("UPDATE positions SET status='closed', exit_px=?, exit_ts=?, exit_reason=?, fees=?, pnl=?, last_px=? WHERE id=?",
         (px, now, reason, fees, pnl, px, pos["id"]))
    word = {"tp": "הגיע ליעד 🎯", "sl": "נעצר בסטופ", "expired": "נגמר הזמן", "manual": "סגרת ידנית", "trail": "הערוץ נשבר"}.get(reason, reason)
    log("close", pos["coin"], f"סגרתי {'לונג' if pos['side'] > 0 else 'שורט'} · {word} · {'+' if pnl >= 0 else ''}{pnl:.2f}$", pos["id"])
    return pnl


def _walk(pos, bars, now):
    """Stop-first 1-minute walk. Returns ((reason, px, ts) or None, best R reached)."""
    side, e, sl, tp = pos["side"], pos["entry"], pos["sl"], pos["tp"]
    risk = abs(e - (pos.get("sl0") or sl)) or 1e-9
    best = pos.get("best_r") or 0.0
    for b in bars:
        t, hi, lo = b[0] / 1000, b[2], b[3]
        best = max(best, (hi - e) / risk if side > 0 else (e - lo) / risk)
        if (lo <= sl) if side > 0 else (hi >= sl):
            return ("sl", sl, t), best
        if (hi >= tp) if side > 0 else (lo <= tp):
            return ("tp", tp, t), best
    if now >= pos["expires"]:
        return ("expired", bars[-1][4] if len(bars) else pos["last_px"] or e, now), best
    return None, best


def track(now=None):
    now = now or time.time()
    try:
        db.backup()
    except Exception:
        pass
    for pos in db.q("SELECT * FROM positions WHERE status='open'"):
        try:
            bars = X.minute_bars(pos["coin"], ((pos["last_check"] or pos["ts"]) - 120) * 1000)
            if bars is None or not len(bars):
                continue
            res, best = _walk(pos, bars, now)
            last = float(bars[-1][4])
            db.x("UPDATE positions SET last_px=?, last_check=?, best_r=? WHERE id=?", (last, now, best, pos["id"]))
            if res:
                reason = "trail" if res[0] == "sl" and pos["sl"] != pos["sl0"] and not pos["be"] else res[0]
                close_position(dict(pos, last_px=last), res[1], reason, res[2])
            elif not pos["be"] and best >= 1.0:
                if pos["side"] > 0 and pos["entry"] > pos["sl"] or pos["side"] < 0 and pos["entry"] < pos["sl"]:
                    db.x("UPDATE positions SET sl=?, be=1 WHERE id=?", (pos["entry"], pos["id"]))
                    log("risk", pos["coin"], "העסקה ב-+1R — הזזתי את הסטופ לנקודת הכניסה, עכשיו היא בלי סיכון", pos["id"])
                else:
                    db.x("UPDATE positions SET be=1 WHERE id=?", (pos["id"],))
        except Exception:
            pass


def close_manual(pid):
    rows = db.q("SELECT * FROM positions WHERE id=? AND status='open'", (pid,))
    if not rows:
        return "העסקה לא פתוחה"
    p = rows[0]
    close_position(p, p["last_px"] or p["entry"], "manual", time.time())
    return None


def positions():
    out = []
    for p in db.q("SELECT * FROM positions WHERE status='open' ORDER BY id DESC"):
        last = p["last_px"] or p["entry"]; risk = abs(p["entry"] - (p["sl0"] or p["sl"])) or 1e-9
        out.append(dict(id=p["id"], coin=p["coin"], side=p["side"], entry=p["entry"], sl=p["sl"], tp=p["tp"], last=last,
                        upnl=round(p["side"] * p["qty"] * (last - p["entry"]), 2), r=round(p["side"] * (last - p["entry"]) / risk, 2),
                        advisor=p["opened_by"], why=p.get("note"), ts=p["ts"], be=p["be"], margin=round(p.get("margin") or 0, 2)))
    return out


def history(n=80):
    return [dict(id=p["id"], coin=p["coin"], side=p["side"], entry=p["entry"], exit=p["exit_px"], pnl=round(p["pnl"] or 0, 2),
                 reason=p["exit_reason"], ts=p["ts"], exit_ts=p["exit_ts"], advisor=p["opened_by"], why=p.get("note"))
            for p in db.q("SELECT * FROM positions WHERE status='closed' ORDER BY exit_ts DESC LIMIT ?", (n,))]


def curve():
    eq, out = start_balance(), []
    for r in db.q("SELECT exit_ts, pnl FROM positions WHERE status='closed' ORDER BY exit_ts"):
        eq += r["pnl"] or 0; out.append([int(r["exit_ts"]), round(eq, 2)])
    return out


def reset(balance=1000.0):
    try:
        db.backup_now("before-reset")
    except Exception:
        pass
    db.x("DELETE FROM positions"); db.x("DELETE FROM actions")
    db.put("start_balance", float(balance))
