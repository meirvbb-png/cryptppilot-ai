"""SQLite for CoinPilot 2 (its own file next to the old one; same access code)."""
import json, sqlite3, threading, time
from coinpilot import config as C

DB = C.DATA_DIR / "cp2.db"
_lock = threading.RLock()
# the data dir (/var/lib/coinpilot on the server) already survives deploys and reboots — the same place the old app used
_open = sqlite3.connect
_con = _open(str(DB), check_same_thread=False)
_con.row_factory = sqlite3.Row
_con.executescript("""
CREATE TABLE IF NOT EXISTS trades(
  id INTEGER PRIMARY KEY AUTOINCREMENT, book TEXT, method TEXT, coin TEXT, side INTEGER,
  entry REAL, sl REAL, sl0 REAL, tp REAL, qty REAL, lev REAL, margin REAL, risk_usd REAL, liq REAL,
  ts REAL, max_ts REAL, status TEXT DEFAULT 'open', exit_px REAL, exit_ts REAL, reason TEXT,
  fees REAL DEFAULT 0, pnl REAL, last_px REAL, checked_ms REAL, note TEXT);
CREATE INDEX IF NOT EXISTS ix_tr ON trades(status, book);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, coin TEXT, text TEXT, seen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
""")
_con.commit()


def q(sql, a=()):
    with _lock:
        return [dict(r) for r in _con.execute(sql, a).fetchall()]


def x(sql, a=()):
    with _lock:
        c = _con.execute(sql, a); _con.commit(); return c.lastrowid


def get(k, d=None):
    r = q("SELECT v FROM kv WHERE k=?", (k,))
    return json.loads(r[0]["v"]) if r else d


def put(k, v):
    x("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)", (k, json.dumps(v)))


def event(kind, coin, text):
    x("INSERT INTO events(ts,kind,coin,text) VALUES(?,?,?,?)", (time.time(), kind, coin or "", text))
    x("DELETE FROM events WHERE id < (SELECT MAX(id) - 400 FROM events)")
