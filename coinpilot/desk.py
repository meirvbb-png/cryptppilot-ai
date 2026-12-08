"""⏱️ Day-trade desk — the user's day-trade skills (trader-entry, trader-exit, trader-risk), run on crypto.

Entry Timer (trader-entry): the opening range is the first 15 minutes of the session (default: the New York stock
  open, 9:30 ET — when crypto volume peaks too). The trigger is the first CLOSED 5-minute bar after the range that
  closes above the range high (long) or below the range low (short; crypto can short). A wick is not a trigger, one
  trigger per day, an optional volume check, and only inside the entry window (15 minutes after the open .. 6 hours).
  Or the "level" setup: a closed bar beyond the 20-day high / low.
Exit Planner (trader-exit): the stop at the opening-range midpoint (or the far side of the range, or 1.5 ATR),
  rounded away from the entry; the target at 2R. Refused when the stop is on the wrong side or tighter than 0.05%.
  Flat by 6h25m after the open (15:55 ET), win or lose.
Risk Manager (trader-risk): size = max loss per trade / risk per coin; BLOCK when the loss at the stop measured from
  the higher (long) of the plan's entry and the live price is over the limit, reward:risk under the minimum, today's
  total risk over the daily loss limit, too many trades today, outside the window, a duplicate, or not enough margin.
A PASS is a rules check, not a recommendation. Demo money only, never a real order.
"""
import time, json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from . import data as X, store as db, book as B, alpha as AL

NY = ZoneInfo("America/New_York")
BAR = 300
DEFAULT = dict(session="ny", or_min=15, setup="orb", stop="or-mid", target_r=2.0, vol_x=0.0,
               max_loss=20.0, daily_loss=60.0, max_trades=3, rr_min=1.0)
_cache = {}


def cfg():
    c = dict(DEFAULT)
    try:
        c.update(json.loads(db.get("desk_cfg") or "{}"))
    except Exception:
        pass
    return c


def set_cfg(upd):
    c = cfg()
    for k, v in upd.items():
        if k in DEFAULT and v is not None:
            c[k] = type(DEFAULT[k])(v)
    c["or_min"] = max(5, min(60, int(c["or_min"]) // 5 * 5))
    c["max_loss"] = max(1.0, c["max_loss"]); c["daily_loss"] = max(c["max_loss"], c["daily_loss"])
    c["max_trades"] = max(1, min(20, int(c["max_trades"]))); c["target_r"] = max(0.5, min(10.0, c["target_r"]))
    db.put("desk_cfg", json.dumps(c)); _cache.clear()
    return c


def session_open(now, c):
    """Unix time of the latest session open at or before `now` (today's if it has opened, else yesterday's)."""
    if c["session"] == "utc":
        d = datetime.fromtimestamp(now, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        return int(d.timestamp())
    d = datetime.fromtimestamp(now, NY).replace(hour=9, minute=30, second=0, microsecond=0)
    if d.timestamp() > now:
        d -= timedelta(days=1)
    return int(d.timestamp())


def _hm(ts):
    return datetime.fromtimestamp(ts, ZoneInfo("Asia/Jerusalem")).strftime("%H:%M")


def _today_desk(open_ts):
    return db.q("SELECT * FROM positions WHERE opened_by='day' AND ts>=?", (open_ts,))


def check(coin, now=None, levels=None):
    """Entry Timer + Exit Planner + Risk Manager for one coin. Information only."""
    now = now or time.time(); c = cfg(); coin = X.norm(coin)
    key = (coin, int(now // 30))
    if key in _cache:
        return _cache[key]
    o = session_open(now, c); or_end = o + c["or_min"] * 60; win_end = o + 6 * 3600; flat = o + 6 * 3600 + 25 * 60
    rows, src = X.chart_history(coin, "5m", 0, 330)
    r = dict(coin=coin, cfg=c, open=o, or_end=or_end, win_end=win_end, flat=flat, src=src, now=int(now),
             open_hm=_hm(o), or_end_hm=_hm(or_end), win_end_hm=_hm(win_end), flat_hm=_hm(flat))
    if not rows:
        r.update(status="nodata", say="אין נרות 5 דקות כרגע"); return r
    live = rows[-1][4]; r["price"] = live
    if now >= flat:
        nxt = o + 86400 if c["session"] == "utc" else session_open(now + 86400, c)
        r.update(status="closed", say=f"הסשן של היום נגמר. הבא נפתח ב-{_hm(nxt)}", next_open=nxt)
    orb = [k for k in rows if o <= k[0] < or_end]
    if now < or_end:
        r.update(status="forming", say=f"טווח הפתיחה נבנה עד {_hm(or_end)} ({len(orb)} מתוך {c['or_min'] // 5} נרות)")
        if orb:
            r.update(or_hi=max(k[2] for k in orb), or_lo=min(k[3] for k in orb))
        _cache[key] = r; return r
    if len(orb) < c["or_min"] // 5:
        r.update(status="nodata", say="חסרים נרות בטווח הפתיחה"); return r
    hi, lo = max(k[2] for k in orb), min(k[3] for k in orb); mid = (hi + lo) / 2
    avgv = sum(k[5] for k in orb) / len(orb) or 1
    r.update(or_hi=hi, or_lo=lo, or_mid=mid)
    lv_hi, lv_lo = (levels or (None, None))
    up, dn = (hi, lo) if c["setup"] == "orb" else (lv_hi, lv_lo)
    r["level_hi"], r["level_lo"] = up, dn
    trig = None
    for k in rows:
        t, cl = k[0], k[4]
        if t < or_end or t + BAR > now or t + BAR > win_end:
            continue
        if c["vol_x"] and k[5] < c["vol_x"] * avgv:
            continue
        if up and cl > up:
            trig = dict(side=1, t=t + BAR, px=cl, vx=round(k[5] / avgv, 2)); break
        if dn and cl < dn:
            trig = dict(side=-1, t=t + BAR, px=cl, vx=round(k[5] / avgv, 2)); break
    last_closed = next((k for k in reversed(rows) if k[0] + BAR <= now), rows[-1])
    if not trig:
        if r.get("status") != "closed":
            if now >= win_end:
                r.update(status="expired", say=f"לא הייתה פריצה עד {_hm(win_end)} — אין עסקה היום")
            else:
                lc = last_closed[4]
                du = (up - lc) / lc * 100 if up else None; dd = (lc - dn) / lc * 100 if dn else None
                near = "למעלה" if du is not None and (dd is None or du <= dd) else "למטה"
                r.update(status="waiting", dist_up=du, dist_dn=dd,
                         say=f"מחכה לנר 5 דקות שייסגר מחוץ לטווח. הכי קרוב: {near} "
                             f"({min(x for x in (du, dd) if x is not None):.2f}%)")
        _cache[key] = r; return r
    side, e = trig["side"], trig["px"]
    if c["stop"] == "or-far":
        sl = lo if side > 0 else hi
    elif c["stop"] == "atr":
        import pandas as pd
        df = pd.DataFrame([k[1:5] for k in rows if k[0] < trig["t"]], columns=["open", "high", "low", "close"])
        a = float(AL.rma(AL.true_range(df), 14).iloc[-1]); sl = e - side * 1.5 * a
    else:
        sl = mid
    risk = side * (e - sl); tp = e + side * c["target_r"] * risk
    plan = dict(side=side, entry=e, sl=sl, tp=tp, risk=risk, t=trig["t"], t_hm=_hm(trig["t"]), vx=trig["vx"])
    if risk <= 0:
        plan["refused"] = "הסטופ בצד הלא נכון של הכניסה"
    elif risk < 0.0005 * e:
        plan["refused"] = "סטופ צמוד מדי (פחות מ-0.05%) — תנודה רגילה תוציא אותך"
    # how it went so far (or how it ended): stop first, then target, else flat at the flat-by time
    res, rr_now = "live", None
    for k in rows:
        if k[0] < trig["t"] or k[0] + BAR > min(now, flat) + BAR:
            continue
        if (side > 0 and k[3] <= sl) or (side < 0 and k[2] >= sl):
            res, rr_now = "stop", -1.0; break
        if (side > 0 and k[2] >= tp) or (side < 0 and k[3] <= tp):
            res, rr_now = "target", c["target_r"]; break
    if res == "live" and risk > 0:
        last = [k for k in rows if k[0] < min(now, flat)][-1][4]
        rr_now = side * (last - e) / risk
        if now >= flat:
            res = "flat"
    plan["result"], plan["r_now"] = res, rr_now
    r["plan"] = plan
    if r.get("status") != "closed":
        r.update(status="triggered", say=f"{'▲ לונג' if side > 0 else '▼ שורט'} — הנר של {_hm(trig['t'] - BAR)} נסגר "
                                         f"{'מעל' if side > 0 else 'מתחת'} לטווח ב-{_hm(trig['t'])}, מחיר {e:,.6g}")
    r["risk"] = gate(coin, plan, live, now, c, o, r)
    _cache[key] = r
    return r


def gate(coin, plan, live, now, c, o, r):
    """trader-risk for the plan: PASS / BLOCK with every reason."""
    why, warn = [], []
    if plan.get("refused"):
        why.append(plan["refused"])
    side, e, sl, tp = plan["side"], plan["entry"], plan["sl"], plan["tp"]
    ref = max(e, live) if side > 0 else min(e, live)          # the worse of the plan's entry and the live price
    rpu = side * (ref - sl)
    qty = c["max_loss"] / plan["risk"] if plan["risk"] > 0 else 0
    loss = qty * rpu if rpu > 0 else 0
    rr = side * (tp - ref) / rpu if rpu > 0 else 0
    if rpu <= 0:
        why.append("המחיר כבר עבר את הסטופ")
    elif loss > c["max_loss"] * 1.0001:
        why.append(f"המחיר זז: ההפסד בסטופ ${loss:.2f} מעל המקסימום ${c['max_loss']:.0f} לעסקה")
    if rr < c["rr_min"]:
        why.append(f"סיכוי:סיכון {rr:.2f} מתחת למינימום {c['rr_min']:.1f}")
    today = _today_desk(o)
    used = sum(p["risk_usd"] or 0 for p in today)
    if used + min(loss, c["max_loss"]) > c["daily_loss"] + 1e-9:
        why.append(f"מגבלת הפסד יומית: כבר בסיכון ${used:.0f} מתוך ${c['daily_loss']:.0f}")
    if len(today) >= c["max_trades"]:
        why.append(f"כבר {len(today)} עסקאות היום (מקסימום {c['max_trades']})")
    if any(p["coin"] == coin for p in today):
        why.append("כבר נכנסת למטבע הזה היום — טריגר אחד ליום")
    if now >= r["win_end"]:
        why.append(f"מחוץ לחלון הכניסות (עד {r['win_end_hm']})")
    if now - plan["t"] > 3 * BAR:
        why.append(f"הטריגר היה ב-{plan['t_hm']} — כניסה מאוחרת היא עסקה אחרת")
    acc = B.account(); notional = qty * ref
    if notional / B.LEV > acc["free"]:
        why.append(f"אין מספיק מרג'ין פנוי (צריך ${notional / B.LEV:.0f}, יש ${acc['free']:.0f})")
    if r["cfg"]["session"] == "ny" and datetime.fromtimestamp(o, NY).weekday() >= 5:
        warn.append("סוף שבוע — בורסת ניו יורק סגורה, הנפח בקריפטו נמוך יותר")
    return dict(ok=not why, why=why, warn=warn, qty=qty, notional=notional, loss=loss, rr=rr, ref=ref,
                used=used, trades=len(today))


def board(coins, levels):
    now = time.time()
    out = []
    for c in coins:
        try:
            out.append(check(c, now, levels.get(c)))
        except Exception as e:
            out.append(dict(coin=c, status="nodata", say=str(e)[:80]))
    return out


def open_demo(coin, levels=None):
    r = check(coin, levels=levels)
    if r.get("status") != "triggered" or "plan" not in r:
        raise ValueError("אין טריגר פעיל במטבע הזה עכשיו")
    g = r["risk"]
    if not g["ok"]:
        raise ValueError("BLOCK: " + " · ".join(g["why"]))
    p = r["plan"]
    v = dict(side=p["side"], entry=g["ref"], sl=p["sl"], tp=p["tp"], risk_usd=r["cfg"]["max_loss"],
             exp_h=max(0.1, (r["flat"] - time.time()) / 3600), style="day")
    why = (f"⏱️ דיי-טרייד: פריצת טווח הפתיחה ({r['open_hm']}-{r['or_end_hm']}) {'למעלה' if p['side'] > 0 else 'למטה'} · "
           f"סטופ באמצע הטווח · יעד {r['cfg']['target_r']:g}R · יוצאים עד {r['flat_hm']}")
    pid = B.open_position(coin, v, "day", why)
    if not pid:
        raise ValueError("התיק לא איפשר לפתוח (מרג'ין או מקסימום עסקאות)")
    _cache.clear()
    return pid
