"""Walk one paper trade the way research/cp2_methods.py::walk does for Trend Rider.

Researched rule (the +63R out-of-sample run, params in cp2/methods.py RIDER):
  * Enter at the close of the signal day.
  * Stop = close ∓ max(2×ATR, 0.4% of close). No fixed target. Max hold 60 days.
  * On each later day, ratchet the stop to the prior n_out-day channel (only tighter),
    then exit if that day's range hits the stop.
  * After a day's favorable extreme reaches +1R, move the stop to entry for the NEXT day.
    The day that first reaches +1R is still guarded by the old stop (stop is checked first).

Intentional paper differences, both stricter than that daily walk:
  * Stops are applied to 1-minute bars. A day that both tags +1R and the stop is resolved
    in time order. The daily research bar cannot see that order and assumes the stop.
  * If a minute opens through the stop, the fill is the open, not the stop price.
    The daily research walk always fills at the stop.
Break-even still arms on the UTC day change, not inside the day, so it matches the research.
"""


def _tighten(side, sl, candidate):
    if candidate is None:
        return sl
    if side > 0 and candidate > sl:
        return float(candidate)
    if side < 0 and candidate < sl:
        return float(candidate)
    return sl


def _day(ts_ms):
    return int(ts_ms // 1000 // 86400)


def walk(trade, bars, breakeven=False, on_new_day=None):
    """Walk `bars` (ts_ms, o, h, l, c, ...). Returns a result dict. Does not touch the database.

    `on_new_day(day_start_sec)` may return a new channel stop. It is called before the first
    bar of a UTC day, after the previous day has been fully walked.
    """
    side = int(trade["side"])
    entry = float(trade["entry"])
    sl = float(trade["sl"])
    sl0 = float(trade["sl0"])
    risk = abs(entry - sl0)
    tp = trade.get("tp")
    be = int(trade.get("be_armed") or 0)
    fav = entry if trade.get("fav") is None else float(trade["fav"])
    prev = trade.get("day_key")
    events = []
    last_px = trade.get("last_px") or entry
    checked = trade.get("checked_ms")
    start_ms = float(trade["ts"]) * 1000 - 60_000

    def snap(closed, px=None, reason=None, at_ms=None, gap=False):
        return dict(closed=closed, px=px, reason=reason, at=(at_ms / 1000.0) if at_ms else None,
                    gap=gap, events=events, sl=sl, be_armed=be, fav=fav, day_key=prev,
                    last_px=last_px, checked_ms=checked)

    for b in bars:
        ts, o, h, l, c = int(b[0]), float(b[1]), float(b[2]), float(b[3]), float(b[4])
        if ts < start_ms:
            continue
        day = _day(ts)
        if prev is not None and day != prev and (breakeven or on_new_day):
            if breakeven and not be and risk > 0 and side * (fav - entry) >= risk - 1e-12:
                be = 1
                moved = _tighten(side, sl, entry)
                if moved != sl:
                    sl = moved
                    events.append(dict(module="exit", action="breakeven",
                                       text="הסטופ עבר לנקודת הכניסה אחרי +1R (מהיום הבא, כמו במחקר)"))
            if on_new_day:
                ch = on_new_day(day * 86400)
                moved = _tighten(side, sl, ch)
                if moved != sl:
                    sl = moved
                    events.append(dict(module="trend", action="trail",
                                       text=f"סטופ נגרר לערוץ ({sl:.6g})"))
        prev = day
        gap = (side > 0 and o <= sl) or (side < 0 and o >= sl)
        hit = gap or (side > 0 and l <= sl) or (side < 0 and h >= sl)
        if hit:
            px = o if gap else sl
            why = "סטופ (פער)" if gap else ("סטופ" if sl == sl0 else "סטופ נגרר")
            checked = ts
            last_px = px
            return snap(True, px, why, ts, gap)
        if tp is not None and ((side > 0 and h >= tp) or (side < 0 and l <= tp)):
            checked = ts
            last_px = float(tp)
            return snap(True, float(tp), "הגיע ליעד", ts, False)
        if trade.get("max_ts") and ts / 1000.0 >= float(trade["max_ts"]):
            checked = ts
            last_px = c
            return snap(True, c, "תם הזמן", ts, False)
        fav = max(fav, h) if side > 0 else min(fav, l)
        last_px = c
        checked = ts
    return snap(False)
