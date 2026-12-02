"""Settings of the signals app (separate from the bots app). Values come from sigapp.env / environment."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _dotenv():
    p = ROOT / "sigapp.env"
    if p.exists():
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


_dotenv()


def env(k, default=None):
    return os.environ.get(k, default)


DATA_DIR = Path(env("SIG_DATA_DIR", ROOT / "signals_data")); DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "signals.db"
HOST = env("SIG_HOST", "127.0.0.1")
PORT = int(env("SIG_PORT", "8100"))
REST = env("SIG_REST", "https://api.bybit.com")
MIN_TURNOVER = {"futures": float(env("SIG_MIN_TURNOVER_FUT", "3000000")),   # 24h USD, below = not scanned
                "spot": float(env("SIG_MIN_TURNOVER_SPOT", "500000"))}
FEES = {"futures": dict(taker=0.00055, maker=0.0002), "spot": dict(taker=0.001, maker=0.001)}
SLIP = 0.0002
FUNDING_8H = 0.0001
REQ_PER_SEC = float(env("SIG_REQ_PER_SEC", "15"))          # Bybit allows far more; stay polite


def _token():
    """Access code for opening the app from outside the tablet (link via Cloudflare). Created once, kept in the data dir."""
    t = env("SIG_TOKEN", "")
    if t:
        return t
    f = DATA_DIR / "token.txt"
    if not f.exists():
        import secrets
        f.write_text(secrets.token_urlsafe(9))
    return f.read_text().strip()


TOKEN = _token()
