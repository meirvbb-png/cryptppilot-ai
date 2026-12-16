"""CoinPilot 2 paper book: Trend Rider execution, risk limits, fees, restart. No network."""
import os, tempfile
os.environ["CP_DATA_DIR"] = tempfile.mkdtemp()
os.environ["CP_TOKEN"] = "cp2-test-token"
os.environ["CP_MAX_HEAT_PCT"] = "3"
os.environ["CP_KILL_DD_PCT"] = "20"
os.environ["CP_KILL_DAY_PCT"] = "5"
os.environ["CP_MAX_RISK_PCT"] = "2"
os.environ.pop("SENTRY_DSN", None)

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from cp2 import book, bot, db, monitor, rider_exec, risk
from cp2 import server as SV
from coinpilot import config as C


@pytest.fixture(autouse=True)
def _clean():
    for table in ("trades", "events", "bars", "days", "equity"):
        db.x(f"DELETE FROM {table}")
    db.x("DELETE FROM kv")
    book._day_fetched.clear()
    yield


def _trade(sl=90, entry=100, side=1, ts=1_700_000_000):
    return dict(id=1, side=side, entry=entry, sl=sl, sl0=sl, tp=None, ts=ts, max_ts=None,
                be_armed=0, fav=entry, day_key=None, checked_ms=ts * 1000, last_px=entry, method="rider")


def _bar(ts, o, h, l, c):
    return (int(ts), o, h, l, c, 1.0)


def test_break_even_arms_on_the_next_day_not_the_same_day():
    t = _trade()
    day0 = 1_700_000_000 * 1000
    day1 = day0 + 86400 * 1000
    # +1R is 110. Same day never trades the old stop, so the trade stays open and BE is not the exit yet.
    same = rider_exec.walk(t, [_bar(day0 + 60_000, 100, 111, 95, 108)], breakeven=True)
    assert not same["closed"] and same["be_armed"] == 0 and same["fav"] == 111
    nxt = rider_exec.walk(dict(t, fav=111, day_key=int(day0 // 1000 // 86400), checked_ms=day0),
                          [_bar(day1 + 60_000, 108, 109, 100, 104)], breakeven=True)
    assert nxt["closed"] and nxt["px"] == 100 and "סטופ" in nxt["reason"]
    assert any(e["action"] == "breakeven" for e in nxt["events"])


def test_stop_wins_when_the_same_day_also_reaches_one_r():
    t = _trade()
    ts = t["ts"] * 1000 + 60_000
    hit = rider_exec.walk(t, [_bar(ts, 100, 111, 90, 100)], breakeven=True)
    assert hit["closed"] and hit["px"] == 90 and hit["be_armed"] == 0


def test_trail_only_tightens_and_uses_prior_days():
    t = _trade()
    day_now = int(t["ts"] // 86400)
    nxt = (day_now + 1) * 86400
    t["day_key"] = day_now
    seen = {}

    def on_new_day(day_ts):
        seen["day"] = day_ts
        return 96.0          # tighter than 90

    out = rider_exec.walk(t, [_bar((nxt + 60) * 1000, 100, 101, 97, 100)], breakeven=True, on_new_day=on_new_day)
    assert seen["day"] == nxt and out["sl"] == 96 and not out["closed"]
    # a wider channel must not loosen the stop
    later = (day_now + 2) * 86400
    loose = rider_exec.walk(dict(t, sl=96, day_key=day_now + 1), [_bar((later + 60) * 1000, 100, 101, 97, 100)],
                            on_new_day=lambda ts: 80)
    assert loose["sl"] == 96


def test_gap_through_the_stop_fills_at_the_open():
    t = _trade()
    out = rider_exec.walk(t, [_bar(t["ts"] * 1000 + 60_000, 80, 81, 79, 80)])
    assert out["closed"] and out["gap"] and out["px"] == 80 and out["reason"] == "סטופ (פער)"


def test_open_sizes_risk_and_fees_match_the_research_schedule():
    tid = book.open_trade("me", "manual", "BTC", 1, 90, entry=100, risk_pct=1, lev=2, opened_at=1_000_000)
    t = db.q("SELECT * FROM trades WHERE id=?", (tid,))[0]
    dist = 10
    risk_usd = 1000 * 0.01
    qty = risk_usd / (dist + book.FEE * 2 * 100)
    assert t["qty"] == pytest.approx(qty)
    assert t["risk_usd"] == pytest.approx(risk_usd)
    assert t["fees"] == pytest.approx(book.FEE * qty * 100)
    at = 1_000_000 + 8 * 3600
    book.close(t, 110, "הגיע ליעד", at=at)
    closed = db.q("SELECT * FROM trades WHERE id=?", (tid,))[0]
    fees = book.FEE * qty * 100 + book.FEE * qty * 110 + book.FUND_8H * qty * 100
    assert closed["fees"] == pytest.approx(fees)
    assert closed["pnl"] == pytest.approx(qty * (110 - 100) - fees)
    ev = db.q("SELECT * FROM events WHERE action='open'")[0]
    assert ev["module"] == "entry" and ev["action"] == "open"


def test_heat_cap_blocks_the_next_trade(monkeypatch):
    monkeypatch.setenv("CP_MAX_HEAT_PCT", "4")
    book.open_trade("swing", "rider", "BTC", 1, 90, entry=100, risk_pct=1.5, lev=3)
    book.open_trade("swing", "rider", "ETH", 1, 90, entry=100, risk_pct=1.5, lev=3)
    with pytest.raises(ValueError, match="תקרת"):
        book.open_trade("swing", "rider", "SOL", 1, 90, entry=100, risk_pct=1.5, lev=3)


def test_drawdown_and_daily_loss_kill_switch_then_resume():
    risk.evaluate("me", 1000, now=1_700_000_000)
    assert risk.evaluate("me", 790, now=1_700_000_100)
    assert risk.state("me")["killed"]
    with pytest.raises(ValueError, match="מתג"):
        book.open_trade("me", "manual", "BTC", 1, 90, entry=100, risk_pct=1)
    # a fresh day that is only a 6% loss still trips the daily stop
    risk.resume("me", 1000, now=1_700_000_200)
    assert not risk.state("me")["killed"]
    book.open_trade("me", "manual", "BTC", 1, 90, entry=100, risk_pct=1)
    assert risk.evaluate("quick", 1000, now=1_800_000_000) is None
    assert risk.evaluate("quick", 940, now=1_800_000_100)     # 6% > 5% day, under the 20% peak limit
    assert "היום" in risk.state("quick")["reason"]


def test_restart_replays_stored_bars_and_cannot_skip_a_stop(monkeypatch):
    monkeypatch.setattr(book, "_fetch_minutes", lambda coin, since: [])
    monkeypatch.setattr(book, "_ensure_days", lambda coin: None)
    ts = 1_700_000_000
    book.open_trade("swing", "rider", "BTC", 1, 95, entry=100, risk_pct=1, lev=2, opened_at=ts)
    start = ts * 1000
    quiet = [((start + i * 60_000), 100, 101, 99, 100, 1) for i in range(1, 4)]
    db.save_bars("BTC", quiet + [(start + 4 * 60_000, 100, 100, 94, 94, 1)])
    book.track()
    row = db.q("SELECT * FROM trades")[0]
    assert row["status"] == "closed" and row["exit_px"] == 95 and row["pnl"] < 0


def test_a_hole_in_the_bars_does_not_jump_the_stop(monkeypatch):
    monkeypatch.setattr(book, "_fetch_minutes", lambda coin, since: [])
    monkeypatch.setattr(book, "_ensure_days", lambda coin: None)
    ts = 1_700_000_000
    book.open_trade("me", "manual", "ETH", 1, 95, entry=100, risk_pct=1, lev=2, opened_at=ts)
    start = ts * 1000
    db.save_bars("ETH", [(start + 60_000, 100, 101, 99, 100, 1), (start + 600_000, 100, 100, 90, 90, 1)])
    book.track()
    row = db.q("SELECT * FROM trades")[0]
    assert row["status"] == "open" and row["checked_ms"] == start + 60_000
    db.save_bars("ETH", [(start + 120_000, 100, 100, 90, 90, 1)])
    book.track()
    assert db.q("SELECT status FROM trades")[0]["status"] == "closed"


def test_swing_enters_at_the_signal_close(monkeypatch):
    idx = pd.date_range("2024-01-01", periods=80, freq="1D", tz="UTC")
    close = np.full(80, 100.0)
    close[-1] = 130.0
    high = np.full(80, 101.0)
    high[-1] = 131.0
    low = close - 1
    df = pd.DataFrame({"open": close, "high": high, "low": low, "close": close, "volume": np.ones(80)}, index=idx)
    monkeypatch.setattr(bot.M, "daily", lambda coin: df)
    monkeypatch.setattr(bot.M, "UNIVERSE", ["BTC"])
    captured = {}

    def fake_open(*a, **k):
        captured["k"] = k
        captured["side"] = a[3]
        captured["sl"] = a[4]
        return 1

    monkeypatch.setattr(bot.B, "open_trade", fake_open)
    monkeypatch.setattr(bot.B, "positions", lambda book: [])
    bot.run_swing()
    sig = bot.M.rider("BTC", df)
    assert captured["k"]["entry"] == sig["close"] == 130
    assert captured["k"]["opened_at"] == sig["day"] + 86400
    assert captured["side"] == 1 and captured["sl"] == pytest.approx(sig["sl"])
    assert sig["sl"] < sig["close"]


def test_access_code_is_not_taken_from_the_url():
    SV.app.router.lifespan_context = None
    c = TestClient(SV.app, base_url="https://example.test")
    assert c.get("/api/desk").status_code == 401
    assert c.get("/api/desk", params={"token": C.TOKEN}).status_code == 401
    r = c.get("/", params={"token": C.TOKEN}, follow_redirects=False)
    assert r.status_code == 303 and "cptoken" not in r.headers.get("set-cookie", "")
    assert c.post("/api/login", json={"token": "nope"}).status_code == 401
    assert c.post("/api/login", json={"token": C.TOKEN}).status_code == 200
    desk = c.get("/api/desk").json()
    assert {a["id"] for a in desk["agents"]} == {"entry", "exit", "risk", "trend", "momentum", "news"}
    assert desk["books"] and "equity" in desk["books"][0]


def test_sentry_is_a_noop_without_a_dsn():
    os.environ.pop("SENTRY_DSN", None)
    assert monitor.init() is False
    monitor.capture(RuntimeError("paper"))
