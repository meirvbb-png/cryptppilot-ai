"""CoinPilot 2 server."""
import asyncio, hmac, json, logging, time
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from coinpilot import config as C, data as X
from . import db, book as B, scanner as S, bot, agent as A, methods as M, desk, monitor, risk as risk_mod
from . import charts, explain as explain_mod

log = logging.getLogger("cp2")
ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
VERSION = "2.0"
_t = {"scan": 0, "swing": 0, "brief": None}


async def _loop():
    await asyncio.sleep(3)
    while True:
        now = time.time()
        try:
            await asyncio.to_thread(B.track)
            if now - _t["scan"] > 150:
                _t["scan"] = now
                await asyncio.to_thread(S.scan)
                await asyncio.to_thread(bot.run_quick)
                _t["brief"] = await asyncio.to_thread(A.brief)
            if now - _t["swing"] > 600:
                _t["swing"] = now
                await asyncio.to_thread(bot.run_swing)
        except Exception as e:
            log.warning("loop: %s", e)
            monitor.capture(e)
        await asyncio.sleep(20)


@asynccontextmanager
async def lifespan(app):
    for b in B.BOOKS:
        if db.get("born_" + b) is None:
            db.put("born_" + b, time.time()); db.put("start_" + b, 1000.0)
    if not db.get("hello"):
        db.put("hello", True)
        db.event("info", "", "ברוך הבא ל-CoinPilot 2. הכל דמו: בוט סווינג, בוט מהיר (ניסוי), התיק שלך.")
    monitor.init()
    try:
        await asyncio.to_thread(B.reconcile)
    except Exception as e:
        log.warning("reconcile: %s", e)
        monitor.capture(e)
    task = asyncio.create_task(_loop())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
PROXY = ("x-forwarded-for", "x-real-ip", "forwarded")


def _local(r):
    h = r.client.host if r.client else ""
    return h in ("127.0.0.1", "::1", "localhost") and not any(k in r.headers for k in PROXY)


@app.middleware("http")
async def auth(request: Request, call_next):
    p = request.url.path
    if p.startswith("/api") and p not in ("/api/ping", "/api/health", "/api/login"):
        tok = request.headers.get("x-token") or request.cookies.get("cptoken") or ""
        if not (_local(request) or hmac.compare_digest(tok, C.TOKEN)):
            return JSONResponse({"error": "צריך קוד גישה"}, status_code=401)
    return await call_next(request)


@app.post("/api/login")
async def login(request: Request):
    body = await request.json()
    if not hmac.compare_digest(str(body.get("token", "")), C.TOKEN):
        return JSONResponse({"error": "קוד שגוי"}, status_code=401)
    r = JSONResponse({"ok": True})
    r.set_cookie("cptoken", C.TOKEN, max_age=365 * 86400, httponly=True, samesite="lax", secure=not _local(request))
    return r


def bad(e):
    return JSONResponse({"error": str(e)}, status_code=400)


@app.get("/desk")
def desk_page(request: Request):
    if "token" in request.query_params:
        return RedirectResponse("/desk", status_code=303)
    return FileResponse(STATIC / "desk.html", headers={"Cache-Control": "no-cache"})


@app.get("/")
def index(request: Request):
    # Old links put the access code in ?token=. Drop it from the address bar and do not accept it.
    if "token" in request.query_params:
        return RedirectResponse("/", status_code=303)
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/sw.js")
def sw():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/api/ping")
def ping():
    return dict(ok=True, version=VERSION)


@app.get("/api/health")
def health():
    """For the release guard on the server (deploy/ample/cp-guard.sh): healthy once the loop is scanning."""
    return dict(ok=True, version=VERSION, scanned=bool(S._state["ts"]))


@app.get("/api/home")
def home():
    unread = db.q("SELECT COUNT(*) n FROM events WHERE seen=0")[0]["n"]
    return dict(books=[B.account(b) for b in B.BOOKS], brief=_t["brief"] or A.brief(), unread=unread,
                bots={b: bot.enabled(b) for b in ("swing", "quick")}, curves={b: B.curve(b) for b in B.BOOKS},
                ai=bool(__import__("os").environ.get("CP_LLM_KEY")))


@app.get("/api/scanner")
def scanner(f: str = "best"):
    return S.view(f)


@app.get("/api/coin/{coin}")
async def coin(coin: str):
    d = await asyncio.to_thread(S.coin, coin)
    if not d:
        return bad("אין נתונים למטבע הזה")
    sw = await asyncio.to_thread(M.rider, X.norm(coin))
    return dict(d, rider=sw)


@app.get("/api/candles/{coin}")
async def candles(coin: str, tf: str = "1h", bars: int = 500):
    rows, src = await asyncio.to_thread(X.chart_history, coin, tf, 0, bars)
    return dict(rows=rows, src=src)


@app.get("/api/methods")
def methods():
    r = json.loads((ROOT / "research.json").read_text())
    return dict(research=r, live=dict(rider=B.stats("rider"), quick=B.stats("quick")), rider=M.RIDER, quick=M.QUICK)


@app.get("/api/watch")
async def watch():
    return dict(rows=await asyncio.to_thread(bot.watchlist))


@app.get("/api/book/{book}")
def book(book: str):
    if book not in B.BOOKS:
        return bad("אין תיק כזה")
    return dict(account=B.account(book), open=B.positions(book), history=B.history(book), curve=B.curve(book))


@app.post("/api/trade")
async def trade(req: Request):
    j = await req.json()
    try:
        tp = j.get("tp")
        tid = await asyncio.to_thread(B.open_trade, "me", j.get("method") or "manual", j["coin"], int(j["side"]), float(j["sl"]),
                                      float(tp) if tp else None, float(j.get("risk", 1)), float(j.get("lev", 5)),
                                      float(j["hours"]) if j.get("hours") else None, j.get("note", ""))
        return dict(ok=True, id=tid)
    except Exception as e:
        return bad(e)


@app.post("/api/close/{tid}")
async def close(tid: int):
    try:
        return dict(ok=True, pnl=await asyncio.to_thread(B.close_id, tid))
    except Exception as e:
        return bad(e)


@app.post("/api/stop/{tid}")
def stop(tid: int, sl: float):
    t = db.q("SELECT * FROM trades WHERE id=? AND status='open' AND book='me'", (tid,))
    if not t:
        return bad("העסקה לא נמצאה")
    px = t[0]["last_px"]
    if t[0]["side"] * (px - sl) <= 0:
        return bad("הסטופ חייב להיות מתחת למחיר בלונג / מעליו בשורט")
    B.move_stop(tid, sl); return dict(ok=True)


@app.post("/api/reset/{book}")
def reset(book: str, balance: float = 1000.0):
    if book not in B.BOOKS:
        return bad("אין תיק כזה")
    B.reset(book, balance); return dict(ok=True)


@app.post("/api/bot/{name}")
def toggle(name: str, on: int = 1):
    if name not in ("swing", "quick"):
        return bad("אין בוט כזה")
    db.put("on_" + name, bool(on))
    db.event("info", "", f"{B.BOOKS[name]} {'הופעל' if on else 'הושהה'}"); return dict(ok=True)


@app.post("/api/agent/ask")
async def ask(req: Request):
    j = await req.json()
    q = (j.get("q") or "").strip()[:500]
    if not q:
        return bad("שאלה ריקה")
    return await asyncio.to_thread(A.ask, q, j.get("hist") or [])


@app.get("/api/desk")
def desk_view(n: int = 80, replay: int = 0, live: int = 0):
    """Paper desk: charts, agents, feed, positions. `replay=1` is a fixture and writes nothing."""
    if replay:
        return desk.payload(n, replay=True)
    fn = charts.load_live if live else None
    return desk.payload(n, candle_fn=fn)


@app.post("/api/desk/explain")
async def desk_explain(req: Request):
    """Explain the current desk. This route cannot open, change, or close a trade."""
    j = await req.json()
    q = (j.get("q") or "").strip()[:500]
    if not q:
        return bad("שאלה ריקה")
    snap = await asyncio.to_thread(desk.payload, 40, bool(j.get("replay")))
    try:
        return explain_mod.answer(q, snap)
    except ValueError as e:
        return bad(e)


@app.post("/api/risk/{book}/resume")
def risk_resume(book: str):
    if book not in B.BOOKS:
        return bad("אין תיק כזה")
    eq = B.account(book)["equity"]
    risk_mod.resume(book, eq)
    return dict(ok=True, account=B.account(book))


@app.get("/api/events")
def events(n: int = 60):
    return dict(rows=db.recent_events(n))


@app.post("/api/events/seen")
def seen():
    db.x("UPDATE events SET seen=1 WHERE seen=0"); return dict(ok=True)
