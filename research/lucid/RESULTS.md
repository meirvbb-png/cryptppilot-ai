# Lucid 25K + trader skills (opening-range breakout) — fair test, 2026-12-08
Rules used: target +$1,250, max loss $1,000 trailing end-of-day (locks at $25,100), 40% consistency, max 20 micros.
Method (skills): 15-min opening range (or 1st hour on 1h data), entry on a bar CLOSE beyond the range,
stop = range midpoint, target 2R, no entries after 15:30, flat by close, 1 trade/day. Costs: 1 tick slip/side + commission.
Data: Yahoo QQQ 1h 2024-01..2026-12 (NQ proxy), NQ=F and QQQ 5m last ~60d. Run on the Ample server (Yahoo blocked here).
- Best params on A (mid stop, 3R, both sides, gap filter): A +12.9R / 197 trades -> B -0.3R / 105 trades (x2 costs -1.1R). Grid positive in B: 4/32.
- Skill default (mid, 2R) B: 186 trades, 46% win, -7.4R.
- Lucid simulation on B: 0 passes at every risk size ($100-$300/trade); $200-$300 risk failed 1-3 evaluations.
- Exact skill version, 5m NQ=F 50 days: -8.0R (2R), -10.3R (1R).
Verdict: FAILED — not proven. Do not use as-is on a Lucid account.
