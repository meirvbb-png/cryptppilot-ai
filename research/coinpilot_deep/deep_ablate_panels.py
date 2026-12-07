"""Stage 1 (ablation): store every analyst's own vote per 15m bar (day style), 10 coins, 360 days.
Tech: trend, structure, momentum, meanrev, levels · plus flow (volume part only — no historical order book) ·
sentiment (historical Fear & Greed) · skeptic components (RSI, distance from EMA200, funding)."""
import os, sys, time, pickle, json
import numpy as np, pandas as pd, httpx
sys.argv = [sys.argv[0]]
import bt
from coinpilot import agents as AG
from concurrent.futures import ProcessPoolExecutor

COINS = "BTC,ETH,SOL,XRP,DOGE,BNB,ADA,LINK,AVAX,LTC".split(",")
END = int(open("deep/END").read()); DAYS = 360; T0 = END - DAYS * 86400; SEC = bt.SEC
NAMES = ["trend", "structure", "momentum", "meanrev", "levels", "flow"]


def fng():
    fn = "deep/fng.json"
    if not os.path.exists(fn):
        d = httpx.get("https://api.alternative.me/fng/", params={"limit": 0}, timeout=30).json()["data"]
        json.dump({int(x["timestamp"]): int(x["value"]) for x in d}, open(fn, "w"))
    return {int(k): v for k, v in json.load(open(fn)).items()}


def funding_series(coin):
    f = json.load(open(f"deep/funding_{coin}.json"))
    return np.array([t for t, _ in sorted(f)]), np.array([r for _, r in sorted(f)])


def run(coin):
    fn = f"deep/abl_{coin}_{END}.pkl"
    if os.path.exists(fn):
        return fn
    st = AG.STYLES["day"]; fr = {tf: bt.hist(coin, tf, T0 - 300 * SEC[tf], END) for tf in st["tfs"]}
    fast = fr["15min"]; ts = fast.ts.values; idx = int(np.searchsorted(ts, T0))
    F = fng(); fdays = np.array(sorted(F)); fvals = np.array([F[k] for k in fdays])
    fts, frt = funding_series(coin)
    rows = []
    for i in range(idx, len(fast) - 1):
        tc = int(ts[i]) + 900; v = {}
        for tf in st["tfs"]:
            df = fr[tf]; j = np.searchsorted(df.ts.values, tc - SEC[tf] + 1, side="right")
            if j >= 60:
                v[tf] = df.iloc[max(0, j - 300):j]
        if len(v) < 3:
            continue
        try:
            a = [AG.agent_trend(v), AG.agent_structure(v), AG.agent_momentum(v, {}), AG.agent_meanrev(v), AG.agent_levels(v),
                 AG.agent_flow(v, {})]
            k = np.searchsorted(fdays, tc - 86400, side="right") - 1          # yesterday's index (known)
            sen = AG.agent_sentiment(dict(value=int(fvals[k]))) if k >= 0 else AG.agent_sentiment(None)
            fk = np.searchsorted(fts, tc, side="right") - 1
            fund = float(frt[fk]) * 100 if fk >= 0 else 0.01
            h1 = v["1h"].close; r = float(AG.rsi(h1).iloc[-1]); far = abs(h1.iloc[-1] / AG.ema(h1, 200).iloc[-1] - 1)
        except Exception:
            continue
        rows.append([i, tc] + [x for o in a + [sen] for x in (o["bias"], o["conf"])] + [a[4]["levels"]["atr"], r, far, fund])
    cols = ["i", "tc"] + [f"{n}_{x}" for n in NAMES + ["sentiment"] for x in ("b", "c")] + ["atr", "rsi", "far", "fund"]
    df = pd.DataFrame(rows, columns=cols); pickle.dump(df, open(fn, "wb")); return fn


if __name__ == "__main__":
    fng(); t = time.time()
    with ProcessPoolExecutor(4) as ex:
        for fn in ex.map(run, COINS):
            print(fn, round(time.time() - t), "s", flush=True)
