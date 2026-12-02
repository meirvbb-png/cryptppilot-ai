"""Pine Lab: PineTS runs a Pine v6 script (needs node + pinelab/node_modules), its signals equal the same rule in
Python, the walk-forward + jesse luck test produce a verdict, and an activated script scans like a built-in strategy."""
import json, os, shutil, sys, tempfile, time
from pathlib import Path
os.environ.setdefault("SIG_DATA_DIR", tempfile.mkdtemp())
import numpy as np, pandas as pd, pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not shutil.which("node") or not (ROOT / "pinelab/node_modules/pinets").exists(),
                                reason="node / pinets not installed")
sys.path.insert(0, str(ROOT / "pinelab"))
import lab as L  # noqa: E402


def frame(seed, n=1200):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.02, n)))
    o = np.r_[c[0], c[:-1]]; h = np.maximum(o, c) * (1 + rng.uniform(0, .01, n)); l = np.minimum(o, c) * (1 - rng.uniform(0, .01, n))
    return pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0), index=pd.date_range("2025-01-01", periods=n, freq="4h"))


def test_pinets_matches_python_rule():
    df = frame(1)
    r = L.run_pine(L.EXAMPLE, {"AUSDT": df}, "4h")["AUSDT"]
    up = df.high.rolling(55).max().shift(); dn = df.low.rolling(55).min().shift()
    e = df.close.ewm(span=200, adjust=False).mean()
    py_long = ((df.close > up) & (df.close > e)).to_numpy()
    pine_long = np.array(r["long"]) > 0.5
    assert pine_long[260:].tolist() == py_long[260:].tolist()      # identical after the EMA warm-up
    assert "LONG" in r["plots"] and "SHORT" in r["plots"]


def test_lab_verdict_and_luck_test():
    res = L.lab(L.EXAMPLE, {f"C{i}USDT": frame(i) for i in range(4)}, "4h", "futures", 2, 6, 100)
    s = res["summary"]
    assert s["coins"] == 4 and s["verdict"] in ("pass", "marginal", "fail", "few")
    assert s["luck"] is None or 0 <= s["luck"]["p_value"] <= 1
    bad = L.lab('//@version=6\nindicator("x")\nplot(close)', {"AUSDT": frame(1)}, "4h")
    assert bad["rows"][0]["error"] == "no LONG/SHORT plot"


def test_activated_script_scans_like_builtin():
    from sigapp import pine as P, store as db
    db.x("DELETE FROM lab_runs"); db.set_setting("pine_specs", [])
    summary = dict(verdict="pass", coins=4, oos_trades=40, oos_avg_r=0.2, pct_coins_profit=60, is_mean=1, oos_mean=1, luck=dict(p_value=0.02))
    req = dict(source=L.EXAMPLE, name="test", tf="4h", market="futures", sl_atr=2, tp_atr=6, hold=100, coins=4)
    rid = db.x("INSERT INTO lab_runs(ts,status,name,request,result) VALUES(?,?,?,?,?)",
               (time.time(), "done", "test", json.dumps(req), json.dumps(dict(summary=summary))))
    sp = P.activate(rid)
    assert sp["strategy"] == "PINE" and sp["style"] == "swing" and P.specs()[0]["id"] == sp["id"]
    df = frame(3)
    full = L.lab(L.EXAMPLE, {"AUSDT": df}, "4h", luck=False)
    sig = np.array(L.run_pine(L.EXAMPLE, {"AUSDT": df}, "4h")["AUSDT"]["long"])
    i = int(np.nonzero(sig > 0.5)[0][-1])                          # last long signal bar
    r = P.evaluate_many(sp, {"AUSDT": df.iloc[:i + 1]})["AUSDT"]
    assert r["sig"] == 1 and r["sl_d"] > 0 and r["tp_d"] == pytest.approx(3 * r["sl_d"]) and full["rows"]
    P.remove(sp["id"]); assert P.specs() == []
