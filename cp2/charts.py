"""Chart payloads for the paper desk: up to six symbols, with BUY/SELL/STOP/TP markers.

Candles default to a deterministic synthetic series so the desk renders without an exchange.
Live candles are optional and labeled. Replay mode never writes to the database.
"""
import random, time

DEFAULTS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "BNB"]
_BUY = "#3dff9a"
_SELL = "#ff4d6d"
_STOP = "#ffb020"
_TP = "#3ee0ff"


def flat_positions(books):
    out = []
    for b in books:
        for p in b.get("positions") or []:
            out.append(p)
    return out


def summary(books):
    from . import risk
    equity = sum(float(b.get("equity") or 0) for b in books)
    start = sum(float(b.get("start") or 0) for b in books)
    peak = sum(float((b.get("risk") or {}).get("peak") or b.get("equity") or 0) for b in books)
    heat = max((float((b.get("risk") or {}).get("heat_pct") or 0) for b in books), default=0.0)
    cap = risk.limits()["max_heat_pct"]
    dd = 100.0 * (1 - equity / peak) if peak > 0 else 0.0
    return dict(equity=round(equity, 2), start=round(start, 2), peak=round(peak, 2),
                drawdown_pct=round(max(0.0, dd), 2), heat_pct=round(heat, 2), heat_cap=cap,
                open=sum(len(b.get("positions") or []) for b in books))


def symbols(books, limit=6):
    out = []
    for p in flat_positions(books):
        if p["coin"] not in out:
            out.append(p["coin"])
    for c in DEFAULTS:
        if len(out) >= limit:
            break
        if c not in out:
            out.append(c)
    return out[:limit]


def load_live(coin):
    """Exchange candles when they answer quickly; otherwise the synthetic series."""
    try:
        from coinpilot import data as X
        rows, src = X.chart_history(coin, "1h", 0, 160)
        if rows and len(rows) > 10:
            out = [dict(time=int(r[0]), open=float(r[1]), high=float(r[2]), low=float(r[3]), close=float(r[4])) for r in rows]
            return out, src or "live"
    except Exception:
        pass
    return synthetic(coin)


def synthetic(coin, n=120, now=None):
    now = int(now or time.time())
    end = now - now % 3600
    rng = random.Random(coin)
    px = 20.0 + (sum(ord(ch) for ch in coin) % 400)
    rows = []
    for i in range(n):
        t = end - (n - 1 - i) * 3600
        o = px
        c = max(0.01, px * (1 + rng.uniform(-0.012, 0.014)))
        h = max(o, c) * (1 + rng.uniform(0, 0.006))
        l = min(o, c) * (1 - rng.uniform(0, 0.006))
        rows.append(dict(time=t, open=round(o, 6), high=round(h, 6), low=round(l, 6), close=round(c, 6)))
        px = c
    return rows, "synthetic"


def _snap(ts, candles):
    if not candles:
        return int(ts)
    return min(candles, key=lambda c: abs(c["time"] - int(ts)))["time"]


def _marker(ts, text, candles):
    up = text in ("BUY", "TP")
    color = {"BUY": _BUY, "SELL": _SELL, "STOP": _STOP, "TP": _TP}[text]
    return dict(time=_snap(ts, candles), position="belowBar" if text in ("BUY", "TP") else "aboveBar",
                shape="arrowUp" if up else "arrowDown", color=color, text=text)


def _lines(t):
    lines = [
        dict(price=t["entry"], title="ENTRY", color="#7aa2ff"),
        dict(price=t["sl"], title="STOP", color=_STOP),
    ]
    if t.get("tp"):
        lines.append(dict(price=t["tp"], title="TP", color=_TP))
    return lines


def _exit_text(t):
    reason = t.get("reason") or ""
    if "סטופ" in reason or "stop" in reason.lower():
        return "STOP"
    if "יעד" in reason or reason.upper() == "TP":
        return "TP"
    return "SELL" if t["side"] > 0 else "BUY"


def for_books(books, candle_fn, closed=(), limit=6, now=None):
    """One chart per symbol. `candle_fn(coin) -> (candles, source)`."""
    held = {p["coin"]: p for p in flat_positions(books)}
    out = []
    for coin in symbols(books, limit):
        candles, src = candle_fn(coin)
        marks = []
        lines = []
        pos = held.get(coin)
        if pos:
            marks.append(_marker(pos["ts"], "BUY" if pos["side"] > 0 else "SELL", candles))
            lines = _lines(pos)
        for t in closed:
            if t.get("coin") != coin or not t.get("exit_ts"):
                continue
            marks.append(_marker(t["ts"], "BUY" if t["side"] > 0 else "SELL", candles))
            marks.append(_marker(t["exit_ts"], _exit_text(t), candles))
        marks.sort(key=lambda m: m["time"])
        out.append(dict(coin=coin, source=src, candles=candles, markers=marks, lines=lines,
                        position=pos))
    return out


def replay_fixture(now=None):
    """A fixed paper scene for screenshots and empty-desk demos. Nothing is stored."""
    now = int(now or time.time())
    charts = []
    positions = []
    stories = {
        "BTC": dict(side=1, sl_pct=0.03, tp_pct=0.06, r=0.8, upnl=86.4, book="swing", method="rider", lev=3),
        "ETH": dict(side=-1, sl_pct=0.025, tp_pct=0.05, r=-0.35, upnl=-22.1, book="quick", method="quick", lev=5),
    }
    for coin in DEFAULTS:
        candles, _ = synthetic(coin, 100, now)
        last = candles[-1]["close"]
        entry_bar = candles[-16]
        marks, lines, pos = [], [], None
        if coin in stories:
            st = stories[coin]
            entry = entry_bar["close"]
            sl = round(entry * (1 - st["side"] * st["sl_pct"]), 6)
            tp = round(entry * (1 + st["side"] * st["tp_pct"]), 6)
            pos = dict(coin=coin, book=st["book"], method=st["method"], side=st["side"], entry=entry, sl=sl, tp=tp,
                       ts=entry_bar["time"], r=st["r"], upnl=st["upnl"], qty=round(500 / entry, 6), lev=st["lev"],
                       last_px=last, risk_usd=15.0, status="open")
            marks.append(_marker(pos["ts"], "BUY" if st["side"] > 0 else "SELL", candles))
            lines = _lines(pos)
            positions.append(pos)
        if coin == "SOL":
            stopped = candles[-28]
            marks.append(_marker(stopped["time"], "BUY", candles))
            marks.append(_marker(candles[-22]["time"], "STOP", candles))
        charts.append(dict(coin=coin, source="replay", candles=candles, markers=marks, lines=lines, position=pos))
    agents = [
        dict(id="entry", name="Entry", signal="WATCH", tone="ok",
             reason="Replay: BTC daily close is through the 30-day high and above EMA50. No new entry while that position is open.",
             status="watching the daily channel"),
        dict(id="exit", name="Exit", signal="TRAIL", tone="ok",
             reason="BTC reached +1R on a prior day, so the stop now sits at the entry. ETH still uses its opening stop.",
             status="break-even armed on BTC"),
        dict(id="risk", name="Risk", signal="OK", tone="ok",
             reason="Open heat is 4.2% of equity. The cap is 6%. The kill switch is off.",
             status="heat 4.2 / 6"),
        dict(id="trend", name="Trend", signal="LONG", tone="ok",
             reason="Trend Rider is long BTC. The other four names are below their 30-day high, so they stay flat.",
             status="1 long, 0 short"),
        dict(id="momentum", name="Momentum", signal="FLAT", tone="info",
             reason="The 1-hour momentum rule is experimental and is flat. It failed the doubled-fee test, so it does not override the swing book.",
             status="no 24h break with volume"),
        dict(id="news", name="News", signal="OFF", tone="info",
             reason="No model is deciding trades. This panel only explains the rules. It cannot place, change, or close an order.",
             status="explain only"),
    ]
    feed = [
        dict(ts=now - 3600, module="exit", action="breakeven", coin="BTC",
             text="Exit moved the BTC stop to the entry after +1R."),
        dict(ts=now - 86400, module="risk", action="reject", coin="SOL",
             text="Risk rejected a third swing entry: heat would have passed the cap."),
        dict(ts=now - 3 * 86400, module="exit", action="close", coin="SOL",
             text="SOL stopped out. Fill at the stop."),
        dict(ts=now - 4 * 86400, module="entry", action="open", coin="BTC",
             text="Entry opened BTC long at the daily close, stop 2×ATR."),
    ]
    summary = dict(equity=3048.2, start=3000, peak=3210, drawdown_pct=5.04, heat_pct=4.2, heat_cap=6, open=2)
    return dict(replay=True, charts=charts, positions=positions, agents=agents, events=feed, summary=summary,
                ts=now)
