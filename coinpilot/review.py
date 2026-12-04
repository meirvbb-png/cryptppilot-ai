"""Trade coach: reviews one of YOUR open demo trades and says keep / adjust / close, with concrete numbers.

Runs the same 9 analysis agents on the coin, then checks the trade itself: direction vs. the agents,
stop distance vs. ATR (too tight = noise stops you, too wide = big loss), reward:risk, how much of the
account is at risk, leverage vs. liquidation, BTC trend. If an LLM is configured (CP_LLM_KEY) it also
writes a short Hebrew summary; otherwise the summary is rule-based. Never trades on its own."""
import json, os, time, urllib.request
from . import agents as AG, config as C, data as X, store as db
from . import news_llm as NEWS

LEV_DEFAULT = 5


def _fmt(p):
    a = abs(p)
    return f"{p:,.2f}" if a >= 100 else f"{p:.4g}" if a >= 0.01 else f"{p:.3g}"


def _levels(v):
    for a in v.get("agents", []):
        if "levels" in a:
            return a["levels"]
    return {}


def review(pos, style=None):
    style = style or pos.get("style") or db.get("style", C.DEFAULT_STYLE)
    st = AG.STYLES.get(style, AG.STYLES["day"])
    v = AG.analyze(pos["coin"], style)
    if v.get("error"):
        return dict(verdict="unknown", headline="לא הצלחתי לנתח את המטבע כרגע", points=[], ts=time.time())
    side, entry, sl, tp = pos["side"], pos["entry"], pos["sl"], pos["tp"]
    price = v.get("price") or pos.get("last_px") or entry
    lv = _levels(v); atr = lv.get("atr") or abs(entry - sl) or entry * 0.01
    acc_eq = _equity()
    lev = pos.get("lev") or LEV_DEFAULT
    pts, sugg, bad, warn = [], {}, 0, 0
    sd = "לונג" if side > 0 else "שורט"

    def add(kind, text):
        nonlocal bad, warn
        pts.append(dict(kind=kind, text=text))
        bad += kind == "bad"; warn += kind == "warn"

    # 1. do the agents agree with the direction?
    core = [a for a in v["agents"] if a.get("veto") is None]
    pro = sum(1 for a in core if a["bias"] == side)
    con = sum(1 for a in core if a["bias"] == -side)
    score = side * v.get("score", 0)                       # >0 = agents lean your way
    if score >= 15:
        add("ok", f"{pro} מתוך {len(core)} סוכנים תומכים ב{sd} (ציון {score:+d})")
    elif score > -15:
        add("warn", f"הסוכנים חלוקים: {pro} בעד, {con} נגד — אין יתרון ברור לכיוון")
    else:
        add("bad", f"רוב הסוכנים נגדך: {con} נגד {sd}, רק {pro} בעד (ציון {score:+d})")
    skep = next((a for a in v["agents"] if a.get("veto") is not None), None)
    if skep and skep.get("veto"):
        add("warn", f"הספקן מזהיר: {skep['say']}")
    reg = v.get("regime") or {}
    if reg.get("btc_bias") == -side:
        add("warn", f"העסקה נגד מגמת הביטקוין ({'BTC עולה' if reg['btc_bias'] > 0 else 'BTC יורד'})")
    elif reg.get("btc_bias") == side:
        add("ok", "בכיוון מגמת הביטקוין")

    # 2. stop distance vs. volatility
    sl_d = abs(entry - sl); good_sl_d = max(st["atr"] * atr, 0.004 * entry)
    in_atr = sl_d / atr if atr else 0
    if pos.get("be"):
        add("ok", "הסטופ כבר הוזז לנקודת הכניסה — העסקה מוגנת")
    elif in_atr < 0.8:
        add("bad" if in_atr < 0.5 else "warn",
            f"הסטופ צמוד מדי ({in_atr:.1f} ATR) — תנודה רגילה עלולה להוציא אותך")
        sugg["sl"] = entry - side * good_sl_d
    elif in_atr > 4:
        add("warn", f"הסטופ רחוק מאוד ({in_atr:.1f} ATR) — הפסד גדול אם הוא נפגע")
        sugg["sl"] = entry - side * good_sl_d
    else:
        add("ok", f"מרחק הסטופ סביר ({in_atr:.1f} ATR)")

    # 3. reward : risk
    use_sl_d = abs(entry - sugg.get("sl", sl)) or sl_d
    rr = abs(tp - entry) / use_sl_d if use_sl_d else 0
    if rr < 1.3:
        add("warn", f"יחס סיכוי/סיכון נמוך (1:{rr:.1f}) — היעד קרוב מדי ביחס לסטופ")
        sugg["tp"] = entry + side * st["tp"] * use_sl_d
    elif rr > 4.5:
        add("warn", f"היעד רחוק מאוד (1:{rr:.1f}) — סביר שלא יגיע אליו לפני שהמגמה תתהפך")
        sugg["tp"] = entry + side * 2.5 * use_sl_d
    else:
        add("ok", f"יחס סיכוי/סיכון טוב (1:{rr:.1f})")
    # a nearby wall: resistance for longs / support for shorts before the target
    wall = lv.get("hi") if side > 0 else lv.get("lo")
    if wall and (side > 0 and price < wall < tp or side < 0 and tp < wall < price):
        add("warn", f"{'התנגדות' if side > 0 else 'תמיכה'} ב-{_fmt(wall)} לפני היעד — אפשר לשקול לקחת רווח חלקי שם")

    # 4. money at risk and leverage
    loss_at_sl = pos["qty"] * abs(entry - sugg.get("sl", sl))
    risk_pct = 100 * loss_at_sl / acc_eq if acc_eq else 0
    if risk_pct > 10:
        add("bad", f"אם הסטופ נפגע תפסיד ${loss_at_sl:,.0f} — {risk_pct:.0f}% מהתיק. מומלץ להקטין סכום או מינוף")
    elif risk_pct > 4:
        add("warn", f"סיכון של ${loss_at_sl:,.0f} ({risk_pct:.1f}% מהתיק) — גבוה מהמקובל (1–3%)")
    else:
        add("ok", f"סיכון ${loss_at_sl:,.0f} = {risk_pct:.1f}% מהתיק")
    liq = entry * (1 - side * 0.9 / lev)                   # rough isolated-margin liquidation
    stop = sugg.get("sl", sl)
    if side > 0 and liq >= stop or side < 0 and liq <= stop:
        add("bad", f"במינוף ×{lev:g} תחוסל ב-{_fmt(liq)} עוד לפני הסטופ — הורד מינוף")
    elif lev >= 10:
        add("warn", f"מינוף גבוה (×{lev:g}) — חיסול ב-{_fmt(liq)}")

    # 5. how is it going so far
    r_now = side * (price - entry) / sl_d if sl_d else 0
    if r_now >= 1 and not pos.get("be"):
        add("ok", f"העסקה ברווח של {r_now:.1f}R — כדאי להזיז את הסטופ לנקודת הכניסה")
        sugg["sl"] = entry

    # verdict
    if score <= -30 and con > pro:
        verdict, head = "close", f"רוב הסוכנים נגד ה{sd} — שקול לסגור את העסקה"
    elif sugg:
        verdict, head = "adjust", "כדאי לשנות משהו בעסקה — ראה הצעה למטה"
    elif bad:
        verdict, head = "adjust", "יש בעיה בעסקה — שקול להקטין סיכון או לסגור"
    elif warn:
        verdict, head = "keep", "אפשר להשאיר, אבל שים לב לאזהרות"
    else:
        verdict, head = "keep", "עסקה טובה — אפשר להשאיר כמו שהיא"
    sugg = {k: float(val) for k, val in sugg.items()}
    out = dict(verdict=verdict, headline=head, points=pts, suggest=sugg or None, score=score,
               rr=round(rr, 2), risk_pct=round(risk_pct, 1), price=price, ts=time.time(), ai=None)
    ai = _llm(pos, out)
    if ai:
        out["ai"] = ai
    return out


def _equity():
    try:
        from . import room as R
        return R.account()["equity"]
    except Exception:
        return 1000.0


def _llm(pos, rv):
    """Optional: a short human summary from the configured LLM (Groq/Gemini/OpenAI). None if off/failed."""
    if not NEWS.enabled():
        return None
    facts = dict(coin=pos["coin"], side="long" if pos["side"] > 0 else "short", entry=pos["entry"], stop=pos["sl"],
                 target=pos["tp"], price=rv["price"], leverage=pos.get("lev"), verdict=rv["verdict"],
                 findings=[p["text"] for p in rv["points"]], suggested=rv["suggest"])
    base = os.environ.get("CP_LLM_BASE", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("CP_LLM_MODEL", "gpt-4o-mini")
    payload = {"model": model, "temperature": 0.3, "max_tokens": 500, "messages": [
        {"role": "system", "content": "You are a careful crypto trading coach reviewing a demo (paper) trade. "
         "Using ONLY the facts given, write 2 short sentences in Hebrew: whether to keep the trade as is or what "
         "to change, and why. No hype, no guarantees. Reply with plain text only."},
        {"role": "user", "content": json.dumps(facts, ensure_ascii=False)}]}
    if "gpt-oss" in model or "qwen3" in model or model.startswith(("o1", "o3")):
        payload["reasoning_effort"] = "low"
    try:
        req = urllib.request.Request(base + "/chat/completions", data=json.dumps(payload).encode(), headers={
            "Authorization": "Bearer " + os.environ.get("CP_LLM_KEY", ""), "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"})
        r = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore"))
        t = (r["choices"][0]["message"]["content"] or "").strip()
        return t[:400] or None
    except Exception:
        return None


def review_and_store(pid):
    rows = db.q("SELECT * FROM positions WHERE id=? AND status='open'", (pid,))
    if not rows:
        return None
    pos = rows[0]
    rv = review(pos)
    db.x("UPDATE positions SET review=?, review_ts=? WHERE id=?", (json.dumps(rv, ensure_ascii=False), rv["ts"], pid))
    prev = pos.get("review_verdict")
    if prev != rv["verdict"]:
        db.x("UPDATE positions SET review_verdict=? WHERE id=?", (rv["verdict"], pid))
        word = {"keep": "להשאיר", "adjust": "לשנות", "close": "לשקול סגירה"}.get(rv["verdict"], "")
        db.x("INSERT INTO actions(ts,agent,verb,coin,detail,tag,pos_id) VALUES(?,?,?,?,?,?,?)",
             (time.time(), "coach", "בדק עסקה", pos["coin"], f"{word} · {rv['headline']}", rv["verdict"], pid))
    return rv


def due(max_age=300):
    """Your open trades whose review is missing or older than max_age seconds."""
    now = time.time()
    return [r["id"] for r in db.q("SELECT id, review_ts FROM positions WHERE status='open' AND opened_by='you'")
            if not r["review_ts"] or now - r["review_ts"] > max_age]
