"""Competing analysis agents. Each has its own method and 'voice', reads REAL market data across timeframes,
and forms an opinion: bias (+1 long / -1 short / 0 flat), confidence 0-100, and a short Hebrew reason.
A judge weighs the votes, the Skeptic can veto, and the Levels agent supplies entry / stop / target.
Opinions feel like independent views, but every one is grounded in numbers — never invented."""
import numpy as np
import pandas as pd
from . import exchanges as X

TFS = ["15min", "1h", "4h"]
TF_HE = {"15min": "15 דקות", "1h": "שעה", "4h": "4 שעות"}


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(c, n=14):
    d = c.diff(); up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def atr(df, n=14):
    pc = df.close.shift()
    tr = pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def _pick(frames, *keys):
    for k in keys:
        if k in frames:
            return frames[k]
    return next(iter(frames.values()))


def _frames(symbol):
    out = {}
    for tf in TFS:
        df = X.candles(symbol, tf, 300)
        if df is not None:
            out[tf] = df
    return out


# ---------------- individual agents -----------------------------------------
def agent_trend(frames):
    """Trend Rider — follows EMA structure. Agrees with itself across timeframes = high confidence."""
    votes, notes = [], []
    for tf, df in frames.items():
        c = df.close; e50, e200 = ema(c, 50).iloc[-1], ema(c, 200).iloc[-1]
        up = c.iloc[-1] > e50 > e200; dn = c.iloc[-1] < e50 < e200
        v = 1 if up else -1 if dn else (1 if c.iloc[-1] > e50 else -1) * 0.4
        votes.append(v)
        notes.append(f"{TF_HE[tf]}: {'מעל' if c.iloc[-1] > e50 else 'מתחת'} EMA50")
    bias = int(np.sign(sum(votes))) if votes else 0
    agree = abs(sum(votes)) / (len(votes) or 1)
    conf = round(min(95, 40 + 55 * agree))
    return dict(name="רוכב המגמה", emoji="📈", bias=bias, conf=conf if bias else 20,
                say=("כל הטיים-פריימים מיושרים " + ("למעלה" if bias > 0 else "למטה")) if agree > 0.8
                    else "המגמה לא אחידה בין הטיים-פריימים", detail=" · ".join(notes))


def agent_momentum(frames, ctx):
    """Momentum — RSI, rate of change, and funding/OI pressure."""
    df = _pick(frames, "1h")
    c = df.close; r = rsi(c).iloc[-1]; roc = 100 * (c.iloc[-1] / c.iloc[-13] - 1) if len(c) > 13 else 0
    fund = ctx.get("funding", 0)
    score = (r - 50) / 50 + np.clip(roc / 5, -1, 1)
    bias = 1 if score > 0.3 else -1 if score < -0.3 else 0
    conf = round(min(92, 35 + 30 * abs(score) + 15 * (abs(roc) > 3)))
    say = f"RSI {r:.0f}, שינוי 13 נרות {roc:+.1f}%"
    if abs(fund) > 0.05:
        say += f" · מימון {fund:+.3f}% (עומס {'לונגים' if fund > 0 else 'שורטים'})"
    return dict(name="מומנטום", emoji="⚡", bias=bias, conf=conf if bias else 25, say=say,
                detail=f"RSI(14)={r:.1f} · ROC(13)={roc:+.2f}% · funding={fund:+.3f}%")


def agent_flow(frames, ctx):
    """Order Flow — book imbalance + where volume sits + funding crowding."""
    imb = ctx.get("book_imbalance", 0)
    df = _pick(frames, "15min")
    up_vol = df.volume[df.close >= df.open].tail(20).sum(); dn_vol = df.volume[df.close < df.open].tail(20).sum()
    flow = (up_vol - dn_vol) / (up_vol + dn_vol) if up_vol + dn_vol else 0
    score = 0.6 * imb + 0.4 * flow
    bias = 1 if score > 0.12 else -1 if score < -0.12 else 0
    conf = round(min(88, 35 + 120 * abs(score)))
    return dict(name="זרימת פקודות", emoji="🌊", bias=bias, conf=conf if bias else 25,
                say=f"ספר הפקודות {'נוטה לקונים' if imb > 0 else 'נוטה למוכרים'} ({imb:+.0%}), נפח 20 נרות {'ירוק' if flow > 0 else 'אדום'}",
                detail=f"book imbalance={imb:+.2%} · vol flow={flow:+.2%}")


def agent_levels(frames):
    """Levels — recent swing high/low (Donchian) for entry zone, stop and targets. Also votes on breakout."""
    df = _pick(frames, "4h", "1h")
    c = df.close.iloc[-1]; a = atr(df).iloc[-1]
    hi = df.high.rolling(40).max().iloc[-2]; lo = df.low.rolling(40).min().iloc[-2]
    near_hi = (hi - c) / a if a else 9; near_lo = (c - lo) / a if a else 9
    bias = 1 if c > hi else -1 if c < lo else (1 if near_lo < near_hi else -1) * 0.5
    bias = int(np.sign(bias)) if abs(bias) >= 1 else (1 if near_lo < near_hi else -1)
    conf = round(min(85, 45 + 20 * (c > hi or c < lo)))
    return dict(name="רמות מחיר", emoji="📏", bias=bias, conf=conf,
                say=(f"פרץ את השיא ({hi:.4g})" if c > hi else f"שבר את השפל ({lo:.4g})" if c < lo
                     else f"בין תמיכה {lo:.4g} להתנגדות {hi:.4g}"),
                detail=f"range40 {lo:.4g}–{hi:.4g} · ATR {a:.4g}",
                levels=dict(atr=float(a), hi=float(hi), lo=float(lo), price=float(c)))


def agent_skeptic(frames, ctx, others):
    """The Skeptic — looks for reasons NOT to trade. Can veto. Bias is the side it would AVOID."""
    risks = []; block = 0
    fund = ctx.get("funding", 0); turn = ctx.get("turnover", 0)
    df = _pick(frames, "1h")
    r = rsi(df.close).iloc[-1]
    biases = [o["bias"] for o in others if o["bias"]]
    if biases and len(set(np.sign(biases))) > 1:
        risks.append("הסוכנים חלוקים בכיוון"); block += 35
    if abs(fund) > 0.1:
        risks.append(f"מימון קיצוני {fund:+.3f}% — הצד עמוס, סכנת סקוויז"); block += 30
    if turn and turn < 2_000_000:
        risks.append("נזילות נמוכה — החלקה גדולה"); block += 40
    if r > 78 or r < 22:
        risks.append(f"RSI קיצוני ({r:.0f}) — מתוח מדי לכניסה"); block += 25
    c = df.close; e200 = ema(c, 200).iloc[-1]
    if abs(c.iloc[-1] / e200 - 1) > 0.25:
        risks.append("המחיר רחוק מאוד מהממוצע — נטייה לחזרה"); block += 20
    block = min(95, block)
    return dict(name="הספקן", emoji="🛡️", bias=0, conf=block, veto=block >= 60,
                say="הכל נראה תקין, אין סיבה חזקה להימנע" if not risks else "; ".join(risks),
                detail=f"ציון חסימה {block}/100", risks=risks)


# ---------------- the judge -------------------------------------------------
def analyze(symbol):
    frames = _frames(symbol)
    if not frames:
        return dict(error="לא נמצאו נתונים למטבע הזה ב-MEXC/Bybit. בדוק את השם (למשל SOL, PEPE, BTC).")
    ctx = X.context(symbol)
    a_trend = agent_trend(frames); a_mom = agent_momentum(frames, ctx)
    a_flow = agent_flow(frames, ctx); a_lv = agent_levels(frames)
    core = [a_trend, a_mom, a_flow, a_lv]
    a_skep = agent_skeptic(frames, ctx, core)
    agents = core + [a_skep]
    # weighted vote (confidence as weight); skeptic doesn't vote direction, it can veto
    score = sum(o["bias"] * o["conf"] for o in core)
    wsum = sum(o["conf"] for o in core) or 1
    direction = int(np.sign(score))
    strength = abs(score) / wsum                       # 0..1 agreement*confidence
    agree = sum(1 for o in core if o["bias"] == direction and direction)
    lv = a_lv["levels"]; price = ctx.get("price") or lv["price"]; atr_v = lv["atr"]
    verdict = dict(symbol=X._norm(symbol), source=ctx.get("source"), price=price, ctx=ctx,
                   agents=agents, score=round(100 * score / wsum), agree=agree)
    if a_skep["veto"]:
        verdict.update(action="no_trade", reason=f"הספקן חסם: {a_skep['say']}", strength=round(100 * strength))
        return verdict
    if direction == 0 or agree < 2 or strength < 0.25:
        verdict.update(action="no_trade", reason="אין הסכמה מספקת בין הסוכנים — עדיף להמתין", strength=round(100 * strength))
        return verdict
    side = direction
    sl_d = max(1.5 * atr_v, 0.004 * price)
    tp_d = (2.0 + strength) * sl_d                     # 2R..3R by conviction
    entry = price
    sl = entry - side * sl_d; tp = entry + side * tp_d
    verdict.update(action="trade", side=side, entry=float(entry), sl=float(sl), tp=float(tp),
                   rr=round(tp_d / sl_d, 2), strength=round(100 * strength),
                   reason=f"{agree} מתוך 4 הסוכנים מסכימים ל{'לונג' if side > 0 else 'שורט'} בביטחון ממוצע {round(wsum/4)}%",
                   tf="4h" if "4h" in frames else "1h")
    return verdict
