"""CoinPilot server: the live agent room + a single-coin analyzer, on real data with a demo portfolio."""
import asyncio, hmac, logging, time
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from .compat import guard_otel
guard_otel()
from . import agents as AG, config as C, data as X, review as RV, room as R, store as db, replay as RP, scanner as SC, league as LG, backtest as BT

log = logging.getLogger("coinpilot")
STATIC = C.ROOT / "static"
TICK_SECONDS = 20


@asynccontextmanager
async def lifespan(app):
    # 24/7 auto-scanner: unless told to boot paused, start the room trading right away
    # (ephemeral storage resets the flag on every restart, so we re-arm it here).
    if C.AUTORUN and not db.get("running", False):
        try:
            R.set_running(True)
        except Exception as e:
            log.warning("autorun: %s", e)
    try:
        SC.init(); LG.init()
    except Exception as e:
        log.warning("scanner init: %s", e)
    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        task.cancel()


_BOOT = time.time()


async def _loop():
    while True:
        try:
            await asyncio.to_thread(R.tick)
            if time.time() - SC._state["last"] >= SC.EVERY and not SC._state["running"]:
                asyncio.create_task(asyncio.to_thread(SC.sweep))      # market-wide scan, in the background
            if time.time() - _BOOT > 180 and BT.due():
                BT.start()                                            # weekly league backtest, in its own thread
        except Exception as e:
            log.warning("tick: %s", e)
        await asyncio.sleep(TICK_SECONDS)


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
PROXY = ("x-forwarded-for", "x-real-ip", "forwarded")


def _local(request):
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "localhost") and not any(h in request.headers for h in PROXY)


def _authed(request):
    tok = request.headers.get("x-token") or request.cookies.get("cptoken") or request.query_params.get("token") or ""
    return _local(request) or hmac.compare_digest(tok, C.TOKEN)


@app.middleware("http")
async def auth(request: Request, call_next):
    p = request.url.path
    if p.startswith("/api") and p not in ("/api/login", "/api/ping", "/api/health") and not _authed(request):
        return JSONResponse({"error": "access code required"}, status_code=401)
    return await call_next(request)


@app.get("/")
def index(request: Request, token: str = ""):
    if token and hmac.compare_digest(token, C.TOKEN):
        r = RedirectResponse("/", status_code=303)
        r.set_cookie("cptoken", C.TOKEN, max_age=365 * 86400, httponly=True, samesite="lax", secure=not _local(request))
        return r
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/api/ping")
def ping():
    return dict(ok=True, sources=X.reachable(), watchlist=R.watchlist())


@app.get("/api/snapshot")
async def snapshot(style: str = "", pf: int = 1):
    return await asyncio.to_thread(R.snapshot, style or None, pf)


@app.post("/api/room/start")
def room_start():
    R.set_running(True); return dict(running=True)


@app.post("/api/room/stop")
def room_stop():
    R.set_running(False); return dict(running=False)


@app.post("/api/room/style/{style}")
def room_style(style: str):
    R.set_style(style); return dict(style=style)


@app.post("/api/room/reset")
def room_reset(balance: float = 100.0):
    R.reset(balance); return dict(ok=True)


@app.post("/api/room/tick")
async def room_tick():
    await asyncio.to_thread(R.tick); return await asyncio.to_thread(R.snapshot, None)


@app.get("/api/chart/{symbol}")
async def chart(symbol: str, tf: str = "1h", end: int = 0, bars: int = 400, pf: int = 1):
    coin = X.norm(symbol)
    if not coin.isalnum() or len(coin) > 15:
        raise HTTPException(400, "שם מטבע לא תקין")
    rows, src = await asyncio.to_thread(X.chart_history, coin, tf, end, bars)
    if not rows:
        raise HTTPException(404, f"אין נתוני גרף ל-{coin} בטווח הזה")
    pos = await asyncio.to_thread(db.q, "SELECT id,side,entry,sl,tp,ts,opened_by,status,trail FROM positions WHERE coin=? AND status IN ('open','pending') AND pf=?", (coin, pf))
    al = await asyncio.to_thread(db.q, "SELECT id,price,dir,note FROM alerts WHERE coin=? AND status='active'", (coin,))
    hist = await asyncio.to_thread(db.q, "SELECT id,side,entry,exit_px,ts,exit_ts,pnl,opened_by,exit_reason FROM positions "
                                         "WHERE coin=? AND status='closed' AND pf=? ORDER BY exit_ts DESC LIMIT 200", (coin, pf))
    try:
        sig = await asyncio.to_thread(db.q, "SELECT id,ts,side,entry,sl,tp,status,trigger FROM signals WHERE coin=? ORDER BY id DESC LIMIT 60", (coin,))
    except Exception:
        sig = []
    return dict(coin=coin, tf=tf, source=src, candles=rows, positions=pos, alerts=al, history=hist, signals=sig)


@app.post("/api/review/{pid}")
async def review_now(pid: int):
    rv = await asyncio.to_thread(RV.review_and_store, pid)
    if not rv:
        raise HTTPException(404, "העסקה לא פתוחה")
    return rv


@app.post("/api/room/adjust/{pid}")
async def adjust(pid: int, sl: float = 0, tp: float = 0):
    err = await asyncio.to_thread(R.adjust, pid, sl or None, tp or None)
    if err:
        raise HTTPException(400, err)
    rv = await asyncio.to_thread(RV.review_and_store, pid)
    return dict(ok=True, review=rv)


@app.get("/api/analyze")
async def analyze(symbol: str, style: str = "day"):
    if not symbol or len(symbol) > 20:
        raise HTTPException(400, "שם מטבע לא תקין")
    if style not in AG.STYLES:
        style = "day"
    r = await asyncio.to_thread(AG.analyze, symbol, style)
    if r.get("error"):
        raise HTTPException(404, r["error"])
    return r


@app.post("/api/room/open/{symbol}")
async def room_open(symbol: str, side: str = "long", amount: float = 0, lev: float = 0, limit: float = 0, trail: int = 0,
                    pf: int = 1, risk: float = 0):
    s = 1 if side in ("long", "buy", "1") else -1
    if amount and not (1 <= amount <= 1_000_000):
        raise HTTPException(400, "סכום לא תקין")
    lev = max(1.0, min(20.0, lev)) if lev else None
    if limit < 0:
        raise HTTPException(400, "מחיר לימיט לא תקין")
    pid = await asyncio.to_thread(R.manual_open, X.norm(symbol), s, None, None, amount or None, lev, limit or None, bool(trail), pf, risk or None)
    if not pid:
        raise HTTPException(400, R.LAST_ERR["msg"] or "לא נפתחה עסקה")
    if not limit:
        asyncio.create_task(asyncio.to_thread(RV.review_and_store, pid))
    return dict(position_id=pid, side=s, pending=bool(limit))


@app.post("/api/room/partial/{pid}")
async def room_partial(pid: int, frac: float = 0.5):
    err = await asyncio.to_thread(R.partial_close, pid, frac)
    if err:
        raise HTTPException(400, err)
    return dict(ok=True)


@app.post("/api/room/cancel/{pid}")
async def room_cancel(pid: int):
    err = await asyncio.to_thread(R.cancel_order, pid)
    if err:
        raise HTTPException(400, err)
    return dict(ok=True)


@app.post("/api/room/trail/{pid}")
async def room_trail(pid: int, on: int = 1):
    rows = await asyncio.to_thread(db.q, "SELECT * FROM positions WHERE id=? AND status IN ('open','pending')", (pid,))
    if not rows:
        raise HTTPException(404, "העסקה לא פתוחה")
    p = rows[0]
    d = abs((p["last_px"] or p["entry"]) - p["sl"]) if on else None
    await asyncio.to_thread(db.x, "UPDATE positions SET trail=? WHERE id=?", (d, pid))
    return dict(ok=True, trail=d)


@app.post("/api/alerts")
async def alert_add(coin: str, price: float, note: str = ""):
    if not price or price <= 0:
        raise HTTPException(400, "מחיר לא תקין")
    aid, err = await asyncio.to_thread(R.add_alert, X.norm(coin), price, note)
    if err:
        raise HTTPException(400, err)
    return dict(id=aid)


@app.delete("/api/alerts/{aid}")
async def alert_del(aid: int):
    await asyncio.to_thread(db.x, "UPDATE alerts SET status='deleted' WHERE id=?", (aid,))
    return dict(ok=True)


@app.get("/api/stats")
async def stats(pf: int = 1):
    return await asyncio.to_thread(R.stats, pf)


@app.get("/api/journal")
async def journal(ai: int = 0):
    ins = await asyncio.to_thread(RV.insights)
    if ai:
        ins["ai"] = await asyncio.to_thread(RV.journal_llm, ins)
    return ins


@app.post("/api/room/close/{symbol}")
async def room_close(symbol: str, id: int = 0, pf: int = 1):
    coin = X.norm(symbol)
    if id:
        rows = await asyncio.to_thread(db.q, "SELECT * FROM positions WHERE id=? AND status='open'", (id,))
    else:
        rows = await asyncio.to_thread(db.q, "SELECT * FROM positions WHERE coin=? AND status='open' AND pf=? ORDER BY (opened_by='you') DESC, id", (coin, pf))
    if not rows:
        raise HTTPException(404, "אין פוזיציה פתוחה למטבע הזה")
    pos = rows[0]
    px = pos["last_px"] or pos["entry"]
    import time as _t
    await asyncio.to_thread(R.close_position, pos, px, "manual", _t.time())
    return dict(ok=True)


@app.post("/api/analyze/paper/{symbol}")
async def analyze_paper(symbol: str, style: str = "day", amount: float = 0, lev: float = 0, pf: int = 1):
    if style not in AG.STYLES:
        style = "day"
    r = await asyncio.to_thread(AG.analyze, symbol, style)
    if r.get("action") != "trade":
        raise HTTPException(400, "אין עסקה לפתוח כרגע")
    if amount and 1 <= amount <= 1_000_000:
        r = dict(r, amount=amount, lev=max(1.0, min(20.0, lev)) if lev else None)
    pid = await asyncio.to_thread(R.open_position, X.norm(symbol), r, "you", None, pf)
    if not pid:
        raise HTTPException(400, R.LAST_ERR["msg"] or "לא נפתחה עסקה")
    asyncio.create_task(asyncio.to_thread(RV.review_and_store, pid))
    return dict(position_id=pid)


# ---------------- v9: watchlist, drawings, size calc, analysts, replay, daily, portfolios ----------
@app.get("/api/watchlist")
def wl_get():
    return dict(watchlist=R.watchlist(), default=C.WATCHLIST)


@app.post("/api/watchlist")
async def wl_set(request: Request):
    body = await request.json()
    err = await asyncio.to_thread(R.set_watchlist, body.get("coins") or [])
    if err:
        raise HTTPException(400, err)
    return dict(watchlist=R.watchlist())


@app.get("/api/draw/{coin}")
def draw_get(coin: str):
    return dict(coin=X.norm(coin), items=db.get("draw:" + X.norm(coin), []))


@app.put("/api/draw/{coin}")
async def draw_put(coin: str, request: Request):
    items = (await request.json()).get("items") or []
    clean = []
    for it in items[:60]:                                  # trend / hline only, numbers only
        if it.get("t") in ("trend", "hline", "ray"):
            try:
                clean.append(dict(t=it["t"], p=[[int(a), float(b)] for a, b in it.get("p", [])][:2],
                                  c=str(it.get("c") or "#2962ff")[:9]))
            except Exception:
                pass
    db.put("draw:" + X.norm(coin), clean)
    return dict(ok=True, n=len(clean))


@app.get("/api/size/{symbol}")
async def size_calc(symbol: str, side: str = "long", risk: float = 1.0, lev: float = 5, pf: int = 1, limit: float = 0):
    risk = max(0.1, min(10.0, risk)); lev = max(1.0, min(50.0, lev))
    r = await asyncio.to_thread(R.size, X.norm(symbol), 1 if side != "short" else -1, risk, lev, pf, limit or None)
    if not r:
        raise HTTPException(404, "אין מחיר חי למטבע הזה")
    return r


@app.get("/api/analysts")
async def analysts(pf: int = 0):
    return await asyncio.to_thread(R.analysts_board, pf or None)


@app.post("/api/analysts/toggle")
async def analysts_toggle(name: str, on: int = 1):
    err = await asyncio.to_thread(R.toggle_analyst, name, bool(on))
    if err:
        raise HTTPException(400, err)
    return await asyncio.to_thread(R.analysts_board, None)


@app.get("/api/replay/{symbol}")
async def replay(symbol: str, date: str, style: str = "day", days: float = 0):
    if style not in AG.STYLES:
        style = "day"
    r = await asyncio.to_thread(RP.replay, X.norm(symbol), date, style, days or None, R.analysts_off())
    if r.get("error"):
        raise HTTPException(400, r["error"])
    return r


@app.get("/api/daily")
async def daily(pf: int = 1, day: str = ""):
    return await asyncio.to_thread(R.daily, pf, day or None)


@app.get("/api/portfolios")
async def portfolios():
    return await asyncio.to_thread(R.portfolios_summary)


@app.get("/api/backtest")
def backtest_status():
    return BT.status()


@app.post("/api/backtest/run")
def backtest_run():
    return dict(ok=BT.start(), **{k: v for k, v in BT.status().items() if k in ("running", "progress")})


@app.post("/api/portfolios/{pf}/agents")
def pf_agents(pf: int, on: int = 1):
    R.set_pf_agents(pf, bool(on)); return dict(ok=True)


# ---------------- v10 ----------------------------------------------------------------
@app.get("/api/health")
def health():
    """Deep health check for deploys: the database answers, the portfolio maths runs, the UI files exist.
    Returns 503 when anything is broken, so a bad release is caught before anyone opens the app."""
    checks = {}
    try:
        db.q("SELECT 1"); checks["db"] = True
    except Exception:
        checks["db"] = False
    try:
        R.account(1); R.portfolios_summary(); checks["room"] = True
    except Exception:
        checks["room"] = False
    checks["ui"] = all((STATIC / f).exists() for f in ("index.html", "app.js", "v9.js", "v10.js", "v11.js", "v12.js", "viewer.js", "ind.js", "app.css", "lwc.js", "v14.js", "v17.js", "v18.js"))
    ok = all(checks.values())
    guard = []
    try:
        guard = (C.DATA_DIR / "guard.log").read_text().strip().splitlines()[-5:]
    except Exception:
        pass
    return JSONResponse(dict(ok=ok, checks=checks, version="v20", guard=guard), status_code=200 if ok else 503)


@app.get("/api/signals")
async def signals():
    return await asyncio.to_thread(SC.board)


@app.post("/api/signals/scan")
async def signals_scan():
    await asyncio.to_thread(SC.sweep, True)
    return await asyncio.to_thread(SC.board)


@app.post("/api/signals/{sid}/take")
async def signals_take(sid: int, pf: int = 1, amount: float = 10, lev: float = 5):
    pid, err = await asyncio.to_thread(SC.take, sid, pf, amount, lev)
    if not pid:
        raise HTTPException(400, err or "לא ניתן לפתוח")
    asyncio.create_task(asyncio.to_thread(RV.review_and_store, pid))
    return dict(ok=True, pid=pid)


@app.post("/api/analysts/auto")
async def analysts_auto(on: int = 1):
    await asyncio.to_thread(R.set_analysts_auto, bool(on))
    return await asyncio.to_thread(R.analysts_board, None)


@app.get("/api/discipline")
async def discipline(pf: int = 0):
    return await asyncio.to_thread(RV.discipline, pf or None)


@app.get("/api/compare")
async def compare(coins: str, tf: str = "1h", bars: int = 168):
    """Several coins on one axis: % change from the first candle of the window."""
    out = []
    names = [X.norm(c) for c in coins.split(",") if c.strip()][:10]

    def one(c):
        rows, _ = X.chart_history(c, tf, 0, bars)
        if not rows:
            return None
        b = rows[0][4]
        return dict(coin=c, pts=[[r[0], round(100 * (r[4] / b - 1), 3)] for r in rows], last=rows[-1][4],
                    chg=round(100 * (rows[-1][4] / b - 1), 2))
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as ex:
        out = [r for r in await asyncio.to_thread(lambda: list(ex.map(one, names))) if r]
    out.sort(key=lambda r: -r["chg"])
    return dict(tf=tf, bars=bars, series=out)
