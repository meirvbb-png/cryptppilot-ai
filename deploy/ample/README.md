# Deploy the signals analyzer to Ample (stable phone URL, always-on)

A slim, analyzer-only copy of `sigapp/` runs on Ample. Binance/Bybit are
geo-blocked from Ample's US region, so the 🐋 positioning agent abstains and
the live Bybit scanner is idle — the analyzer itself runs on MEXC + Fear&Greed
(8 of 9 agents). For the full 9 agents + scanner, run on the tablet instead
(`deploy/tablet-autoupdate.sh`).

## Package layout (built in a scratch dir, not committed wholesale)
- `main.py`     — binds uvicorn to 0.0.0.0:$PORT and serves `sigapp.server:app`
- `requirements.txt` — fastapi, uvicorn, httpx, numpy, pandas (no lightgbm/node)
- `ample.toml`  — the manifest below (volume schema is fiddly; keep this copy)
- `sigapp/`     — copied from the repo, minus `__pycache__` and `signals_data`

## Deploy
1. Build the package: copy `sigapp/`, `main.py`, `requirements.txt`, `ample.toml`
   into one folder (exclude `__pycache__`, `signals_data`).
2. `ample_upload_create` (archive, deploy) → PUT the tar.gz to the upload URL.
   Needs `api.ample.computer` on the environment allowlist.
3. `ample_deploy` with `env SIG_DATA_DIR=/data SIG_TOKEN=<code> SIG_HOST=0.0.0.0`
   and `public=true`. The volume + sqlite_paths come from ample.toml.

## Access
Open the app URL and POST the access code to `/api/login` (the page does this from the login form).
Do not put `SIG_TOKEN` in the query string. Change it by redeploying with a new `SIG_TOKEN`.
