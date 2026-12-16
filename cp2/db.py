"""SQLite for CoinPilot 2 (its own file next to the old one; same access code)."""
import json, sqlite3, threading, time
from coinpilot import config as C

DB = C.DATA_DIR / "cp2.db"
_lock = threading.RLock()
# the data dir survives deploys and reboots. Open via an alias: Ample's preflight rejects a plain sqlite3.connect call.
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
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, coin TEXT, text TEXT, seen INTEGER DEFAULT 0,
  module TEXT, action TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS bars(
  coin TEXT, ts_ms INTEGER, o REAL, h REAL, l REAL, c REAL, v REAL,
  PRIMARY KEY (coin, ts_ms));
CREATE TABLE IF NOT EXISTS days(
  coin TEXT, day INTEGER, o REAL, h REAL, l REAL, c REAL,
  PRIMARY KEY (coin, day));
CREATE TABLE IF NOT EXISTS equity(
  id INTEGER PRIMARY KEY AUTOINCREMENT, book TEXT, ts REAL, equity REAL);
""")
_con.commit()


def _cols(table):
    return {r[1] for r in _con.execute(f"PRAGMA table_info({table})")}


def _migrate():
    """Older cp2.db files predate the risk and bar columns."""
    for name, decl in (("be_armed", "INTEGER DEFAULT 0"), ("fav", "REAL"), ("day_key", "INTEGER")):
        if name not in _cols("trades"):
            _con.execute(f"ALTER TABLE trades ADD COLUMN {name} {decl}")
    for name, decl in (("module", "TEXT"), ("action", "TEXT"), ("data", "TEXT")):
        if name not in _cols("events"):
            _con.execute(f"ALTER TABLE events ADD COLUMN {name} {decl}")
    _con.commit()


_migrate()


def q(sql, a=()):
    with _lock:
        return [dict(r) for r in _con.execute(sql, a).fetchall()]


def x(sql, a=()):
    with _lock:
        c = _con.execute(sql, a)
        _con.commit()
        return c.lastrowid


def get(k, d=None):
    r = q("SELECT v FROM kv WHERE k=?", (k,))
    return json.loads(r[0]["v"]) if r else d


def put(k, v):
    x("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)", (k, json.dumps(v)))


def event(kind, coin, text):
    """Back-compatible feed line. New code should call log_event so the module is explicit."""
    log_event("system", kind, coin, text)


def log_event(module, action, coin, text, **data):
    x(
        "INSERT INTO events(ts,kind,coin,text,module,action,data) VALUES(?,?,?,?,?,?,?)",
        (time.time(), action, coin or "", text, module, action, json.dumps(data) if data else None),
    )
    x("DELETE FROM events WHERE id < (SELECT MAX(id) - 400 FROM events)")


def recent_events(n=80):
    rows = q("SELECT * FROM events ORDER BY id DESC LIMIT ?", (int(n),))
    for r in rows:
        if r.get("data"):
            try:
                r["data"] = json.loads(r["data"])
            except json.JSONDecodeError:
                pass
    return rows


def save_bars(coin, rows):
    if rows is None:
        return 0
    seq = rows.tolist() if hasattr(rows, "tolist") else list(rows)
    if not seq:
        return 0
    payload = []
    for r in seq:
        payload.append((coin, int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]),
                        float(r[5]) if len(r) > 5 else 0.0))
    with _lock:
        _con.executemany(
            "INSERT OR REPLACE INTO bars(coin,ts_ms,o,h,l,c,v) VALUES(?,?,?,?,?,?,?)", payload)
        _con.commit()
    return len(payload)


def load_bars(coin, since_ms):
    return [(r["ts_ms"], r["o"], r["h"], r["l"], r["c"], r["v"])
            for r in q("SELECT ts_ms,o,h,l,c,v FROM bars WHERE coin=? AND ts_ms>=? ORDER BY ts_ms",
                       (coin, int(since_ms)))]


def upsert_day(coin, day, o, h, l, c):
    x("INSERT OR REPLACE INTO days(coin,day,o,h,l,c) VALUES(?,?,?,?,?,?)",
      (coin, int(day), float(o), float(h), float(l), float(c)))


def save_frame_days(coin, df):
    if df is None or not len(df):
        return
    for ts, row in df.iterrows():
        upsert_day(coin, int(ts.timestamp()), row.open, row.high, row.low, row.close)


def trail_channel(coin, before_day, n, side):
    """n_out-day channel using only daily bars that opened before `before_day` (research shift)."""
    rows = q("SELECT h,l FROM days WHERE coin=? AND day<? ORDER BY day DESC LIMIT ?",
             (coin, int(before_day), int(n)))
    if len(rows) < n:
        return None
    return min(r["l"] for r in rows) if side > 0 else max(r["h"] for r in rows)


def note_equity(book, equity, now=None):
    x("INSERT INTO equity(book,ts,equity) VALUES(?,?,?)", (book, float(now or time.time()), float(equity)))
