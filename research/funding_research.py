"""Delta-neutral funding research on Bybit (1 year of real funding rates, 80 liquid coins with a spot market).
Position: long spot + short USDT perp of equal size, perp margin 1/2 of notional (2x) -> capital = 1.5 x notional.
Costs per round trip (open+close both legs): spot taker 0.1% x2 + perp taker 0.055% x2 + 2 bps slippage x4 = 0.39%.
Not modelled: spot/perp price gap (basis) at entry/exit, borrow, exchange risk.
A) always on: hold all year.   B) smart: be in only when the last 3 days averaged > 10%/yr, leave when < 0.
C) portfolio: each week hold the 5 coins with the highest previous-week funding (switching costs paid)."""
import glob, json, os
import numpy as np, pandas as pd
D = os.path.join(os.path.dirname(__file__), "data", "funding")
RT = 0.0039; CAPITAL = 1.5
meta = json.load(open(f"{D}/meta.json")); rows = []; series = {}
for s in meta:
    a = json.load(open(f"{D}/{s}.json"))
    if len(a) < 300: continue
    f = pd.Series([v for _, v in a], index=pd.to_datetime([t for t, _ in a], unit="ms"))
    series[s] = f
    days = (f.index[-1] - f.index[0]).days or 1
    ann = lambda x: x * 365 / days
    always = (f.sum() - RT) / CAPITAL
    daily = f.resample("1D").sum()
    trail = daily.rolling(3).mean() * 365
    inpos, pnl, trades = False, 0.0, 0
    for d, v in daily.items():
        t = trail.get(d)
        if inpos: pnl += v
        if not inpos and t is not None and t > 0.10: inpos = True; pnl -= RT / 2; trades += 1     # decided at day end
        elif inpos and t is not None and t < 0: inpos = False; pnl -= RT / 2
    if inpos: pnl -= RT / 2
    rows.append(dict(symbol=s, days=days, avg_apr=round(100 * ann(f.sum()), 1), neg_pct=round(100 * (f < 0).mean(), 1),
                     always_net_apr=round(100 * ann(always), 1), smart_net_apr=round(100 * ann(pnl / CAPITAL), 1), smart_entries=trades,
                     perp_turnover_m=round(meta[s]["perp_turnover"] / 1e6, 1)))
df = pd.DataFrame(rows).sort_values("always_net_apr", ascending=False)
# C) weekly top-5 rotation
W = pd.DataFrame({s: f.resample("1D").sum() for s, f in series.items()}).fillna(0).resample("W").sum()
hold, cap_pnl, prev = [], 0.0, set()
for i in range(1, len(W)):
    pick = set(W.iloc[i - 1].nlargest(5).index)
    turnover = len(pick - prev)
    week = W.iloc[i][list(pick)].mean() if pick else 0
    cap_pnl += (week - turnover / 5 * RT) / CAPITAL
    prev = pick; hold.append(round(100 * week * 52, 1))
days = (W.index[-1] - W.index[0]).days
print(df.head(15).to_string(index=False)); print()
print(f"coins {len(df)} | always-on: median {df.always_net_apr.median():.1f}%/yr, positive {100*(df.always_net_apr>0).mean():.0f}% of coins | "
      f"smart: median {df.smart_net_apr.median():.1f}%/yr")
print(f"BTC/ETH/SOL always-on: " + ", ".join(f"{r.symbol} {r.always_net_apr}%" for r in df[df.symbol.isin(['BTCUSDT','ETHUSDT','SOLUSDT'])].itertuples()))
print(f"C) weekly top-5 rotation: {100*cap_pnl*365/days:.1f}%/yr net on capital")
df.to_csv(os.path.join(os.path.dirname(__file__), "results", "funding_coins.csv"), index=False)
