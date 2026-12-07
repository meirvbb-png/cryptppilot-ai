"""Competing analysis agents. Each has its own method and 'voice', reads REAL market data across timeframes,
and forms an opinion: bias (+1 long / -1 short / 0 flat), confidence 0-100, and a short Hebrew reason.
A judge weighs the votes, the Skeptic can veto, a market-regime gate keeps us from fighting the trend,
and the Levels agent supplies entry / stop / target.
Opinions feel like independent views, but every one is grounded in numbers — never invented."""
import numpy as np
import pandas as pd
from . import data as X
from . import news_llm as NEWS

# trading styles decide which timeframes the agents read and how wide the trade is built
STYLES = {
    "scalp": dict(tfs=["5min", "15min", "1h"], atr=1.2, tp=1.8, he="סקאלפ", exp_h=12),
    "day":   dict(tfs=["15min", "1h", "4h"],  atr=1.5, tp=2.0, he="יומי",  exp_h=72),
    "swing": dict(tfs=["1h", "4h", "1d"],     atr=2.0, tp=2.4, he="סווינג", exp_h=240),
}
DEFAULT_STYLE = "day"
TF_HE = {"5min": "5 דקות", "15min": "15 דקות", "1h": "שעה", "4h": "4 שעות", "1d": "יום"}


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


def _frames(symbol, tfs):
    out = {}
    for tf in tfs:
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
        notes.append(f"{TF_HE.get(tf, tf)}: {'מעל' if c.iloc[-1] > e50 else 'מתחת'} EMA50")
    bias = int(np.sign(sum(votes))) if votes else 0
    agree = abs(sum(votes)) / (len(votes) or 1)
    conf = round(min(95, 40 + 55 * agree))
    return dict(name="רוכב המגמה", emoji="📈", bias=bias, conf=conf if bias else 20,
                say=("כל הטיים-פריימים מיושרים " + ("למעלה" if bias > 0 else "למטה")) if agree > 0.8
                    else "המגמה לא אחידה בין הטיים-פריימים", detail=" · ".join(notes))


def agent_momentum(frames, ctx):
    """Momentum — RSI, rate of change, and funding/OI pressure."""
    df = _pick(frames, "1h", "15min")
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
    df = _pick(frames, "15min", "5min")
    up_vol = df.volume[df.close >= df.open].tail(20).sum(); dn_vol = df.volume[df.close < df.open].tail(20).sum()
    flow = (up_vol - dn_vol) / (up_vol + dn_vol) if up_vol + dn_vol else 0
    score = 0.6 * imb + 0.4 * flow
    bias = 1 if score > 0.12 else -1 if score < -0.12 else 0
    conf = round(min(88, 35 + 120 * abs(score)))
    return dict(name="זרימת פקודות", emoji="🌊", bias=bias, conf=conf if bias else 25,
                say=f"ספר הפקודות {'נוטה לקונים' if imb > 0 else 'נוטה למוכרים'} ({imb:+.0%}), נפח 20 נרות {'ירוק' if flow > 0 else 'אדום'}",
                detail=f"book imbalance={imb:+.2%} · vol flow={flow:+.2%}")


def _pivots(df, w=3):
    h, l = df.high.values, df.low.values
    highs, lows = [], []
    for i in range(w, len(df) - w):
        if h[i] == max(h[i - w:i + w + 1]):
            highs.append((i, h[i]))
        if l[i] == min(l[i - w:i + w + 1]):
            lows.append((i, l[i]))
    return highs, lows


def agent_structure(frames):
    """Market Structure (ICT/SMC) — swing highs/lows, trend by HH-HL / LH-LL, and Break-of-Structure vs
    Change-of-Character. Pure price action, works on any coin/venue."""
    df = _pick(frames, "1h", "15min", "4h")
    highs, lows = _pivots(df, 3)
    if len(highs) < 2 or len(lows) < 2:
        return dict(name="מבנה שוק SMC", emoji="🏛️", bias=0, conf=20,
                    say="אין מספיק נקודות קיצון לקריאת מבנה", detail="")
    sh, sh2 = highs[-1][1], highs[-2][1]; sl, sl2 = lows[-1][1], lows[-2][1]
    c = df.close.iloc[-1]
    up = sh > sh2 and sl > sl2; dn = sh < sh2 and sl < sl2
    trend = 1 if up else -1 if dn else 0
    bos = c > sh; brk = c < sl
    if bos:
        bias, tag = 1, ("פריצת מבנה (BOS) למעלה" if trend >= 0 else "שינוי אופי (CHoCH) לשורי")
    elif brk:
        bias, tag = -1, ("שבירת מבנה (BOS) למטה" if trend <= 0 else "שינוי אופי (CHoCH) לדובי")
    else:
        bias, tag = trend, ("מבנה עולה HH/HL" if trend > 0 else "מבנה יורד LH/LL" if trend < 0 else "מבנה דשדוש")
    conf = round(min(90, (70 if (bos or brk) else 45) + 10 * (trend == bias)))
    return dict(name="מבנה שוק SMC", emoji="🏛️", bias=bias, conf=conf if bias else 25, say=tag,
                detail=f"שיא אחרון {sh:,.6g} · שפל אחרון {sl:,.6g}")


def agent_meanrev(frames):
    """Mean Reversion — Bollinger %B. Fades extremes (contrarian). A deliberate counterweight to the
    trend agents; its confidence rises only when price is genuinely stretched outside the bands."""
    df = _pick(frames, "15min", "1h")
    c = df.close; ma = c.rolling(20).mean(); sd = c.rolling(20).std()
    up_b = ma + 2 * sd; lo_b = ma - 2 * sd
    width = (up_b.iloc[-1] - lo_b.iloc[-1]) or np.nan
    pb = (c.iloc[-1] - lo_b.iloc[-1]) / width if width == width and width else 0.5
    if pb > 1:
        bias, stretch = -1, pb - 1
    elif pb < 0:
        bias, stretch = 1, -pb
    else:
        bias, stretch = 0, 0
    conf = round(min(80, 35 + 180 * stretch)) if bias else 22
    return dict(name="חזרה לממוצע", emoji="🧲", bias=bias, conf=conf,
                say=("מתוח מעל הבולינגר — נטייה לחזור למטה" if bias < 0 else
                     "מתוח מתחת לבולינגר — נטייה לחזור למעלה" if bias > 0 else "בתוך הבולינגר, בלי קצה"),
                detail=f"%B={pb:.2f}")


def agent_sentiment(fg):
    """Sentiment — the crypto Fear & Greed index, read contrarian. Market-wide context, not coin-specific,
    so it carries modest weight."""
    if not fg:
        return dict(name="סנטימנט", emoji="😱", bias=0, conf=20, say="אין נתוני סנטימנט כרגע", detail="")
    v = fg["value"]
    if v <= 25:
        bias, conf = 1, min(70, 30 + (25 - v) * 1.6)
        say = f"פחד קיצוני ({v}) — לרוב הזדמנות קנייה קונטרה"
    elif v >= 75:
        bias, conf = -1, min(70, 30 + (v - 75) * 1.6)
        say = f"חמדנות ({v}) — השוק חם, סיכון לתיקון"
    else:
        bias, conf = 0, 22
        say = f"סנטימנט מאוזן ({v})"
    return dict(name="סנטימנט", emoji="😱", bias=bias, conf=round(conf),
                say=say, detail=f"Fear & Greed {v} · {fg.get('label','')}")


def agent_news_llm(llm):
    """AI news/sentiment agent — reads the market mood via an LLM (opencodex-compatible). Off when no key."""
    if not llm:
        return dict(name="חדשות AI", emoji="📰", bias=0, conf=12,
                    say="סוכן החדשות כבוי — הוסף מפתח LLM כדי להפעיל", detail="")
    b = 1 if llm.get("bias", 0) > 0 else -1 if llm.get("bias", 0) < 0 else 0
    return dict(name="חדשות AI", emoji="📰", bias=b, conf=min(70, int(llm.get("conf", 40))),
                say=llm.get("say") or "קריאת סנטימנט שוק", detail=f"מודל {llm.get('src', '')}")


def agent_positioning(symbol, ctx):
    """Crowd Positioning — Binance long/short account ratios. Fades an over-crowded retail crowd and
    sides with the smart-money (top-trader) book. Abstains cleanly where Binance is geo-blocked."""
    ls = X.long_short(symbol)
    if not ls:
        return dict(name="מיצוב ההמון", emoji="🐋", bias=0, conf=18,
                    say="אין נתוני מיצוב (Binance לא נגיש מכאן — יעבוד מהטבלט)", detail="")
    crowd, top = ls["crowd"], ls["top"]
    # contrarian on the retail crowd, follow the top traders; combine the two
    sig = np.tanh((top - 1) * 1.2) - 0.6 * np.tanh((crowd - 1.3) * 1.0)
    bias = 1 if sig > 0.15 else -1 if sig < -0.15 else 0
    conf = round(min(82, 30 + 90 * abs(sig)))
    return dict(name="מיצוב ההמון", emoji="🐋", bias=bias, conf=conf if bias else 24,
                say=(f"סוחרי הענק {'לונג' if top > 1 else 'שורט'} ({top:.2f}), ההמון {'עמוס לונגים' if crowd > 1.3 else 'מאוזן'} ({crowd:.2f})"),
                detail=f"top L/S={top:.2f} · crowd L/S={crowd:.2f}")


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
                say=(f"פרץ את השיא ({hi:,.6g})" if c > hi else f"שבר את השפל ({lo:,.6g})" if c < lo
                     else f"בין תמיכה {lo:,.6g} להתנגדות {hi:,.6g}"),
                detail=f"range40 {lo:.4g}–{hi:.4g} · ATR {a:.4g}",
                levels=dict(atr=float(a), hi=float(hi), lo=float(lo), price=float(c)))


def agent_skeptic(frames, ctx, others):
    """The Skeptic — looks for reasons NOT to trade. Can veto."""
    risks = []; block = 0
    fund = ctx.get("funding", 0); turn = ctx.get("turnover", 0)
    df = _pick(frames, "1h", "15min")
    r = rsi(df.close).iloc[-1]
    biases = [o["bias"] for o in others if o["bias"]]
    if biases:
        longs = sum(1 for b in biases if b > 0); shorts = sum(1 for b in biases if b < 0)
        if longs and shorts and min(longs, shorts) / (longs + shorts) >= 0.4:
            risks.append("הסוכנים חלוקים בכיוון"); block += 30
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


# ---------------- market regime gate ----------------------------------------
def regime():
    """Big-picture context: BTC's own trend plus the Fear & Greed index. The judge uses this so a trade
    is not opened straight against the whole market without strong local conviction."""
    fg = X.fear_greed()
    btc = X.candles("BTC", "4h", 300)
    bias, notes = 0, []
    if btc is not None:
        c = btc.close; e50, e200 = ema(c, 50).iloc[-1], ema(c, 200).iloc[-1]
        bias = 1 if c.iloc[-1] > e50 > e200 else -1 if c.iloc[-1] < e50 < e200 else 0
        notes.append("BTC " + ("במגמת עלייה" if bias > 0 else "במגמת ירידה" if bias < 0 else "בדשדוש"))
    if fg:
        notes.append(f"פחד/חמדנות {fg['value']}")
    return dict(btc_bias=bias, fg=(fg or {}).get("value"), note=" · ".join(notes) or "אין נתוני מצב-שוק")


# ---------------- the judge -------------------------------------------------
def analyze(symbol, style=DEFAULT_STYLE, off=None, weights=None):
    st = STYLES.get(style, STYLES[DEFAULT_STYLE])
    frames = _frames(symbol, st["tfs"])
    if not frames:
        return dict(error="לא נמצאו נתונים למטבע הזה ב-MEXC/Bybit. בדוק את השם (למשל SOL, PEPE, BTC).")
    ctx = X.context(symbol); fg = X.fear_greed(); reg = regime()
    a_trend = agent_trend(frames); a_mom = agent_momentum(frames, ctx)
    a_flow = agent_flow(frames, ctx); a_struct = agent_structure(frames)
    a_mr = agent_meanrev(frames); a_sent = agent_sentiment(fg)
    a_pos = agent_positioning(symbol, ctx); a_lv = agent_levels(frames)
    a_news = agent_news_llm(NEWS.sentiment(dict(fng=(fg or {}).get("value"),
             moves=[(X.norm(symbol), ctx.get("chg24"))])))
    every = [a_trend, a_struct, a_mom, a_flow, a_pos, a_mr, a_sent, a_lv, a_news]
    off = set(off or [])
    core = [a for a in every if a["name"] not in off]          # analysts you switched off don't vote
    for a in every:
        a["off"] = a["name"] in off
    a_skep = agent_skeptic(frames, ctx, core)
    agents = every + [a_skep]
    W = weights or {}                                          # analysts that have been right more often count more
    for a in every:
        a["w"] = round(W.get(a["name"], 1.0), 2)
    score = sum(o["bias"] * o["conf"] * o["w"] for o in core)
    wsum = sum(o["conf"] * o["w"] for o in core) or 1
    direction = int(np.sign(score))
    strength = abs(score) / wsum
    agree = sum(1 for o in core if o["bias"] == direction and direction)
    lv = a_lv["levels"]; price = ctx.get("price") or lv["price"]; atr_v = lv["atr"]
    verdict = dict(symbol=X.norm(symbol) + "USDT", style=style, style_he=st["he"], source=ctx.get("source"),
                   price=price, ctx=ctx, regime=reg, agents=agents,
                   score=round(100 * score / wsum), agree=agree, n_agents=len(core))
    if a_skep["veto"]:
        verdict.update(action="no_trade", reason=f"הספקן חסם: {a_skep['say']}", strength=round(100 * strength))
        return verdict
    # market-regime gate: don't open against a clear BTC trend without strong local conviction
    if direction and reg["btc_bias"] and direction == -reg["btc_bias"] and strength < 0.45:
        verdict.update(action="no_trade", strength=round(100 * strength),
                       reason=f"הכיוון ({'לונג' if direction > 0 else 'שורט'}) נגד מגמת BTC — בלי שכנוע חזק עדיף להמתין")
        return verdict
    if direction == 0 or agree < 3 or strength < 0.22:
        verdict.update(action="no_trade", strength=round(100 * strength),
                       reason=f"רק {agree} סוכנים מסכימים (צריך 3+) — אין הסכמה מספקת, עדיף להמתין")
        return verdict
    side = direction
    sl_d = max(st["atr"] * atr_v, 0.004 * price)
    tp_d = (st["tp"] + strength) * sl_d
    entry = price
    sl = entry - side * sl_d; tp = entry + side * tp_d
    aligned = reg["btc_bias"] == side
    verdict.update(action="trade", side=side, entry=float(entry), sl=float(sl), tp=float(tp),
                   rr=round(tp_d / sl_d, 2), strength=round(100 * strength), exp_h=st["exp_h"],
                   reason=f"{agree} מתוך {len(core)} הסוכנים מסכימים ל{'לונג' if side > 0 else 'שורט'}"
                          + (" · בכיוון מגמת BTC" if aligned else "") + f" · סגנון {st['he']}",
                   tf=st["tfs"][-1])
    return verdict
