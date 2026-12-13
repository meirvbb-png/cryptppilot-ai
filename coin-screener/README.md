# Coin Screener

A rules-first due-diligence filter for spot crypto (research only: no trading, no keys).
Based on a watchlist prompt: verified catalyst, volume vs 30-day median, exit liquidity for your position size,
supply risk, a filter step, and a strict output (WATCH / PASS, UNKNOWN for missing data, NO CANDIDATES when nothing passes).

- Checks are deterministic code on public data (MEXC; CoinGecko, Bybit, OKX when reachable). Nothing is guessed.
- A coin is WATCH only if it has no failed gate and a catalyst with an https source link dated in the next 30 days
  (add it in the app). Token unlocks and holder concentration are always UNKNOWN: no free source.
- Deploy: `python3 build.py`, upload `dist/worker.js` as a Cloudflare Worker with a KV binding `KV` and secret `ACCESS_KEY`.
- Tests: `node test.mjs` (`LIVE=1` runs a real scan).
