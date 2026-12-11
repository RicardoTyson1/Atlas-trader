"""Research-only exit options in the backtester (cfg.exits): breakeven, lock ladder, ATR trail, tp cap."""
import copy

import numpy as np
import pytest

from atlas_trader.backtest import extra_stop, run_backtest
from test_backtest import OneShot, bars, zero_cost


def test_extra_stop_off_by_default():
    assert extra_stop(1, 100, 90, 90, 130, 125, 2.0, {}) is None


def test_breakeven_after_1r():
    assert extra_stop(1, 100, 90, 90, 109, 105, np.nan, {"be_at_r": 1.0}) is None
    assert extra_stop(1, 100, 90, 90, 110, 105, np.nan, {"be_at_r": 1.0}) == 100
    assert extra_stop(-1, 100, 110, 110, 90, 95, np.nan, {"be_at_r": 1.0}) == 100


def test_lock_ladder():
    ex = {"lock_start_r": 1.5, "lock_gap_r": 1.0, "lock_step_r": 1.0}
    assert extra_stop(1, 100, 90, 90, 114, 113, np.nan, ex) is None          # 1.4R: nothing
    assert extra_stop(1, 100, 90, 90, 115, 113, np.nan, ex) == pytest.approx(105)   # 1.5R -> +0.5R
    assert extra_stop(1, 100, 90, 90, 126, 120, np.nan, ex) == pytest.approx(115)   # 2.6R -> +1.5R
    assert extra_stop(1, 100, 90, 116, 126, 120, np.nan, ex) is None          # never loosens


def test_atr_trail_and_stays_behind_price():
    ex = {"atr_trail_mult": 3.0, "atr_trail_start_r": 1.0}
    assert extra_stop(1, 100, 90, 90, 120, 118, 2.0, ex) == pytest.approx(114)
    assert extra_stop(1, 100, 90, 90, 120, 113, 2.0, ex) is None             # would be above the close
    assert extra_stop(-1, 100, 110, 110, 80, 82, 2.0, ex) == pytest.approx(86)


def test_engine_breakeven_then_stopped_at_entry(cfg):
    cfg = copy.deepcopy(cfg)
    cfg.exits = {"be_at_r": 1.0}
    inst = zero_cost(cfg)
    df = bars([(100, 100, 100, 100), (100, 100, 100, 100), (100, 111, 100, 108),
               (108, 108, 95, 96), (96, 96, 96, 96)])
    t = run_backtest(df, OneShot(cfg.session, at=0, stop=90, target=200), inst, cfg).trades.iloc[0]
    assert t.reason == "stop" and t.exit == 100 and t.r == pytest.approx(0.0)
    cfg.exits = {}
    t = run_backtest(df, OneShot(cfg.session, at=0, stop=90, target=200), inst, cfg).trades.iloc[0]
    assert t.exit != 100                                                       # off: no breakeven


def test_engine_tp_cap(cfg):
    cfg = copy.deepcopy(cfg)
    cfg.exits = {"tp_r": 2.0}
    inst = zero_cost(cfg)
    df = bars([(100, 100, 100, 100), (100, 100, 100, 100), (100, 121, 100, 120), (120, 120, 120, 120)])
    t = run_backtest(df, OneShot(cfg.session, at=0, stop=90, target=500), inst, cfg).trades.iloc[0]
    assert t.reason == "target" and t.exit == 120 and t.r == pytest.approx(2.0)
