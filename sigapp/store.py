"""SQLite journal: every signal ever issued stays here with its outcome (nothing is deleted)."""
import json, sqlite3, threading
from . import config as C

_lock = threading.RLock()
_con = sqlite3.connect(C.DB_PATH, check_same_thread=False)
_con.row_factory = sqlite3.Row
with _lock:
    _con.executescript("""
CREATE TABLE IF NOT EXISTS signals(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, symbol TEXT, market TEXT, style TEXT, strategy TEXT, tf TEXT,
  side INTEGER, entry REAL, sl REAL, tp REAL, rr REAL, expires REAL, status TEXT DEFAULT 'active',
  exit_ts REAL, exit_px REAL, r_mult REAL, pnl_pct REAL, best_r REAL DEFAULT 0, last_px REAL, last_check REAL,
  bar_time TEXT, context TEXT);
CREATE INDEX IF NOT EXISTS ix_sig_status ON signals(status);
CREATE UNIQUE INDEX IF NOT EXISTS ux_sig_bar ON signals(symbol, market, strategy, tf, bar_time);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS lab_runs(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, status TEXT, name TEXT, request TEXT, result TEXT, error TEXT);
""")
    _con.commit()


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in _con.execute(sql, args).fetchall()]


def x(sql, args=()):
    with _lock:
        cur = _con.execute(sql, args); _con.commit()
        return cur.lastrowid


def get_setting(k, default=None):
    r = q("SELECT v FROM settings WHERE k=?", (k,))
    return json.loads(r[0]["v"]) if r else default


def set_setting(k, v):
    x("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))
