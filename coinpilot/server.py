"""CoinPilot server: the live agent room + a single-coin analyzer, on real data with a demo portfolio."""
import asyncio, hmac, logging
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from . import agents as AG, config as C, data as X, review as RV, room as R, store as db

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
    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        task.cancel()


async def _loop():
    while True:
        try:
            await asyncio.to_thread(R.tick)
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
    if p.startswith("/api") and p not in ("/api/login", "/api/ping") and not _authed(request):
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
    return dict(ok=True, sources=X.reachable(), watchlist=C.WATCHLIST)


@app.get("/api/snapshot")
async def snapshot(style: str = ""):
    return await asyncio.to_thread(R.snapshot, style or None)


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
def room_reset(balance: float = 1000.0):
    R.reset(balance); return dict(ok=True)


@app.post("/api/room/tick")
async def room_tick():
    await asyncio.to_thread(R.tick); return await asyncio.to_thread(R.snapshot, None)


@app.get("/api/chart/{symbol}")
async def chart(symbol: str, tf: str = "1h", end: int = 0, bars: int = 400):
    coin = X.norm(symbol)
    if not coin.isalnum() or len(coin) > 15:
        raise HTTPException(400, "שם מטבע לא תקין")
    rows, src = await asyncio.to_thread(X.chart_history, coin, tf, end, bars)
    if not rows:
        raise HTTPException(404, f"אין נתוני גרף ל-{coin} בטווח הזה")
    pos = await asyncio.to_thread(db.q, "SELECT id,side,entry,sl,tp,ts,opened_by,status,trail FROM positions WHERE coin=? AND status IN ('open','pending')", (coin,))
    al = await asyncio.to_thread(db.q, "SELECT id,price,dir,note FROM alerts WHERE coin=? AND status='active'", (coin,))
    return dict(coin=coin, tf=tf, source=src, candles=rows, positions=pos, alerts=al)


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
async def room_open(symbol: str, side: str = "long", amount: float = 0, lev: float = 0, limit: float = 0, trail: int = 0):
    s = 1 if side in ("long", "buy", "1") else -1
    if amount and not (1 <= amount <= 1_000_000):
        raise HTTPException(400, "סכום לא תקין")
    lev = max(1.0, min(20.0, lev)) if lev else None
    if limit < 0:
        raise HTTPException(400, "מחיר לימיט לא תקין")
    pid = await asyncio.to_thread(R.manual_open, X.norm(symbol), s, None, None, amount or None, lev, limit or None, bool(trail))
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
async def stats():
    return await asyncio.to_thread(R.stats)


@app.get("/api/journal")
async def journal(ai: int = 0):
    ins = await asyncio.to_thread(RV.insights)
    if ai:
        ins["ai"] = await asyncio.to_thread(RV.journal_llm, ins)
    return ins


@app.post("/api/room/close/{symbol}")
async def room_close(symbol: str, id: int = 0):
    coin = X.norm(symbol)
    if id:
        rows = await asyncio.to_thread(db.q, "SELECT * FROM positions WHERE id=? AND status='open'", (id,))
    else:
        rows = await asyncio.to_thread(db.q, "SELECT * FROM positions WHERE coin=? AND status='open' ORDER BY (opened_by='you') DESC, id", (coin,))
    if not rows:
        raise HTTPException(404, "אין פוזיציה פתוחה למטבע הזה")
    pos = rows[0]
    px = pos["last_px"] or pos["entry"]
    import time as _t
    await asyncio.to_thread(R.close_position, pos, px, "manual", _t.time())
    return dict(ok=True)


@app.post("/api/analyze/paper/{symbol}")
async def analyze_paper(symbol: str, style: str = "day", amount: float = 0, lev: float = 0):
    if style not in AG.STYLES:
        style = "day"
    r = await asyncio.to_thread(AG.analyze, symbol, style)
    if r.get("action") != "trade":
        raise HTTPException(400, "אין עסקה לפתוח כרגע")
    if amount and 1 <= amount <= 1_000_000:
        r = dict(r, amount=amount, lev=max(1.0, min(20.0, lev)) if lev else None)
    pid = await asyncio.to_thread(R.open_position, X.norm(symbol), r, "you")
    if not pid:
        raise HTTPException(400, R.LAST_ERR["msg"] or "לא נפתחה עסקה")
    asyncio.create_task(asyncio.to_thread(RV.review_and_store, pid))
    return dict(position_id=pid)
