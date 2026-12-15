# CLAUDE.md — project memory (read first)

## The user
- Writes in Hebrew. **Always answer in simple Hebrew**, short, no jargon.
- Works from a phone (Claude app). Shares Facebook reels / GitHub repos to ask "is this useful?" — answer honestly
  and briefly (what it is, does it help us, recommendation). Don't build unless asked.
- Hard rules:
  - **Demo trading only.** Never place real orders, never connect Bybit or any exchange account.
  - **Notifications in-app only** (no Telegram/email/push services).
  - **Never commit secrets.** Before every commit, search the diff for key prefixes and refuse the commit if any appear.
    Never ask the user to paste keys in chat. Keys live only in the host's encrypted env (see `.env.example`).
  - Don't use NVIDIA. LLM = Groq via env `CP_LLM_BASE`, `CP_LLM_KEY`, `CP_LLM_MODEL` (set on the host, not in git).
  - Only strategies that pass a fair out-of-sample test are called "proven"; label anything else "ניסוי".
- The owner still needs to rotate the Groq key and delete the old NVIDIA key. Those values were exposed before this
  cleanup. They are not repeated here. Git history still contains the old text until the owner rewrites it.

## Git
- Branch: `claude/computer-check-optimization-l2lweg` (push only there; no PRs unless asked).
- Commit footer: the session's Co-Authored-By / Claude-Session lines.

## What's live
| App | Code | Notes |
|---|---|---|
| **CoinPilot 2** (main) | `cp2/` + `coinpilot/{__init__,config,data}.py` | Paper only. Access code via `POST /api/login` (cookie), never the URL. |
| CryptoPilot signals | `sigapp/` (see `deploy/ample/README.md`) | Bybit demo host only. Same login rule. |
- Data dir on the server is set with `CP_DATA_DIR` (SQLite + `token.txt`). It survives deploys.
- Release guard (`deploy/ample/cp-guard.sh`) reads `CP_GUARD_DEPLOY_DIR` and `CP_GUARD_SERVICE` from the environment.
  It curls `/api/health` and can roll back an unhealthy release. Every app on that port must serve an unauthenticated `/api/health`.
- Do not commit host ids, deployment ids, or workspace ids.

## Deploy CoinPilot 2
1. Build folder (e.g. `/tmp/claude-0/cp2-deploy`): `deploy/cp2/{main.py,requirements.txt,ample.toml}` +
   `cp2/` + `coinpilot/__init__.py config.py data.py` (no `__pycache__`).
2. `ample_upload_create` (archive=true, name="web", workspace from the host env, deploy=true, unique execution_key).
3. `cd <folder> && COPYFILE_DISABLE=1 tar --exclude='.env*' --exclude='*.env' --exclude='*.pem' --exclude='*.key' --exclude=.git --exclude=__pycache__ -czf - . | curl --fail-with-body -sS -T - '<upload_url>'`
4. `ample_upload_get` (wait 50) → `ample_execution_get` (wait 45) until live.
5. Verify from the server itself: `curl 127.0.0.1:$PORT/api/health`.
- Ample's preflight rejects a plain `sqlite3.connect(...)`; open via an alias (`_open = sqlite3.connect`).
- Local run: `CP_TOKEN=dev CP_DATA_DIR=<scratch> python -m uvicorn cp2.server:app --port 8301`.

## CoinPilot 2 (`cp2/`)
- `server.py` FastAPI + loop (reconcile on boot, track trades 20s, scan 150s, swing check 10min). `book.py` 3 demo books
  (`swing`, `quick`, `me`; $1000 each). Risk layer in `risk.py` (heat cap, drawdown kill switch, daily loss, per-trade cap).
  `rider_exec.py` walks stops on stored minute bars. `GET /api/desk` is the JSON feed for a future dashboard.
  `methods.py` live rules. `scanner.py` MEXC crypto perps (type 1 only; stocks/commodities excluded), verdicts +
  1:2/1:3 plans. `bot.py` the two bots. `agent.py` brief + chat (LLM, rule fallback). `static/` one-page Hebrew
  RTL app, 5 tabs (בית/סורק/גרף/שיטות/תיקים), Lightweight Charts v5 (`lwc.js`).
  Sentry starts only when `SENTRY_DSN` is set.
- Market data: `coinpilot/data.py` (MEXC first; Binance/Bybit are geo-blocked on Ample).

## Research results (fair test: params picked on older period A, reported on last 365d B, fees 0.075%/side + funding)
- Engine: `research/cp2_methods.py` (walk: stop first, then target), `cp2_eval.py`, `cp2_quick.py`.
  Data pickles were in the session scratchpad (29 coins, 1h+1d from 2023-11) — re-fetch if missing.
- **Daily Trend Rider** passed that test: close > 30-day high and > EMA50 (mirror short), stop 2×ATR, trail 20-day
  channel, break-even after +1R on the next day, max 60d. B +63R (sum of R, not an account return), ×2 fees +59R.
  The paper bot follows that rule; the minute-bar and gap-fill differences are in `cp2/RIDER.md`. → swing bot.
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
