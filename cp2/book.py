"""Three demo books on live MEXC prices. Nothing here ever touches a real exchange account.
swing = the proven bot, quick = the experimental scanner bot, me = your own trades."""
import time
import numpy as np
from coinpilot import data as X
from . import db

BOOKS = {"swing": "בוט סווינג", "quick": "בוט מהיר (ניסוי)", "me": "התיק שלי"}
FEE = 0.00055 + 0.0002          # taker + slippage per side
FUND_8H = 0.0001
MMR = 0.005                     # maintenance margin for the liquidation estimate


def start(book):
    return float(db.get("start_" + book, 1000.0))


def price(coin):
    c = X.context(coin) or {}
    return c.get("price")


def _open(book=None):
    if book:
        return db.q("SELECT * FROM trades WHERE status='open' AND book=? ORDER BY id DESC", (book,))
    return db.q("SELECT * FROM trades WHERE status='open' ORDER BY id DESC")


def upnl(t, px=None):
    px = px or t["last_px"] or t["entry"]
    return t["side"] * (px - t["entry"]) * t["qty"]


def account(book):
    closed = db.q("SELECT COALESCE(SUM(pnl),0) s, COUNT(*) n, COALESCE(SUM(pnl>0),0) w FROM trades WHERE book=? AND status='closed'", (book,))[0]
    op = _open(book)
    cash = start(book) + closed["s"]
    used = sum(t["margin"] for t in op)
    eq = cash + sum(upnl(t) - t["fees"] for t in op)
    return dict(book=book, name=BOOKS[book], start=start(book), cash=round(cash, 2), equity=round(eq, 2),
                free=round(cash - used, 2), open=len(op), closed=closed["n"],
                win=round(100 * closed["w"] / closed["n"]) if closed["n"] else None,
                ret=round(100 * (eq / start(book) - 1), 2))


def liq_price(entry, side, lev):
    return entry * (1 - side * (1 / lev - MMR))


def open_trade(book, method, coin, side, sl, tp=None, risk_pct=1.0, lev=5, max_hours=None, note="", entry=None):
    """Market entry at the live price. Size = risk_pct of equity lost if the stop is hit (plus fees)."""
    coin = X.norm(coin); side = 1 if side > 0 else -1
    px = float(entry or price(coin) or 0)
    if not px:
        raise ValueError("אין מחיר חי למטבע הזה כרגע")
    if any(t["coin"] == coin for t in _open(book)):
        raise ValueError(f"כבר יש עסקה פתוחה על {coin} בתיק הזה")
    dist = side * (px - sl)
    if dist <= 0:
        raise ValueError("הסטופ בצד הלא נכון של המחיר")
    if tp is not None and side * (tp - px) <= 0:
        raise ValueError("היעד בצד הלא נכון של המחיר")
    lev = max(1, min(50, float(lev)))
    liq = liq_price(px, side, lev)
    if side * (sl - liq) <= 0:
        raise ValueError(f"עם מינוף x{lev:g} החיסול ({liq:.6g}) קורה לפני הסטופ — הורד מינוף או קרב את הסטופ")
    acc = account(book)
    risk_usd = acc["equity"] * risk_pct / 100
    qty = risk_usd / (dist + FEE * 2 * px)
    margin = qty * px / lev
    if margin > acc["free"] * 0.95:
        if acc["free"] <= 1:
            raise ValueError("אין מספיק כסף פנוי בתיק")
        qty *= acc["free"] * 0.95 / margin; margin = qty * px / lev
        note = (note + " · הגודל הוקטן לפי הכסף הפנוי").strip(" ·")
    risk_usd = qty * (dist + FEE * 2 * px)
    now = time.time()
    tid = db.x("""INSERT INTO trades(book,method,coin,side,entry,sl,sl0,tp,qty,lev,margin,risk_usd,liq,ts,max_ts,fees,last_px,checked_ms,note)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (book, method, coin, side, px, sl, sl, tp, qty, lev, margin, risk_usd, liq, now,
                 now + max_hours * 3600 if max_hours else None, FEE * qty * px, px, now * 1000, note))
    word = "לונג" if side > 0 else "שורט"
    db.event("open", coin, f"{BOOKS[book]}: נפתח {word} {coin} ב-{px:.6g} · סטופ {sl:.6g}" + (f" · יעד {tp:.6g}" if tp else "") + f" · סיכון ${risk_usd:.2f} · x{lev:g}")
    return tid


def close(t, px, reason):
    hours = (time.time() - t["ts"]) / 3600
    fees = t["fees"] + FEE * t["qty"] * px + FUND_8H * t["qty"] * t["entry"] * hours / 8
    pnl = t["side"] * (px - t["entry"]) * t["qty"] - fees
    db.x("UPDATE trades SET status='closed', exit_px=?, exit_ts=?, reason=?, fees=?, pnl=?, last_px=? WHERE id=?",
         (px, time.time(), reason, fees, pnl, px, t["id"]))
    r = pnl / t["risk_usd"] if t["risk_usd"] else 0
    db.event("close", t["coin"], f"{BOOKS[t['book']]}: נסגר {t['coin']} — {reason} · {'+' if pnl >= 0 else ''}${pnl:.2f} ({r:+.1f}R)")
    return pnl


def close_id(tid):
    t = db.q("SELECT * FROM trades WHERE id=? AND status='open'", (tid,))
    if not t:
        raise ValueError("העסקה לא נמצאה")
    px = price(t[0]["coin"]) or t[0]["last_px"]
    return close(t[0], px, "סגירה ידנית")


def track():
    """Walk every open trade through the 1-minute bars since its last check: stop first, then target, then expiry."""
    for t in _open():
        bars = X.minute_bars(t["coin"], t["checked_ms"] or t["ts"] * 1000)
        if bars is None or not len(bars):
            continue
        done = False
        for b in bars:
            ts_ms, hi, lo, cl = b[0], b[2], b[3], b[4]
            if ts_ms < t["ts"] * 1000 - 60000:
                continue
            if (t["side"] > 0 and lo <= t["sl"]) or (t["side"] < 0 and hi >= t["sl"]):
                why = "סטופ" if t["sl"] == t["sl0"] else "סטופ נגרר"
                close(t, t["sl"], why); done = True; break
            if t["tp"] and ((t["side"] > 0 and hi >= t["tp"]) or (t["side"] < 0 and lo <= t["tp"])):
                close(t, t["tp"], "הגיע ליעד 🎯"); done = True; break
            if t["max_ts"] and ts_ms / 1000 >= t["max_ts"]:
                close(t, cl, "תם הזמן"); done = True; break
        if not done:
            db.x("UPDATE trades SET last_px=?, checked_ms=? WHERE id=?", (float(bars[-1][4]), float(bars[-1][0]), t["id"]))


def move_stop(tid, sl):
    db.x("UPDATE trades SET sl=? WHERE id=?", (sl, tid))


def positions(book):
    out = []
    for t in _open(book):
        u = upnl(t) - t["fees"]
        out.append(dict(t, upnl=round(u, 2), r=round(u / t["risk_usd"], 2) if t["risk_usd"] else 0))
    return out


def history(book, n=100):
    rows = db.q("SELECT * FROM trades WHERE book=? AND status='closed' ORDER BY exit_ts DESC LIMIT ?", (book, n))
    for t in rows:
        t["r"] = round(t["pnl"] / t["risk_usd"], 2) if t["risk_usd"] else 0
    return rows


def curve(book):
    eq = start(book); pts = [[int(db.get("born_" + book, time.time())), eq]]
    for t in db.q("SELECT exit_ts, pnl FROM trades WHERE book=? AND status='closed' ORDER BY exit_ts", (book,)):
        eq += t["pnl"]; pts.append([int(t["exit_ts"]), round(eq, 2)])
    pts.append([int(time.time()), account(book)["equity"]])
    return pts


def reset(book, balance=1000.0):
    db.x("DELETE FROM trades WHERE book=?", (book,))
    db.put("start_" + book, float(balance)); db.put("born_" + book, time.time())
    db.event("info", "", f"{BOOKS[book]} אופס ל-${balance:,.0f}")


def stats(method):
    rows = db.q("SELECT pnl, risk_usd FROM trades WHERE method=? AND status='closed'", (method,))
    rs = [r["pnl"] / r["risk_usd"] for r in rows if r["risk_usd"]]
    return dict(n=len(rs), sum_r=round(float(np.sum(rs)), 1) if rs else 0.0,
                win=round(100 * float(np.mean([r > 0 for r in rs]))) if rs else None,
                usd=round(sum(r["pnl"] for r in rows), 2))
