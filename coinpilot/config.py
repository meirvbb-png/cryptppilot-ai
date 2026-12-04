"""CoinPilot settings — self-contained (no dependency on the old project)."""
import os, secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("CP_DATA_DIR", ROOT.parent / "coinpilot_data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "coinpilot.db"
# moved off /tmp (can be wiped on a server reboot): carry the old portfolio over once
_OLD = os.environ.get("CP_OLD_DATA_DIR", "")
if _OLD and not DB_PATH.exists() and (Path(_OLD) / "coinpilot.db").exists():
    import shutil
    shutil.copy2(Path(_OLD) / "coinpilot.db", DB_PATH)
    if (Path(_OLD) / "token.txt").exists() and not (DATA_DIR / "token.txt").exists():
        shutil.copy2(Path(_OLD) / "token.txt", DATA_DIR / "token.txt")
HOST = os.environ.get("CP_HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", os.environ.get("CP_PORT", "8300")))

# fees/slippage used by the demo portfolio (Bybit-like perp taker/maker)
FEES = {"futures": dict(taker=0.00055, maker=0.0002), "spot": dict(taker=0.001, maker=0.001)}
SLIP = 0.0002
FUNDING_8H = 0.0001

# the live room's watchlist (the grid of charts). Majors + the memecoins the user follows.
WATCHLIST = [s.strip().upper() for s in os.environ.get(
    "CP_WATCHLIST", "BTC,ETH,SOL,XRP,DOGE,PEPE,BNB,ADA,AVAX,LINK,SUI,TON,TRX,LTC,WIF,BONK,SHIB,DOT").split(",") if s.strip()]

DEFAULT_STYLE = os.environ.get("CP_STYLE", "day")

# 24/7 auto-scanner: start the room trading on boot without anyone pressing "start".
# Set CP_AUTORUN=0 to boot paused.
AUTORUN = os.environ.get("CP_AUTORUN", "1").strip().lower() not in ("0", "false", "no", "off", "")


def token():
    t = os.environ.get("CP_TOKEN", "")
    if t:
        return t
    f = DATA_DIR / "token.txt"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(9))
    return f.read_text().strip()


TOKEN = token()
