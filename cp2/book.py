"""Three demo books on live prices. Nothing here ever touches a real exchange account.
swing = Trend Rider, quick = the experimental scanner bot, me = your own trades."""
import time
import numpy as np
from coinpilot import data as X
from . import db, methods as M, rider_exec
from . import risk

BOOKS = {"swing": "בוט סווינג", "quick": "בוט מהיר (ניסוי)", "me": "התיק שלי"}
FEE = 0.00055 + 0.0002          # taker + slippage per side, same as the research walk
FUND_8H = 0.0001
MMR = 0.005                     # maintenance margin for the liquidation estimate
MAX_HOLE_MS = 90_000            # a missing minute blocks the walk so a restart cannot skip a stop
_day_fetched = {}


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
    out = dict(book=book, name=BOOKS[book], start=start(book), cash=round(cash, 2), equity=round(eq, 2),
               free=round(cash - used, 2), open=len(op), closed=closed["n"],
               win=round(100 * closed["w"] / closed["n"]) if closed["n"] else None,
               ret=round(100 * (eq / start(book) - 1), 2))
    out["risk"] = risk.view(book, out["equity"], op)
    return out


def liq_price(entry, side, lev):
    return entry * (1 - side * (1 / lev - MMR))


def open_trade(book, method, coin, side, sl, tp=None, risk_pct=1.0, lev=5, max_hours=None, note="",
               entry=None, opened_at=None):
    """Size so a stop-out loses about risk_pct of equity, including both sides' fees.

    `entry` is the fill price. Trend Rider passes the signal day's close (the research fill).
    `opened_at` is when that fill happened; minute bars after it are replayed, including after a restart.
    """
    coin = X.norm(coin)
    side = 1 if side > 0 else -1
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
    risk_usd = acc["equity"] * float(risk_pct) / 100
    qty = risk_usd / (dist + FEE * 2 * px)
    margin = qty * px / lev
    if margin > acc["free"] * 0.95:
        if acc["free"] <= 1:
            raise ValueError("אין מספיק כסף פנוי בתיק")
        qty *= acc["free"] * 0.95 / margin
        margin = qty * px / lev
        note = (note + " · הגודל הוקטן לפי הכסף הפנוי").strip(" ·")
        risk_usd = qty * (dist + FEE * 2 * px)
    ok, why = risk.allow_open(book, acc["equity"], _open(book), risk_pct, risk_usd)
    if not ok:
        db.log_event("risk", "reject", coin, f"{BOOKS[book]}: {why}", book=book, risk_usd=round(risk_usd, 2))
        raise ValueError(why)
    now = time.time()
    ts = float(opened_at if opened_at is not None else now)
    if ts > now + 5:
        ts = now
    tid = db.x("""INSERT INTO trades(book,method,coin,side,entry,sl,sl0,tp,qty,lev,margin,risk_usd,liq,ts,max_ts,fees,last_px,checked_ms,note,be_armed,fav,day_key)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,NULL)""",
               (book, method, coin, side, px, sl, sl, tp, qty, lev, margin, risk_usd, liq, ts,
                ts + max_hours * 3600 if max_hours else None, FEE * qty * px, px, ts * 1000, note, px))
    word = "לונג" if side > 0 else "שורט"
    db.log_event("entry", "open", coin,
                 f"{BOOKS[book]}: נפתח {word} {coin} ב-{px:.6g} · סטופ {sl:.6g}"
                 + (f" · יעד {tp:.6g}" if tp else "") + f" · סיכון ${risk_usd:.2f} · x{lev:g}",
                 book=book, method=method, side=side, entry=px, sl=sl, tp=tp, qty=qty,
                 risk_usd=round(risk_usd, 2), lev=lev, id=tid)
    return tid


def close(t, px, reason, at=None, module="exit", gap=False):
    at = float(at or time.time())
    hours = max(0.0, at - t["ts"]) / 3600
    fees = t["fees"] + FEE * t["qty"] * px + FUND_8H * t["qty"] * t["entry"] * hours / 8
    pnl = t["side"] * (px - t["entry"]) * t["qty"] - fees
    db.x("UPDATE trades SET status='closed', exit_px=?, exit_ts=?, reason=?, fees=?, pnl=?, last_px=? WHERE id=?",
         (px, at, reason, fees, pnl, px, t["id"]))
    r = pnl / t["risk_usd"] if t["risk_usd"] else 0
    db.log_event(module, "close", t["coin"],
                 f"{BOOKS[t['book']]}: נסגר {t['coin']} — {reason} · {'+' if pnl >= 0 else ''}${pnl:.2f} ({r:+.1f}R)",
                 book=t["book"], method=t["method"], reason=reason, pnl=round(pnl, 4),
                 r=round(r, 3), exit=px, fees=round(fees, 4), gap=gap)
    return pnl


def close_id(tid):
    t = db.q("SELECT * FROM trades WHERE id=? AND status='open'", (tid,))
    if not t:
        raise ValueError("העסקה לא נמצאה")
    px = price(t[0]["coin"]) or t[0]["last_px"]
    return close(t[0], px, "סגירה ידנית")


def _fetch_minutes(coin, since_ms):
    return X.minute_bars(coin, since_ms)


def _ensure_days(coin):
    """Pull daily candles at most every 10 minutes so the 20-day channel exists before we have 20 days of minutes."""
    now = time.time()
    if now - _day_fetched.get(coin, 0) < 600:
        return
    _day_fetched[coin] = now
    try:
        d1 = M.daily(coin)
    except Exception:
        return
    if d1 is not None:
        db.save_frame_days(coin, d1)


def _gap(t, since, hole):
    key = "gap_" + str(t["id"])
    if db.get(key) == hole:
        return
    db.put(key, hole)
    db.log_event("risk", "gap", t["coin"],
                 "חסרות נרות דקה. הסטופ לא דולג — הבדיקה נעצרת בחור וממשיכה כשהנרות מגיעים.",
                 book=t["book"], since_ms=since, hole_ms=hole, id=t["id"])


def _contiguous(bars, anchor_ms):
    kept = [b for b in bars if b[0] >= anchor_ms - 60_000]
    if not kept:
        return [], None
    if kept[0][0] - anchor_ms > MAX_HOLE_MS:
        return [], kept[0][0]
    out = [kept[0]]
    for b in kept[1:]:
        if b[0] - out[-1][0] > MAX_HOLE_MS:
            return out, b[0]
        out.append(b)
    return out, None


def _flush_days(coin, bars, before_day):
    buckets = {}
    for b in bars:
        day = int(b[0] // 1000 // 86400) * 86400
        if day >= before_day:
            continue
        rec = buckets.get(day)
        if rec is None:
            buckets[day] = [b[1], b[2], b[3], b[4]]
        else:
            rec[1] = max(rec[1], b[2])
            rec[2] = min(rec[2], b[3])
            rec[3] = b[4]
    for day, (o, h, l, c) in buckets.items():
        db.upsert_day(coin, day, o, h, l, c)


def _track_one(t):
    since = int(t["checked_ms"] or t["ts"] * 1000)
    try:
        fetched = _fetch_minutes(t["coin"], since)
    except Exception:
        fetched = None
    if fetched is not None:
        db.save_bars(t["coin"], fetched)
    rows = db.load_bars(t["coin"], since - 60_000)
    chunk, hole = _contiguous(rows, since)
    if hole is not None and not chunk:
        _gap(t, since, hole)
        return
    rider = t["method"] == "rider"
    if rider:
        _ensure_days(t["coin"])

    def on_new_day(day_ts, bars=chunk, coin=t["coin"], side=t["side"]):
        _flush_days(coin, bars, day_ts)
        return db.trail_channel(coin, day_ts, M.RIDER["n_out"], side)

    result = rider_exec.walk(t, chunk, breakeven=rider, on_new_day=on_new_day if rider else None)
    for ev in result["events"]:
        db.log_event(ev["module"], ev["action"], t["coin"], ev["text"], book=t["book"], id=t["id"])
    if result["closed"]:
        close(t, result["px"], result["reason"], at=result["at"], gap=result["gap"])
        return
    if result["checked_ms"] is not None:
        db.x("UPDATE trades SET sl=?, be_armed=?, fav=?, day_key=?, last_px=?, checked_ms=? WHERE id=?",
             (result["sl"], result["be_armed"], result["fav"], result["day_key"], result["last_px"],
              result["checked_ms"], t["id"]))
    if hole is not None:
        _gap(t, result["checked_ms"], hole)


def track():
    """Replay stored and freshly fetched minute bars. Stop before target. A hole stops the replay."""
    for t in list(_open()):
        _track_one(t)
    for book in BOOKS:
        risk.evaluate(book, account(book)["equity"])


def reconcile():
    """Boot: walk every open trade from its last checked minute, using bars kept in SQLite."""
    n = len(_open())
    track()
    db.log_event("system", "reconcile", "", f"אחרי עלייה נבדקו {n} עסקאות פתוחות מול הנרות השמורים.", n=n)
    return n


def move_stop(tid, sl):
    db.x("UPDATE trades SET sl=? WHERE id=?", (sl, tid))
    db.log_event("exit", "stop", "", f"סטופ עודכן ל-{sl}", id=tid, sl=sl)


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
    eq = start(book)
    pts = [[int(db.get("born_" + book, time.time())), eq]]
    for t in db.q("SELECT exit_ts, pnl FROM trades WHERE book=? AND status='closed' ORDER BY exit_ts", (book,)):
        eq += t["pnl"]
        pts.append([int(t["exit_ts"]), round(eq, 2)])
    pts.append([int(time.time()), account(book)["equity"]])
    return pts


def reset(book, balance=1000.0):
    db.x("DELETE FROM trades WHERE book=?", (book,))
    db.put("start_" + book, float(balance))
    db.put("born_" + book, time.time())
    risk.resume(book, float(balance))
    db.log_event("system", "reset", "", f"{BOOKS[book]} אופס ל-${balance:,.0f}", book=book)


def stats(method):
    rows = db.q("SELECT pnl, risk_usd FROM trades WHERE method=? AND status='closed'", (method,))
    rs = [r["pnl"] / r["risk_usd"] for r in rows if r["risk_usd"]]
    return dict(n=len(rs), sum_r=round(float(np.sum(rs)), 1) if rs else 0.0,
                win=round(100 * float(np.mean([r > 0 for r in rs]))) if rs else None,
                usd=round(sum(r["pnl"] for r in rows), 2))
