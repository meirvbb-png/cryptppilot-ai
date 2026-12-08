"""Fetch Nasdaq-100 1-minute bars (Dukascopy USATECHIDXUSD, free) into one CSV.
Run on a host that can reach datafeed.dukascopy.com:  python3 fetch.py 2023-01-01 out.csv"""
import sys, lzma, struct, datetime as dt, urllib.request, concurrent.futures as cf
SYM = "USATECHIDXUSD"
def day(d):
    url = f"https://datafeed.dukascopy.com/datafeed/{SYM}/{d.year}/{d.month-1:02d}/{d.day:02d}/BID_candles_min_1.bi5"
    for _ in range(3):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=20).read()
            break
        except Exception:
            raw = None
    if not raw:
        return []
    b = lzma.decompress(raw); base = int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())
    out = []
    for i in range(0, len(b), 24):
        t, o, c, l, h, v = struct.unpack(">iiiiif", b[i:i+24])
        out.append((base+t, o/1000, h/1000, l/1000, c/1000, v))
    return out
start = dt.date.fromisoformat(sys.argv[1]); end = dt.date.today()
days = [start+dt.timedelta(n) for n in range((end-start).days) if (start+dt.timedelta(n)).weekday() < 5]
with cf.ThreadPoolExecutor(8) as ex, open(sys.argv[2], "w") as f:
    f.write("ts,o,h,l,c,v\n")
    for rows in ex.map(day, days):
        for r in rows: f.write("%d,%.3f,%.3f,%.3f,%.3f,%.1f\n" % r)
print("done", len(days))
