"""🤖 The one agent. It consults, decides, draws and trades — one brain instead of a room full of agents.

How it decides (the deep test behind it: 360 days, 10 coins, full costs + real funding):
  • two advisors may open a trade — the only ones that passed every test:
      📐 AlphaTrend  — 1h AlphaTrend cross, only with the daily trend (settings from the fair optimizer)
      📅 Daily rider — 20-day breakout on daily candles, only with the daily trend, stop pulled along the 10-day channel
    together: +226R, every quarter positive, P(profit) 100%, drawdown 91R (vs +251R / 153R with the old entry rules too)
  • five technical analysts (trend, structure, momentum, mean-reversion, levels) are consulted for the explanation and
    the drawings (support/resistance) — they don't open trades: as a trade trigger they added little and doubled the drawdown
  • one trade per coin per advisor, never long and short on the same coin at once
  • it trades only the 10 coins it was tested on; it picks the coin to show by itself
"""
import time
import numpy as np
from . import agents as AG, alpha as AL, book as B, data as X, rider as RD, store as db

COINS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "ADA", "LINK", "AVAX", "LTC"]
ADVISORS = {"alpha": "📐 AlphaTrend", "rider": "📅 רוכב יומי", "day": "⏱️ דיי-טרייד"}
_seen_bar = {}            # (advisor, coin) -> signal bar already acted on
_cache = {}               # coin -> (ts, consultation)
_state = dict(focus=None, focus_why="", last=0, err="")


def running():
    return db.get("running", True)


def set_running(on):
    db.put("running", bool(on))
    B.log("agent", "", "התחלתי לעבוד — סורק 10 מטבעות כל 20 שניות" if on else "עצרתי. עסקאות פתוחות ממשיכות להיות מנוהלות (סטופ ויעד)")


def _p(x):
    """Readable price: 65,662 · 2,341.5 · 1.2345 · 0.00001234"""
    x = float(x)
    return f"{x:,.0f}" if x >= 1000 else f"{x:,.2f}" if x >= 100 else f"{x:.4f}" if x >= 1 else f"{x:.4g}"


def _side_he(s):
    return "לונג (עלייה)" if s > 0 else "שורט (ירידה)"


def consult(coin, fresh=False):
    """Ask everyone about one coin. Cached for a minute: the candles behind it change once a minute at most."""
    hit = _cache.get(coin)
    if hit and not fresh and time.time() - hit[0] < 60:
        return hit[1]
    h1 = X.candles(coin, "1h", 300); h4 = X.candles(coin, "4h", 300); d1 = X.candles(coin, "1d", 300)
    if h1 is None or d1 is None or len(h1) < 60 or len(d1) < 60:
        return dict(coin=coin, error="אין נתונים")
    frames = {"1h": h1, "4h": h4 if h4 is not None else h1, "1d": d1}
    price = float(h1.close.iloc[-1])
    dclosed = d1.iloc[:-1]
    ema50 = float(dclosed.close.ewm(span=50, adjust=False).mean().iloc[-1])
    trend = int(np.sign(float(dclosed.close.iloc[-1]) - ema50))
    # advisors (the two that may trade)
    try:
        va = AL.verdict(coin)
    except Exception as e:
        va = dict(action="no_trade", reason=str(e))
    try:
        vr = RD.verdict(coin)
    except Exception as e:
        vr = dict(action="no_trade", reason=str(e))
    p = AL.params(); at = AL.line(h1.iloc[:-1], p["period"], p["coeff"])
    at_dir = int(np.sign(at.iloc[-1] - at.iloc[-3])) if len(at) > 3 else 0
    hh = float(dclosed.high.iloc[-RD.N_IN - 1:-1].max()); ll = float(dclosed.low.iloc[-RD.N_IN - 1:-1].min())
    datr = float(AL.rma(AL.true_range(dclosed), 14).iloc[-1]) or 1e-9
    to_hi, to_lo = (hh - price) / datr, (price - ll) / datr
    adv = [
        dict(key="alpha", name=ADVISORS["alpha"], action=va.get("action"), side=va.get("side"),
             say=(f"אות {_side_he(va['side'])} עם המגמה היומית" if va.get("action") == "trade" else
                  f"הקו שלו {'עולה' if at_dir > 0 else 'יורד' if at_dir < 0 else 'שטוח'} · " +
                  ("אין חצייה חדשה" if va.get("reason") == "no AlphaTrend cross" else
                   "יש חצייה אבל נגד המגמה היומית — מדלג" if va.get("reason") == "against the daily trend" else "ממתין"))),
        dict(key="rider", name=ADVISORS["rider"], action=vr.get("action"), side=vr.get("side"),
             say=(f"פריצה של 20 יום · {_side_he(vr['side'])}" if vr.get("action") == "trade" else
                  f"{to_hi:.1f} ATR עד פריצה למעלה ({_p(hh)}) · {to_lo:.1f} ATR עד שבירה למטה ({_p(ll)})")),
    ]
    # analysts (consulted, they don't trade)
    an = []
    for fn in (lambda f: AG.agent_trend(f), lambda f: AG.agent_structure(f), lambda f: AG.agent_momentum(f, {}),
               lambda f: AG.agent_meanrev(f), lambda f: AG.agent_levels(f)):
        try:
            a = fn(frames); an.append(dict(name=a["name"], emoji=a.get("emoji", ""), bias=a["bias"], conf=a["conf"], say=a.get("say", "")))
            if a["name"] == "רמות מחיר":
                lv = a["levels"]
        except Exception:
            pass
    votes = sum(a["bias"] for a in an)
    lv = locals().get("lv") or dict(hi=hh, lo=ll, atr=datr, price=price)
    # the decision, in words
    sig = [a for a in adv if a["action"] == "trade"]
    if sig:
        s = sig[0]
        decision = f"{s['name']} נותן אות {_side_he(s['side'])}" + (f", והאנליסטים מסכימים ({abs(votes)} מתוך 5)" if votes * s["side"] > 0 else
                                                               ", האנליסטים לא משוכנעים — אבל הם רק מייעצים, והיועץ הזה עבר את הבדיקה") + "."
    else:
        near = min(to_hi, to_lo)
        decision = ("אין אות. " + (f"הכי קרוב: פריצה {'למעלה' if to_hi < to_lo else 'למטה'} בעוד {near:.1f} ATR" +
                                    (" — עם המגמה, שווה לעקוב." if (to_hi < to_lo) == (trend > 0) else " — נגד המגמה, לא אכנס.")))
    out = dict(coin=coin, price=price, chg24=None, trend=trend, ema50=ema50, advisors=adv, analysts=an, votes=votes,
               decision=decision, signal=bool(sig), to_break=min(to_hi, to_lo), break_up=hh, break_dn=ll,
               levels=dict(hi=float(lv["hi"]), lo=float(lv["lo"])), va=va, vr=vr, t=time.time())
    _cache[coin] = (time.time(), out)
    return out


def _open_on(coin):
    return db.q("SELECT * FROM positions WHERE coin=? AND status='open'", (coin,))


def _rider_trail():
    """The daily rider's exit: its stop follows the 10-day opposite channel (only ever tightens)."""
    for p in db.q("SELECT * FROM positions WHERE status='open' AND opened_by='rider'"):
        try:
            ch = RD.channel(p["coin"], p["side"])
        except Exception:
            continue
        if ch and (p["side"] > 0 and ch > p["sl"] or p["side"] < 0 and ch < p["sl"]):
            db.x("UPDATE positions SET sl=? WHERE id=?", (ch, p["id"]))
            B.log("risk", p["coin"], f"הרוכב היומי: הזזתי את הסטופ לערוץ 10 הימים ({_p(ch)})", p["id"])


def tick(now=None):
    now = now or time.time()
    try:
        _rider_trail()
        if running():
            best = None
            for coin in COINS:
                try:
                    c = consult(coin)
                except Exception as e:
                    _state["err"] = f"{coin}: {e}"; continue
                if c.get("error"):
                    continue
                for a in c["advisors"]:
                    v = c["va"] if a["key"] == "alpha" else c["vr"]
                    if v.get("action") != "trade" or _seen_bar.get((a["key"], coin)) == v.get("bar"):
                        continue
                    _seen_bar[(a["key"], coin)] = v.get("bar")
                    opn = _open_on(coin)
                    if any(p["opened_by"] == a["key"] for p in opn):
                        continue
                    if any(p["side"] != v["side"] for p in opn):
                        B.log("skip", coin, f"{a['name']} רצה {_side_he(v['side'])}, אבל יש לי עסקה פתוחה בכיוון ההפוך — מדלג")
                        continue
                    why = f"{a['name']}: {a['say']}. {c['decision']}"
                    if B.open_position(coin, v, a["key"], why, now):
                        _state.update(focus=coin, focus_why="פתחתי כאן עסקה עכשיו")
                score = (0 if c["signal"] else 1, c["to_break"])
                if best is None or score < best[0]:
                    best = (score, coin, c)
            if best and not _state.get("pin"):
                recent = db.q("SELECT coin FROM positions WHERE status='open' AND ts>? ORDER BY ts DESC LIMIT 1", (now - 6 * 3600,))
                if recent:
                    _state.update(focus=recent[0]["coin"], focus_why="כאן פתחתי את העסקה האחרונה")
                else:
                    _state.update(focus=best[1], focus_why=("יש כאן אות עכשיו" if best[2]["signal"] else
                                                            f"הכי קרוב לפריצה ({best[2]['to_break']:.1f} ATR)"))
        B.track(now)
    except Exception as e:
        _state["err"] = str(e)[:200]
    _state["last"] = now


def focus(coin=None):
    if coin:
        coin = X.norm(coin)
        _state.update(pin=coin if coin in COINS else None, focus=coin, focus_why="בחרת את המטבע הזה")
    return _state.get("focus") or "BTC"


def unpin():
    _state["pin"] = None


# every TradingView timeframe: (exchange interval, how many of them make one bar, seconds per bar)
TFMAP = {"1m": ("1m", 1, 60), "3m": ("1m", 3, 180), "5m": ("5m", 1, 300), "15m": ("15m", 1, 900), "30m": ("30m", 1, 1800),
         "1h": ("1h", 1, 3600), "2h": ("1h", 2, 7200), "4h": ("4h", 1, 14400), "6h": ("1h", 6, 21600), "12h": ("4h", 3, 43200),
         "1d": ("1D", 1, 86400), "3d": ("1D", 3, 259200), "1w": ("1W", 1, 604800), "1M": ("1M", 1, 2592000)}


def hist(coin, tf="1h", end=0, bars=500):
    """Candles for any timeframe; the ones the exchange lacks are built from smaller candles (UTC-aligned)."""
    base, k, sec = TFMAP.get(tf, TFMAP["1h"])
    rows, src = X.chart_history(coin, base, end, min(1500, bars * k))
    if k == 1 or not rows:
        return rows, src
    out = {}
    for t, o, h, l, c, v in rows:
        b = int(t // sec * sec)
        r = out.get(b)
        if r is None:
            out[b] = [b, o, h, l, c, v]
        else:
            r[2] = max(r[2], h); r[3] = min(r[3], l); r[4] = c; r[5] += v
    return [out[b] for b in sorted(out)], src


def candles(coin, tf="1h", end=0, bars=500):
    """Plain candles for scrolling back in time (the chart asks for older bars as you drag left)."""
    rows, src = hist(X.norm(coin), tf, end, bars)
    return dict(candles=[r for r in rows if not end or r[0] < end], source=src)


def view(coin, tf="1h"):
    """What the agent draws on the chart for one coin."""
    coin = X.norm(coin)
    rows, src = hist(coin, tf, 0, 500)
    if not rows:
        return dict(error="אין נתוני גרף")
    import pandas as pd
    a = np.array(rows, dtype=float)
    df = pd.DataFrame(a[:, 1:6], columns=["open", "high", "low", "close", "volume"], index=pd.to_datetime(a[:, 0].astype("int64"), unit="s"))
    c = consult(coin) if coin in COINS else None
    lines, zones = [], []
    if tf == "1h":
        p = AL.params(); at = AL.line(df, p["period"], p["coeff"])
        lines.append(dict(name="AlphaTrend", color="#00b8d4", pts=[[int(t), round(float(v), 8)] for t, v in zip(a[:, 0], at.values) if v]))
        lines.append(dict(name="AlphaTrend (לפני 2 נרות)", color="#ff6d00", dashed=True,
                          pts=[[int(t), round(float(v), 8)] for t, v in zip(a[:, 0], at.shift(2).values) if v and not np.isnan(v)]))
    if c:
        zones += [dict(price=c["break_up"], color="#2962ff", label="פריצה 20 יום ▲"), dict(price=c["break_dn"], color="#2962ff", label="שבירה 20 יום ▼"),
                  dict(price=c["levels"]["hi"], color="#9598a1", label="התנגדות"), dict(price=c["levels"]["lo"], color="#9598a1", label="תמיכה")]
        if tf in ("1d", "3d", "1w", "1M"):
            e = df.close.ewm(span=50, adjust=False).mean()
            lines.append(dict(name="EMA50 יומי (המגמה)", color="#7c4dff", pts=[[int(t), round(float(v), 8)] for t, v in zip(a[:, 0], e.values)]))
    pos = [dict(id=p["id"], side=p["side"], entry=p["entry"], sl=p["sl"], tp=p["tp"], advisor=p["opened_by"], ts=p["ts"])
           for p in _open_on(coin)]
    marks = []
    for h in db.q("SELECT * FROM positions WHERE coin=? ORDER BY ts DESC LIMIT 60", (coin,)):
        marks.append(dict(t=int(h["ts"]), kind="in", side=h["side"], text=("BUY" if h["side"] > 0 else "SELL") + " · " + ADVISORS.get(h["opened_by"], "")))
        if h["status"] == "closed" and h["exit_ts"]:
            marks.append(dict(t=int(h["exit_ts"]), kind="out", side=h["side"], text=f"{'+' if (h['pnl'] or 0) >= 0 else ''}{(h['pnl'] or 0):.2f}$"))
    if coin in COINS:
        from . import sig as SG
        for g in SG.coin_signals(coin):
            marks.append(dict(t=g["t"], kind="sig", side=g["side"], adv=g["adv"],
                              text=("● פעיל " if g["status"] == "live" else "") + f"{g['r']:+.1f}R"))
    return dict(coin=coin, tf=tf, source=src, candles=rows, lines=lines, zones=zones, positions=pos, marks=marks, consult=c)


def state():
    from . import backtest as BT
    acts = db.q("SELECT * FROM actions ORDER BY id DESC LIMIT 60")
    tiles = []
    for coin in COINS:
        c = _cache.get(coin, (0, None))[1]
        o = _open_on(coin)
        tiles.append(dict(coin=coin, price=c and c.get("price"), signal=bool(c and c.get("signal")), trend=c and c.get("trend"),
                          to_break=c and round(c.get("to_break", 9), 1), open=[p["side"] for p in o]))
    return dict(running=running(), account=B.account(), focus=focus(), focus_why=_state.get("focus_why", ""),
                pinned=bool(_state.get("pin")), coins=tiles, positions=B.positions(), history=B.history(), curve=B.curve(),
                log=[dict(id=a["id"], ts=a["ts"], kind=a["agent"], coin=a["coin"], text=a["detail"]) for a in acts],
                backtest=BT.summary(), last=_state.get("last"), err=_state.get("err"))


def levels():
    """20-day high / low per coin from the agent's last consult (the desk's "level" setup)."""
    out = {}
    for coin in COINS:
        c = _cache.get(coin, (0, None))[1]
        if c:
            out[coin] = (c.get("break_up"), c.get("break_dn"))
    return out
