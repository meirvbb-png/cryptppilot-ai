"""Solana memecoin launch collector (research phase): logs every new pool from GeckoTerminal, checks it with
RugCheck, and records its price/liquidity/volume after 5m, 15m, 1h, 3h, 6h and 24h from DexScreener.
After 1-2 weeks the database answers: which launches (by safety score, liquidity, early volume, buyers...)
were worth buying, with realistic slippage - before any signal is shown to the user.
Run (Termux):  python collector.py   ->  ~/memes.db"""
import json, os, sqlite3, time, traceback
import httpx

DB = os.path.expanduser(os.environ.get("MEMES_DB", "~/memes.db"))
CHECKS = [5, 15, 60, 180, 360, 1440]                     # minutes after the pool was created
c = httpx.Client(timeout=20, headers={"User-Agent": "Mozilla/5.0 (cryptopilot-research)"})
db = sqlite3.connect(DB)
db.executescript("""
CREATE TABLE IF NOT EXISTS pools(pool TEXT PRIMARY KEY, mint TEXT, name TEXT, dex TEXT, created REAL, seen REAL,
  liq0 REAL, fdv0 REAL, price0 REAL, vol5m0 REAL, buys5m0 INTEGER, sells5m0 INTEGER,
  rug_score REAL, rug_risks TEXT, mint_auth INTEGER, freeze_auth INTEGER, top10 REAL, lp_locked REAL, raw TEXT);
CREATE TABLE IF NOT EXISTS snaps(pool TEXT, minute INTEGER, ts REAL, price REAL, liq REAL, fdv REAL, vol_h1 REAL,
  vol_h24 REAL, buys_h1 INTEGER, sells_h1 INTEGER, PRIMARY KEY(pool, minute));
""")


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def new_pools():
    out = []
    for page in (1, 2, 3):
        r = c.get("https://api.geckoterminal.com/api/v2/networks/solana/new_pools", params={"page": page, "include": "base_token,dex"})
        if r.status_code == 429:
            time.sleep(20); continue
        j = r.json()
        for p in j.get("data", []):
            a = p["attributes"]; rel = p.get("relationships", {})
            mint = (rel.get("base_token", {}).get("data", {}).get("id") or "").replace("solana_", "")
            tx = (a.get("transactions") or {}).get("m5") or {}
            out.append(dict(pool=a["address"], mint=mint, name=a.get("name"), dex=(rel.get("dex", {}).get("data", {}) or {}).get("id"),
                            created=time.mktime(time.strptime(a["pool_created_at"][:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone,
                            liq=num(a.get("reserve_in_usd")), fdv=num(a.get("fdv_usd")), price=num(a.get("base_token_price_usd")),
                            vol=num((a.get("volume_usd") or {}).get("m5")), buys=tx.get("buys"), sells=tx.get("sells")))
        time.sleep(2.5)                                        # GeckoTerminal free tier: 30 calls / minute
    return out


def rugcheck(mint):
    try:
        j = c.get(f"https://api.rugcheck.xyz/v1/tokens/{mint}/report/summary").json()
        risks = [r.get("name") for r in j.get("risks", [])]
        return dict(score=num(j.get("score_normalised") or j.get("score")), risks=json.dumps(risks)[:500],
                    mint_auth=int(any("Mint" in r for r in risks)), freeze_auth=int(any("Freeze" in r for r in risks)),
                    top10=None, lp=num(j.get("lpLockedPct")))
    except Exception:
        return dict(score=None, risks=None, mint_auth=None, freeze_auth=None, top10=None, lp=None)


def snapshot(due):
    """due: [(pool, minute)] -> DexScreener pairs, 30 per call."""
    pools = sorted({p for p, _ in due})
    for i in range(0, len(pools), 30):
        chunk = pools[i:i + 30]
        try:
            pairs = c.get("https://api.dexscreener.com/latest/dex/pairs/solana/" + ",".join(chunk)).json().get("pairs") or []
        except Exception:
            continue
        by = {x["pairAddress"]: x for x in pairs}
        for p, m in due:
            if p not in chunk:
                continue
            x = by.get(p)
            if x is None:                                       # pool gone (rugged / removed): record as dead
                db.execute("INSERT OR IGNORE INTO snaps VALUES(?,?,?,?,?,?,?,?,?,?)", (p, m, time.time(), 0, 0, 0, 0, 0, 0, 0)); continue
            tx = (x.get("txns") or {}).get("h1") or {}
            db.execute("INSERT OR IGNORE INTO snaps VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (p, m, time.time(), num(x.get("priceUsd")), num((x.get("liquidity") or {}).get("usd")), num(x.get("fdv")),
                        num((x.get("volume") or {}).get("h1")), num((x.get("volume") or {}).get("h24")), tx.get("buys"), tx.get("sells")))
        time.sleep(0.3)
    db.commit()


def loop():
    while True:
        t0 = time.time()
        try:
            known = {r[0] for r in db.execute("SELECT pool FROM pools")}
            for p in new_pools():
                if p["pool"] in known or not p["mint"]:
                    continue
                rc = rugcheck(p["mint"]); time.sleep(0.5)
                db.execute("INSERT OR IGNORE INTO pools VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (p["pool"], p["mint"], p["name"], p["dex"], p["created"], time.time(), p["liq"], p["fdv"], p["price"],
                            p["vol"], p["buys"], p["sells"], rc["score"], rc["risks"], rc["mint_auth"], rc["freeze_auth"],
                            rc["top10"], rc["lp"], None))
            db.commit()
            now = time.time(); due = []
            for pool, created in db.execute("SELECT pool, created FROM pools WHERE created > ?", (now - 26 * 3600,)):
                done = {r[0] for r in db.execute("SELECT minute FROM snaps WHERE pool=?", (pool,))}
                for m in CHECKS:
                    if m not in done and now >= created + m * 60 and now <= created + m * 60 + 1800:
                        due.append((pool, m))
            if due:
                snapshot(due)
            n = db.execute("SELECT COUNT(*) FROM pools").fetchone()[0]
            print(time.strftime("%H:%M:%S"), f"pools {n}, snapshots due {len(due)}", flush=True)
        except Exception:
            traceback.print_exc()
        time.sleep(max(10, 120 - (time.time() - t0)))


if __name__ == "__main__":
    loop()
