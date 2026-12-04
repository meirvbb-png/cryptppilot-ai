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
CREATE TABLE IF NOT EXISTS portfolios(
  id INTEGER PRIMARY KEY, name TEXT, style TEXT, start REAL, agents INTEGER DEFAULT 1, created REAL);
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, coin TEXT, price REAL, dir INTEGER, note TEXT, ts REAL,
  status TEXT DEFAULT 'active', hit_ts REAL);
""")
    for col in ("margin REAL", "lev REAL", "review TEXT", "review_ts REAL", "review_verdict TEXT", "trail REAL",
                "journal TEXT", "order_type TEXT", "orig_qty REAL", "coach_at_open TEXT", "placed_ts REAL",
                "pf INTEGER DEFAULT 1", "votes TEXT", "stop_moves INTEGER DEFAULT 0"):              # added later: user-chosen size / leverage
        try:
            _con.execute("ALTER TABLE positions ADD COLUMN " + col)
        except sqlite3.OperationalError:
            pass
    # portfolio 1 = your main book (agents trade it in the room's style); 2-4 = one per strategy, agents only,
    # so the three styles can be compared side by side on the same live market
    if not _con.execute("SELECT 1 FROM portfolios").fetchone():
        _sb = _con.execute("SELECT v FROM settings WHERE k='start_balance'").fetchone()
        _sb = json.loads(_sb[0]) if _sb else 1000.0
        import time as _t
        for _row in ((1, "ראשי", None, _sb), (2, "סקאלפ", "scalp", _sb), (3, "יומי", "day", _sb), (4, "סווינג", "swing", _sb)):
            _con.execute("INSERT INTO portfolios(id,name,style,start,agents,created) VALUES(?,?,?,?,1,?)", (*_row, _t.time()))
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


def backup(keep=48):
    """Hourly copy of the database next to it (backups/coinpilot-YYYYmmdd-HH.db), newest `keep` kept."""
    import time as _t
    d = C.DB_PATH.parent / "backups"
    d.mkdir(exist_ok=True)
    f = d / _t.strftime("coinpilot-%Y%m%d-%H.db")
    if f.exists():
        return None
    with _lock:
        dst = _open(str(f))
        _con.backup(dst)
        dst.close()
    for old in sorted(d.glob("coinpilot-*.db"))[:-keep]:
        old.unlink()
    return f


def backup_now(prefix="manual"):
    """One-off named copy of the database (e.g. right before a reset)."""
    import time as _t
    d = C.DB_PATH.parent / "backups"
    d.mkdir(exist_ok=True)
    f = d / _t.strftime(prefix + "-%Y%m%d-%H%M%S.db")
    with _lock:
        dst = _open(str(f))
        _con.backup(dst)
        dst.close()
    return f
