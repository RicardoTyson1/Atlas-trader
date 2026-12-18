"""The Setup scout's setups: no look-ahead, stops on the right side, targets on the right side."""
import numpy as np
import pandas as pd
import pytest

from atlas_trader.agents.market import align, htf_bars, trend_states
from atlas_trader.strategies.scout_setups import SETUPS, ScoutSetups


@pytest.fixture(scope="module")
def bars24():
    """Gold-like 5m bars around the clock (Sun 18:00 - Fri 17:00 NY), ~6 weeks."""
    rng = np.random.default_rng(11)
    idx = pd.date_range("2025-03-02 23:00", "2025-04-11 21:00", freq="5min", tz="UTC")
    loc = idx.tz_convert("America/New_York")
    keep = (loc.weekday < 5) | ((loc.weekday == 6) & (loc.hour >= 18))
    keep &= ~((loc.hour == 17))                       # daily break
    keep &= ~((loc.weekday == 4) & (loc.hour >= 17))
    idx = idx[keep]
    drift = np.repeat(rng.normal(0, 0.15, len(idx) // 288 + 1), 288)[: len(idx)]
    c = 2900 + np.cumsum(rng.normal(0, 1.2, len(idx)) + drift)
    o = np.r_[c[0], c[:-1]]
    w = np.abs(rng.normal(0, 0.8, len(idx)))
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + w, "low": np.minimum(o, c) - w,
                         "close": c, "volume": 1.0}, index=idx)


@pytest.mark.parametrize("setup", SETUPS)
@pytest.mark.parametrize("bias", ["none", "htf"])
def test_no_lookahead(setup, bias, cfg, bars24):
    s = ScoutSetups(cfg.session, setup=setup, bias=bias)
    full = s.generate(bars24)
    for cut in (2000, 5111, 8000, len(bars24) - 3):
        part = s.generate(bars24.iloc[:cut])
        a = full.iloc[:cut]
        assert (part["signal"].values == a["signal"].values).all(), f"look-ahead in {setup}/{bias} at {cut}"
        np.testing.assert_allclose(part["stop"].values, a["stop"].values, equal_nan=True)
        np.testing.assert_allclose(part["target"].values, a["target"].values, equal_nan=True)


@pytest.mark.parametrize("setup", SETUPS)
def test_stops_and_targets_on_correct_side(setup, cfg, bars24):
    out = ScoutSetups(cfg.session, setup=setup).generate(bars24)
    c = bars24["close"]
    lg, sh = out.signal == 1, out.signal == -1
    assert (lg | sh).sum() > 0, f"{setup} never fired on 6 weeks of data"
    assert (out.stop[lg] < c[lg]).all() and (out.stop[sh] > c[sh]).all()
    t = out.target
    assert (t[lg].isna() | (t[lg] > c[lg])).all() and (t[sh].isna() | (t[sh] < c[sh])).all()


def test_htf_candles_only_used_after_they_close(bars24):
    h4 = htf_bars(bars24, "4H")
    ts = trend_states(h4, 2)
    al = align(bars24, ts, ["sh"])
    close_t = bars24.index + pd.Timedelta(minutes=5)
    # the value at each bar must come from a candle that was complete at that bar's close
    for i in (500, 3000, 7000):
        known = ts[ts["avail"] <= close_t[i]]
        exp = known["sh"].iloc[-1] if len(known) else np.nan
        assert (np.isnan(exp) and np.isnan(al["sh"].iloc[i])) or exp == al["sh"].iloc[i]


def test_4h_candles_start_at_1800_new_york(bars24):
    h4 = htf_bars(bars24, "4H")
    hrs = set(h4.index.tz_convert("America/New_York").hour)
    assert hrs <= {18, 22, 2, 6, 10, 14}


def test_bad_setup_rejected(cfg):
    with pytest.raises(ValueError):
        ScoutSetups(cfg.session, setup="nope")
