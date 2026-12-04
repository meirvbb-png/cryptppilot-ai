"""Scanner agent: sweeps every liquid MEXC USDT perpetual, picks the coins that are actually moving, runs the full
analyst panel on them and turns the agreed setups into signals. The agents take each signal in their own
"Scanner" book (portfolio 5) so its record is measurable; you can take any signal yourself from the Signals tab.
Every signal is followed afterwards (target / stop / expired) so the scanner gets an honest hit rate."""
import json
import threading
import time
from . import data as X, room as R, store as db

PF = 5                   # the scanner's own demo book
EVERY = 300              # seconds between sweeps
MIN_TURNOVER = 5e6       # 24h USDT turnover: skip thin coins
N_DEEP = 12              # coins that get the full analyst panel each sweep
STYLE = "day"
MAX_MOVE = 40           # % in 24h: skip coins that are crashing or being pumped
MAX_STOP = 0.12         # a stop further than 12% from entry means the levels are broken (e.g. right after a crash)
SKIP = {"USDC", "FDUSD", "TUSD", "DAI", "USDE", "BUSD"}
_lock = threading.Lock()
_state = {"last": 0.0, "running": False, "n_market": 0, "n_liquid": 0, "cands": [], "err": ""}


def _ensure_pf():
    if not db.q("SELECT 1 FROM portfolios WHERE id=?", (PF,)):
        start = float(R.start_balance(1))
        db.x("INSERT INTO portfolios(id,name,style,start,agents,created) VALUES(?,?,?,?,1,?)",
             (PF, "סורק", STYLE, start, time.time()))


def _ensure_table():
    db.x("""CREATE TABLE IF NOT EXISTS signals(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, coin TEXT, side INTEGER, entry REAL, sl REAL, tp REAL, rr REAL,
        strength INTEGER, agree INTEGER, n_agents INTEGER, why TEXT, reasons TEXT, chg24 REAL, turnover REAL,
        trigger TEXT, expires REAL, status TEXT DEFAULT 'open', exit_px REAL, exit_ts REAL, r REAL,
        agent_pos INTEGER, your_pos INTEGER)""")


def init():
    _ensure_table(); _ensure_pf()


def candidates(tickers):
    """Rank the liquid market by how much is going on: big 24h move, close to the day's high/low (breakout),
    and turnover. Returns [(coin, score, trigger, chg, turnover)]."""
    out = []
    for t in tickers:
        sym = t.get("symbol", "")
        if not sym.endswith("_USDT"):
            continue
        coin = sym[:-5]
        try:
            px = float(t["lastPrice"]); hi = float(t["high24Price"]); lo = float(t["lower24Price"])
            chg = float(t.get("riseFallRate") or 0) * 100; amt = float(t.get("amount24") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        if coin in SKIP or amt < MIN_TURNOVER or px <= 0 or hi <= lo or abs(chg) > MAX_MOVE:
            continue                                      # >40% in a day = crash / pump / delisting: not tradable
        pos = (px - lo) / (hi - lo)                       # 0 = at the day's low, 1 = at the high
        rng = (hi - lo) / px * 100
        edge = max(pos, 1 - pos)                          # pressing against either extreme
        score = abs(chg) * 1.0 + rng * 0.5 + (edge - 0.5) * 12 + min(amt / 1e8, 5)
        trig = ("פריצת שיא יומי" if pos > 0.92 else "שבירת שפל יומי" if pos < 0.08 else
                "תנועה חזקה" if abs(chg) > 6 else "טווח רחב")
        out.append((coin, round(score, 2), trig, round(chg, 2), amt))
    out.sort(key=lambda z: -z[1])
    return out


def _follow(now):
    """Score every open signal against the candles since it fired."""
    for s in db.q("SELECT * FROM signals WHERE status='open'"):
        df = X.candles(s["coin"], "15min", 300)
        if df is None or not len(df):
            continue
        after = df[df.index.astype("int64") // 10**9 >= s["ts"] - 900]
        res = None
        for _, k in after.iterrows():
            if (s["side"] > 0 and k["low"] <= s["sl"]) or (s["side"] < 0 and k["high"] >= s["sl"]):
                res = ("loss", s["sl"]); break
            if (s["side"] > 0 and k["high"] >= s["tp"]) or (s["side"] < 0 and k["low"] <= s["tp"]):
                res = ("win", s["tp"]); break
        if not res and now > s["expires"]:
            res = ("expired", float(df["close"].iloc[-1]))
        if res:
            r = s["side"] * (res[1] - s["entry"]) / (abs(s["entry"] - s["sl"]) or 1e-9)
            db.x("UPDATE signals SET status=?, exit_px=?, exit_ts=?, r=? WHERE id=?", (res[0], res[1], now, round(r, 2), s["id"]))


def sweep(force=False):
    """One scan of the market. Safe to call from the room loop: runs at most every EVERY seconds, one at a time."""
    now = time.time()
    if not force and now - _state["last"] < EVERY:
        return None
    if not _lock.acquire(blocking=False):
        return None
    try:
        _state.update(last=now, running=True, err="")
        init()
        tk = X.tickers() or []
        _state["n_market"] = len(tk)
        cands = candidates(tk)
        _state["n_liquid"] = len(cands)
        fresh = []
        open_coins = {r["coin"] for r in db.q("SELECT coin FROM signals WHERE status='open'")}
        deep = cands[:N_DEEP]
        _state["cands"] = [dict(coin=c, score=s, trigger=t, chg=ch, turnover=round(a)) for c, s, t, ch, a in deep]
        for coin, sc, trig, chg, amt in deep:
            if coin in open_coins:
                continue
            v = R._verdict(coin, STYLE)
            if v.get("error") or v.get("action") != "trade":
                continue
            if v["tp"] <= 0 or v["sl"] <= 0 or abs(v["entry"] - v["sl"]) / v["entry"] > MAX_STOP:
                continue
            reasons = [dict(name=a["name"], bias=a["bias"], conf=a["conf"], say=a.get("say", ""))
                       for a in v.get("agents", []) if a.get("bias") == v["side"]][:6]
            sid = db.x("""INSERT INTO signals(ts,coin,side,entry,sl,tp,rr,strength,agree,n_agents,why,reasons,chg24,turnover,trigger,expires)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (now, coin, v["side"], v["entry"], v["sl"], v["tp"], v.get("rr"), v.get("strength"), v.get("agree"),
                        v.get("n_agents"), v.get("reason", ""), json.dumps(reasons, ensure_ascii=False), chg, amt, trig,
                        now + v.get("exp_h", 72) * 3600))
            R._log("scanner", "מצא איתות", coin, ("לונג" if v["side"] > 0 else "שורט") + f" · {trig} · {v.get('agree')}/{v.get('n_agents')} מסכימים")
            fresh.append(sid)
            if db.get("running", False) and R.pf_row(PF)["agents"]:
                pid = R.open_position(coin, v, "scanner", now, PF)
                if pid:
                    db.x("UPDATE signals SET agent_pos=? WHERE id=?", (pid, sid))
        _follow(now)
        return fresh
    except Exception as e:
        _state["err"] = str(e)[:200]
        return None
    finally:
        _state["running"] = False
        _lock.release()


def _row(s):
    s = dict(s)
    s["reasons"] = json.loads(s["reasons"] or "[]")
    return s


def board(limit=40):
    init()
    rows = [_row(s) for s in db.q("SELECT * FROM signals ORDER BY id DESC LIMIT ?", (limit,))]
    done = db.q("SELECT status, r FROM signals WHERE status IN ('win','loss','expired')")
    n = len(done); wins = sum(1 for d in done if d["status"] == "win" or (d["status"] == "expired" and (d["r"] or 0) > 0))
    acc = R.account(PF)
    return dict(signals=rows, state=dict(_state, next=max(0, int(_state["last"] + EVERY - time.time()))),
                stats=dict(n=n, wins=wins, win=round(100 * wins / n, 1) if n else None,
                           avg_r=round(sum(d["r"] or 0 for d in done) / n, 2) if n else None,
                           open=sum(1 for r in rows if r["status"] == "open")),
                book=dict(equity=acc["equity"], start=acc["start"], ret=round(100 * (acc["equity"] / acc["start"] - 1), 2) if acc["start"] else 0,
                          open=acc["open"], agents=bool(R.pf_row(PF)["agents"])),
                min_turnover=MIN_TURNOVER, every=EVERY)


def take(sid, pf=1, amount=None, lev=None):
    """You take a signal: entry at the live price, same stop/target distances as the signal."""
    s = db.q("SELECT * FROM signals WHERE id=?", (int(sid),))
    if not s:
        return None, "האיתות לא נמצא"
    s = s[0]
    if s["status"] != "open":
        return None, "האיתות כבר נסגר (" + {"win": "הגיע ליעד", "loss": "נגע בסטופ", "expired": "פג תוקף"}.get(s["status"], s["status"]) + ")"
    df = X.candles(s["coin"], "5min", 300)
    if df is None or not len(df):
        return None, "אין מחיר חי למטבע כרגע"
    px = float(df["close"].iloc[-1]); side = s["side"]
    sl_d = abs(s["entry"] - s["sl"]); tp_d = abs(s["tp"] - s["entry"])
    if side * (px - s["entry"]) > 0.6 * tp_d:
        return None, "המחיר כבר עבר יותר מחצי מהדרך ליעד — מאוחר מדי להיכנס לאיתות הזה"
    v = dict(symbol=s["coin"] + "USDT", side=side, entry=px, sl=px - side * sl_d, tp=px + side * tp_d,
             rr=s["rr"], style=STYLE, exp_h=max(1, (s["expires"] - time.time()) / 3600), amount=amount or 10, lev=lev or R.LEV, mkt=px)
    pid = R.open_position(s["coin"], v, "you", time.time(), int(pf))
    if not pid:
        return None, R.LAST_ERR["msg"]
    db.x("UPDATE signals SET your_pos=? WHERE id=?", (pid, s["id"]))
    return pid, None
