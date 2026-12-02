"""ICT / SMC entry checklist (the user's TradingView "TA · Entry Checklist") as objective rules.

The Pine script is a manual checklist; here every item is turned into a rule that a computer can test
without looking ahead. A trade is taken only when ALL six items are true (6/6, like "✅ כניסה מאושרת"):

  4. Entry for liquidity in HTF  - price sweeps higher-timeframe liquidity: the previous day's low
                                   or an unswept confirmed 1h swing low (long; highs for short).
  1. MSS 5m                      - after the sweep a 5m candle CLOSES above the last confirmed 5m
                                   swing high that preceded the sweep low (market structure shift).
  3. BB (breaker block)          - the last up-close 5m candle of the down-leg into the sweep low;
                                   the MSS breaks through it, so it flips to support.
  2. FVG on BB                   - a bullish fair-value gap (low[j] > high[j-2]) created by the move
                                   from the low up to the MSS that overlaps the breaker block.
                                   The overlap is the entry zone.
  5. Daily premium/discount      - long only below the middle of the previous day's range.
  6. Movement premium/discount   - long only in the lower half of the swing leg (sweep low -> leg high).

Entry: a later 5m candle trades into the zone and closes back inside/above it -> market entry at the
next 1m open (same execution model as every other bot). Stop: below the sweep low (- buffer x ATR).
Target: rr x risk. The setup is cancelled if price makes a new low or no entry comes within
`entry_win` 5m bars. Shorts are the exact mirror (the series is negated and the same code runs).
Pivots use k bars on each side and are only used after they are confirmed (no look-ahead).
"""
import numpy as np
import pandas as pd


def _atr(h, l, c, n=14):
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    return pd.Series(tr).ewm(alpha=1 / n, adjust=False).mean().to_numpy()


def _long_setups(t, o, h, l, c, k=2, sweep_win=36, entry_win=24, rr=2.0, min_sl_pct=0.002, buf_atr=0.1,
                 htf="1h", keep_levels=4, collect=False, stats=None):
    st = stats if stats is not None else {}
    inc = lambda key: st.__setitem__(key, st.get(key, 0) + 1)
    """Bullish setups on (possibly mirrored) 5m arrays. t = DatetimeIndex of bar starts."""
    n = len(c)
    sig = np.zeros(n, np.int8); sl_d = np.zeros(n); tp_d = np.zeros(n)
    atr = _atr(h, l, c)
    # ---- previous-day range per bar (completed days only)
    day = t.floor("D")
    dfd = pd.DataFrame({"h": h, "l": l}, index=t).groupby(day).agg(h=("h", "max"), l=("l", "min"))
    prev = dfd.shift(1)
    pdh = prev["h"].reindex(day).to_numpy(); pdl = prev["l"].reindex(day).to_numpy()
    new_day = np.r_[True, day[1:] != day[:-1]]
    # ---- confirmed HTF swing lows: (bar index from which they are known, level)
    hh = pd.DataFrame({"l": l}, index=t).resample(htf, label="left", closed="left").min()["l"].dropna()
    hv = hh.to_numpy(); hpiv = []
    for j in range(k, len(hv) - k):
        if hv[j] == hv[j - k:j + k + 1].min():
            avail = hh.index[j + k] + pd.Timedelta(htf)            # after the confirming HTF bar closed
            hpiv.append((avail, hv[j]))
    hpiv_i = t.searchsorted([a for a, _ in hpiv]) if hpiv else np.zeros(0, int)
    # ---- confirmed 5m swing highs, known from bar j+k
    ph = np.zeros(n, bool)
    for j in range(k, n - k):
        if h[j] == h[j - k:j + k + 1].max():
            ph[j] = True
    levels = []                     # untaken sell-side liquidity: [level, kind]
    hp = 0
    sweep = None                    # dict(i0, low, low_i)
    setup = None                    # dict(zlo, zhi, mss_i, leg_hi)
    last_ph = []                    # indices of confirmed 5m swing highs (ascending)
    log = [] if collect else None
    for i in range(n):
        # new information known at the close of bar i
        if i - k >= k and ph[i - k]:
            last_ph.append(i - k)
        if new_day[i] and np.isfinite(pdl[i]):
            levels = [x for x in levels if x[1] != "PDL"] + [[pdl[i], "PDL"]]
        while hp < len(hpiv_i) and hpiv_i[hp] <= i:
            levels.append([hpiv[hp][1], "HTF"]); hp += 1
            hl = [x for x in levels if x[1] == "HTF"]
            if len(hl) > keep_levels:
                levels.remove(hl[0])
        # 4. HTF liquidity taken -> (re)start a sweep; a new low also kills any pending setup
        taken = [x for x in levels if l[i] < x[0]]
        if taken:
            for x in taken:
                levels.remove(x)
            if sweep is None or setup is not None or i - sweep["i0"] > sweep_win:
                sweep = dict(i0=i, low=l[i], low_i=i); setup = None; inc("1_sweep")
        if sweep is not None and l[i] < sweep["low"]:
            sweep["low"], sweep["low_i"] = l[i], i
            setup = None                                   # a lower low invalidates the structure
        if sweep is not None and setup is None and i - sweep["i0"] > sweep_win:
            sweep = None
        if sweep is None:
            continue
        # 1. MSS: close above the last confirmed swing high before the sweep low
        if setup is None and i > sweep["low_i"]:
            ref = next((j for j in reversed(last_ph) if j < sweep["low_i"]), None)
            if ref is None or c[i] <= h[ref]:
                continue
            # 3. breaker block: last up-close candle of the down-leg (ref .. low_i)
            bb = next((j for j in range(sweep["low_i"], ref - 1, -1) if c[j] > o[j]), None)
            inc("2_mss")
            if bb is None:
                sweep = None; continue
            inc("3_breaker")
            bb_lo, bb_hi = l[bb], h[bb]
            # 2. FVG created by the up-move that overlaps the breaker block
            zone = None
            for j in range(i, sweep["low_i"] + 1, -1):
                if l[j] > h[j - 2]:
                    zlo, zhi = max(h[j - 2], bb_lo), min(l[j], bb_hi)
                    if zlo < zhi:
                        zone = (zlo, zhi); break
            if zone is None:
                sweep = None; continue                     # MSS without FVG-on-BB: not our setup
            inc("4_fvg_on_bb")
            setup = dict(zlo=zone[0], zhi=zone[1], mss_i=i, leg_hi=h[sweep["low_i"]:i + 1].max())
            continue
        if setup is None:
            continue
        # entry phase
        if i - setup["mss_i"] > entry_win:
            sweep = setup = None; continue
        if l[i] <= setup["zhi"] and c[i] >= setup["zlo"]:
            if not setup.get("touched"):
                setup["touched"] = True; inc("5_retest")
            mid_day = (pdh[i] + pdl[i]) / 2
            mid_leg = sweep["low"] + 0.5 * (setup["leg_hi"] - sweep["low"])
            stop = sweep["low"] - buf_atr * atr[i]
            d = c[i] - stop
            ok5 = np.isfinite(mid_day) and c[i] < mid_day          # 5. daily discount
            ok6 = c[i] <= mid_leg                                  # 6. leg discount
            inc("fail_daily") if not ok5 else None
            inc("fail_leg") if not ok6 else None
            inc("fail_minstop") if d < min_sl_pct * abs(c[i]) else None
            if ok5 and ok6 and d >= min_sl_pct * abs(c[i]):
                inc("6_trade")
                sig[i] = 1; sl_d[i] = d; tp_d[i] = rr * d
                if collect:
                    log.append(dict(i=i, sweep_low=sweep["low"], zone=(setup["zlo"], setup["zhi"]),
                                    mss_i=setup["mss_i"], leg_hi=setup["leg_hi"]))
                sweep = setup = None
                continue
        setup["leg_hi"] = max(setup["leg_hi"], h[i])
    return (sig, sl_d, tp_d, log) if collect else (sig, sl_d, tp_d)


def ict_checklist(df, tf="5min", k=2, sweep_win=36, entry_win=24, rr=2.0, min_sl_pct=0.002, buf_atr=0.1,
                  hold=288, htf="1h"):
    """Long + short (mirror) signals on 5m bars, in the research `_pack` format."""
    from .strategies import _pack
    t = df.index
    o, h, l, c = (df[x].to_numpy(np.float64) for x in ("open", "high", "low", "close"))
    kw = dict(k=k, sweep_win=sweep_win, entry_win=entry_win, rr=rr, min_sl_pct=min_sl_pct, buf_atr=buf_atr, htf=htf)
    sl, dl, tl = _long_setups(t, o, h, l, c, **kw)
    ss, ds, ts = _long_setups(t, -o, -l, -h, -c, **kw)          # mirror: shorts become longs
    long_, short_ = (sl == 1) & (ss != 1), (ss == 1) & (sl != 1)
    return _pack(df, long_, short_, np.where(long_, dl, ds), np.where(long_, tl, ts), hold, tf)
