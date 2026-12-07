# CoinPilot deep test (v20)

Run from a scratch folder (scripts write `cache/` and `deep/` next to themselves):

1. `python deep_panels.py` — technical panel per bar, 10 coins, 360 days (day/scalp/swing), cached.
2. `python deep_eval.py` — rule variants with full costs (taker 0.055% + slippage 0.02% per side + real MEXC funding),
   monkey tests (random entries, and random entries with the daily trend), Monte Carlo (5,000 bootstraps), and a
   walk-forward of the AlphaTrend agent (learn 180 days, trade 90, roll; 540 days out of sample).
3. `comp.py` — the 12-strategy contest (TradingView community strategies re-written from their published logic).

`agents.json` / `alpha.json` are the results of the 2026-12-07 run that drove the v20 changes.
