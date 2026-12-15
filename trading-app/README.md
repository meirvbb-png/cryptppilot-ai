# Trading App (demo)

Simple phone app (PWA, Cloudflare Worker + KV) for paper trading ideas, including ideas from Grok.
Paste an idea → it is checked against live MEXC data (spread, slippage, leverage, R:R) → a demo trade opens with 1.5% risk of a $450 account.
SL/TP are checked every minute by a cron trigger. Stats are split by idea source. Demo only: no real money, no exchange keys.

Build: `python3 build.py`; deploy `dist/worker.js` with KV binding `KV`, secret `ACCESS_KEY`, cron `* * * * *`. Tests: `node test.mjs` (`LIVE=1` for a real-data run).
