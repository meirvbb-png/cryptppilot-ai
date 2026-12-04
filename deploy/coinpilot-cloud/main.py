import os, logging, uvicorn
# persistent location (survives deploys and reboots); the old /tmp copy is migrated once by config.py
os.environ.setdefault("CP_DATA_DIR", "/var/lib/coinpilot")
os.environ.setdefault("CP_OLD_DATA_DIR", "/tmp/coinpilot_data")
logging.basicConfig(level=logging.WARNING)
if __name__ == "__main__":
    uvicorn.run("coinpilot.server:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8300")), log_level="warning")
