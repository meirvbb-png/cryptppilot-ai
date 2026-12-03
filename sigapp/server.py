"""Signals app web API + static UI."""
import asyncio, hmac, json, logging, time
from contextlib import asynccontextmanager
from pathlib import Path
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from . import bybit as B, config as C, engine as E, pine as P, store as db

log = logging.getLogger("sigapp")
STATIC = Path(__file__).parent / "static"
VENDOR = C.ROOT / "app" / "static" / "vendor"
FNG = {"ts": 0, "data": None}


@asynccontextmanager
async def lifespan(app):
    tasks = [asyncio.create_task(E.run()), asyncio.create_task(E.track_loop())]
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
if VENDOR.exists():
    app.mount("/vendor", StaticFiles(directory=VENDOR), name="vendor")


PROXY_HEADERS = ("cf-connecting-ip", "x-forwarded-for", "cf-ray")


def _local(request):
    """Opened on the tablet itself (not through the Cloudflare link)."""
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "localhost") and not any(h in request.headers for h in PROXY_HEADERS)


def _authed(request):
    tok = request.headers.get("x-token") or request.cookies.get("sigtoken") or request.query_params.get("token") or ""
    return _local(request) or hmac.compare_digest(tok, C.TOKEN)


@app.middleware("http")
async def auth(request: Request, call_next):
    if request.url.path.startswith("/api") and request.url.path != "/api/login" and not _authed(request):
        return JSONResponse({"error": "access code required"}, status_code=401)
    return await call_next(request)


@app.post("/api/login")
async def login(request: Request):
    b = await request.json()
    if not hmac.compare_digest(str(b.get("token", "")), C.TOKEN):
        await asyncio.sleep(1)                           # slow down guessing
        raise HTTPException(401, "wrong code")
    r = JSONResponse({"ok": True})
    r.set_cookie("sigtoken", C.TOKEN, max_age=365 * 86400, httponly=True, samesite="lax", secure=not _local(request))
    return r


@app.get("/")
def index(request: Request, token: str = ""):
    if token and hmac.compare_digest(token, C.TOKEN):   # link with ?token=...: remember it and hide it from the address bar
        r = RedirectResponse("/", status_code=303)
        r.set_cookie("sigtoken", C.TOKEN, max_age=365 * 86400, httponly=True, samesite="lax", secure=not _local(request))
        return r
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return JSONResponse(dict(name="CryptoPilot איתותים", short_name="איתותים", start_url="/", display="standalone",
                             background_color="#0b0f17", theme_color="#0b0f17", dir="rtl", lang="he",
                             icons=[dict(src="/static/icon.svg", sizes="any", type="image/svg+xml")]))


def _settings():
    return dict(account=db.get_setting("account", 1000.0), risk=db.get_setting("risk", 1.0),
                risk_mode=db.get_setting("risk_mode", "pct"), risk_usd=db.get_setting("risk_usd", 12.0),
                lev=db.get_setting("lev", 5), disabled=db.get_setting("disabled", []),
                experimental_on=db.get_setting("experimental_on", []))


def _size(s, st):
    risk_usd = st["risk_usd"] if st.get("risk_mode") == "usd" else st["account"] * st["risk"] / 100
    dist = abs(s["entry"] - s["sl"])
    qty = risk_usd / dist if dist > 0 else 0
    notional = qty * s["entry"]
    cap = st["account"] * (st["lev"] if s["market"] == "futures" else 1)
    if notional > cap:                                   # leverage / cash cap
        notional = cap; qty = notional / s["entry"]
    f = C.FEES[s["market"]]
    fee_in = notional * (f["taker"] + C.SLIP)
    win = qty * abs(s["tp"] - s["entry"]) - fee_in - qty * s["tp"] * f["maker"]
    loss = qty * dist + fee_in + qty * s["sl"] * (f["taker"] + C.SLIP)
    return dict(qty=qty, notional=notional, margin=notional / (st["lev"] if s["market"] == "futures" else 1),
                risk_usd=qty * dist, capped=notional >= cap - 1e-9, win_net=win, loss_net=loss,
                fees_rt=fee_in + qty * s["sl"] * (f["taker"] + C.SLIP))


def _view(s, st):
    v = dict(s); v["context"] = json.loads(s["context"] or "{}"); v["size"] = _size(s, st)
    px = s["last_px"] or s["entry"]; risk = abs(s["entry"] - s["sl"]) or 1
    v["live_r"] = s["side"] * (px - s["entry"]) / risk if s["status"] == "active" else s["r_mult"]
    v["style_he"] = E.STYLE_HE.get(s["style"], s["style"])
    d = db.q("SELECT status, order_id FROM demo_orders WHERE signal_id=? ORDER BY id DESC LIMIT 1", (s["id"],))
    v["demo"] = d[0] if d else None
    pp = db.q("SELECT id, status, pnl FROM paper_trades WHERE signal_id=? ORDER BY id DESC LIMIT 1", (s["id"],))
    v["paper"] = pp[0] if pp else None
    return v


@app.get("/api/status")
def status():
    return dict(started=E.STATE["started"], scanning=E.STATE["scanning"], last_scan=E.STATE["last_scan"],
                universe={m: len(v) for m, v in E.STATE["universe"].items()}, errors=E.STATE["errors"][-5:],
                specs=[dict(id=s["id"], style=s["style"], style_he=E.STYLE_HE[s["style"]], strategy=s.get("name") or s["strategy"], tf=s["tf"],
                            markets=s["markets"], verdict=s["verdict"], bench=s.get("bench", {}), desc=s.get("desc", ""),
                            pine=s["strategy"] == "PINE", lab_run=s.get("lab_run"),
                            on=(s["id"] in _settings()["experimental_on"]) if s["verdict"] == "experimental" else s["id"] not in _settings()["disabled"]) for s in E.all_specs()],
                settings=_settings(), server_time=time.time())


@app.get("/api/signals")
def signals(status: str = "active", market: str = "", style: str = "", limit: int = 200):
    st = _settings()
    sql = "SELECT * FROM signals WHERE 1=1"; a = []
    if status == "active":
        sql += " AND status='active'"
    elif status == "closed":
        sql += " AND status!='active'"
    if market:
        sql += " AND market=?"; a.append(market)
    if style:
        sql += " AND style=?"; a.append(style)
    sql += " ORDER BY ts DESC LIMIT ?"; a.append(limit)
    return [_view(s, st) for s in db.q(sql, a)]


@app.get("/api/stats")
def stats():
    rows = db.q("SELECT * FROM signals")
    out = {"all": E.stats(rows)}
    for key in ("market", "style", "strategy"):
        out[key] = {v: E.stats([r for r in rows if r[key] == v]) for v in sorted({r[key] for r in rows})}
    return out


@app.get("/api/candles")
def candles(symbol: str, market: str = "futures", tf: str = "1h", limit: int = 500):
    symbol = symbol.upper() if symbol.upper().endswith("USDT") else symbol.upper() + "USDT"
    try:
        df = B.klines("spot" if market == "spot" else "futures", symbol, tf if tf in B.TF_SEC else "1h",
                      limit=max(50, min(1000, limit)), now=time.time() + 10**6)     # include the running candle
    except Exception:
        df = None
    if df is None or not len(df):
        raise HTTPException(404, "no data")
    return [dict(time=int(t.timestamp()), open=o, high=h, low=l, close=c, volume=v)
            for t, o, h, l, c, v in zip(df.index, df.open, df.high, df.low, df.close, df.volume)]


@app.get("/api/market")
def market():
    tk = E.STATE["tickers"].get("futures") or {}
    uni = {u["symbol"] for u in E.STATE["universe"].get("futures") or []}
    rows = [dict(symbol=s, chg=100 * float(t.get("price24hPcnt") or 0), turnover=float(t.get("turnover24h") or 0),
                 funding=100 * float(t.get("fundingRate") or 0), price=float(t.get("lastPrice") or 0))
            for s, t in tk.items() if s in uni]
    if time.time() - FNG["ts"] > 3600:
        try:
            d = httpx.get("https://api.alternative.me/fng/", params={"limit": 8}, timeout=10).json()["data"]
            FNG.update(ts=time.time(), data=dict(value=int(d[0]["value"]), label=d[0]["value_classification"],
                                                 week_ago=int(d[7]["value"]) if len(d) > 7 else None))
        except Exception:
            pass
    srt = lambda k, rev: sorted(rows, key=lambda r: r[k], reverse=rev)[:8]
    return dict(fng=FNG["data"], gainers=srt("chg", True), losers=srt("chg", False),
                funding_hi=srt("funding", True)[:5], funding_lo=srt("funding", False)[:5],
                btc=next((r for r in rows if r["symbol"] == "BTCUSDT"), None))


@app.post("/api/settings")
async def set_settings(request: Request):
    b = await request.json()
    if b.get("risk_mode") in ("pct", "usd"):
        db.set_setting("risk_mode", b["risk_mode"])
    for k, lo, hi in (("account", 10, 10_000_000), ("risk", 0.1, 5), ("lev", 1, 20), ("risk_usd", 1, 100_000)):
        if k in b:
            db.set_setting(k, max(lo, min(hi, float(b[k]))))
    if "disabled" in b:
        db.set_setting("disabled", [str(x) for x in b["disabled"]])
    if "experimental_on" in b:
        db.set_setting("experimental_on", [str(x) for x in b["experimental_on"]])
    return _settings()


# ---------------- Pine Lab ----------------
@app.get("/api/lab/example")
def lab_example():

    return dict(source=P.L.EXAMPLE)


@app.post("/api/lab")
async def lab_start(request: Request):
    b = await request.json()
    if not str(b.get("source", "")).strip():
        raise HTTPException(400, "empty script")
    return dict(id=P.start(b))


@app.get("/api/lab")
def lab_list():
    return [P.run_view(r) for r in db.q("SELECT id,ts,status,name,request,result,error FROM lab_runs ORDER BY id DESC LIMIT 20")]


@app.get("/api/lab/{rid}")
def lab_get(rid: int):
    r = db.q("SELECT * FROM lab_runs WHERE id=?", (rid,))
    if not r:
        raise HTTPException(404)
    return P.run_view(r[0])


@app.post("/api/lab/{rid}/activate")
def lab_activate(rid: int):
    try:
        return P.activate(rid)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/pine/{spec_id}")
def pine_remove(spec_id: str):
    P.remove(spec_id); return {"ok": True}


# ---------------- Bybit demo account ----------------
from . import demo as DM  # noqa: E402
DEMO = DM.Demo()


@app.get("/api/demo")
def demo_status():
    return DEMO.status()


@app.post("/api/demo/keys")
async def demo_keys(request: Request):
    b = await request.json()
    k, sct = str(b.get("key", "")).strip(), str(b.get("secret", "")).strip()
    if not (6 <= len(k) <= 100 and 6 <= len(sct) <= 200):
        raise HTTPException(400, "מפתח לא תקין")
    db.set_setting("demo_key", k); db.set_setting("demo_secret", sct)
    st = await asyncio.to_thread(DEMO.status)
    if not st["connected"]:
        db.set_setting("demo_key", ""); db.set_setting("demo_secret", "")
    return st


@app.delete("/api/demo/keys")
def demo_forget():
    db.set_setting("demo_key", ""); db.set_setting("demo_secret", ""); return {"ok": True}


@app.post("/api/demo/open/{sid}")
async def demo_open(sid: int):
    r = db.q("SELECT * FROM signals WHERE id=?", (sid,))
    if not r:
        raise HTTPException(404)
    if db.q("SELECT id FROM demo_orders WHERE signal_id=? AND status='sent'", (sid,)):
        raise HTTPException(400, "האיתות הזה כבר נפתח בדמו")
    st = _settings(); z = _size(r[0], st)
    try:
        return await asyncio.to_thread(DEMO.open, r[0], z["qty"], int(st["lev"]))
    except Exception as e:
        raise HTTPException(400, str(e))


# ---------------- in-app demo portfolio (no Bybit account needed) ----------------
from . import paper as PP  # noqa: E402


def _live_px(symbol, market, fallback):
    t = (E.STATE["tickers"].get(market) or {}).get(symbol) or {}
    try:
        return float(t.get("lastPrice") or 0) or fallback
    except (TypeError, ValueError):
        return fallback


@app.get("/api/paper")
def paper_view():
    opn = db.q("SELECT * FROM paper_trades WHERE status='open' ORDER BY ts DESC")
    for t in opn:
        t["last_px"] = _live_px(t["symbol"], t["market"], t["last_px"] or t["entry"])
        t["upnl"] = t["side"] * t["qty"] * (t["last_px"] - t["entry"]) - t["fees"]
    closed = db.q("SELECT * FROM paper_trades WHERE status!='open' ORDER BY exit_ts DESC LIMIT 200")
    pn = [c["pnl"] for c in closed]
    wins = [x for x in pn if x > 0]; losses = [x for x in pn if x <= 0]
    acc = PP.account(); acc["upnl"] = sum(t["upnl"] + t["fees"] for t in opn); acc["equity"] = acc["balance"] + acc["upnl"]
    return dict(account=acc, open=opn, closed=closed,
                stats=dict(n=len(pn), win=round(100 * len(wins) / len(pn), 1) if pn else None, total=round(sum(pn), 2),
                           avg_win=round(sum(wins) / len(wins), 2) if wins else None,
                           avg_loss=round(sum(losses) / len(losses), 2) if losses else None))


@app.post("/api/paper/open/{sid}")
def paper_open(sid: int):
    r = db.q("SELECT * FROM signals WHERE id=?", (sid,))
    if not r or r[0]["status"] != "active":
        raise HTTPException(400, "האיתות כבר לא פעיל")
    s = r[0]; px = _live_px(s["symbol"], s["market"], s["last_px"] or s["entry"])
    try:
        tid = PP.open_trade(s, _size(s, _settings()), px)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return dict(id=tid, price=px)


@app.post("/api/paper/close/{tid}")
def paper_close(tid: int):
    r = db.q("SELECT * FROM paper_trades WHERE id=? AND status='open'", (tid,))
    if not r:
        raise HTTPException(404)
    px = _live_px(r[0]["symbol"], r[0]["market"], r[0]["last_px"] or r[0]["entry"])
    return dict(pnl=PP.close_trade(r[0], px, "manual", time.time()))


@app.post("/api/paper/reset")
async def paper_reset(request: Request):
    b = await request.json()
    PP.reset(max(10.0, min(10_000_000.0, float(b.get("balance", 1000)))))
    return PP.account()


# ---------------- coin analyzer (competing agents) ----------------
from . import agents as AG  # noqa: E402


@app.get("/api/analyze")
async def analyze(symbol: str, style: str = "day"):
    if not symbol or len(symbol) > 20:
        raise HTTPException(400, "שם מטבע לא תקין")
    if style not in AG.STYLES:
        style = "day"
    r = await asyncio.to_thread(AG.analyze, symbol, style)
    if r.get("error"):
        raise HTTPException(404, r["error"])
    st = _settings()
    if r.get("action") == "trade":
        r["size"] = _size(dict(entry=r["entry"], sl=r["sl"], tp=r["tp"], market="futures"), st)
    return r


@app.post("/api/analyze/paper/{symbol}")
async def analyze_paper(symbol: str, style: str = "day"):
    if style not in AG.STYLES:
        style = "day"
    r = await asyncio.to_thread(AG.analyze, symbol, style)
    if r.get("action") != "trade":
        raise HTTPException(400, "אין עסקה לפתוח")
    now = time.time()
    exp_h = r.get("exp_h", 72)
    sid = db.x("""INSERT INTO signals(ts,symbol,market,style,strategy,tf,side,entry,sl,tp,rr,expires,last_px,last_check,bar_time,context)
                  VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (now, r["symbol"], "futures", r.get("style", "analyzer"), "AGENTS", r.get("tf", "4h"), r["side"], r["entry"], r["sl"], r["tp"],
                r["rr"], now + exp_h * 3600, r["entry"], now, "analyzer", json.dumps({"agents": [a["name"] for a in r["agents"]]})))
    sig = db.q("SELECT * FROM signals WHERE id=?", (sid,))[0]
    try:
        tid = PP.open_trade(sig, _size(sig, _settings()), r["entry"], now)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return dict(signal_id=sid, trade_id=tid)
