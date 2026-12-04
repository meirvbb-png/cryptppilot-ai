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
    if not pos.get("coach_at_open"):
        db.x("UPDATE positions SET coach_at_open=? WHERE id=?", (json.dumps(dict(verdict=rv["verdict"], suggest=rv["suggest"],
             score=rv["score"], sl=pos["sl"], tp=pos["tp"]), ensure_ascii=False), pid))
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


# ---------------- trading journal --------------------------------------------
TAGS = {
    "against_coach": "נכנסת למרות שהמאמן אמר לשקול סגירה",
    "ignored_fix": "המאמן הציע תיקון ולא יישמת אותו",
    "tight_stop": "סטופ צמוד מדי — נפגע מהר",
    "fast_loss": "הפסד תוך פחות משעה",
    "early_exit": "סגרת ידנית לפני היעד ברווח קטן",
    "held_loser": "החזקת עסקה מפסידה עד הסטופ/פקיעה",
    "big_risk": "סיכון גבוה מ-4% מהתיק",
    "high_lev": "מינוף 10 ומעלה",
    "widened_stop": "הרחבת את הסטופ (הגדלת סיכון באמצע עסקה)",
    "followed_plan": "עסקה לפי התוכנית",
}
# discipline: what each habit costs out of 100 for that trade (results like a quick stop-out are luck, not discipline)
PENALTY = {"against_coach": 30, "widened_stop": 25, "big_risk": 25, "ignored_fix": 15, "high_lev": 15,
           "early_exit": 10, "held_loser": 5, "tight_stop": 5}


def trade_score(tags):
    return max(0, 100 - sum(PENALTY.get(t, 0) for t in tags))


def discipline(pf=None):
    """0-100 score of how well you trade your plan: last 20 of your trades, recent ones count more."""
    sql = "SELECT * FROM positions WHERE status='closed' AND opened_by IN ('you','you-part')"
    rows = db.q(sql + (" AND pf=?" if pf else "") + " ORDER BY exit_ts DESC LIMIT 20", (pf,) if pf else ())
    if not rows:
        return dict(score=None, grade="—", n=0, trend=[], habits=[])
    sc, cnt = [], {}
    for p in rows:
        j = json.loads(p["journal"]) if p.get("journal") else journal(p)
        sc.append(trade_score(j["tags"]))
        for t in j["tags"]:
            if t in PENALTY:
                cnt[t] = cnt.get(t, 0) + 1
    w = [0.93 ** i for i in range(len(sc))]
    score = round(sum(a * b for a, b in zip(sc, w)) / sum(w))
    grade = "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 55 else "D" if score >= 40 else "F"
    habits = sorted([dict(tag=t, text=TAGS[t], n=n, cost=PENALTY[t]) for t, n in cnt.items()], key=lambda h: -h["n"] * h["cost"])
    return dict(score=score, grade=grade, n=len(sc), trend=list(reversed(sc)), habits=habits)


def _hold(sec):
    return f"{sec/60:.0f} דק'" if sec < 3600 else f"{sec/3600:.1f} שע'" if sec < 86400 else f"{sec/86400:.1f} ימים"


def journal(p):
    side, entry = p["side"], p["entry"]
    sl0 = p.get("sl0") or p["sl"]
    r1 = abs(entry - sl0) or entry * 0.01
    px = p.get("exit_px") or entry
    r = side * (px - entry) / r1
    hold = (p.get("exit_ts") or time.time()) - p["ts"]
    co = json.loads(p["coach_at_open"]) if p.get("coach_at_open") else None
    rv = json.loads(p["review"]) if p.get("review") else None
    tags = []
    if co and co.get("verdict") == "close":
        tags.append("against_coach")
    if co and co.get("suggest"):
        sg = co["suggest"]
        moved = ("sl" in sg and abs(p["sl"] - co["sl"]) > 1e-12) or ("tp" in sg and abs(p["tp"] - co["tp"]) > 1e-12)
        if not moved:
            tags.append("ignored_fix")
    reason = p.get("exit_reason") or ""
    pnl = p.get("pnl") or 0
    if reason == "sl" and not p.get("be") and hold < 3600:
        tags.append("fast_loss")
    if reason == "sl" and r1 / entry < 0.006:
        tags.append("tight_stop")
    if reason in ("manual", "agent") and 0 < r < 0.6:
        tags.append("early_exit")
    if pnl < 0 and reason in ("sl", "expiry"):
        tags.append("held_loser")
    if rv and (rv.get("risk_pct") or 0) > 4:
        tags.append("big_risk")
    if (p.get("lev") or 0) >= 10:
        tags.append("high_lev")
    if (p.get("stop_moves") or 0) > 0:
        tags.append("widened_stop")
    if not tags or (pnl > 0 and not any(t in tags for t in ("against_coach", "big_risk", "high_lev", "widened_stop"))):
        tags.append("followed_plan")
    word = {"tp": "יעד", "sl": "סטופ", "manual": "סגירה ידנית", "agent": "סגירה ידנית", "expiry": "פקיעה",
            "partial": "סגירה חלקית"}.get(reason, reason)
    res = "רווח" if pnl > 0 else "הפסד" if pnl < 0 else "איזון"
    lesson = ""
    if "against_coach" in tags and pnl < 0:
        lesson = "המאמן המליץ לא להיכנס — הפעם הוא צדק."
    elif "ignored_fix" in tags and pnl < 0:
        lesson = "שווה ליישם את התיקון שהמאמן מציע לפני שהעסקה רצה."
    elif "fast_loss" in tags:
        lesson = "יציאה מהירה בהפסד — אולי כניסה מוקדמת מדי או סטופ צמוד; חכה לאישור."
    elif "early_exit" in tags:
        lesson = "יצאת מוקדם עם רווח קטן — נסה לתת לעסקה להגיע ליעד או לסגור חצי."
    elif pnl > 0:
        lesson = "עסקה טובה — שמור על אותו תהליך."
    else:
        lesson = "הפסד בתוך התוכנית — זה חלק מהמשחק כל עוד הסיכון קטן."
    return dict(result=res, r=round(r, 2), pnl=round(pnl, 2), hold=_hold(hold), exit=word, tags=tags,
                tag_text=[TAGS[t] for t in tags], coach=(co or {}).get("verdict"), lesson=lesson,
                text=f"{res} {r:+.1f}R ({pnl:+.2f}$) אחרי {_hold(hold)} · יציאה: {word}. {lesson}")


def journal_and_store(pid):
    rows = db.q("SELECT * FROM positions WHERE id=?", (pid,))
    if rows:
        j = journal(rows[0])
        db.x("UPDATE positions SET journal=? WHERE id=?", (json.dumps(j, ensure_ascii=False), pid))
        return j


def insights():
    """Patterns across your closed trades: which mistakes repeat and what they cost you."""
    rows = db.q("SELECT * FROM positions WHERE status='closed' AND opened_by IN ('you','you-part') ORDER BY exit_ts DESC LIMIT 300")
    for p in rows:
        if not p.get("journal"):
            journal_and_store(p["id"])
    rows = db.q("SELECT * FROM positions WHERE status='closed' AND opened_by IN ('you','you-part') ORDER BY exit_ts DESC LIMIT 300")
    notes, agg = [], {}
    for p in rows:
        j = json.loads(p["journal"]) if p.get("journal") else journal(p)
        notes.append(dict(id=p["id"], coin=p["coin"], side=p["side"], ts=p["ts"], exit_ts=p["exit_ts"], **j))
        for t in j["tags"]:
            a = agg.setdefault(t, dict(tag=t, text=TAGS[t], n=0, pnl=0.0, wins=0))
            a["n"] += 1; a["pnl"] += j["pnl"]; a["wins"] += j["pnl"] > 0
    pats = sorted(agg.values(), key=lambda a: a["pnl"])
    tips = []
    for a in pats:
        if a["tag"] == "followed_plan" or a["n"] < 2 or a["pnl"] >= 0:
            continue
        tips.append(f"{a['text']} — קרה {a['n']} פעמים ועלה לך {a['pnl']:.2f}$")
    fp = agg.get("followed_plan")
    if fp and fp["n"] >= 2:
        tips.append(f"כשעבדת לפי התוכנית: {fp['n']} עסקאות, {fp['pnl']:+.2f}$")
    longs = [n for n in notes if n["side"] > 0]; shorts = [n for n in notes if n["side"] < 0]
    if len(longs) >= 3 and len(shorts) >= 3:
        lp, sp = sum(n["pnl"] for n in longs), sum(n["pnl"] for n in shorts)
        tips.append(f"לונגים: {lp:+.2f}$ ב-{len(longs)} עסקאות · שורטים: {sp:+.2f}$ ב-{len(shorts)}")
    for a in pats:
        a["pnl"] = round(a["pnl"], 2)
    return dict(notes=notes[:60], patterns=pats, tips=tips, n=len(notes), discipline=discipline())


def journal_llm(ins):
    if not NEWS.enabled() or not ins["notes"]:
        return None
    facts = dict(patterns=[dict(mistake=a["text"], times=a["n"], pnl=a["pnl"]) for a in ins["patterns"]],
                 last=[n["text"] for n in ins["notes"][:15]])
    base = os.environ.get("CP_LLM_BASE", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("CP_LLM_MODEL", "gpt-4o-mini")
    payload = {"model": model, "temperature": 0.3, "max_tokens": 700, "messages": [
        {"role": "system", "content": "You are a trading coach reading a trader's demo journal. Using ONLY the facts, "
         "write in Hebrew 3 short bullet points: the most costly repeating mistake, what works, and one concrete rule "
         "for next week. Plain text, lines starting with '• '."},
        {"role": "user", "content": json.dumps(facts, ensure_ascii=False)}]}
    if "gpt-oss" in model or "qwen3" in model:
        payload["reasoning_effort"] = "low"
    try:
        req = urllib.request.Request(base + "/chat/completions", data=json.dumps(payload).encode(), headers={
            "Authorization": "Bearer " + os.environ.get("CP_LLM_KEY", ""), "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"})
        r = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore"))
        return (r["choices"][0]["message"]["content"] or "").strip()[:900] or None
    except Exception:
        return None
