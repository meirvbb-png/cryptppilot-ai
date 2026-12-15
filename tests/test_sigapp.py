"""Signals app: stop/target/expiry tracking on 1m bars (stop first), net R after fees, spot never shorts,
no duplicate signal per candle, position sizing. Offline (no network)."""
import os, tempfile, time
os.environ.setdefault("SIG_DATA_DIR", tempfile.mkdtemp())
import numpy as np, pytest
from sigapp import engine as E, store as db, server as SV


@pytest.fixture(autouse=True)
def _clean():
    db.x("DELETE FROM signals")


def sig(side=1, entry=100.0, sl=98.0, tp=106.0, ts=1_000_000.0, market="futures", hold_h=24):
    return dict(id=1, side=side, entry=entry, sl=sl, tp=tp, ts=ts, expires=ts + hold_h * 3600, best_r=0.0, market=market)


def bars(rows, t0=1_000_000):
    return np.array([[(t0 + 60 * i) * 1000, *r] for i, r in enumerate(rows)], float)


def test_walk_target_stop_gap_and_expiry():
    s = sig()
    (res, best) = E.walk(s, bars([[100, 101, 99.5, 100.5], [100.5, 106.5, 100, 106]]), 2e6)
    assert res[0] == "tp" and res[1] == 106 and best >= 0.5
    res, _ = E.walk(s, bars([[100, 107, 97, 100]]), 2e6)                # both in one minute -> stop first
    assert res[0] == "sl" and res[1] == 98
    res, _ = E.walk(s, bars([[100, 100, 99, 99], [96, 96.5, 95, 96]]), 2e6)   # gap below the stop -> worse fill
    assert res[0] == "sl" and res[1] == 96
    sh = sig(side=-1, entry=100, sl=102, tp=94)
    assert E.walk(sh, bars([[100, 100.2, 93.5, 94]]), 2e6)[0][0] == "tp"
    res, _ = E.walk(s, bars([[100, 101, 99, 100.7]]), s["expires"] + 10)
    assert res[0] == "expired" and res[1] == 100.7
    assert E.walk(s, bars([[100, 101, 99, 100.2]]), s["ts"] + 3600)[0] is None   # still running


def test_net_r_after_fees():
    db.x("INSERT INTO signals(id,ts,symbol,market,style,strategy,tf,side,entry,sl,tp,rr,expires,bar_time) VALUES"
         "(1,1e6,'XUSDT','futures','swing','x','4h',1,100,98,106,3,2e6,'b')")
    s = db.q("SELECT * FROM signals")[0]
    E.close_signal(s, 106, "tp", 1e6 + 8 * 3600)
    r = db.q("SELECT * FROM signals")[0]
    assert r["status"] == "tp" and 2.8 < r["r_mult"] < 3.0         # 3R gross minus taker+maker+slip+funding
    db.x("UPDATE signals SET status='active', market='spot'"); E.close_signal(db.q("SELECT * FROM signals")[0], 98, "sl", 1e6 + 60)
    assert db.q("SELECT r_mult FROM signals")[0]["r_mult"] < -1.1   # spot fees 0.1% each side


def test_issue_rules():
    spec = dict(id="t", style="swing", tf="4h")
    r = dict(sig=-1, sl_d=2.0, tp_d=6.0, hold_min=600, bar_time="2026-01-01 00:00:00")
    assert E.issue(spec, "spot", "AUSDT", r, 100, {}, time.time()) is None          # spot: long only
    assert E.issue(spec, "futures", "AUSDT", r, 100, {}, time.time())
    assert E.issue(spec, "futures", "AUSDT", r, 100, {}, time.time()) is None       # one active per coin/strategy
    s = db.q("SELECT * FROM signals")[0]
    assert s["sl"] == 102 and s["tp"] == 94 and s["rr"] == 3


def test_position_size_risk_and_caps():
    st = dict(account=1000, risk=1.0, lev=5)
    z = SV._size(dict(entry=100, sl=98, tp=106, market="futures"), st)
    assert z["risk_usd"] == pytest.approx(10) and z["qty"] == pytest.approx(5) and not z["capped"]
    assert 29 < z["win_net"] < 30 and 10.5 < z["loss_net"] < 11 and 0.5 < z["fees_rt"] < 1   # $30 gross, fees on $500
    z = SV._size(dict(entry=100, sl=99.9, tp=100.3, market="spot"), st)             # tiny stop: cash cap
    assert z["capped"] and z["notional"] == pytest.approx(1000) and z["risk_usd"] < 10
    z = SV._size(dict(entry=100, sl=99, tp=103, market="futures"), dict(st, risk_mode="usd", risk_usd=12))
    assert z["risk_usd"] == pytest.approx(12) and 34 < z["win_net"] < 36           # fixed $12 risk, 3R target


def test_strategy_exit_closes_signal():
    spec = dict(id="t", style="swing", tf="4h")
    r = dict(sig=1, sl_d=2.0, tp_d=6.0, hold_min=600, bar_time="b1", exit_l=False, exit_s=False)
    E.issue(spec, "futures", "AUSDT", r, 100, {}, time.time())
    E.exit_on_signal(spec, "futures", "AUSDT", dict(r, exit_s=True), 101, time.time())   # wrong side: stays open
    assert db.q("SELECT status FROM signals")[0]["status"] == "active"
    E.exit_on_signal(spec, "futures", "AUSDT", dict(r, exit_l=True), 101, time.time())
    s = db.q("SELECT * FROM signals")[0]
    assert s["status"] == "exit" and 0.3 < s["r_mult"] < 0.5 and E.stats([s])["exit"] == 1


def test_live_evaluate_matches_research_function():
    import pandas as pd
    n = 400; idx = pd.date_range("2026-01-01", periods=n, freq="4h")
    c = 100 + np.cumsum(np.sin(np.arange(n) / 7.0)) + np.arange(n) * 0.05
    df = pd.DataFrame(dict(open=c, high=c + 1, low=c - 1, close=c, volume=1.0, quote_vol=1.0, buy_vol=0.0, trades=0), index=idx)
    for spec in [s for s in E.SPECS if s["verdict"] != "fail"]:
        full = E._rs().REGISTRY[spec["strategy"]][0](df, spec["tf"], **spec["params"])
        for i in (300, 350, n - 1):
            assert E.evaluate(spec, df.iloc[:i + 1])["sig"] == full["sig"][i]


def test_access_code_required_from_outside():
    from fastapi.testclient import TestClient
    from sigapp import config as C
    app = SV.app; app.router.lifespan_context = None          # no background scanner in tests
    c = TestClient(SV.app, base_url="https://testserver")      # client host "testclient" = not the tablet; https like the link
    assert c.get("/api/stats").status_code == 401
    assert c.get("/api/stats", headers={"cf-connecting-ip": "1.2.3.4"}).status_code == 401
    assert c.post("/api/login", json={"token": "wrong"}).status_code == 401
    assert c.post("/api/login", json={"token": C.TOKEN}).status_code == 200      # sets the cookie
    assert c.get("/api/stats").status_code == 200
    c2 = TestClient(SV.app, base_url="https://testserver")
    r = c2.get("/?token=" + C.TOKEN, follow_redirects=False)                   # query token is ignored
    assert r.status_code == 303 and "sigtoken" not in r.headers.get("set-cookie", "")
    assert c2.get("/api/stats").status_code == 401
    assert c2.post("/api/login", json={"token": C.TOKEN}).status_code == 200
    assert c2.get("/api/stats").status_code == 200
    assert TestClient(SV.app).get("/").status_code == 200                       # the page itself loads (login screen)


def test_demo_account_orders_only_to_demo_with_sl_tp():
    import httpx, json as J
    from sigapp import demo as DM
    sent = []

    def handler(req):
        assert req.url.host == "api-demo.bybit.com"                       # never the real exchange
        p = req.url.path
        if p == "/v5/user/query-api":
            return httpx.Response(200, json=dict(retCode=0, result=dict(permissions=dict(ContractTrade=["Order"]), readOnly=0)))
        if p == "/v5/account/wallet-balance":
            return httpx.Response(200, json=dict(retCode=0, result=dict(list=[dict(totalEquity="50000")])))
        if p == "/v5/market/instruments-info":
            return httpx.Response(200, json=dict(retCode=0, result=dict(list=[dict(lotSizeFilter=dict(qtyStep="0.1", minOrderQty="0.1"),
                                                                                    priceFilter=dict(tickSize="0.01"))])))
        assert "X-BAPI-SIGN" in req.headers
        sent.append((p, J.loads(req.content)))
        return httpx.Response(200, json=dict(retCode=0, result=dict(orderId="abc")))

    d = DM.Demo(transport=httpx.MockTransport(handler))
    db.set_setting("demo_key", "k" * 10); db.set_setting("demo_secret", "s" * 20)
    st = d.status(); assert st["connected"] and st["equity"] == 50000
    s = dict(id=7, status="active", market="futures", side=-1, symbol="AUSDT", sl=102.123, tp=94.456)
    r = d.open(s, 5.27, 5)
    assert r["order_id"] == "abc" and r["qty"] == 5.2 and r["sl"] == 102.12 and r["tp"] == 94.46
    order = [b for p, b in sent if p == "/v5/order/create"][0]
    assert order["side"] == "Sell" and order["stopLoss"] == "102.12" and order["takeProfit"] == "94.46" and order["category"] == "linear"
    with pytest.raises(ValueError):
        d.open(dict(s, market="spot"), 5, 1)                                # spot cannot short
    with pytest.raises(ValueError):
        d.open(dict(s), 0.01, 5)                                            # below Bybit minimum
    def bad(req):
        return httpx.Response(200, json=dict(retCode=0, result=dict(permissions=dict(Wallet=["Withdraw"]), readOnly=0)))
    assert not DM.Demo(transport=httpx.MockTransport(bad)).status()["connected"]   # withdraw keys refused
    db.set_setting("demo_key", ""); db.set_setting("demo_secret", "")


def test_experimental_strategy_only_when_switched_on():
    db.set_setting("experimental_on", []); db.set_setting("disabled", [])
    ids = {s["id"] for s in E.active_specs()}
    assert "scalp_ict_fut" not in ids and "day_best" not in ids and "swing_ema_spot" in ids
    db.set_setting("experimental_on", ["scalp_ict_fut"])
    assert "scalp_ict_fut" in {s["id"] for s in E.active_specs()}
    db.set_setting("experimental_on", [])


def test_in_app_demo_portfolio_open_track_close():
    from sigapp import paper as PP
    PP.reset(1000)
    sig = dict(id=42, symbol="AUSDT", market="futures", side=1, entry=100, sl=98, tp=106, expires=2e6)
    size = dict(risk_usd=12.0)
    tid = PP.open_trade(sig, size, 100.0, now=1e6)
    t = db.q("SELECT * FROM paper_trades WHERE id=?", (tid,))[0]
    assert t["qty"] == pytest.approx(6) and t["notional"] == pytest.approx(600) and t["fees"] > 0     # $12 risk / $2 stop
    with pytest.raises(ValueError):
        PP.open_trade(sig, size, 100.0)                                       # no duplicate
    with pytest.raises(ValueError):
        PP.open_trade(dict(sig, id=43), size, 107.0)                          # price already past the target
    with pytest.raises(ValueError):
        PP.open_trade(dict(sig, id=44, market="spot", side=-1, sl=102, tp=94), size, 100.0)   # spot cannot short
    res, _ = E.walk(t, bars([[100, 101, 99.5, 100.5], [100.5, 106.5, 100, 106]]), 1.5e6)
    pnl = PP.close_trade(t, res[1], res[0], res[2])
    assert res[0] == "tp" and 35 < pnl < 36                                    # 6 x $6 = $36 minus fees
    a = PP.account(); assert a["balance"] == pytest.approx(1000 + pnl) and a["open"] == 0 and a["closed"] == 1
    tid2 = PP.open_trade(dict(sig, id=45), size, 100.0, now=1e6)
    t2 = db.q("SELECT * FROM paper_trades WHERE id=?", (tid2,))[0]
    assert PP.close_trade(t2, 98.0, "sl", 1e6 + 60) == pytest.approx(-12, abs=1)  # stop = about -$12 incl. fees
    PP.reset(1000)


def test_analyzer_agents_and_verdict(monkeypatch):
    import numpy as np, pandas as pd
    from sigapp import agents as AG
    tr = {"5min": 0.01, "15min": 0.02, "1h": 0.05, "4h": 0.1, "1d": 0.3}
    def up_candles(sym, tf, limit=300):                       # realistic uptrend: drift + noise (real swings, real RSI)
        n = 300; idx = pd.date_range("2026-01-01", periods=n, freq="1h")
        rng = np.random.default_rng(7)
        steps = tr.get(tf, 0.05) + rng.normal(0, tr.get(tf, 0.05) * 0.6, n)
        c = 100 + np.cumsum(np.abs(steps) * 0.5 + steps * 0.5)
        hi = c + np.abs(rng.normal(0, 0.8, n)); lo = c - np.abs(rng.normal(0, 0.8, n))
        return pd.DataFrame(dict(open=np.r_[c[0], c[:-1]], high=hi, low=lo, close=c, volume=100.0), index=idx)
    monkeypatch.setattr(AG.X, "candles", up_candles)
    monkeypatch.setattr(AG.X, "fear_greed", lambda: dict(value=50, label="Neutral"))
    monkeypatch.setattr(AG.X, "long_short", lambda s: None)   # Binance geo-blocked -> positioning abstains
    px = float(up_candles("A", "4h").close.iloc[-1])          # context price consistent with the candles
    monkeypatch.setattr(AG.X, "context", lambda s: dict(symbol="AUSDT", source="MEXC", price=px, chg24=5,
                                                        turnover=5e8, oi=1e6, funding=0.01, book_imbalance=0.3))
    r = AG.analyze("A")
    assert r["action"] == "trade" and r["side"] == 1 and r["sl"] < r["entry"] < r["tp"]
    assert len(r["agents"]) == 9 and r["agents"][0]["bias"] == 1 and r["agents"][0]["conf"] >= 90   # trend aligned
    assert r["rr"] >= 2 and r["regime"]["btc_bias"] == 1
    # a thin, extreme-funding coin -> the skeptic vetoes
    monkeypatch.setattr(AG.X, "context", lambda s: dict(symbol="BUSDT", source="MEXC", price=115.0, chg24=5,
                                                        turnover=100000, oi=1e6, funding=0.5, book_imbalance=0.0))
    v = AG.analyze("B")
    assert v["action"] == "no_trade" and any(a.get("veto") for a in v["agents"])
    assert len(v["agents"]) == 9
    assert AG.analyze.__module__                               # smoke
