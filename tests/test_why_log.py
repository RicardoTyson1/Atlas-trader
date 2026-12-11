"""Desk 'Why' log + fills panel: decisions.csv written on every entry attempt, desk reads the tails."""
from atlas_trader.journal import append_decision, append_fill, tail


def test_tail_reads_last_rows(tmp_path):
    p = tmp_path / "decisions.csv"
    for i in range(500):
        append_decision(p, {"time": str(i), "strategy": "smc_ob", "result": "skipped", "reason": f"r{i}"})
    rows = tail(p, 3)
    assert [r["time"] for r in rows] == ["497", "498", "499"]
    assert tail(tmp_path / "nope.csv", 3) == []
    assert [r["time"] for r in tail(p, 1000)][:2] == ["0", "1"]


def test_desk_fills_slippage_and_exit_kind(tmp_path):
    from atlas_trader.desk.feed import DeskFeed
    append_fill(tmp_path / "fills.csv", {"close_time": "2026-12-11T10:00:00-05:00", "strategy": "smc_ob",
                                         "symbol": "XAUUSD.R", "side": 1, "qty": 1, "signal_price": 2000.0,
                                         "fill_entry": 2000.5, "init_stop": 1990.5, "last_stop": 2010.0,
                                         "fill_exit": 2010.0, "pnl": 95, "source": "fills"})
    f = DeskFeed.fills(type("X", (), {"state_dir": tmp_path})())
    assert f[0]["slip_pts"] == -0.5 and f[0]["slip_r"] == -0.05
    assert f[0]["r"] == 0.95 and f[0]["exit_kind"] == "trailed stop"



def test_runner_logs_every_entry_decision(cfg):
    from test_runner import _guard_setup
    cfg.strategies = []
    cfg.risk.min_target_r = 1.0
    base, broker, runner, t = _guard_setup(cfg)
    bid, ask = broker.quote("NAS100")
    local, eq = t.tz_convert("America/New_York"), broker.account().equity
    runner._try_enter("NAS100", 1, ask - 18.0, ask + 2.78, None, local, eq, 0, "smc_ob")
    runner._try_enter("NAS100", 1, ask - 10.0, ask + 20.0, None, local, eq, 0, "smc_ob")
    rows = tail(runner.state_dir / "decisions.csv", 10)
    assert [r["result"] for r in rows] == ["skipped", "entered"]
    assert rows[0]["reason"].startswith("target pays only") and rows[0]["strategy"] == "smc_ob"
    assert rows[1]["side"] == "long" and rows[1]["reason"] == ""
