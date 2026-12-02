"""Bot 5 (ICT checklist): signals exist on real Bybit history, the live adapter on data cut at a bar gives the
same decision as the full-history backtest (no look-ahead), stops/targets are consistent. Offline."""
import os, tempfile
os.environ.setdefault("DATA_DIR", tempfile.mkdtemp())
import numpy as np, pytest
from app import market, strategies as AS
from research.bt import ict
from research.bt.data import resample

SEED = os.path.join(os.path.dirname(__file__), "..", "deploy", "history")


@pytest.fixture(scope="module")
def eth():
    return market.load_bars(os.path.join(SEED, "bars_ETHUSDT.npz"))


def test_signals_and_levels(eth):
    p = next(b for b in AS.BOTS if b["id"] == "bot5")["params"]
    d5 = resample(eth, "5min")
    a = ict.ict_checklist(d5, "5min", **p)
    idx = np.nonzero(a["sig"])[0]
    assert len(idx) >= 2                                            # a few setups over ~130 days
    c = d5.close.to_numpy()
    assert (a["sl_d"][idx] >= p["min_sl_pct"] * c[idx] - 1e-9).all()
    assert np.allclose(a["tp_d"][idx], p["rr"] * a["sl_d"][idx])
    assert (a["hold"][idx] == p["hold"] * 5).all()


def test_live_adapter_matches_backtest_no_lookahead(eth):
    spec = next(b for b in AS.BOTS if b["id"] == "bot5")
    ad = AS.make_adapter(spec)
    d5 = resample(eth, "5min")
    full = ict.ict_checklist(d5, "5min", **spec["params"])["sig"]
    sig_bars = list(np.nonzero(full)[0])
    quiet = [i for i in range(len(d5) - 4000, len(d5), 997) if full[i] == 0][:3]
    for i in sig_bars + quiet:
        cut = eth.loc[:d5.index[i] + np.timedelta64(4, "m")]      # data up to the close of 5m bar i
        r = ad.evaluate(cut)
        assert r is not None and r["sig"] == full[i], (d5.index[i], r and r["sig"], full[i])
