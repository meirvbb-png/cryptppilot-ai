"""Optional LLM 'news/sentiment' agent. Feeds the market snapshot (24h moves + Fear&Greed, and any
headlines if a news URL is set) to any OpenAI-compatible endpoint and gets back a one-line Hebrew read
with a directional bias. Point it at any provider — OpenAI, Groq, DeepSeek, Gemini (OpenAI-compat), or a
self-hosted opencodex proxy — via env. With no key it stays silent and the Fear&Greed agent is used.

Env:
  CP_LLM_BASE   OpenAI-compatible base, e.g. https://api.groq.com/openai/v1  (default https://api.openai.com/v1)
  CP_LLM_KEY    API key (Bearer). If empty -> disabled.
  CP_LLM_MODEL  model id, e.g. gpt-4o-mini / llama-3.3-70b-versatile / deepseek-chat (default gpt-4o-mini)
  CP_NEWS_URL   optional JSON/RSS news endpoint; if set, its titles are included in the prompt.
"""
import json, os, time, urllib.request, urllib.error

_cache = {"ts": 0.0, "val": None}
TTL = 600  # 10 minutes


def enabled():
    return bool(os.environ.get("CP_LLM_KEY"))


# Free, keyless crypto headlines feed (CoinTelegraph RSS). Override with CP_NEWS_URL (JSON or RSS),
# or disable with CP_NEWS_URL="off".
DEFAULT_NEWS_URL = "https://cointelegraph.com/rss"


def _clean(t):
    import re, html
    t = re.sub(r"<!\[CDATA\[|\]\]>", "", t)          # drop CDATA wrappers
    t = re.sub(r"<[^>]+>", "", t)                     # drop stray tags
    return html.unescape(t).strip()[:120]


def _headlines():
    url = os.environ.get("CP_NEWS_URL", DEFAULT_NEWS_URL)
    if not url or url.lower() == "off":
        return []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; CoinPilot/1.0)"})
        raw = urllib.request.urlopen(req, timeout=8).read().decode("utf-8", "ignore")
        try:
            d = json.loads(raw)                        # JSON feed (e.g. an OpenAI-style provider)
            items = d.get("Data") or d.get("articles") or d.get("results") or []
            out = [_clean(str(a.get("title") or a.get("headline") or "")) for a in items[:10] if a]
        except Exception:
            import re                                  # RSS/Atom: one title per <item>/<entry>
            blocks = re.split(r"<item[ >]|<entry[ >]", raw)[1:]
            out = []
            for b in blocks:
                m = re.search(r"<title[^>]*>(.*?)</title>", b, re.S)
                if m:
                    out.append(_clean(m.group(1)))
        return [t for t in out if t][:8]
    except Exception:
        return []


def _chat(prompt):
    base = os.environ.get("CP_LLM_BASE", "https://api.openai.com/v1").rstrip("/")
    key = os.environ.get("CP_LLM_KEY", "")
    model = os.environ.get("CP_LLM_MODEL", "gpt-4o-mini")
    payload = {
        "model": model, "temperature": 0.2, "max_tokens": 400,
        "messages": [
            {"role": "system", "content": "You are a crypto market sentiment analyst. Reply ONLY with compact JSON: "
             '{"bias": -1|0|1, "conf": 0-100, "say": "<one short sentence in Hebrew>"}. '
             "bias is the short-term market direction, conf your confidence."},
            {"role": "user", "content": prompt},
        ],
    }
    # Reasoning models (e.g. Groq openai/gpt-oss-*, qwen3) spend the token budget on a hidden
    # reasoning pass and return empty content unless the effort is capped.
    if "gpt-oss" in model or "qwen3" in model or model.startswith("o1") or model.startswith("o3"):
        payload["reasoning_effort"] = "low"
    body = json.dumps(payload).encode()
    req = urllib.request.Request(base + "/chat/completions", data=body, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"})
    r = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
    msg = json.loads(r)["choices"][0]["message"]["content"].strip()
    if msg.startswith("```"):
        msg = msg.strip("`").split("\n", 1)[-1].rsplit("```", 1)[0]
    s = msg[msg.find("{"): msg.rfind("}") + 1]
    o = json.loads(s)
    return {"bias": int(o.get("bias", 0)), "conf": max(0, min(100, int(o.get("conf", 40)))),
            "say": str(o.get("say", ""))[:160]}


def sentiment(market):
    """market: {fng:int, moves:[(coin,chg24)]}. Returns {bias,conf,say,src} or None if disabled/failed."""
    if not enabled():
        return None
    now = time.time()
    if _cache["val"] and now - _cache["ts"] < TTL:
        return _cache["val"]
    moves = ", ".join(f"{c} {p:+.1f}%" for c, p in market.get("moves", []) if p is not None)
    heads = _headlines()
    prompt = (f"Fear&Greed index: {market.get('fng')}. 24h moves: {moves}."
              + (f" Headlines: {' | '.join(heads)}." if heads else "")
              + " Give the short-term market sentiment.")
    try:
        out = _chat(prompt)
        out["src"] = os.environ.get("CP_LLM_MODEL", "llm")
        _cache["val"] = out
        _cache["ts"] = now
        return out
    except Exception:
        return None
