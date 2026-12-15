"""Settings (from .env / environment). Secrets are read from the environment only."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv():
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8-sig", errors="replace").splitlines():   # Windows-safe
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


def env(k, default=None):
    return os.environ.get(k, default)


SYMBOLS = [s.strip() for s in env("SYMBOLS", "BTCUSDT,ETHUSDT,SOLUSDT").split(",")]
TICK = {"BTCUSDT": 0.1, "ETHUSDT": 0.01, "SOLUSDT": 0.01}
DATA_DIR = Path(env("DATA_DIR", ROOT / "app_data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "bots.db"
# optional local history (the research archive) used as a cache
HIST_DIR = Path(env("HIST_DIR", ROOT / "research" / "data" / "raw1m"))
SEED_DIR = ROOT / "deploy" / "history"            # history snapshot shipped with the code (fast first start)
HISTORY_DAYS = int(env("HISTORY_DAYS", "130"))      # needed by FreqAI (90d train + warm-up)
ARCHIVE_DAYS = int(env("ARCHIVE_DAYS", "7"))        # days of tick archives (taker buy/sell volume)

HOST = env("HOST", "0.0.0.0")
# hard kill switch per bot (automatic pause, no approval): drawdown from peak / loss in one UTC day, in %
KILL_DD_PCT = float(env("KILL_DD_PCT", "20"))
KILL_DAY_PCT = float(env("KILL_DAY_PCT", "5"))
PORT = int(env("PORT", "8000"))
APP_TOKEN = env("APP_TOKEN", "")                    # optional access code for the web app

# Costs (Bybit non-VIP USDT perpetual) - same as the backtest
TAKER = float(env("FEE_TAKER", "0.00055"))
MAKER = float(env("FEE_MAKER", "0.0002"))
SLIP = float(env("SLIPPAGE", "0.0002"))
FUNDING_8H = float(env("FUNDING_8H", "0.0001"))

# Live trading is OFF unless every condition in order_gate() passes. Reading the flag at
# import time is not enough: order_gate() re-reads the environment on every order.
LIVE_ENABLED = env("BYBIT_LIVE_ENABLED", "false").lower() == "true"
BYBIT_ENV = env("BYBIT_ENV", "demo")                # demo | mainnet | testnet
BYBIT_KEY = env("BYBIT_API_KEY", "")
BYBIT_SECRET = env("BYBIT_API_SECRET", "")
REST_BASE = {"mainnet": "https://api.bybit.com", "demo": "https://api-demo.bybit.com",
             "testnet": "https://api-testnet.bybit.com"}
WS_PUBLIC = "wss://stream.bybit.com/v5/public/linear"

DEMO_CONFIRM = "DEMO_ORDERS_ONLY"
MAINNET_CONFIRM = "I_ACCEPT_REAL_MONEY_LOSS"
MAINNET_ARM = "ARMED"
_HOSTS = {"mainnet": "api.bybit.com", "demo": "api-demo.bybit.com", "testnet": "api-testnet.bybit.com"}


def _host(base):
    return str(base or "").split("://", 1)[-1].split("/", 1)[0].split(":", 1)[0]


def order_gate(base_url=None):
    """Return (allowed, reason). Default is paper: no order leaves this process.

    Demo or testnet orders need BYBIT_LIVE_ENABLED=true, matching BYBIT_ENV, both API keys,
    and BYBIT_LIVE_CONFIRM=DEMO_ORDERS_ONLY.
    Real-money (mainnet) orders need those plus BYBIT_ENV=mainnet, the mainnet host,
    BYBIT_LIVE_CONFIRM=I_ACCEPT_REAL_MONEY_LOSS, and BYBIT_LIVE_ARM=ARMED.
    A mismatch between the host and BYBIT_ENV is always refused.
    """
    if os.environ.get("BYBIT_LIVE_ENABLED", "false").strip().lower() != "true":
        return False, "live orders are off (BYBIT_LIVE_ENABLED is not true)"
    key = os.environ.get("BYBIT_API_KEY", "").strip()
    secret = os.environ.get("BYBIT_API_SECRET", "").strip()
    if not key or not secret:
        return False, "live orders need BYBIT_API_KEY and BYBIT_API_SECRET"
    env_name = os.environ.get("BYBIT_ENV", "demo").strip().lower()
    confirm = os.environ.get("BYBIT_LIVE_CONFIRM", "")
    arm = os.environ.get("BYBIT_LIVE_ARM", "")
    if base_url is None:
        base_url = REST_BASE.get(env_name, "")
    host = _host(base_url)
    if env_name == "mainnet" or host == _HOSTS["mainnet"]:
        if env_name != "mainnet" or host != _HOSTS["mainnet"]:
            return False, "refusing real-money orders: BYBIT_ENV and the API host disagree"
        if confirm != MAINNET_CONFIRM or arm != MAINNET_ARM:
            return False, "real-money orders need BYBIT_LIVE_CONFIRM and BYBIT_LIVE_ARM"
        return True, "mainnet armed"
    if env_name not in ("demo", "testnet"):
        return False, "BYBIT_ENV must be demo, testnet, or mainnet"
    if host != _HOSTS[env_name]:
        return False, "refusing orders: API host does not match BYBIT_ENV"
    if confirm != DEMO_CONFIRM:
        return False, "demo orders need BYBIT_LIVE_CONFIRM=DEMO_ORDERS_ONLY"
    return True, "demo armed"
