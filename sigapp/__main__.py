"""Run:  python -m sigapp      (http://127.0.0.1:8100 by default; SIG_HOST=0.0.0.0 to open it to the Wi-Fi)"""
import logging
import uvicorn
from . import config as C

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

if __name__ == "__main__":
    print(f"\n  CryptoPilot איתותים:  http://{'localhost' if C.HOST in ('127.0.0.1', '0.0.0.0') else C.HOST}:{C.PORT}\n")
    uvicorn.run("sigapp.server:app", host=C.HOST, port=C.PORT, log_level="warning")
