"""Free market-context sources picked from the public-apis list (no keys, verified live):

  * Fear & Greed Index (api.alternative.me) - whole-market sentiment 0-100, daily.
  * Coinpaprika /v1/tickers - market cap, rank, 7d change and distance from ATH for ~2000 coins,
    plus coins that only recently got market data (new launches, often not on Bybit yet).
  * DefiLlama /protocols - total value locked and its 7d change per DeFi protocol (real usage growth).

Each source is cached and refreshed on its own interval; a failure keeps the last good data and is
reported in the scanner's source chips. Nothing here trades: it only enriches the watch-list.
"""
import logging, time
from datetime import datetime, timezone
import httpx

log = logging.getLogger("context")
UA = {"User-Agent": "Mozilla/5.0 (cryptopilot-scanner)"}
REFRESH = {"fng": 3600, "paprika": 900, "llama": 3600}
FNG_HE = {"Extreme Fear": "פחד קיצוני", "Fear": "פחד", "Neutral": "ניטרלי", "Greed": "חמדנות",
          "Extreme Greed": "חמדנות קיצונית"}
SKIP_LLAMA = {"CEX", "Chain", "Bridge"}       # exchange reserves / chains are not a token's own usage
CTX = {"fng": None, "coins": {}, "tvl": {}, "new_coins": [], "ts": {}}


def _due(name, now):
    return now - CTX["ts"].get(name, 0) >= REFRESH[name]


def fear_greed(src):
    try:
        d = httpx.get("https://api.alternative.me/fng/", params={"limit": 31}, timeout=20, headers=UA).json()["data"]
        v = [int(x["value"]) for x in d]
        CTX["fng"] = dict(value=v[0], label=d[0]["value_classification"], label_he=FNG_HE.get(d[0]["value_classification"], ""),
                          yesterday=v[1] if len(v) > 1 else None, week_ago=v[7] if len(v) > 7 else None,
                          month_ago=v[30] if len(v) > 30 else None, ts=int(d[0]["timestamp"]),
                          history=list(reversed(v)))
        src("fng", True, f"{v[0]} · {FNG_HE.get(d[0]['value_classification'], '')}")
        return True
    except Exception as e:
        log.warning("fear&greed: %s", e); src("fng", False, "לא זמין כרגע")
        return False


def paprika(src, bases):
    try:
        data = httpx.get("https://api.coinpaprika.com/v1/tickers", timeout=40, headers=UA).json()
        coins, now = {}, time.time()
        for c in sorted(data, key=lambda c: c.get("rank") or 10**9):   # a symbol shared by two coins -> the bigger one
            q = (c.get("quotes") or {}).get("USD") or {}
            sym = (c.get("symbol") or "").upper()
            if not sym or sym in coins or not c.get("rank"):
                continue
            coins[sym] = dict(name=c["name"], rank=c["rank"], mcap=q.get("market_cap") or 0, vol=q.get("volume_24h") or 0,
                              chg7d=q.get("percent_change_7d"), chg30d=q.get("percent_change_30d"),
                              from_ath=q.get("percent_from_price_ath"), first=c.get("first_data_at"))
        new = []
        for sym, c in coins.items():
            try:
                age = (now - datetime.fromisoformat(c["first"].replace("Z", "+00:00")).timestamp()) / 86400
            except Exception:
                continue
            if age <= 30 and c["vol"] >= 1_000_000:
                new.append(dict(symbol=sym, name=c["name"], rank=c["rank"], mcap=c["mcap"], vol=c["vol"],
                                chg7d=c["chg7d"], days=round(age, 1), on_bybit=sym in bases))
        CTX["coins"] = coins
        CTX["new_coins"] = sorted(new, key=lambda r: -r["vol"])[:25]
        src("paprika", True, f"{len(coins)} מטבעות · {len(new)} חדשים בשוק")
        return True
    except Exception as e:
        log.warning("coinpaprika: %s", e); src("paprika", False, "לא זמין כרגע")
        return False


def llama(src):
    try:
        data = httpx.get("https://api.llama.fi/protocols", timeout=60, headers=UA).json()
        tvl = {}
        for p in data:
            sym = (p.get("symbol") or "").upper()
            t = p.get("tvl") or 0
            if not sym or sym == "-" or p.get("category") in SKIP_LLAMA or t < 1_000_000:
                continue
            if sym not in tvl or t > tvl[sym]["tvl"]:          # the token's main protocol
                tvl[sym] = dict(name=p.get("name"), tvl=t, chg1d=p.get("change_1d"), chg7d=p.get("change_7d"),
                                category=p.get("category"))
        CTX["tvl"] = tvl
        src("llama", True, f"{len(tvl)} פרוטוקולים")
        return True
    except Exception as e:
        log.warning("defillama: %s", e); src("llama", False, "לא זמין כרגע")
        return False


def refresh(src, bases, now=None):
    """Refresh whatever is due. Returns CTX."""
    now = now or time.time()
    for name, fn in (("fng", lambda: fear_greed(src)), ("paprika", lambda: paprika(src, bases)), ("llama", lambda: llama(src))):
        if _due(name, now) and fn():
            CTX["ts"][name] = now
    return CTX


def enrich(base):
    """Extra score + flags + display fields for one Bybit coin (base symbol, e.g. 'SOL')."""
    add, flags, info = 0.0, [], {}
    c = CTX["coins"].get(base)
    if c:
        info.update(mcap=c["mcap"], mcap_rank=c["rank"], chg7d=c["chg7d"], from_ath=c["from_ath"])
        if 0 < c["mcap"] < 30_000_000:
            flags.append("מיקרו-קאפ - תנודתי מאוד")
        elif 30_000_000 <= c["mcap"] <= 300_000_000 and (c["chg7d"] or 0) > 0:
            add += 5                                          # small cap already moving up: room to grow
    t = CTX["tvl"].get(base)
    if t:
        info.update(tvl=t["tvl"], tvl_chg7d=t["chg7d"])
        if t["tvl"] >= 10_000_000 and (t["chg7d"] or 0) > 0:
            add += min(10, t["chg7d"] / 3)                    # real usage growing (DefiLlama)
    return add, flags, info
