"""Trade journal and weekly keep/drop review."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from atlas_trader.brokers.sim import SimBroker
from atlas_trader.data import synthetic_intraday
from atlas_trader.journal import MIN_TRADES, append, load, session_of, weekly_report
from atlas_trader.notify import MemoryNotifier
from atlas_trader.runner import Runner

NY = ZoneInfo("America/New_York")


def test_sessions():
    assert session_of(datetime(2026, 11, 5, 9, 0, tzinfo=NY)) == "NY morning 08-11"
    assert session_of(datetime(2026, 11, 5, 20, 0, tzinfo=NY)) == "Asia 18-02"
    assert session_of(datetime(2026, 11, 5, 1, 0, tzinfo=NY)) == "Asia 18-02"
    assert session_of(datetime(2026, 11, 5, 3, 0, tzinfo=NY)) == "London 02-08"


def test_weekly_report_verdicts(tmp_path):
    f = tmp_path / "journal.csv"
    for i in range(MIN_TRADES):
        append(f, {"close_time": "2026-11-05T10:00:00-05:00", "strategy": "momentum_rsi", "symbol": "XAUUSD.R",
                   "side": 1, "entry_time": "2026-11-05T09:00:00-05:00", "pnl": 100 if i % 2 else -40,
                   "risk_usd": 50, "r": 2.0 if i % 2 else -0.8})
        append(f, {"close_time": "2026-11-05T21:00:00-05:00", "strategy": "reversal_trail", "symbol": "XAUUSD.R",
                   "side": -1, "entry_time": "2026-11-05T20:00:00-05:00", "pnl": -10, "risk_usd": 10, "r": -1.0})
    assert len(load(f)) == 2 * MIN_TRADES
    txt = weekly_report(f, datetime(2026, 11, 6, 17, 10, tzinfo=NY))
    assert "- momentum_rsi:" in txt and "- reversal_trail:" in txt
    assert txt.index("KEEP") > txt.index("- momentum_rsi:") and "DROP?" in txt
    assert "Asia" not in txt                       # verdicts per strategy only


def test_runner_journals_closed_trades_and_sends_weekly_review(cfg):
    cfg.strategies = []
    base = synthetic_intraday(days=3, seed=11)
    broker = SimBroker({"NAS100": base}, cfg.starting_balance, {"NAS100": 1.0})
    runner = Runner(cfg, broker, MemoryNotifier())
    runner.clock = lambda: broker.now
    t = base.index[0] + pd.Timedelta(minutes=60)
    broker.set_time(t)
    _, ask = broker.quote("NAS100")
    assert runner.submit_external("NAS100", 1, ask - 20) == "entered"
    pid = next(iter(runner.tracked))
    broker.close_position(pid)
    runner.step(t + pd.Timedelta(minutes=1))
    rows = load(runner.state_dir / "journal.csv")
    assert len(rows) == 1 and rows[0]["strategy"] == "tradingview" and rows[0]["r"] != ""
    fri = pd.Timestamp("2026-11-06 17:10", tz="America/New_York")
    runner._weekly_review(fri)
    runner._weekly_review(fri)                     # only once per Friday
    sent = [m for m in runner.notify.messages if "WEEKLY REVIEW" in m]
    assert len(sent) == 1


def test_overlapping_trades_each_get_their_own_pnl(cfg):
    """2026-12-11 review: a donchian trade (own slot) that lost was journaled as a win because an
    smc_ob win closed while it was open. Each trade must get its own broker-filled P/L."""
    cfg.strategies = []
    base = synthetic_intraday(days=3, seed=11)
    broker = SimBroker({"NAS100": base}, cfg.starting_balance, {"NAS100": 1.0}, multi=True)
    runner = Runner(cfg, broker, MemoryNotifier())
    runner.clock = lambda: broker.now
    t = base.index[0] + pd.Timedelta(minutes=60)
    broker.set_time(t)
    px = broker._mark("NAS100")
    long_id = broker.market_bracket("NAS100", 1, 1.0, px - 5000, px + 5000)     # the multi-day trade
    short_id = broker.market_bracket("NAS100", -1, 1.0, px + 5000, px - 5000)   # the quick trade
    for pid, strat in ((long_id, "donchian_trend_1h"), (short_id, "smc_ob")):
        runner.tracked[pid] = {"symbol": "NAS100", "bot": True, "bal_before": broker.balance,
                               "entry_time": str(t), "strategy": strat, "side": 1, "init_stop": px - 50,
                               "stop": px - 50, "risk_usd": 50.0, "signal_price": px}
    t2 = t + pd.Timedelta(minutes=30)
    broker.set_time(t2)
    move = broker._mark("NAS100") - px
    broker.close_position(short_id)
    runner.step(t2)
    t3 = t2 + pd.Timedelta(minutes=30)
    broker.set_time(t3)
    move2 = broker._mark("NAS100") - px
    broker.close_position(long_id)
    runner.step(t3)
    rows = {r["strategy"]: r for r in load(runner.state_dir / "journal.csv")}
    fee = 2 * cfg.instrument("NAS100").commission_per_lot
    assert abs(float(rows["smc_ob"]["pnl"]) - (-move - fee)) < 0.01
    assert abs(float(rows["donchian_trend_1h"]["pnl"]) - (move2 - fee)) < 0.01   # not mixed with smc_ob
    fills = load(runner.state_dir / "fills.csv")
    assert {f["source"] for f in fills} == {"fills"} and fills[0]["signal_price"] != ""


def test_balance_fallback_when_broker_has_no_fills(cfg):
    cfg.strategies = []
    base = synthetic_intraday(days=3, seed=11)
    broker = SimBroker({"NAS100": base}, cfg.starting_balance, {"NAS100": 1.0})
    broker.closed_trade = lambda pid: None                    # e.g. order history not updated yet
    runner = Runner(cfg, broker, MemoryNotifier())
    runner.clock = lambda: broker.now
    t = base.index[0] + pd.Timedelta(minutes=60)
    broker.set_time(t)
    _, ask = broker.quote("NAS100")
    assert runner.submit_external("NAS100", 1, ask - 20) == "entered"
    pid = next(iter(runner.tracked))
    bal0 = runner.tracked[pid]["bal_before"]
    broker.close_position(pid)
    runner.step(t + pd.Timedelta(minutes=1))
    row = load(runner.state_dir / "journal.csv")[0]
    assert abs(float(row["pnl"]) - (broker.balance - bal0)) < 0.01
    assert load(runner.state_dir / "fills.csv")[0]["source"] == "balance"
