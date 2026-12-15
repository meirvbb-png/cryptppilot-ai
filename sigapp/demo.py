"""Open a signal on the user's Bybit DEMO account (api-demo.bybit.com only - never real money).
Keys are stored only in this tablet's local database. Keys that can withdraw are refused."""
import hashlib, hmac, json, time
import httpx
from . import store as db

DEMO = "https://api-demo.bybit.com"          # fixed on purpose: this module can never reach the real account
CAT = {"futures": "linear", "spot": "spot"}
db.x("""CREATE TABLE IF NOT EXISTS demo_orders(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, signal_id INTEGER,
  symbol TEXT, market TEXT, side INTEGER, qty REAL, order_id TEXT, status TEXT, info TEXT)""")


class Demo:
    def __init__(self, transport=None):
        self.c = httpx.Client(base_url=DEMO, timeout=15, transport=transport)

    @property
    def keys(self):
        return db.get_setting("demo_key", ""), db.get_setting("demo_secret", "")

    def _hdr(self, payload):
        k, s = self.keys
        ts = str(int(time.time() * 1000)); rw = "5000"
        sig = hmac.new(s.encode(), (ts + k + rw + payload).encode(), hashlib.sha256).hexdigest()
        return {"X-BAPI-API-KEY": k, "X-BAPI-SIGN": sig, "X-BAPI-TIMESTAMP": ts, "X-BAPI-RECV-WINDOW": rw,
                "Content-Type": "application/json"}

    def get(self, path, signed=True, **params):
        qs = "&".join(f"{k}={v}" for k, v in params.items())
        r = self.c.get(path + ("?" + qs if qs else ""), headers=self._hdr(qs) if signed else None).json()
        if r.get("retCode") != 0:
            raise RuntimeError(f"{r.get('retCode')} {r.get('retMsg')}")
        return r["result"]

    def _demo_only(self):
        host = str(self.c.base_url).split("://", 1)[-1].split("/", 1)[0]
        if host != "api-demo.bybit.com":
            raise RuntimeError("this module only talks to the Bybit demo host")

    def post(self, path, body, ok=(0,)):
        self._demo_only()
        b = json.dumps(body)
        r = self.c.post(path, content=b, headers=self._hdr(b)).json()
        if r.get("retCode") not in ok:
            raise RuntimeError(f"{r.get('retCode')} {r.get('retMsg')}")
        return r.get("result", {})

    def status(self):
        k, s = self.keys
        if not (k and s):
            return dict(connected=False, reason="לא הוזנו מפתחות")
        try:
            info = self.get("/v5/user/query-api")
            if "Withdraw" in json.dumps(info.get("permissions", {})):
                return dict(connected=False, reason="המפתח כולל הרשאת משיכה, נחסם. צור מפתח בלי Withdraw.")
            if info.get("readOnly") == 1:
                return dict(connected=False, reason="המפתח לקריאה בלבד. צריך הרשאת Trade.")
            w = self.get("/v5/account/wallet-balance", accountType="UNIFIED")["list"]
            eq = float(w[0].get("totalEquity") or 0) if w else 0.0
            return dict(connected=True, equity=eq, reason="מחובר לחשבון הדמו")
        except Exception as e:
            return dict(connected=False, reason=f"שגיאת חיבור: {e}")

    def _filters(self, market, symbol):
        it = self.get("/v5/market/instruments-info", signed=False, category=CAT[market], symbol=symbol)["list"][0]
        lot = it["lotSizeFilter"]
        step = float(lot.get("qtyStep") or lot.get("basePrecision") or 0.001)
        return step, float(lot.get("minOrderQty") or step), float(it["priceFilter"]["tickSize"])

    @staticmethod
    def _round(x, step, down=True):
        n = int(x / step) if down else round(x / step)
        d = max(0, -int(f"{step:e}".split("e")[1])) if step < 1 else 0
        return round(n * step, d + 2)

    def open(self, s, qty, lev):
        """s = signal row. Market order with exchange-side stop-loss and take-profit."""
        self._demo_only()
        if s["status"] != "active":
            raise ValueError("האיתות כבר נסגר")
        if s["market"] == "spot" and s["side"] < 0:
            raise ValueError("בספוט אפשר רק לקנות")
        step, minq, tick = self._filters(s["market"], s["symbol"])
        q = self._round(qty, step)
        if q < minq:
            raise ValueError(f"הכמות ({qty:g}) קטנה מהמינימום של Bybit ({minq:g}). הגדל את סכום החשבון או את אחוז הסיכון.")
        sl, tp = self._round(s["sl"], tick, False), self._round(s["tp"], tick, False)
        body = dict(category=CAT[s["market"]], symbol=s["symbol"], side="Buy" if s["side"] > 0 else "Sell",
                    orderType="Market", qty=f"{q}", takeProfit=f"{tp}", stopLoss=f"{sl}")
        if s["market"] == "futures":
            self.post("/v5/position/set-leverage", dict(category="linear", symbol=s["symbol"], buyLeverage=str(lev),
                                                        sellLeverage=str(lev)), ok=(0, 110043))
            body.update(positionIdx=0, tpslMode="Full", tpTriggerBy="LastPrice", slTriggerBy="LastPrice")
        else:
            body.update(marketUnit="baseCoin")
        try:
            r = self.post("/v5/order/create", body)
            oid, st, info = r.get("orderId"), "sent", json.dumps(body)
        except Exception as e:
            oid, st, info = None, "error", str(e)
        db.x("INSERT INTO demo_orders(ts,signal_id,symbol,market,side,qty,order_id,status,info) VALUES(?,?,?,?,?,?,?,?,?)",
             (time.time(), s["id"], s["symbol"], s["market"], s["side"], q, oid, st, info))
        if st == "error":
            raise RuntimeError(info)
        return dict(order_id=oid, qty=q, sl=sl, tp=tp)
