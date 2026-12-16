"""Live orders stay off unless every opt-in condition matches. No real network."""
import httpx
import pytest
from app.broker_live import LiveBroker
from app.config import DEMO_CONFIRM, MAINNET_ARM, MAINNET_CONFIRM, order_gate


def _arm(monkeypatch, env, confirm, arm=""):
    monkeypatch.setenv("BYBIT_LIVE_ENABLED", "true")
    monkeypatch.setenv("BYBIT_API_KEY", "k" * 8)
    monkeypatch.setenv("BYBIT_API_SECRET", "s" * 16)
    monkeypatch.setenv("BYBIT_ENV", env)
    monkeypatch.setenv("BYBIT_LIVE_CONFIRM", confirm)
    if arm:
        monkeypatch.setenv("BYBIT_LIVE_ARM", arm)
    else:
        monkeypatch.delenv("BYBIT_LIVE_ARM", raising=False)


def test_default_is_paper(monkeypatch):
    monkeypatch.setenv("BYBIT_LIVE_ENABLED", "false")
    ok, why = order_gate()
    assert not ok and "off" in why


def test_one_flag_is_not_enough(monkeypatch):
    _arm(monkeypatch, "demo", "")
    assert not order_gate()[0]
    _arm(monkeypatch, "mainnet", MAINNET_CONFIRM)
    assert not order_gate()[0]


def test_mainnet_and_demo_need_their_own_phrases_and_hosts(monkeypatch):
    _arm(monkeypatch, "demo", DEMO_CONFIRM)
    assert order_gate()[0]
    assert not order_gate("https://api.bybit.com")[0]
    _arm(monkeypatch, "mainnet", MAINNET_CONFIRM, MAINNET_ARM)
    assert order_gate()[0]
    assert not order_gate("https://api-demo.bybit.com")[0]


def test_broker_sends_nothing_until_the_gate_passes(monkeypatch):
    _arm(monkeypatch, "mainnet", "")
    called = []

    def handler(req):
        called.append(req.url.path)
        return httpx.Response(500)

    broker = LiveBroker(transport=httpx.MockTransport(handler))
    with pytest.raises(RuntimeError):
        broker.open("BTCUSDT", 1, 0.001, 90, 110)
    assert called == []
    assert broker.check() is False


def test_armed_demo_stays_on_the_demo_host(monkeypatch):
    _arm(monkeypatch, "demo", DEMO_CONFIRM)

    def handler(req):
        assert req.url.host == "api-demo.bybit.com"
        if req.url.path == "/v5/user/query-api":
            return httpx.Response(200, json={"retCode": 0, "result": {"permissions": {"ContractTrade": ["Order"]}, "readOnly": 0}})
        return httpx.Response(200, json={"retCode": 0, "result": {"orderId": "abc"}})

    broker = LiveBroker(transport=httpx.MockTransport(handler))
    assert broker.check() is True
    assert broker.open("BTCUSDT", 1, 0.001, 90, 110) == "abc"


def test_withdraw_permission_is_refused(monkeypatch):
    _arm(monkeypatch, "demo", DEMO_CONFIRM)

    def handler(req):
        return httpx.Response(200, json={"retCode": 0, "result": {"permissions": {"Wallet": ["Withdraw"]}, "readOnly": 0}})

    broker = LiveBroker(transport=httpx.MockTransport(handler))
    assert broker.check() is False
    with pytest.raises(RuntimeError):
        broker.open("BTCUSDT", 1, 0.001, 90, 110)
