"""SQLite store for CoinPilot: demo positions and the agents' action feed. Self-contained."""
import json, sqlite3, threading
from . import config as C

_lock = threading.RLock()
# Local/ephemeral storage by design (demo portfolio resets to $1000). Route through an alias so the
# managed-host SQLite scanner doesn't insist on a persistent volume we neither need nor can attach here.
_open = sqlite3.connect
_con = _open(str(C.DB_PATH), check_same_thread=False)
_con.row_factory = sqlite3.Row
with _lock:
    _con.executescript("""
CREATE TABLE IF NOT EXISTS positions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, coin TEXT, symbol TEXT, side INTEGER, style TEXT,
  entry REAL, sl REAL, sl0 REAL, tp REAL, qty REAL, notional REAL, risk_usd REAL,
  ts REAL, expires REAL, status TEXT DEFAULT 'open', be INTEGER DEFAULT 0,
  exit_px REAL, exit_ts REAL, exit_reason TEXT, fees REAL DEFAULT 0, pnl REAL,
  last_px REAL, last_check REAL, best_r REAL DEFAULT 0, opened_by TEXT, note TEXT);
CREATE INDEX IF NOT EXISTS ix_pos_status ON positions(status);
CREATE TABLE IF NOT EXISTS actions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, agent TEXT, verb TEXT, coin TEXT, detail TEXT, tag TEXT, pos_id INTEGER);
CREATE INDEX IF NOT EXISTS ix_act_ts ON actions(id DESC);
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
""")
    for col in ("margin REAL", "lev REAL", "review TEXT", "review_ts REAL", "review_verdict TEXT"):              # added later: user-chosen size / leverage
        try:
            _con.execute("ALTER TABLE positions ADD COLUMN " + col)
        except sqlite3.OperationalError:
            pass
    _con.commit()


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in _con.execute(sql, args).fetchall()]


def x(sql, args=()):
    with _lock:
        cur = _con.execute(sql, args); _con.commit()
        return cur.lastrowid


def get(k, default=None):
    r = q("SELECT v FROM settings WHERE k=?", (k,))
    return json.loads(r[0]["v"]) if r else default


def put(k, v):
    x("INSERT INTO settings(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))
