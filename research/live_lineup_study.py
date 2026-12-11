"""Pre-registered 2026-12-11 (month review, Rick chose "test Asia cut + reversal_trail off").

Live evidence (broker fills, Nov 17 - Dec 10): Asia entries (18:00-02:00 NY) -1.8R over 16 trades,
every other session positive; reversal_trail_1m -0.04R/trade. Before anything changes live, test:

Q1  Asia cut for reversal_trail_1m and donchian_trend_1h.
    PASS (fixed before running) for a model: its Asia-entry trades lose (total R < 0) in BOTH halves
    of every data set tested, AND dropping them raises that model's total R in both halves.
Q2  reversal_trail_1m off. The bot holds ONE main-slot trade, so reversal trades can block smc_ob.
    The live main-slot lineup (all hours, config order) is replayed on one timeline with and without it.
    PASS: the lineup without reversal has MORE total R than the live lineup in BOTH halves.
    Also reported: the lineup with reversal kept but its Asia entries removed.

Data: GatesFX XAUUSD.R 5m 2023-03 -> 2026-11 (3.7 yrs) and 1m 2025-10 -> 2026-11 (13 months, the only
1m data, so Q2 runs on those 13 months), halves A/B at the 5m date midpoint as portfolio_study.py.
Donchian also on 16 yrs of COMEX GC from research/library_16y_trades.csv (halves 2010-18 / 2019-26).
Costs: real spread + slippage + $7/lot; exits replayed as live (research/exit_options_study.replay).
Not modelled: news blackouts, the 30-min cooldown, 1m trailing outside 08-11 (same as earlier studies).

Run in /opt/atlas-research (sequential: 1 CPU / 1 GB box):
  PYTHONPATH=.:research nice -n 19 python research/live_lineup_study.py data/raw/XAUUSD.R_5m.csv data/raw/XAUUSD.R_1m.csv
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

from atlas_trader.backtest import run_backtest
from atlas_trader.data import load_csv, resample
from atlas_trader.strategies import build_strategy
from exit_options_study import replay, research_cfg

ALL = "00:00-23:59"
NY = "America/New_York"
LINEUP = {  # name: (model, timeframe, data, params, exit) -- live settings, config order = priority
    "smc_ob": ("smc_ob", "5m", "5m", {"sweep_bars": 24, "reward_risk": 0.0, "hours": ALL}, "base"),
    "reversal_1m": ("reversal_trail", "1m", "1m",
                    {"move_atr": 5.0, "rsi_level": 25, "target": "half_move", "spike_atr": 0.0, "hours": ALL},
                    "half0.5_be"),
    "break_retest": ("session_sweep", "5m", "5m",
                     {"mode": "retest", "bias": "4h", "ref_session": "18:00-24:00,00:00-08:00", "hours": ALL,
                      "wick_frac": 0.4}, "base"),
    "sweep_evening": ("session_sweep", "15m", "5m",
                      {"ref_session": "08:00-17:00", "bias": "4h", "confirm": "choch", "hours": ALL}, "half1.0_be"),
}
DONCHIAN = ("donchian_trend", "1H", "5m", {"entry_bars": 55, "exit_bars": 20}, "base")
VARIANTS = {
    "live": ["smc_ob", "reversal_1m", "break_retest", "sweep_evening"],
    "no_reversal": ["smc_ob", "break_retest", "sweep_evening"],
    "reversal_no_asia": ["smc_ob", "reversal_1m", "break_retest", "sweep_evening"],
}


def is_asia(ts: pd.Series) -> pd.Series:
    h = pd.to_datetime(ts, utc=True).dt.tz_convert(NY).dt.hour
    return (h >= 18) | (h < 2)


def trades(df, spec) -> pd.DataFrame:
    model, tf, _, params, ex = spec
    cfg, inst = research_cfg()
    t = run_backtest(df, build_strategy(model, cfg.session, params), inst, cfg).trades
    if not len(t):
        return pd.DataFrame(columns=["entry_time", "exit_time", "r"])
    r = [replay(df, tr, inst, ex) for tr in t.itertuples()]
    return pd.DataFrame({"entry_time": t["entry_time"].to_numpy(), "exit_time": t["exit_time"].to_numpy(), "r": r})


def one_slot(lists: dict, order: list) -> pd.DataFrame:
    rows = []
    for prio, name in enumerate(order):
        d = lists[name].copy()
        d["strategy"], d["prio"] = name, prio
        rows.append(d)
    allt = pd.concat(rows).sort_values(["entry_time", "prio"])
    taken, busy = [], None
    for tr in allt.itertuples():
        if busy is not None and tr.entry_time < busy:
            continue
        taken.append(tr)
        busy = tr.exit_time
    return pd.DataFrame(taken)


def asia_split(label, t) -> list[dict]:
    a = is_asia(t.entry_time)
    out = []
    for name, s in (("asia", t[a]), ("rest", t[~a]), ("all", t)):
        out.append({"label": label, "subset": name, "n": len(s), "totR": round(float(s.r.sum()), 1),
                    "avgR": round(float(s.r.mean()), 3) if len(s) else 0.0})
    return out


def main(path5, path1):
    pd.set_option("display.width", 200)
    b5 = load_csv(path5)
    mid = b5.index[0] + (b5.index[-1] - b5.index[0]) / 2
    b1 = load_csv(path1)
    halves = {"A": (b5[b5.index < mid], b1[b1.index < mid]), "B": (b5[b5.index >= mid], b1[b1.index >= mid])}
    print(f"5m {b5.index[0]} -> {b5.index[-1]}, 1m {b1.index[0]} -> {b1.index[-1]}, split {mid}", flush=True)
    split_rows, lists = [], {"A": {}, "B": {}}
    for part, (d5, d1) in halves.items():
        for name, spec in list(LINEUP.items()) + [("donchian_1h", DONCHIAN)]:
            src = d5 if spec[2] == "5m" else d1
            if not len(src):
                lists[part][name] = pd.DataFrame(columns=["entry_time", "exit_time", "r"])
                continue
            df = src if spec[1] == spec[2] else resample(src, spec[1])
            t = trades(df, spec)
            lists[part][name] = t
            split_rows += [{**r, "half": part} for r in asia_split(name, t)]
            print(f"done {name} {part}: {len(t)} trades", flush=True)
    # Q1 on 16 yrs COMEX for donchian
    lib = "research/library_16y_trades.csv"
    if os.path.exists(lib):
        T = pd.read_csv(lib)
        T = T[(T.label == "donchian_trend_1h") & T.r.notna()].copy()
        T["entry_time"] = pd.to_datetime(T.entry_time, utc=True)
        for part, s in (("2010-18", T[T.entry_time.dt.year <= 2018]), ("2019-26", T[T.entry_time.dt.year >= 2019])):
            split_rows += [{**r, "half": part} for r in asia_split("donchian_1h_GC16y", s)]
    S = pd.DataFrame(split_rows)
    S.to_csv("research/live_lineup_asia_split.csv", index=False)
    print("\nQ1 Asia split (standalone trades, R after costs)")
    print(S.pivot_table(index=["label", "subset"], columns="half", values=["n", "totR"]).to_string())
    # Q2 one-slot replay of the main-slot lineup, on the 1m period only (halves at ITS midpoint)
    mid1 = b1.index[0] + (b1.index[-1] - b1.index[0]) / 2
    rows = []
    for v, order in VARIANTS.items():
        L = {}
        for k in order:
            x = pd.concat([lists["A"][k], lists["B"][k]])
            x["entry_time"] = pd.to_datetime(x.entry_time, utc=True)
            x["exit_time"] = pd.to_datetime(x.exit_time, utc=True)
            x = x[(x.entry_time >= b1.index[0]) & (x.entry_time <= b1.index[-1])]
            if v == "reversal_no_asia" and k == "reversal_1m":
                x = x[~is_asia(x.entry_time)]
            L[k] = x
        for part in ("A", "B"):
            Lp = {k: (x[x.entry_time < mid1] if part == "A" else x[x.entry_time >= mid1]) for k, x in L.items()}
            t = one_slot(Lp, order)
            for name in order + ["TOTAL"]:
                s = t[t.strategy == name] if name != "TOTAL" and len(t) else t
                rows.append({"variant": v, "half": part, "strategy": name, "n": len(s),
                             "totR": round(float(s.r.sum()), 1) if len(s) else 0.0})
    Q = pd.DataFrame(rows)
    Q.to_csv("research/live_lineup_slot_results.csv", index=False)
    print(f"\nQ2 one-slot lineup, 1m period {b1.index[0]} -> {b1.index[-1]}, halves at {mid1}")
    print(Q.pivot_table(index=["variant", "strategy"], columns="half", values=["n", "totR"]).to_string())


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/raw/XAUUSD.R_5m.csv",
         sys.argv[2] if len(sys.argv) > 2 else "data/raw/XAUUSD.R_1m.csv")
