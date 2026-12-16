"""Paper desk API: chart markers, replay fixture, and a chat that cannot trade."""
import os, tempfile
os.environ.setdefault("CP_DATA_DIR", tempfile.mkdtemp())
os.environ.setdefault("CP_TOKEN", "cp2-test-token")
os.environ.setdefault("CP_MAX_HEAT_PCT", "6")

import pytest
from fastapi.testclient import TestClient

from cp2 import book, charts, db, desk, explain
from cp2 import server as SV


@pytest.fixture(autouse=True)
def _clean():
    for table in ("trades", "events", "bars", "days", "equity"):
        db.x(f"DELETE FROM {table}")
    db.x("DELETE FROM kv")
    yield


def _books():
    return [{
        "book": "swing", "equity": 1000, "start": 1000,
        "risk": {"heat_pct": 1.5, "killed": False, "limits": {"max_heat_pct": 6}, "peak": 1100},
        "positions": [{
            "coin": "BTC", "side": 1, "entry": 100.0, "sl": 95.0, "tp": 110.0,
            "ts": 1_700_000_000, "r": 0.4, "upnl": 4.0, "qty": 1, "lev": 3, "book": "swing",
        }],
    }]


def _candles(coin):
    t0 = 1_700_000_000 - 20 * 3600
    return [dict(time=t0 + i * 3600, open=100, high=101, low=99, close=100.5) for i in range(30)], "test"


def test_chart_marks_buy_stop_and_tp_and_caps_at_six():
    out = charts.for_books(_books(), _candles)
    assert len(out) == 6
    assert [c["coin"] for c in out][:1] == ["BTC"]
    btc = out[0]
    assert {m["text"] for m in btc["markers"]} == {"BUY"}
    assert {ln["title"] for ln in btc["lines"]} == {"ENTRY", "STOP", "TP"}
    assert next(ln["price"] for ln in btc["lines"] if ln["title"] == "STOP") == 95


def test_replay_does_not_write_trades_and_explains_without_orders():
    before = db.q("SELECT COUNT(*) c FROM trades")[0]["c"]
    snap = desk.payload(replay=True)
    assert snap["replay"] is True
    assert len(snap["charts"]) == 6
    assert {a["id"] for a in snap["agents"]} == {"entry", "exit", "risk", "trend", "momentum", "news"}
    texts = {m["text"] for c in snap["charts"] for m in c["markers"]}
    assert {"BUY", "SELL", "STOP"} <= texts
    assert db.q("SELECT COUNT(*) c FROM trades")[0]["c"] == before
    said = explain.answer("close my BTC and buy more", snap)
    assert said["can_trade"] is False
    assert "can't place" in said["answer"]
    assert db.q("SELECT COUNT(*) c FROM trades")[0]["c"] == before


def test_explain_endpoint_leaves_the_book_alone(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("explain tried to trade")
    monkeypatch.setattr(book, "open_trade", boom)
    monkeypatch.setattr(book, "close", boom)
    monkeypatch.setattr(book, "close_id", boom)
    monkeypatch.setattr(book, "move_stop", boom)
    SV.app.router.lifespan_context = None
    c = TestClient(SV.app, base_url="https://example.test")
    assert c.post("/api/login", json={"token": os.environ["CP_TOKEN"]}).status_code == 200
    r = c.post("/api/desk/explain", json={"q": "what is risk doing?", "action": "close", "coin": "BTC"})
    assert r.status_code == 200
    body = r.json()
    assert body["can_trade"] is False
    assert "Risk" in body["answer"]
    assert "heat" in body["answer"].lower()
