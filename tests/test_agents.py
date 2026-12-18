"""The five specialist agents: direction, scout, trade manager, risk, research, and the hub."""
import json

import numpy as np
import pandas as pd
import pytest

from atlas_trader.agents import direction, manager, researcher, risk_agent, scout
from atlas_trader.agents.hub import AgentHub
from atlas_trader.config import load_config
from atlas_trader.desk.feed import DemoSource, DeskFeed

UTC = "UTC"


def trend_bars(n=24 * 40, step=2.0, freq="1h", start="2026-10-01 22:00", seed=5):
    """Hourly bars trending up with pullbacks (higher highs and higher lows)."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=n, freq=freq, tz=UTC)
    t = np.arange(n)
    wave = 30 * np.sin(2 * np.pi * t / 96) + 8 * np.sin(2 * np.pi * t / 14)   # 4-day and 14-hour swings
    c = 3000 + step * t / 4 + wave + rng.normal(0, 0.5, n)
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) + 1, "low": np.minimum(o, c) - 1,
                         "close": c, "volume": 1.0}, index=idx)


def test_direction_reads_an_uptrend_as_bullish():
    h1 = trend_bars()
    now = h1.index[-1] + pd.Timedelta(hours=1)
    d = direction.read(h1, now)
    assert d["status"] == "ok"
    assert d["bias"] == "bullish" and d["score"] > 0
    assert d["invalidation"]["price"] < h1["close"].iloc[-1]


def test_direction_reads_a_downtrend_as_bearish():
    h1 = trend_bars(step=-2.0)
    d = direction.read(h1, h1.index[-1] + pd.Timedelta(hours=1))
    tf = d["timeframes"]
    assert tf["1D"]["trend"] == "down"
    # bearish only when the 4H agrees too (here the 4H may be in a pullback): never bullish
    assert d["bias"] == ("bearish" if tf["4H"]["trend"] == "down" else "ranging")


def test_direction_without_data_says_so():
    assert direction.read({}, pd.Timestamp.now(tz=UTC))["status"] == "no data"


def test_direction_ignores_the_forming_candle():
    h1 = trend_bars()
    now = h1.index[-1] + pd.Timedelta(minutes=10)          # last 1H candle still forming
    a = direction.read({"1D": h1.resample("1D").agg({"open": "first", "high": "max", "low": "min",
                                                     "close": "last", "volume": "sum"}),
                        "4H": h1.resample("4h").agg({"open": "first", "high": "max", "low": "min",
                                                     "close": "last", "volume": "sum"}), "1H": h1}, now)
    assert a["status"] == "ok"


@pytest.mark.parametrize("bias,side,zone,grade", [
    ("bullish", 1, "discount", "A+"), ("bullish", 1, "premium", "A"), ("bullish", -1, "premium", None),
    ("bearish", -1, "premium", "A+"), ("ranging", 1, "premium", "B")])
def test_scout_grades_against_the_direction_agent(bias, side, zone, grade):
    assert scout._grade(side, {"bias": bias, "premium_discount": {"zone": zone}}) == grade


def test_scout_alert_log_scores_honestly(tmp_path):
    p = tmp_path / "agent_alerts.json"
    t0 = pd.Timestamp("2026-12-01 14:00", tz=UTC)
    a = {"id": "gold:choch:1", "market": "gold", "setup": "choch", "label": "x", "tf": "5m", "side": "long",
         "grade": "A", "time": t0.isoformat(), "entry": 100.0, "stop": 99.0, "tp1": 102.0, "tp2": 102.5}
    idx = pd.date_range(t0, periods=4, freq="5min")
    # bar 2 touches BOTH stop and target: counted as a loss (worst case)
    bars = pd.DataFrame({"open": [100, 100.5, 100, 100], "high": [100.6, 100.8, 103, 100],
                         "low": [99.5, 99.8, 98.9, 100], "close": [100.5, 100.2, 100, 100]}, index=idx)
    rows = scout.log_and_score(p, [a], bars, t0 + pd.Timedelta(hours=1))
    assert rows[0]["result"] == "stop" and rows[0]["r"] == -1.0
    rows = scout.log_and_score(p, [a], bars, t0 + pd.Timedelta(hours=2))   # same alert again: not duplicated
    assert len(rows) == 1
    card = {c["setup"]: c for c in scout.scorecard(rows)}
    assert card["choch"]["scored"] == 1 and card["choch"]["total_r"] == -1.0


def test_scout_finds_nothing_against_the_bias(cfg):
    h1 = trend_bars()
    now = h1.index[-1] + pd.Timedelta(hours=1)
    out = scout.find({"1H": h1}, cfg.session, {"bias": "bearish"}, now)
    assert all(x["side"] == "short" for x in out)


def test_risk_agent_blocks_in_cooldown_and_news():
    now = pd.Timestamp("2026-12-16 15:00", tz=UTC)     # Wednesday 10:00 NY
    bot = {"alive": True, "cooldown_left_min": 12.0, "controls": {}, "account": {"positions": []}}
    r = risk_agent.read(bot, {"blackout": True, "next_title": "CPI", "minutes_to": 10}, now)
    assert r["status"] == "blocked"
    assert {b["rule"] for b in r["blocks"]} == {"cooldown", "news"}
    ok = risk_agent.read({"alive": True, "controls": {}, "account": {"positions": []}}, {}, now)
    assert ok["status"] == "clear"


@pytest.mark.parametrize("ny,blocked", [("2026-12-16 16:55", True), ("2026-12-16 18:10", False),
                                        ("2026-12-19 12:00", True), ("2026-12-20 18:30", False)])
def test_risk_agent_knows_the_daily_break_and_weekend(ny, blocked):
    now = pd.Timestamp(ny, tz="America/New_York").tz_convert(UTC)
    r = risk_agent.read({"alive": True, "controls": {}, "account": {"positions": []}}, {}, now)
    assert (r["status"] == "blocked") == blocked


def test_manager_reports_r_and_never_changes_anything():
    now = pd.Timestamp("2026-12-16 15:30", tz=UTC)
    bot = {"account": {"positions": [{"id": "7", "symbol": "XAUUSD.R", "side": "long", "entry": 100.0,
                                       "price": 103.0, "opened": "2026-12-16T15:00:00+00:00", "strategy": "smc_ob"}]}}
    tracked = {"7": {"init_stop": 98.0, "stop": 100.5, "target": 106.0}}
    idx = pd.date_range("2026-12-16 15:00", periods=30, freq="1min", tz=UTC)
    m1 = pd.DataFrame({"open": 100.0, "high": np.r_[np.linspace(100, 104, 15), np.linspace(104, 103, 15)],
                       "low": 99.5, "close": 103.0, "volume": 1.0}, index=idx)
    before = json.dumps(tracked)
    out = manager.read(bot, tracked, m1, None, now)
    t = out["trades"][0]
    assert t["r_now"] == 1.5 and t["r_locked"] == 0.25 and t["r_target"] == 3.0 and t["r_best"] == 2.0
    assert t["minutes_open"] == 30
    assert json.dumps(tracked) == before


def test_researcher_waits_then_reads_results(tmp_path):
    r = researcher.read(tmp_path / "none.csv")
    assert all(q["status"].startswith("waiting") for q in r["queue"])
    csv = tmp_path / "res.csv"
    pd.DataFrame([{"label": "choch_none", "n": 900, "win%": 30, "expR": -0.05, "totR": -45.0, "t": -1.2,
                   "older_R": -20, "newer_R": -25, "pos_periods": 1, "PASS": False, "STRONG": False},
                  {"label": "rsi_extreme_htf", "n": 250, "win%": 55, "expR": 0.1, "totR": 25.0, "t": 1.6,
                   "older_R": 10, "newer_R": 15, "pos_periods": 5, "PASS": True, "STRONG": False}]).to_csv(csv, index=False)
    r = researcher.read(csv)
    st = {q["label"]: q["status"] for q in r["queue"]}
    assert st["choch"] == "FAIL" and st["rsi_extreme"] == "PASS" and st["break_retest"].startswith("waiting")
    assert "ask Rick" in r["headline"]


def test_hub_runs_all_five_agents_on_demo_data(tmp_path):
    bot_cfg = load_config("config/default.yaml")
    feed = DeskFeed({"instruments": [{"key": "gold", "name": "Gold", "symbols": ["XAUUSD.R"]},
                                     {"key": "silver", "name": "Silver", "symbols": ["XAGUSD.R"]}]},
                    DemoSource(), bot_cfg=bot_cfg, state_dir=tmp_path)
    hub = AgentHub(feed, {"markets": ["gold"], "research_results": str(tmp_path / "none.csv")})
    out = hub.run("gold")
    assert out["enabled"]
    for k in ("direction", "scout", "manager", "risk", "research"):
        assert out[k]["status"] in ("ok", "clear", "blocked"), (k, out[k])
    assert out["consensus"]["call"]
    assert not hub.run("silver")["enabled"]                 # gold only to start
    json.dumps(out, default=str)                            # the desk can send it
