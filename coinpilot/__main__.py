"""Run:  python -m coinpilot   (http://127.0.0.1:8300 ; CP_HOST=0.0.0.0 to open to the LAN)"""
import logging, uvicorn
from . import config as C
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
if __name__ == "__main__":
    print(f"\n  CoinPilot חדר הסוכנים:  http://localhost:{C.PORT}\n")
    uvicorn.run("coinpilot.server:app", host=C.HOST, port=C.PORT, log_level="warning")
