"""CoinPilot server — one agent, one chart. The agent (pilot.py) consults its advisors, trades a demo book on live
MEXC prices, and explains and draws everything it does."""
import asyncio, hmac, logging, time
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from .compat import guard_otel
guard_otel()
from . import config as C, data as X, store as db, book as B, pilot as P, backtest as BT

log = logging.getLogger("coinpilot")
STATIC = C.ROOT / "static"
TICK_SECONDS = 20
VERSION = "v27"
_BOOT = time.time()


def _migrate_v23():
    """One time: the old room (9 books, the league, the scanner) is gone. Keep a copy, then start one clean book."""
    if db.get("mig_v23"):
        return
    try:
        db.backup_now("before-v23")
    except Exception:
        pass
    start = 1000.0
    try:
        r = db.q("SELECT start FROM portfolios WHERE id=1")
        start = float(r[0]["start"]) if r else 1000.0
    except Exception:
        pass
    db.x("DELETE FROM positions"); db.x("DELETE FROM actions")
    for k in ("bt_last", "bt_hist", "analysts_off", "running"):
        db.x("DELETE FROM settings WHERE k=?", (k,))
    db.put("start_balance", start); db.put("mig_v23", True)
    B.log("agent", "", f"גרסה חדשה: סוכן אחד, גרף אחד. התחלתי תיק נקי של ${start:,.0f}")


@asynccontextmanager
async def lifespan(app):
    _migrate_v23()
    if not C.AUTORUN:
        db.put("running", False)
    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        task.cancel()


async def _loop():
    while True:
        try:
            await asyncio.to_thread(P.tick)
            if time.time() - _BOOT > 180 and BT.due():
                BT.start()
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
    if p.startswith("/api") and p not in ("/api/ping", "/api/health") and not _authed(request):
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
    return dict(ok=True, version=VERSION)


@app.get("/api/state")
async def state():
    return await asyncio.to_thread(P.state)


@app.get("/api/candles/{coin}")
async def candles(coin: str, tf: str = "1h", end: int = 0, bars: int = 500):
    c = X.norm(coin)
    if not c.isalnum() or len(c) > 15 or tf not in P.TFMAP:
        raise HTTPException(400, "בקשה לא תקינה")
    return await asyncio.to_thread(P.candles, c, tf, max(0, end), max(50, min(1000, bars)))


@app.get("/api/desk")
async def desk(coin: str = ""):
    from . import desk as D
    c = X.norm(coin) if coin else ""
    coins = list(P.COINS) + ([c] if c and c.isalnum() and c not in P.COINS and len(c) <= 15 else [])
    return dict(board=await asyncio.to_thread(D.board, coins, P.levels()), cfg=D.cfg())


@app.post("/api/desk/cfg")
async def desk_cfg(request: Request):
    from . import desk as D
    body = await request.json()
    return D.set_cfg({k: body.get(k) for k in D.DEFAULT})


@app.post("/api/desk/open/{coin}")
async def desk_open(coin: str):
    from . import desk as D
    try:
        pid = await asyncio.to_thread(D.open_demo, X.norm(coin), P.levels().get(X.norm(coin)))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return dict(ok=True, id=pid)


@app.get("/api/signals")
async def signals():
    from . import sig as SG
    return await asyncio.to_thread(SG.feed, P.COINS)


@app.get("/api/view/{coin}")
async def view(coin: str, tf: str = "1h"):
    c = X.norm(coin)
    if not c.isalnum() or len(c) > 15 or tf not in P.TFMAP:
        raise HTTPException(400, "בקשה לא תקינה")
    v = await asyncio.to_thread(P.view, c, tf)
    if v.get("error"):
        raise HTTPException(404, v["error"])
    return v


@app.post("/api/focus/{coin}")
def set_focus(coin: str):
    if coin == "auto":
        P.unpin(); return dict(ok=True)
    P.focus(coin); return dict(ok=True)


@app.post("/api/run")
def run(on: int = 1):
    P.set_running(bool(on)); return dict(ok=True, running=bool(on))


@app.post("/api/close/{pid}")
async def close(pid: int):
    err = await asyncio.to_thread(B.close_manual, pid)
    if err:
        raise HTTPException(400, err)
    return dict(ok=True)


@app.post("/api/reset")
def reset(balance: float = 1000.0):
    if not 10 <= balance <= 1_000_000:
        raise HTTPException(400, "סכום לא תקין")
    B.reset(balance); B.log("agent", "", f"התחלתי מחדש עם ${balance:,.0f}")
    return dict(ok=True)


@app.post("/api/backtest/run")
def backtest_run():
    return dict(started=BT.start())


@app.get("/api/health")
def health():
    """Deep health check for deploys: database, the book maths, the UI files. 503 when anything is broken."""
    checks = {}
    try:
        db.q("SELECT 1"); checks["db"] = True
    except Exception:
        checks["db"] = False
    try:
        B.account(); checks["book"] = True
    except Exception:
        checks["book"] = False
    checks["ui"] = all((STATIC / f).exists() for f in ("index.html", "pilot.js", "pro.js", "pilot.css", "lwc.js"))
    ok = all(checks.values())
    guard = []
    try:
        guard = (C.DATA_DIR / "guard.log").read_text().strip().splitlines()[-5:]
    except Exception:
        pass
    return JSONResponse(dict(ok=ok, checks=checks, version=VERSION, guard=guard), status_code=200 if ok else 503)
