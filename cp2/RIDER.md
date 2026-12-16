# Trend Rider — paper execution vs the +63R test

The swing bot uses the same rule that produced the out-of-sample +63R in `cp2/research.json`:

- Signal on the last closed daily bar: close above the prior 30-day high and above EMA50, or the mirror short.
- Fill at that bar's close. Stop = close ∓ max(2×ATR(14), 0.4% of close). No fixed target. Maximum hold 60 days.
- Each new UTC day, the stop ratchets to the prior 20-day channel and only moves in the favorable direction.
- After a day trades +1R in favor, the stop moves to the entry price for the **next** day. The day that first reaches +1R is still protected by the old stop.

Parameters live in `cp2/methods.py` (`RIDER`) and can be overridden with `CP_RIDER_RISK_PCT`. The walk itself is `cp2/rider_exec.py`, called from the paper book.

## Intentional differences

These make the paper book stricter than the daily research walk. They are not a second strategy.

1. Stops are checked on 1-minute bars, stop before target. A day that contains both a +1R spike and the stop is resolved in the order the minutes printed. The daily research bar cannot see that order and assumes the stop filled.
2. If a minute opens through the stop, the fill is that open, not the stop price. The daily research walk always fills at the stop.
3. A signal is taken only for the latest closed day, once. Older signals are not backfilled after downtime. Break-even still waits for the next UTC day, matching the research.

+63R is the sum of per-trade R across coins in that study. It is not a promise of account return. The paper book adds a heat cap and a kill switch the study did not have.
