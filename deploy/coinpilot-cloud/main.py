import os, logging, uvicorn
# persistent location (survives deploys and reboots). If the host still points the data dir at /tmp,
# move it to /var/lib/coinpilot; config.py copies the old database over once.
_d = os.environ.get("CP_DATA_DIR", "")
if not _d or _d.startswith("/tmp"):
    os.environ["CP_OLD_DATA_DIR"] = _d or "/tmp/coinpilot_data"
    os.environ["CP_DATA_DIR"] = "/var/lib/coinpilot"
logging.basicConfig(level=logging.WARNING)
if __name__ == "__main__":
    uvicorn.run("coinpilot.server:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8300")), log_level="warning")
