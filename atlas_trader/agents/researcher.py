"""Strategy researcher agent: keeps the scorecard of every idea and enforces the rule that nothing goes
on the live bot until it passes the pre-registered 16-year test.

Pass bar (fixed before running, same as research/library_16y_study.py): >= 200 trades, total R > 0 after
real costs, profit in BOTH halves (2010-2018 / 2019-2026) and in at least 4 of the 6 periods.
STRONG = also t >= 2.5.

New ideas are tested with `research/scout_setups_16y_study.py` (on the research copy of the server,
never the live bot). Results land in research/scout_setups_16y_results.csv and show up here.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

PASS_BAR = ("16 years of COMEX gold, real costs: >= 200 trades, total R > 0, profit in both halves "
            "(2010-18 / 2019-26) and in 4 of 6 periods. STRONG: also t >= 2.5.")

# Earlier verdicts, from the result docs (newest first). Source in `src`.
HISTORY = [
    {"idea": "donchian_trend_1h", "verdict": "PASS (weak)", "numbers": "+163.6R, all 4 halves positive",
     "src": "docs/RESULTS_LIVE_LINEUP_2026-12-11.md"},
    {"idea": "smc_ob (all hours)", "verdict": "FAIL", "numbers": "-503R over 16 yrs",
     "src": "exit study 2026-12-11"},
    {"idea": "28 exit tweaks (BE 1R, lock ladder, ATR trail, TP 2R/3R)", "verdict": "FAIL", "numbers": "0 of 28 passed",
     "src": "docs/RESULTS_EXIT_UPGRADE_2026-12-11.md"},
    {"idea": "session sweep, evening", "verdict": "WATCH", "numbers": "121 trades in 16 yrs (under 200)",
     "src": "exit study 2026-12-11"},
    {"idea": "break and retest (session, 08-11)", "verdict": "WATCH", "numbers": "positive but not a pass",
     "src": "exit study 2026-12-11"},
    {"idea": "order flow (gold tbbo)", "verdict": "FAIL", "numbers": "0 of 5", "src": "RESULTS_GC_ORDERFLOW_2026-11-22"},
    {"idea": "SMT / lead-lag / multi-market Donchian", "verdict": "FAIL", "numbers": "35 tests, only NQ overnight weak pass",
     "src": "RESULTS_MULTI_MARKET_2026-11-19"},
    {"idea": "momentum_rsi", "verdict": "FAIL", "numbers": "-210.5R over 16 yrs", "src": "library_16y_study"},
    {"idea": "Rick's daily Fib + 1m extreme RSI", "verdict": "FAIL", "numbers": "-98R", "src": "fib_bias_study"},
    {"idea": "All of Rick's pieces stacked", "verdict": "FAIL", "numbers": "-129R, 475 trades", "src": "fib_bias_study"},
    {"idea": "break and retest on 1m", "verdict": "FAIL", "numbers": "costs eat ~0.2R a trade", "src": "RESULTS_NEW_SETUPS"},
]

QUEUE = [   # pre-registered in research/scout_setups_16y_study.py, 2026-12-18
    {"idea": "break_retest (1H level, 5m retest)", "label": "break_retest"},
    {"idea": "change of character (5m)", "label": "choch"},
    {"idea": "3-day 4H trend break", "label": "trend3d_break"},
    {"idea": "RSI overbought / oversold reversal, TP 50% of the move", "label": "rsi_extreme"},
]


def read(results_csv: str | Path = "research/scout_setups_16y_results.csv", bot_cfg=None) -> dict:
    res = None
    p = Path(results_csv)
    if p.exists():
        try:
            res = pd.read_csv(p)
        except (OSError, ValueError):
            res = None
    queue = []
    for q in QUEUE:
        rows = [] if res is None else res[res["label"].str.startswith(q["label"])].to_dict("records")
        if not rows:
            queue.append({**q, "status": "waiting for the 16-year run", "results": []})
            continue
        passed = [r for r in rows if bool(r.get("PASS"))]
        queue.append({**q, "status": ("PASS" if passed else "FAIL"), "results": [
            {k: r.get(k) for k in ("label", "n", "win%", "expR", "totR", "t", "older_R", "newer_R",
                                   "pos_periods", "PASS", "STRONG")} for r in rows]})
    live = []
    if bot_cfg is not None:
        live = [{"id": s.id, "tf": s.timeframe} for s in bot_cfg.strategies]
    waiting = sum(1 for q in queue if q["status"].startswith("waiting"))
    passed = [q["idea"] for q in queue if q["status"] == "PASS"]
    head = (f"{len(passed)} new idea(s) passed: ask Rick before adding to the bot" if passed else
            f"{waiting} idea(s) waiting for the 16-year test" if waiting else "No new idea passed the 16-year test")
    return {"agent": "research", "status": "ok", "headline": head, "pass_bar": PASS_BAR, "queue": queue,
            "history": HISTORY, "live_lineup": live,
            "rule": "Nothing goes on the live bot until it passes, and Rick says yes."}
