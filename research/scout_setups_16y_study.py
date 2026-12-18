"""The Setup scout's four setups on 16 years of COMEX gold, PRE-REGISTERED 2026-12-18 (before any run).

Ideas from Rick (2026-12-18): break and retest, change of character, a break of a trend that has run
about 3 days, RSI overbought / oversold. Exact rules: atlas_trader/strategies/scout_setups.py.
Each setup runs twice: `bias none` (both sides) and `bias htf` (only with the Market direction agent's
call: daily AND 4H structure agree). 8 configs, all with default parameters. No tuning after the run:
a setup that fails is reported as failed.

Data: data/raw/GC_5m.csv (Databento, roll-adjusted, as library_16y_study.py). Costs: real spread +
slippage + $7/lot, in R. Engine exits only (stop / target).
PASS (fixed now, same bar as library_16y_study.py): >= 200 trades, total R > 0, profit in BOTH halves
(2010-2018 / 2019-2026) and in at least 4 of the 6 periods. STRONG: also t >= 2.5.
A pass makes a setup a CANDIDATE for the demo bot; it still needs Rick's yes before it trades.

Run in /opt/atlas-research (never the live bot's folder), one config per process (1 GB server):
  until PYTHONPATH=.:research nice -n 19 python research/scout_setups_16y_study.py --one; [ $? -eq 3 ]; do :; done
  PYTHONPATH=.:research python research/scout_setups_16y_study.py --report
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

from atlas_trader.backtest import run_backtest
from atlas_trader.data import load_csv
from atlas_trader.strategies.scout_setups import SETUPS, ScoutSetups
from exit_options_study import research_cfg

CONFIGS = [(f"{s}_{b}", s, b) for s in SETUPS for b in ("none", "htf")]
PERIODS = [("2010-2012", 2010, 2012), ("2013-2015", 2013, 2015), ("2016-2018", 2016, 2018),
           ("2019-2021", 2019, 2021), ("2022-2024", 2022, 2024), ("2025-2026", 2025, 2026)]
DATA = "data/raw/GC_5m.csv"
OUT = "research/scout_setups_16y_trades.csv"
STARTED = "research/scout_setups_16y_started.txt"
RESULTS = "research/scout_setups_16y_results.csv"


def main(one: bool = False) -> int:
    done = set(pd.read_csv(OUT, usecols=["label"])["label"]) if os.path.exists(OUT) else set()
    started = set(open(STARTED).read().split()) if os.path.exists(STARTED) else set()
    todo = [c for c in CONFIGS if c[0] not in done]
    for label in [c[0] for c in todo if c[0] in started]:
        print(f"{label}: CRASHED earlier (out of memory?) - skipped", flush=True)
        pd.DataFrame({"label": [label], "entry_time": [pd.NaT], "r": [np.nan]}).to_csv(
            OUT, mode="a", header=not os.path.exists(OUT), index=False)
    todo = [c for c in todo if c[0] not in started]
    if not todo:
        return 3
    if one:
        todo = todo[:1]
    gc = load_csv(DATA)
    for label, setup, bias in todo:
        with open(STARTED, "a") as fh:
            fh.write(label + "\n")
        cfg, inst = research_cfg()
        try:
            t = run_backtest(gc, ScoutSetups(cfg.session, setup=setup, bias=bias), inst, cfg).trades
        except Exception as e:  # noqa: BLE001
            print(f"{label}: FAILED {e!r}", flush=True)
            continue
        if len(t):
            risk = (t["entry"] - t["init_stop"]).abs()
            r = t["r"] - 2 * inst.commission_per_lot / (risk * inst.value_per_point)
            out = pd.DataFrame({"label": label, "entry_time": t["entry_time"], "r": r.round(4)})
        else:
            out = pd.DataFrame({"label": [label], "entry_time": [pd.NaT], "r": [np.nan]})
        out.to_csv(OUT, mode="a", header=not os.path.exists(OUT), index=False)
        print(f"done {label}: {len(t)} trades, total {float(out['r'].sum()):.1f}R", flush=True)
    return 0


def evaluate(T: pd.DataFrame) -> pd.DataFrame:
    """Score every config against the pre-registered bar. T: label, entry_time, r (net of costs)."""
    T = T.dropna(subset=["r"]).copy()
    et = pd.to_datetime(T["entry_time"], utc=True).dt.tz_convert("America/New_York")
    T["year"] = et.dt.year
    T["period"] = pd.cut(T.year, [2009, 2012, 2015, 2018, 2021, 2024, 2026], labels=[p[0] for p in PERIODS])
    rows = []
    for label, x in T.groupby("label"):
        per = x.groupby("period", observed=False).r.sum()
        old, new = x[x.year <= 2018].r, x[x.year >= 2019].r
        sd = x.r.std()
        row = {"label": label, "n": len(x), "win%": round(100 * (x.r > 0).mean(), 1),
               "expR": round(x.r.mean(), 3), "totR": round(x.r.sum(), 1),
               "t": round(x.r.mean() / (sd / np.sqrt(len(x))), 2) if len(x) > 2 and sd > 0 else 0.0,
               "older_R": round(old.sum(), 1), "newer_R": round(new.sum(), 1),
               "pos_periods": int((per > 0).sum())}
        row.update({p: round(float(per.get(p, 0.0)), 1) for p, _, _ in PERIODS})
        row["PASS"] = bool(row["n"] >= 200 and row["totR"] > 0 and row["older_R"] > 0 and row["newer_R"] > 0
                           and row["pos_periods"] >= 4)
        row["STRONG"] = bool(row["PASS"] and row["t"] >= 2.5)
        rows.append(row)
    return pd.DataFrame(rows).sort_values(["PASS", "totR"], ascending=[False, False])


def report():
    R = evaluate(pd.read_csv(OUT))
    R.to_csv(RESULTS, index=False)
    pd.set_option("display.width", 250)
    print(R.to_string(index=False))


if __name__ == "__main__":
    if "--report" in sys.argv:
        report()
    else:
        sys.exit(main(one="--one" in sys.argv))
