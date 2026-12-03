import os, logging, uvicorn
os.environ.setdefault("SIG_HOST", "0.0.0.0")
os.environ.setdefault("SIG_PORT", os.environ.get("PORT", "8100"))
logging.basicConfig(level=logging.WARNING)
if __name__ == "__main__":
    uvicorn.run("sigapp.server:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8100")), log_level="warning")
