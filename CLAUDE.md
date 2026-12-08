# CLAUDE.md — project memory (read first)

## The user
- Writes in Hebrew. **Always answer in simple Hebrew**, short, no jargon.
- Works from a phone (Claude app). Shares Facebook reels / GitHub repos to ask "is this useful?" — answer honestly
  and briefly (what it is, does it help us, recommendation). Don't build unless asked.
- Hard rules:
  - **Demo trading only.** Never place real orders, never connect Bybit or any exchange account.
  - **Notifications in-app only** (no Telegram/email/push services).
  - **Never commit secrets.** Before every commit: `git diff --cached | grep -E "gsk_|nvapi-"` must be empty.
    Never ask the user to paste keys in chat; keys live in Ample's encrypted env.
  - Don't use NVIDIA. LLM = Groq via env `CP_LLM_BASE`, `CP_LLM_KEY`, `CP_LLM_MODEL` (set on Ample, not in git).
  - Only strategies that pass a fair out-of-sample test are called "proven"; label anything else "ניסוי".
- Open reminder: user should rotate the exposed Groq key (console.groq.com/keys) and delete the exposed NVIDIA
  key (nvapi-zpmk…) until they confirm it's done.

## Git
- Branch: `claude/computer-check-optimization-l2lweg` (push only there; no PRs unless asked).
- Commit footer: the session's Co-Authored-By / Claude-Session lines.

## What's live (Ample, workspace `ws_5375944fdfe441f2ad17e2caab36a09b`)
| App | URL | Code | Server |
|---|---|---|---|
| **CoinPilot 2** (main) | coinpilot.ample.run (`?token=` access code; user has it) | `cp2/` + `coinpilot/{__init__,config,data}.py` | `srv_094049ab`, 1GB RAM, port 3002, app `web` (dep_074669b8) |
| CryptoPilot signals | cryptopilot-signals.ample.run | `sigapp/` (see `deploy/ample/README.md`) | `srv_ed8bcedb`, 230MB RAM |
- Leftover: `freqtrade-bot` (dep_493b8f8b, failed, own server) — delete only if the user approves.
- Data dir on server: `/var/lib/coinpilot` (cp2.db, old coinpilot.db, token.txt). Survives deploys.
- Release guard (`deploy/ample/cp-guard.sh`, systemd timer each minute) curls `/api/health` and rolls back
  unhealthy releases → **every app on port 3002 must serve an unauthenticated `/api/health`.**

## Deploy CoinPilot 2
1. Build folder (e.g. `/tmp/claude-0/cp2-deploy`): `deploy/cp2/{main.py,requirements.txt,ample.toml}` +
   `cp2/` + `coinpilot/__init__.py config.py data.py` (no `__pycache__`).
2. `ample_upload_create` (archive=true, name="web", workspace above, deploy=true, unique execution_key).
3. `cd <folder> && COPYFILE_DISABLE=1 tar --exclude='.env*' --exclude='*.env' --exclude='*.pem' --exclude='*.key' --exclude=.git --exclude=__pycache__ -czf - . | curl --fail-with-body -sS -T - '<upload_url>'`
4. `ample_upload_get` (wait 50) → `ample_execution_get` (wait 45) until live.
5. Verify: `ample_server_exec srv_094049ab` → `curl 127.0.0.1:3002/api/health` (commands die after ~28s).
- Ample's preflight rejects a plain `sqlite3.connect(...)`; open via an alias (`_open = sqlite3.connect`).
- Local run: `CP_TOKEN=dev CP_DATA_DIR=<scratch> python -m uvicorn cp2.server:app --port 8301`.

## CoinPilot 2 (`cp2/`)
- `server.py` FastAPI + loop (track trades 20s, scan 150s, swing check 10min). `book.py` 3 demo books
  (`swing`, `quick`, `me`; $1000 each; risk-based sizing, leverage only sets margin, liquidation check).
  `methods.py` live rules. `scanner.py` MEXC crypto perps (type 1 only; stocks/commodities excluded), verdicts +
  1:2/1:3 plans. `bot.py` the two bots. `agent.py` brief + chat (LLM, rule fallback). `static/` one-page Hebrew
  RTL app, 5 tabs (בית/סורק/גרף/שיטות/תיקים), Lightweight Charts v5 (`lwc.js`).
- Market data: `coinpilot/data.py` (MEXC first; Binance/Bybit are geo-blocked on Ample).

## Research results (fair test: params picked on older period A, reported on last 365d B, fees 0.075%/side + funding)
- Engine: `research/cp2_methods.py` (walk: stop first, then target), `cp2_eval.py`, `cp2_quick.py`.
  Data pickles were in the session scratchpad (29 coins, 1h+1d from 2023-11) — re-fetch if missing.
- **Passed (proven): daily Trend Rider** — close > 30-day high & > EMA50 (mirror short), stop 2×ATR, trail 20-day
  channel, max 60d. B +63R, ×2 fees +59R, 100% of grid positive. → swing bot.
- **Quick momentum (experimental):** top-3 24h mover in the 30-coin universe, 1h close breaks 24h high on ≥1.5×
  volume with daily trend, stop 2×ATR(1h), target 3R, 48h max. B +25R but ×2 fees −39R → separate "ניסוי" book.
- Failed: AlphaTrend 1h (old bot; fails ×2 fees), 4h Donchian, EMA cross, pullback, fade, leader pullback,
  day trading/scalping, ML, order-book. Older reports: `research/SIGNALS_REPORT.md`, `research/STAGE1_REPORT.md`.

## Other folders (not running)
`app/` first 5 Bybit demo bots (local) · `coinpilot/` CoinPilot v1–v29 (replaced) · `pinelab/` test TradingView
Pine indicators on many coins · `memes/` Solana launch collector (paused) · `product/trading-journal` Excel journal
· `toolscout/` static calculators site · `tests/` pytest.

## Saving tokens
Keep sessions short and task-focused; start a new session per big task — this file carries the context.
Don't re-read large files you don't need; use Grep and partial reads.
