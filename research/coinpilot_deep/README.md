# CoinPilot deep test (v20)

Run from a scratch folder (scripts write `cache/` and `deep/` next to themselves):

1. `python deep_panels.py` — technical panel per bar, 10 coins, 360 days (day/scalp/swing), cached.
2. `python deep_eval.py` — rule variants with full costs (taker 0.055% + slippage 0.02% per side + real MEXC funding),
   monkey tests (random entries, and random entries with the daily trend), Monte Carlo (5,000 bootstraps), and a
   walk-forward of the AlphaTrend agent (learn 180 days, trade 90, roll; 540 days out of sample).
3. `comp.py` — the 12-strategy contest (TradingView community strategies re-written from their published logic).

`agents.json` / `alpha.json` are the results of the 2026-12-07 run that drove the v20 changes.

## v21 — three stages

1. **Analysts ablation** (`deep_ablate_panels.py` → `ablate_eval.py`, 360 days, 10 coins). Each analyst's own vote per
   15m bar, plus historical Fear & Greed and MEXC funding. Removing any of the five technical analysts either lowers
   the result or changes it within noise (checked per quarter), so all five stay. Adding sentiment (+44 → +41) or the
   order-flow volume part (+44 → +13) hurts → both switched off once (`mig_v21`). The skeptic never vetoes here.
2. **Four candidates** (`cand.py`, 730 days, textbook settings). Only the 20-day daily breakout with the daily trend
   passes (+28R, P 90%, beats monkey 88% / smart monkey 90%; neighbours 10/5, 30/15, 55/20 all positive). Run exactly
   like the room (`don_live.py`, channel as a trailing stop + BE at 1R): +24.7R, P 89% → book 10 `rider`.
   Cross-sectional momentum, funding hunter and the 4h squeeze fail.
3. **Money management** (`money.py`). A cap of 4 same-direction positions cuts profit more than drawdown (entry
   +44 → −6, AlphaTrend +141 → +57); a league manager that sizes up recent winners does worse (+261 → +161 / +61).
   Neither is used.
