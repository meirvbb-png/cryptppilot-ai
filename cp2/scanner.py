"""Market scanner: the whole MEXC futures board (what is rising, falling, unusual volume) and a verdict per coin —
enter / watch / don't chase / against the trend — with a ready 1:2 / 1:3 plan."""
import time
from concurrent.futures import ThreadPoolExecutor
from coinpilot import data as X
from . import methods as M, db

STABLE = {"USDC", "FDUSD", "TUSD", "USDE", "DAI", "BUSD", "USDD", "PYUSD", "USD1", "XAUT", "PAXG", "XAU", "XAG", "SILVER", "GOLD", "OIL", "WTI", "BRENT", "NATGAS", "COPPER"}
_state = {"ts": 0, "board": [], "deep": {}}
_crypto = {"ts": 0, "set": None}


def crypto_set():
    """MEXC lists stocks / ETFs / gold as perps too (type 2). Keep crypto only (type 1). Refreshed every 6h."""
    if _crypto["set"] is None or time.time() - _crypto["ts"] > 6 * 3600:
        try:
            d = X._c.get("https://contract.mexc.com/api/v1/contract/detail").json().get("data") or []
            s = {x["symbol"][:-5] for x in d if x.get("type") == 1 and x.get("symbol", "").endswith("_USDT")}
            if len(s) > 100:
                _crypto.update(ts=time.time(), set=s)
        except Exception:
            pass
    return _crypto["set"]


def board():
    rows = []; ok = crypto_set()
    for t in X.tickers() or []:
        s = t.get("symbol", "")
        if not s.endswith("_USDT"):
            continue
        coin = s[:-5]
        if coin in STABLE or not coin.isalnum() or (ok and coin not in ok):
            continue
        try:
            rows.append(dict(coin=coin, price=float(t["lastPrice"]), chg24=round(float(t.get("riseFallRate") or 0) * 100, 2),
                             turnover=float(t.get("amount24") or 0), funding=round(float(t.get("fundingRate") or 0) * 100, 4)))
        except Exception:
            pass
    return [r for r in rows if r["turnover"] >= 1e6]


def verdict(f, rank_up=99, rank_dn=99, in_universe=False):
    """Plain-language verdict with reasons. Only 'enter' when the tested quick rule fires."""
    why = []; side = f["dtrend"] or (1 if f["chg24"] >= 0 else -1)
    qs = M.quick_side(f, rank_up, rank_dn) if in_universe else 0
    hot = f["rsi"] >= 78 or f["ext"] >= 4
    cold = f["rsi"] <= 22 or f["ext"] <= -4
    up_brk = f["close"] > f["hi24"]; dn_brk = f["close"] < f["lo24"]
    if f["dtrend"] > 0: why.append("מגמה יומית עולה")
    elif f["dtrend"] < 0: why.append("מגמה יומית יורדת")
    if f["vol_x"] >= 1.5: why.append(f"נפח פי {f['vol_x']:g} מהרגיל")
    if up_brk: why.append("שבר את השיא של 24 שעות")
    if dn_brk: why.append("שבר את השפל של 24 שעות")
    if qs:
        v, tag, score = ("לונג" if qs > 0 else "שורט"), "enter", 85
        side = qs; why.insert(0, "הכלל של הבוט המהיר נדלק")
    elif (f["chg24"] > 12 and hot) or (f["chg24"] < -12 and cold) or abs(f["chg24"]) >= 25:
        v, tag, score = "לא כדאי — מרדף", "chase", 15
        why.insert(0, f"כבר זז {f['chg24']:+.1f}% ב-24 שעות (RSI {f['rsi']:g}) — כניסה עכשיו = להיכנס מאוחר")
    elif (f["chg24"] > 5 and f["dtrend"] < 0) or (f["chg24"] < -5 and f["dtrend"] > 0):
        v, tag, score = "לא כדאי — נגד המגמה", "against", 25
        why.insert(0, "התנועה של היום הפוכה למגמה היומית")
    elif f["dtrend"] and ((f["dtrend"] > 0 and f["chg24"] > 3) or (f["dtrend"] < 0 and f["chg24"] < -3)):
        v, tag, score = "במעקב", "watch", 55
        why.insert(0, "זז עם המגמה — מחכים לפריצה של 24 שעות בנפח גבוה")
        side = f["dtrend"]
    else:
        v, tag, score = "אין עסקה", "none", 35
    return dict(verdict=v, tag=tag, score=score, why=why[:4], plan=M.plan(f, side))


def scan():
    b = board()
    if not b:
        return _state
    uni = [r for r in b if r["coin"] in M.UNIVERSE]
    up = sorted(uni, key=lambda r: -r["chg24"]); dn = sorted(uni, key=lambda r: r["chg24"])
    rk_up = {r["coin"]: i + 1 for i, r in enumerate(up)}; rk_dn = {r["coin"]: i + 1 for i, r in enumerate(dn)}
    big = [r for r in b if r["turnover"] >= 4e6 and r["coin"] not in M.UNIVERSE]
    extra = sorted(big, key=lambda r: -r["chg24"])[:10] + sorted(big, key=lambda r: r["chg24"])[:8]
    coins = list(dict.fromkeys([r["coin"] for r in uni] + [r["coin"] for r in extra]))

    live = {r["coin"]: r["price"] for r in b}

    def one(c):
        try:
            f = M.features(c)
            if not f:
                return None
            f["live"] = live.get(c)
            v = verdict(f, rk_up.get(c, 99), rk_dn.get(c, 99), c in M.UNIVERSE)
            return c, dict(f, **v, universe=c in M.UNIVERSE)
        except Exception:
            return None
    with ThreadPoolExecutor(6) as ex:
        deep = dict(x for x in ex.map(one, coins) if x)
    _state.update(ts=time.time(), board=b, deep=deep, rk_up=rk_up, rk_dn=rk_dn)
    return _state


def view(filt="best", n=40):
    b = _state["board"]; deep = _state["deep"]
    def row(r):
        d = deep.get(r["coin"]); out = dict(r)
        if d:
            out.update({k: d[k] for k in ("verdict", "tag", "score", "why", "plan", "rsi", "vol_x", "dtrend", "universe", "chg24")})
        return out
    if filt == "up":
        rows = sorted(b, key=lambda r: -r["chg24"])[:n]
    elif filt == "down":
        rows = sorted(b, key=lambda r: r["chg24"])[:n]
    elif filt == "volume":
        rows = sorted(b, key=lambda r: -r["turnover"])[:n]
    else:
        rows = sorted([r for r in b if r["coin"] in deep], key=lambda r: (-deep[r["coin"]]["score"], -abs(r["chg24"])))[:n]
    breadth = round(100 * sum(r["chg24"] > 0 for r in b) / len(b)) if b else None
    return dict(ts=_state["ts"], rows=[row(r) for r in rows], breadth=breadth, total=len(b))


def coin(c):
    c = X.norm(c)
    d = _state["deep"].get(c)
    if d:
        px = (X.context(c) or {}).get("price")
        if px:
            d = dict(d, live=px, plan=M.plan(d, d["plan"]["side"], px))
        return d
    f = M.features(c)
    if not f:
        return None
    f["live"] = (X.context(c) or {}).get("price")
    return dict(f, **verdict(f), universe=c in M.UNIVERSE)
