"""In-app demo portfolio: practice trades on live Bybit prices without any account or API key.
A trade opens at the current market price with the signal's stop and target, is tracked on 1-minute candles
(stop first if both are hit in the same minute, like the backtests) and pays Bybit-like fees."""
import time
from . import bybit as B, config as C, store as db

db.x("""CREATE TABLE IF NOT EXISTS paper_trades(id INTEGER PRIMARY KEY AUTOINCREMENT, signal_id INTEGER, symbol TEXT,
  market TEXT, side INTEGER, entry REAL, sl REAL, tp REAL, qty REAL, notional REAL, ts REAL, expires REAL,
  status TEXT DEFAULT 'open', exit_px REAL, exit_ts REAL, fees REAL, pnl REAL, last_px REAL, last_check REAL, best_r REAL DEFAULT 0)""")


def start_balance():
    return float(db.get_setting("paper_start", 0) or db.get_setting("account", 1000.0))


def account():
    closed = db.q("SELECT COALESCE(SUM(pnl),0) s FROM paper_trades WHERE status!='open'")[0]["s"]
    opn = db.q("SELECT * FROM paper_trades WHERE status='open'")
    upnl = sum(t["side"] * t["qty"] * ((t["last_px"] or t["entry"]) - t["entry"]) for t in opn)
    margin = sum(t["notional"] / (float(db.get_setting("lev", 5)) if t["market"] == "futures" else 1) for t in opn)
    bal = start_balance() + closed
    return dict(start=start_balance(), balance=bal, equity=bal + upnl, upnl=upnl, used=margin, free=bal - margin,
                open=len(opn), closed=db.q("SELECT COUNT(*) n FROM paper_trades WHERE status!='open'")[0]["n"])


def open_trade(sig, size, price, now=None):
    now = now or time.time()
    if sig["market"] == "spot" and sig["side"] < 0:
        raise ValueError("בספוט אפשר רק לקנות")
    if db.q("SELECT id FROM paper_trades WHERE signal_id=? AND status='open'", (sig["id"],)):
        raise ValueError("העסקה הזו כבר פתוחה בתיק הדמו")
    if not ((sig["side"] > 0 and sig["sl"] < price < sig["tp"]) or (sig["side"] < 0 and sig["tp"] < price < sig["sl"])):
        raise ValueError("המחיר כבר מחוץ לטווח הסטופ/יעד של האיתות")
    acc = account(); lev = float(db.get_setting("lev", 5)) if sig["market"] == "futures" else 1
    qty = size["risk_usd"] / abs(price - sig["sl"])                        # same dollar risk from today's price
    notional = min(qty * price, max(0.0, acc["free"]) * lev)
    if notional <= 1:
        raise ValueError("אין מספיק יתרה פנויה בתיק הדמו")
    qty = notional / price
    fee = notional * (C.FEES[sig["market"]]["taker"] + C.SLIP)
    return db.x("""INSERT INTO paper_trades(signal_id,symbol,market,side,entry,sl,tp,qty,notional,ts,expires,fees,last_px,last_check)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (sig["id"], sig["symbol"], sig["market"], sig["side"], price, sig["sl"], sig["tp"], qty, notional, now,
                 sig["expires"], fee, price, now))


def close_trade(t, px, reason, at):
    f = C.FEES[t["market"]]
    fee_out = t["qty"] * px * (f["maker"] if reason == "tp" else f["taker"] + C.SLIP)
    fund = t["notional"] * C.FUNDING_8H * max(0.0, at - t["ts"]) / 3600 / 8 if t["market"] == "futures" else 0.0
    fees = t["fees"] + fee_out + fund
    pnl = t["side"] * t["qty"] * (px - t["entry"]) - fees
    db.x("UPDATE paper_trades SET status=?, exit_px=?, exit_ts=?, fees=?, pnl=?, last_px=? WHERE id=?",
         (reason, px, at, fees, pnl, px, t["id"]))
    return pnl


def track_once(now=None):
    from .engine import walk                                                # same stop-first logic as the signals
    now = now or time.time()
    for t in db.q("SELECT * FROM paper_trades WHERE status='open'"):
        try:
            bars = B.minute_range(t["market"], t["symbol"], ((t["last_check"] or t["ts"]) - 120) * 1000)
            if bars is None or not len(bars):
                continue
            res, best = walk(t, bars, now)
            db.x("UPDATE paper_trades SET last_px=?, last_check=?, best_r=? WHERE id=?", (float(bars[-1][4]), now, best, t["id"]))
            if res:
                close_trade(dict(t, last_px=float(bars[-1][4])), res[1], res[0], res[2])
        except Exception:
            pass


def reset(balance):
    db.x("DELETE FROM paper_trades"); db.set_setting("paper_start", float(balance))
