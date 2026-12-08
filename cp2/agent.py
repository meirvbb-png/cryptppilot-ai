"""The agent: watches the scanner and the three books, writes a short brief in Hebrew, warns about open trades,
and answers questions (through the LLM in CP_LLM_* when set; plain rules otherwise)."""
import json, os, re, time, urllib.request
from coinpilot import data as X
from . import scanner as S, book as B, methods as M, db


def brief():
    st = S._state; b = st["board"]; deep = st["deep"]
    if not b:
        return dict(ts=time.time(), mood="אוסף נתונים מהבורסה…", lines=[], setups=[], warnings=[])
    breadth = round(100 * sum(r["chg24"] > 0 for r in b) / len(b))
    btc = deep.get("BTC") or {}
    fg = None
    try:
        fg = X.fear_greed()
    except Exception:
        pass
    mood = "השוק חיובי" if breadth >= 60 else ("השוק שלילי" if breadth <= 40 else "השוק מעורב")
    lines = [f"{mood}: {breadth}% מהמטבעות עלו ב-24 השעות האחרונות (מתוך {len(b)})."]
    if btc:
        lines.append(f"ביטקוין {btc['chg24']:+.1f}% ב-24 שעות, מגמה יומית {'עולה' if btc['dtrend'] > 0 else 'יורדת'}.")
    if isinstance(fg, dict) and fg.get("value") is not None:
        lines.append(f"מדד פחד/חמדנות: {fg['value']} ({fg.get('label', '')}).")
    elif isinstance(fg, (int, float)):
        lines.append(f"מדד פחד/חמדנות: {fg}.")
    setups = [dict(coin=c, verdict=d["verdict"], why=d["why"][:2], side=d["plan"]["side"]) for c, d in
              sorted(deep.items(), key=lambda kv: -kv[1]["score"]) if d["tag"] in ("enter", "watch")][:5]
    chase = [c for c, d in deep.items() if d["tag"] == "chase"][:4]
    if chase:
        lines.append("לא לרדוף אחרי: " + ", ".join(chase) + " — כבר זזו חזק ומתוחים.")
    warnings = []
    for bk in B.BOOKS:
        for t in B.positions(bk):
            if t["r"] <= -0.7:
                warnings.append(f"{B.BOOKS[bk]}: {t['coin']} קרוב לסטופ ({t['r']:+.1f}R).")
            elif t["r"] >= 1.5 and bk == "me":
                warnings.append(f"{t['coin']} ברווח של {t['r']:+.1f}R — שקול להזיז סטופ לנקודת הכניסה.")
    return dict(ts=time.time(), mood=mood, breadth=breadth, lines=lines, setups=setups, warnings=warnings[:5])


def _llm(messages, max_tokens=500):
    key = os.environ.get("CP_LLM_KEY", "")
    if not key:
        return None
    base = os.environ.get("CP_LLM_BASE", "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("CP_LLM_MODEL", "gpt-4o-mini")
    p = {"model": model, "temperature": 0.3, "max_tokens": max_tokens, "messages": messages}
    if "gpt-oss" in model or "qwen3" in model:
        p["reasoning_effort"] = "low"
    req = urllib.request.Request(base + "/chat/completions", data=json.dumps(p).encode(), headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json", "User-Agent": "Mozilla/5.0 coinpilot2"})
    r = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore"))
    return r["choices"][0]["message"]["content"].strip()


SYSTEM = ("אתה הסוכן של CoinPilot — עוזר מסחר בקריפטו. ענה בעברית פשוטה וקצרה (עד 6 שורות), בלי ז'רגון. "
          "התבסס רק על הנתונים שקיבלת ב-JSON; אם חסר מידע — תגיד. כל המסחר באפליקציה הוא דמו. "
          "אל תבטיח רווח. כשאתה ממליץ על עסקה — תן כיוון, כניסה, סטופ, יעד ומינוף מהתוכנית שבנתונים, "
          "ה-plan של כל מטבע הוא תמיד של השיטה המהירה הניסיונית (1:2/1:3, לא מוכחת) — אמור את זה. "
          "השיטה המוכחת היחידה היא בוט הסווינג (פריצת שיא/שפל 30 יום); הוא פותח עסקאות רק כשיש איתות. "
          "verdict 'במעקב' = עוד לא נכנסים. אם 'לא כדאי' — הסבר למה. "
          "כתוב טקסט רגיל בלי markdown ובלי כוכביות, ואל תכתוב מונחים טכניים כמו side או tp2 — כתוב לונג/שורט, סטופ, יעד.")


def _mentioned(q):
    words = set(re.findall(r"[A-Za-z]{2,10}", q.upper()))
    names = {"ביטקוין": "BTC", "אתריום": "ETH", "סולנה": "SOL", "דוג": "DOGE", "ריפל": "XRP"}
    out = [w for w in words if w in S._state["deep"] or w in M.UNIVERSE]
    out += [v for k, v in names.items() if k in q]
    return list(dict.fromkeys(out))[:3]


def ask(q, hist=None):
    coins = _mentioned(q)
    ctx = dict(brief=brief(), books={b: B.account(b) for b in B.BOOKS},
               open={b: [dict(coin=t["coin"], side=t["side"], entry=t["entry"], sl=t["sl"], tp=t["tp"], r=t["r"]) for t in B.positions(b)] for b in B.BOOKS},
               methods=dict(swing=B.stats("rider"), quick=B.stats("quick")),
               coins={c: _slim(S.coin(c)) for c in coins},
               top=[_slim(d) for c, d in sorted(S._state["deep"].items(), key=lambda kv: -kv[1]["score"])[:6]])
    msgs = [{"role": "system", "content": SYSTEM}]
    for h in (hist or [])[-6:]:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            msgs.append({"role": h["role"], "content": str(h["content"])[:800]})
    msgs.append({"role": "user", "content": f"נתונים: {json.dumps(ctx, ensure_ascii=False, default=str)[:7000]}\n\nשאלה: {q}"})
    try:
        a = _llm(msgs)
        if a:
            a = a.replace("**", "").replace("__", "")
            return dict(answer=a, src="llm", coins=coins)
    except Exception as e:
        db.event("info", "", f"הסוכן: שירות ה-AI לא ענה ({type(e).__name__}) — עונה לפי הכללים")
    return dict(answer=_rules(q, coins, ctx), src="rules", coins=coins)


def _slim(d):
    if not d:
        return None
    out = {k: d.get(k) for k in ("coin", "chg24", "rsi", "vol_x", "verdict", "why")}
    out["price"] = d.get("live") or d.get("close")
    out["daily_trend"] = "עולה" if d.get("dtrend", 0) > 0 else "יורדת"
    p = d.get("plan") or {}
    if p:
        out["quick_plan_experimental"] = dict(direction="לונג" if p["side"] > 0 else "שורט", entry=round(p["entry"], 8),
                                              stop=round(p["sl"], 8), target_1to2=round(p["tp2"], 8), target_1to3=round(p["tp3"], 8),
                                              max_leverage=p["lev_max"])
    return out


def _rules(q, coins, ctx):
    if coins:
        out = []
        for c in coins:
            d = ctx["coins"].get(c)
            if not d:
                out.append(f"{c}: אין לי נתונים כרגע."); continue
            p = d["plan"]; w = "לונג" if p["side"] > 0 else "שורט"
            out.append(f"{c}: {d['verdict']} — " + ", ".join(d["why"][:3]) +
                       f". תוכנית {w}: כניסה {p['entry']:.6g}, סטופ {p['sl']:.6g}, יעד 1:2 {p['tp2']:.6g} / 1:3 {p['tp3']:.6g}, מינוף עד x{p['lev_max']}.")
        return "\n".join(out)
    b = ctx["brief"]
    s = " ".join(b["lines"][:2])
    if b["setups"]:
        s += "\nמה מעניין עכשיו: " + "; ".join(f"{x['coin']} ({x['verdict']})" for x in b["setups"][:4])
    return s + "\n(לתשובות חופשיות צריך מפתח AI מוגדר — כרגע עונה לפי הכללים)"
