import os, uvicorn
os.environ.setdefault("CP_HOST", "0.0.0.0")
if __name__ == "__main__":
    uvicorn.run("coinpilot.server:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8300")), log_level="warning")
