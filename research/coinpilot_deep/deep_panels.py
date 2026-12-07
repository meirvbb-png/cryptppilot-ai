"""Deep test, step 1: compute the technical panel once per bar per coin per style over the last 360 days
(and the 1h/1d frames for AlphaTrend over 730 days). Everything is cached to deep/ so the rule variants,
monkey test and Monte Carlo can be re-run in seconds."""
import os, sys, time, pickle
import numpy as np, pandas as pd
sys.argv = [sys.argv[0]]
import bt
from coinpilot import agents as AG
from concurrent.futures import ProcessPoolExecutor

COINS = "BTC,ETH,SOL,XRP,DOGE,BNB,ADA,LINK,AVAX,LTC".split(",")
DAYS = 360
END = int(os.environ.get("DEEP_END") or (int(time.time()) // 3600 * 3600))
SEC = bt.SEC
os.makedirs("deep", exist_ok=True)


def frames_for(coin, tfs, t0):
    return {tf: bt.hist(coin, tf, t0 - 300 * SEC[tf], END) for tf in tfs}


def panel_series(args):
    coin, style = args
    fn = f"deep/panel_{coin}_{style}_{END}.pkl"
    if os.path.exists(fn):
        return fn
    st = AG.STYLES[style]; t0 = END - DAYS * 86400
    fr = frames_for(coin, st["tfs"], t0)
    fast_tf = st["tfs"][0]; fast = fr[fast_tf]; fsec = SEC[fast_tf]
    ts = fast.ts.values; idx = int(np.searchsorted(ts, t0))
    step = 2 if style == "scalp" else 1
    rows = []
    for i in range(idx, len(fast) - 1, step):
        tc = int(ts[i]) + fsec
        v = {}
        for tf in st["tfs"]:
            df = fr[tf]; j = np.searchsorted(df.ts.values, tc - SEC[tf] + 1, side="right")
            if j >= 60:
                v[tf] = df.iloc[max(0, j - 300):j]
        if len(v) < len(st["tfs"]):
            continue
        try:
            p = bt.panel(v)
        except Exception:
            continue
        rows.append((i, tc, p["d"], p["ok"], p["strength"], p["agree"], p["mom"]["bias"], p["mom"]["conf"], p["atr"]))
    df = pd.DataFrame(rows, columns=["i", "tc", "d", "ok", "strength", "agree", "mom_b", "mom_c", "atr"])
    pickle.dump(df, open(fn, "wb"))
    return fn


def prefetch(coin):
    t0 = END - DAYS * 86400
    for tf in ("5min", "15min", "1h", "4h", "1d"):
        bt.hist(coin, tf, t0 - 300 * SEC[tf], END)
    # long history for AlphaTrend / daily trend
    bt.hist(coin, "1h", END - 730 * 86400 - 300 * 3600, END)
    bt.hist(coin, "1d", END - 730 * 86400 - 300 * 86400, END)
    return coin


if __name__ == "__main__":
    t = time.time()
    print("END", END, flush=True)
    for c in COINS:
        prefetch(c)
    print("prefetch", round(time.time() - t), "s", flush=True)
    jobs = [(c, s) for s in ("swing", "day", "scalp") for c in COINS]
    with ProcessPoolExecutor(4) as ex:
        for fn in ex.map(panel_series, jobs):
            print(fn, round(time.time() - t), "s", flush=True)
    open("deep/END", "w").write(str(END))
