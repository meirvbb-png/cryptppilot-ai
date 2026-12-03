"""Signal engine: scans every liquid Bybit coin on each closed candle with the strategies that passed the
multi-coin research, records each signal (entry / stop / target / expiry) and tracks it on 1-minute data until
the target, the stop or the expiry. The same research functions are used live (research/bt/strategies.py)."""
import asyncio, json, logging, sys, time
from pathlib import Path
import numpy as np
from . import bybit as B, config as C, store as db

RS = None


def _rs():
    """Load the research strategy registry lazily — it lives in research/bt and is only needed by the live
    scanner. The analyzer runs without it, so a cloud host that ships only the app won't crash on import."""
    global RS
    if RS is None:
        sys.path.insert(0, str(C.ROOT / "research"))
        from bt import strategies as _RS
        RS = _RS
    return RS

log = logging.getLogger("signals")

# Strategies that passed research/run_signals.py (see SIGNALS_REPORT.md). verdict: "pass" | "marginal" | "fail".
# Only "pass"/"marginal" are scanned; "fail" styles are listed in the app with their test result and no signals.
def _b(coins, trades, avg_r, prof, is_pct, oos_pct, luck_p=None):
    return dict(coins=coins, trades=trades, oos_avg_r=avg_r, pct_coins_profit=prof, is_pct=is_pct, oos_pct=oos_pct, luck_p=luck_p)


SPECS = [   # research/SIGNALS_REPORT.md - 59 coins, params chosen on the first 6 months, results = last 6 months;
            # luck_p = jesse stationary-bootstrap p-value of the out-of-sample position returns (< 0.05 = unlikely luck)
    dict(id="swing_donchian_fut", style="swing", strategy="Donchian_TSMOM", tf="4h", markets=["futures"],
         params=dict(n=55, sl_atr=2.0, tp_atr=10.0, hold=300, trend=200), verdict="marginal",
         bench=_b(59, 1016, 0.12, 56, 1.7, 2.0, 0.82),
         desc="פריצת ערוץ 55 נרות 4h בכיוון EMA200, לונג ושורט. סטופ 2×ATR, יעד 10×ATR, יציאה גם בשבירת ערוץ 27 נרות נגדי."),
    dict(id="swing_ema_fut", style="swing", strategy="EMA_Cross_TSMOM", tf="4h", markets=["futures"],
         params=dict(fast=20, slow=200, sl_atr=2.0, tp_atr=10.0, hold=300), verdict="marginal",
         bench=_b(59, 446, 0.10, 54, 1.7, 0.8, 0.058),
         desc="חציית EMA20/EMA200 על 4h, לונג ושורט. סטופ 2×ATR, יעד 10×ATR, יציאה בחצייה נגדית."),
    dict(id="swing_donchian_spot", style="swing", strategy="Donchian_TSMOM", tf="4h", markets=["spot"],
         params=dict(n=55, sl_atr=3.0, tp_atr=6.0, hold=300, trend=100), verdict="marginal",
         bench=_b(59, 605, 0.17, 61, -0.2, 1.8, 0.076),
         desc="פריצת ערוץ 55 נרות 4h מעל EMA100, קנייה בלבד. סטופ 3×ATR, יעד 6×ATR."),
    dict(id="swing_ema_spot", style="swing", strategy="EMA_Cross_TSMOM", tf="4h", markets=["spot"],
         params=dict(fast=20, slow=200, sl_atr=2.0, tp_atr=10.0, hold=300), verdict="pass",
         bench=_b(59, 249, 0.31, 59, 0.3, 1.3, 0.013),
         desc="חציית EMA20 מעל EMA200 על 4h, קנייה בלבד. סטופ 2×ATR, יעד 10×ATR, יציאה בחצייה נגדית."),
    # experimental: failed the multi-coin test, scanned ONLY if the user switches it on (for demo practice)
    dict(id="scalp_ict_fut", style="scalp", strategy="ICT_Checklist", tf="5min", markets=["futures"],
         params=dict(rr=3.0, min_sl_pct=0.004, htf="4h", hold=288), verdict="experimental",
         bench=_b(59, 431, -0.139, 37.3, -0.91, -1.02, 0.249),
         desc="הצ'קליסט ICT שלך על 5 דקות (סוויפ, MSS, BB, FVG, פרימיום/דיסקאונט). עסקאות קצרות. נכשל בבדיקה על 59 מטבעות, לתרגול בדמו בלבד."),
    # tested and failed -> shown in the app with the result, never scanned
    dict(id="day_best", style="day", strategy="Trend_Pullback", tf="1h", markets=["futures", "spot"], params={},
         verdict="fail", bench=_b(59, 3292, 0.00, 49, -3.0, 0.1),
         desc="הטובה מבין 4 אסטרטגיות יומיות (15m/1h): הפסידה בחצי הראשון של השנה ויצאה 0 בשני. שאר היומיות הפסידו בשתי התקופות."),
    dict(id="scalp_best", style="scalp", strategy="HB_Bollinger", tf="5min", markets=["futures", "spot"], params={},
         verdict="fail", bench=_b(59, 48112, -0.07, 0, -64.4, -59.6),
         desc="כל 3 אסטרטגיות הסקאלפ (5m) הפסידו על כל 59 המטבעות: העמלות על אלפי עסקאות מוחקות את החשבון."),
]
STYLE_HE = {"scalp": "סקאלפ", "day": "יומי", "swing": "סווינג"}
STATE = {"universe": {}, "tickers": {}, "last_scan": {}, "errors": [], "started": time.time(), "scanning": None}


def _fees(market, side, entry, exit_px, reason, hours):
    f = C.FEES[market]
    fee_in = entry * f["taker"] + entry * C.SLIP
    fee_out = exit_px * (f["maker"] if reason == "tp" else f["taker"]) + (0 if reason == "tp" else exit_px * C.SLIP)
    fund = entry * C.FUNDING_8H * hours / 8 if market == "futures" else 0.0
    return fee_in + fee_out + fund


def close_signal(s, exit_px, reason, at_ts):
    risk = abs(s["entry"] - s["sl"])
    gross = s["side"] * (exit_px - s["entry"])
    cost = _fees(s["market"], s["side"], s["entry"], exit_px, reason, (at_ts - s["ts"]) / 3600)
    r = (gross - cost) / risk if risk > 0 else 0.0
    pnl_pct = 100 * (gross - cost) / s["entry"]
    db.x("UPDATE signals SET status=?, exit_ts=?, exit_px=?, r_mult=?, pnl_pct=? WHERE id=?",
         (reason, at_ts, exit_px, round(r, 3), round(pnl_pct, 3), s["id"]))


def walk(s, bars, now):
    """bars: 1m [start_ms, o, h, l, c]. Returns (reason, price, ts) or None. Stop is checked first in a minute."""
    side, sl, tp = s["side"], s["sl"], s["tp"]
    best = s["best_r"] or 0.0; risk = abs(s["entry"] - sl) or 1e-12
    for t, o, h, l, c in bars:
        ts = t / 1000
        if ts < s["ts"] - 60:
            continue
        if ts >= s["expires"]:
            return ("expired", o, ts), best
        if (side > 0 and l <= sl) or (side < 0 and h >= sl):
            px = o if (side > 0 and o <= sl) or (side < 0 and o >= sl) else sl      # gap through the stop
            return ("sl", px, ts + 60), best
        if (side > 0 and h >= tp) or (side < 0 and l <= tp):
            return ("tp", tp, ts + 60), best
        best = max(best, side * ((h if side > 0 else l) - s["entry"]) / risk)
    if now >= s["expires"] and len(bars):
        return ("expired", bars[-1][4], now), best
    return None, best


def track_once(now=None):
    now = now or time.time()
    for s in db.q("SELECT * FROM signals WHERE status='active'"):
        try:
            since = (s["last_check"] or s["ts"]) - 120
            bars = B.minute_range(s["market"], s["symbol"], since * 1000)
            if bars is None:
                continue
            res, best = walk(s, bars, now)
            last = float(bars[-1][4])
            db.x("UPDATE signals SET last_px=?, last_check=?, best_r=? WHERE id=?", (last, now, round(best, 3), s["id"]))
            if res:
                close_signal(dict(s, best_r=best), res[1], res[0], res[2])
        except Exception as e:
            log.warning("track %s: %s", s["symbol"], e)


def evaluate(spec, df):
    f = _rs().REGISTRY[spec["strategy"]][0]
    a = f(df, spec["tf"], **spec["params"])
    i = len(df) - 1
    return dict(sig=int(a["sig"][i]), sl_d=float(a["sl_d"][i]), tp_d=float(a["tp_d"][i]),
                hold_min=int(a["hold"][i]), bar_time=str(df.index[i]),
                exit_l=bool(a["exit_l"][i]), exit_s=bool(a["exit_s"][i]))


def exit_on_signal(spec, market, sym, r, price, now):
    """The strategy's own exit (e.g. opposite EMA cross) closes an open signal, as in the backtest."""
    for s in db.q("SELECT * FROM signals WHERE status='active' AND symbol=? AND market=? AND strategy=?", (sym, market, spec["id"])):
        if (s["side"] > 0 and r["exit_l"]) or (s["side"] < 0 and r["exit_s"]):
            close_signal(s, price, "exit", now)


def issue(spec, market, sym, r, price, ctx, now):
    side = r["sig"]
    if side == 0 or (market == "spot" and side < 0) or r["sl_d"] <= 0 or price <= 0:
        return None
    if db.q("SELECT id FROM signals WHERE status='active' AND symbol=? AND market=? AND strategy=?", (sym, market, spec["id"])):
        return None
    sl = price - side * r["sl_d"]; tp = price + side * r["tp_d"]
    if sl <= 0 or tp <= 0:
        return None
    try:
        return db.x("""INSERT INTO signals(ts,symbol,market,style,strategy,tf,side,entry,sl,tp,rr,expires,last_px,last_check,
                       bar_time,context) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (now, sym, market, spec["style"], spec["id"], spec["tf"], side, price, sl, tp,
                     round(r["tp_d"] / r["sl_d"], 2), now + r["hold_min"] * 60, price, now, r["bar_time"], json.dumps(ctx)))
    except Exception:          # same candle already recorded (unique index)
        return None


def scan(spec, now=None):
    now = now or time.time()
    STATE["scanning"] = spec["id"]; n_sig = 0
    for market in spec["markets"]:
        uni = STATE["universe"].get(market) or []
        tk = STATE["tickers"].get(market) or {}
        frames, meta = {}, {}
        for u in uni:
            try:
                df = B.klines(market, u["symbol"], spec["tf"], limit=1000 if spec["tf"] == "5min" else 400, now=now)
                if df is not None and len(df) >= 260:
                    frames[u["symbol"]] = df; meta[u["symbol"]] = u
            except Exception as e:
                STATE["errors"] = (STATE["errors"] + [f"{u['symbol']} {spec['tf']}: {e}"])[-20:]
        if spec["strategy"] == "PINE":                    # one PineTS run for every coin
            from . import pine
            try:
                results = pine.evaluate_many(spec, frames)
            except Exception as e:
                STATE["errors"] = (STATE["errors"] + [f"Pine {spec.get('name')}: {e}"])[-20:]; results = {}
        else:
            results = {}
            for sym, df in frames.items():
                try:
                    results[sym] = evaluate(spec, df)
                except Exception as e:
                    STATE["errors"] = (STATE["errors"] + [f"{sym} {spec['tf']}: {e}"])[-20:]
        for sym, r in results.items():
            try:
                u, t = meta[sym], tk.get(sym, {})
                price = float(t.get("lastPrice") or frames[sym].close.iloc[-1])
                if r["exit_l"] or r["exit_s"]:
                    exit_on_signal(spec, market, sym, r, price, time.time())
                if r["sig"] == 0:
                    continue
                ctx = dict(chg24=100 * float(t.get("price24hPcnt") or 0), turnover=u["turnover"],
                           funding=100 * float(t.get("fundingRate") or 0) if market == "futures" else None,
                           oi=float(t.get("openInterestValue") or 0) if market == "futures" else None,
                           long_ratio=B.long_short(sym) if market == "futures" else None)
                if issue(spec, market, sym, r, price, ctx, time.time()):
                    n_sig += 1
            except Exception as e:
                STATE["errors"] = (STATE["errors"] + [f"{sym} {spec['tf']}: {e}"])[-20:]
    STATE["last_scan"][spec["id"]] = dict(ts=time.time(), signals=n_sig,
                                          coins=sum(len(STATE["universe"].get(m) or []) for m in spec["markets"]))
    STATE["scanning"] = None
    log.info("scan %s: %d new signals", spec["id"], n_sig)


def refresh_universe():
    for m in ("futures", "spot"):
        try:
            STATE["universe"][m] = B.universe(m)
        except Exception as e:
            STATE["errors"] = (STATE["errors"] + [f"universe {m}: {e}"])[-20:]


def refresh_tickers():
    for m in ("futures", "spot"):
        try:
            STATE["tickers"][m] = B.tickers(m)
        except Exception as e:
            STATE["errors"] = (STATE["errors"] + [f"tickers {m}: {e}"])[-20:]


def all_specs():
    from . import pine
    return SPECS + pine.specs()


def active_specs():
    off = db.get_setting("disabled", []) or []
    exp_on = db.get_setting("experimental_on", []) or []
    return [s for s in all_specs() if (s["verdict"] in ("pass", "marginal") and s["id"] not in off)
            or (s["verdict"] == "experimental" and s["id"] in exp_on)]


async def track_loop():
    """Demo-portfolio trades and signals are followed every 20 s, independent of the (slow) coin scans."""
    from . import paper
    while True:
        try:
            await asyncio.to_thread(paper.track_once)
        except Exception as e:
            log.warning("paper track: %s", e)
        await asyncio.sleep(20)


async def run():
    await asyncio.to_thread(refresh_universe); await asyncio.to_thread(refresh_tickers)
    last_uni = time.time(); done = {}
    while True:
        now = time.time()
        if now - last_uni > 6 * 3600:
            await asyncio.to_thread(refresh_universe); last_uni = now
        await asyncio.to_thread(refresh_tickers)
        for spec in active_specs():
            sec = B.TF_SEC[spec["tf"]]
            bar = int((now - 20) // sec)                        # 20 s after the candle closes
            if done.get(spec["id"]) != bar:
                done[spec["id"]] = bar
                await asyncio.to_thread(scan, spec)
        await asyncio.to_thread(track_once)
        await asyncio.sleep(30)


def stats(rows):
    closed = [r for r in rows if r["status"] != "active" and r["r_mult"] is not None]
    rs = np.array([r["r_mult"] for r in closed], float)
    wins = rs[rs > 0]; losses = rs[rs <= 0]
    return dict(n=len(closed), active=sum(r["status"] == "active" for r in rows),
                win=round(100 * len(wins) / len(rs), 1) if len(rs) else None,
                avg_r=round(float(rs.mean()), 2) if len(rs) else None, sum_r=round(float(rs.sum()), 2) if len(rs) else 0,
                pf=round(float(wins.sum() / -losses.sum()), 2) if len(losses) and losses.sum() < 0 else None,
                tp=sum(r["status"] == "tp" for r in closed), sl=sum(r["status"] == "sl" for r in closed),
                expired=sum(r["status"] == "expired" for r in closed), exit=sum(r["status"] == "exit" for r in closed))
