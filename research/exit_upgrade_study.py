"""Exit upgrade study, pre-registered 2026-12-11 (Rick: "TP set very far away... don't see trailing to lock
in profits, great gains end up smaller profits"; asked for a very rigorous test; SL looks good, keep it).

Question: can the live setups bank more of their big moves (breakeven, profit lock, ATR trail, fixed TP,
partial) WITHOUT losing total R or adding drawdown? The entries and the initial stop are NOT changed.

Setups (live settings, all hours): smc_ob 5m, session_break_retest 5m, session_sweep_evening 15m
(live partial: half off at +1R + breakeven, kept in every variant), donchian_trend_1h (20-bar channel exit).
Exit variants (all run in the real engine on the setup's own candles, decided at bar close, live next bar):
  base       live exits (candle trailing from +1R after pullback+strong candle; donchian channel)
  be1        + stop to breakeven once price has reached +1R
  lock1.5    + profit lock ladder: at +1.5R lock +0.5R, at +2.5R lock +1.5R, ... (one more R per R)
  atr3       + ATR trail: once +1R, stop = best price - 3 x ATR(14)
  lock+atr3  lock1.5 and atr3 together (tighter of the two)
  tp2 / tp3  fixed take-profit at 2R / 3R (trailing still runs underneath)
  half2      half off at +2R, the rest keeps the live exit (post-hoc replay, as exit_options_study;
             not for sweep_evening, which already takes half at +1R)
Data (two independent sets, each split in two halves):
  G  GatesFX XAUUSD.R 5m 2023-03 -> 2026-11 (the broker the bot trades), halves at the date midpoint
  C  COMEX GC 5m 2010-06 -> 2026-11 (Databento, roll-adjusted), halves 2010-2018 / 2019-2026
Costs: real spread + slippage on every fill + $7/lot per side, in R. Not modelled: news blackouts, cooldown.

PASS (fixed before running), per setup and variant:
  total R >= base total R in ALL FOUR halves (G-A, G-B, C-A, C-B), more total R than base overall, AND
  max drawdown in R no more than 10% worse than base on G and on C.
STRONG: PASS and total R over G+C at least 10% above base.
The recommended exit per setup = the PASS variant with the most total R over G+C; none -> keep base.
Also reported (no pass bar): give-back = best open profit (MFE) vs banked R for base trades that reached +1.5R.

Run in /opt/atlas-research, one job per process (1 GB box), resumable:
  until PYTHONPATH=.:research nice -n 19 python research/exit_upgrade_study.py --one; [ $? -eq 3 ]; do :; done
  PYTHONPATH=.:research python research/exit_upgrade_study.py --report
"""
from __future__ import annotations

import copy
import gc
import os
import sys

import numpy as np
import pandas as pd

from atlas_trader.backtest import run_backtest
from atlas_trader.data import load_csv, resample
from atlas_trader.strategies import build_strategy
from exit_options_study import replay, research_cfg

ALL = "00:00-23:59"
SETUPS = {  # label: (model, timeframe, params, live partial replay mode or None)
    "smc_ob": ("smc_ob", "5m", {"sweep_bars": 24, "reward_risk": 0.0, "hours": ALL}, None),
    "break_retest": ("session_sweep", "5m", {"mode": "retest", "bias": "4h", "ref_session": "18:00-24:00,00:00-08:00",
                                             "hours": ALL, "wick_frac": 0.4}, None),
    "sweep_evening": ("session_sweep", "15m", {"ref_session": "08:00-17:00", "bias": "4h", "confirm": "choch",
                                               "hours": ALL}, "half1.0_be"),
    "donchian_1h": ("donchian_trend", "1H", {"entry_bars": 55, "exit_bars": 20}, None),
}
LOCK = {"lock_start_r": 1.5, "lock_gap_r": 1.0, "lock_step_r": 1.0}
ATR3 = {"atr_trail_mult": 3.0, "atr_trail_start_r": 1.0}
EXITS = {"base": {}, "be1": {"be_at_r": 1.0}, "lock1.5": LOCK, "atr3": ATR3, "lock+atr3": {**LOCK, **ATR3},
         "tp2": {"tp_r": 2.0}, "tp3": {"tp_r": 3.0}, "half2": "replay"}
DATA = {"G": "data/raw/XAUUSD.R_5m.csv", "C": "data/raw/GC_5m.csv"}
OUT = "research/exit_upgrade_trades.csv"
STARTED = "research/exit_upgrade_started.txt"


class Cached:
    def __init__(self, sigs):
        self.sigs = sigs

    def generate(self, df):
        return self.sigs


def half_of(ds: str, ts: pd.Series, mid) -> np.ndarray:
    if ds == "C":
        return np.where(pd.to_datetime(ts, utc=True).dt.year <= 2018, "A", "B")
    return np.where(pd.to_datetime(ts, utc=True) < mid, "A", "B")


def mfe_r(df, t) -> float:
    i0, j = df.index.get_loc(t.entry_time), df.index.get_loc(t.exit_time)
    risk = abs(t.entry - t.init_stop)
    seg = df["high"].iloc[i0:j + 1].max() if t.side == 1 else df["low"].iloc[i0:j + 1].min()
    return float(t.side * (seg - t.entry) / risk) if risk else 0.0


def run_job(label: str, ds: str, part: str = "") -> pd.DataFrame:
    """part "" = whole file; "A"/"B" = only that half of the COMEX file (memory: 1 GB box). Half B loads
    3 months before 2019 so indicators are warm, and keeps only trades entered from 2019 on."""
    model, tf, params, partial = SETUPS[label]
    base = load_csv(DATA[ds])
    mid = base.index[0] + (base.index[-1] - base.index[0]) / 2
    cut = pd.Timestamp("2019-01-01", tz="UTC")
    if part == "A":
        base = base[base.index < cut]
    elif part == "B":
        base = base[base.index >= cut - pd.Timedelta(days=92)]
    df = base if tf == "5m" else resample(base, tf)
    del base
    cfg, inst = research_cfg()
    sigs = build_strategy(model, cfg.session, params).generate(df)
    rows = []
    for ex, opts in EXITS.items():
        if partial and opts == "replay":       # sweep_evening already has its live partial at 1R
            continue
        c = copy.deepcopy(cfg)
        c.exits = {} if opts == "replay" else dict(opts)
        t = run_backtest(df, Cached(sigs), inst, c).trades
        if not len(t):
            continue
        mode = "half2" if opts == "replay" else (partial or "base")
        if part == "B":
            t = t[pd.to_datetime(t["entry_time"], utc=True) >= cut].reset_index(drop=True)
            if not len(t):
                continue
        r = [replay(df, tr, inst, mode) for tr in t.itertuples()]
        gc.collect()
        d = pd.DataFrame({"label": label, "ds": ds, "exit": ex, "entry_time": t["entry_time"].astype(str), "r": r})
        d["half"] = half_of(ds, t["entry_time"], mid)
        d["mfe"] = [mfe_r(df, tr) for tr in t.itertuples()] if ex == "base" else np.nan
        rows.append(d)
        print(f"{label} {ds}{part} {ex}: {len(t)} trades, {np.sum(r):+.1f}R", flush=True)
    if not rows:
        print(f"{label} {ds}: no trades", flush=True)
        return pd.DataFrame([{"label": label, "ds": ds, "exit": "none", "entry_time": "", "r": np.nan,
                              "half": "", "mfe": np.nan}])
    return pd.concat(rows)


def main_one() -> int:
    done = set()
    if os.path.exists(OUT):
        x = pd.read_csv(OUT, usecols=["label", "ds", "job"])
        done = set(x["job"])
    started = set(open(STARTED).read().split()) if os.path.exists(STARTED) else set()
    jobs = [(lab, ds, p) for lab in SETUPS for ds, p in (("G", ""), ("C", "A"), ("C", "B"))]
    todo = [j for j in jobs if "|".join(j) not in done and "|".join(j) not in started]
    if not todo:
        return 3
    lab, ds, p = todo[0]
    with open(STARTED, "a") as f:
        f.write("|".join(todo[0]) + "\n")
    d = run_job(lab, ds, p)
    d["job"] = "|".join(todo[0])
    d.to_csv(OUT, mode="a", header=not os.path.exists(OUT), index=False)
    return 0


def maxdd(r: pd.Series) -> float:
    cum = r.cumsum()
    return float((cum - cum.cummax()).min()) if len(cum) else 0.0


def report() -> None:
    t = pd.read_csv(OUT)
    t = t[t.exit != "none"].sort_values("entry_time")
    rows = []
    for (lab, ex), g in t.groupby(["label", "exit"], sort=False):
        row = {"setup": lab, "exit": ex, "n": len(g), "win_pct": round(100 * (g.r > 0).mean(), 1),
               "expR": round(g.r.mean(), 3), "totR": round(g.r.sum(), 1)}
        for ds in DATA:
            gd = g[g.ds == ds]
            for h in "AB":
                row[f"{ds}{h}"] = round(gd[gd.half == h].r.sum(), 1)
            row[f"dd{ds}"] = round(maxdd(gd.r), 1)
        rows.append(row)
    res = pd.DataFrame(rows)
    keys = [f"{ds}{h}" for ds in DATA for h in "AB"]
    out = []
    for lab, g in res.groupby("setup", sort=False):
        b = g[g.exit == "base"].iloc[0]
        for r in g.itertuples():
            d = r._asdict()
            ok = r.exit != "base" and r.totR > b.totR and all(d[k] >= b[k] for k in keys) and \
                all(d[f"dd{ds}"] >= 1.1 * b[f"dd{ds}"] for ds in DATA)
            d["PASS"] = ok
            d["STRONG"] = ok and r.totR >= b.totR + 0.1 * abs(b.totR)
            out.append(d)
    res = pd.DataFrame(out).drop(columns="Index")
    pd.set_option("display.width", 220)
    print(res.to_string(index=False))
    print("\nRecommended exit per setup:")
    for lab, g in res.groupby("setup", sort=False):
        p = g[g.PASS]
        print(f"  {lab}: " + (f"{p.sort_values('totR').iloc[-1].exit}" if len(p) else "keep base (nothing passed)"))
    b = t[(t.exit == "base") & (t.mfe >= 1.5)]
    print("\nGive-back on base trades that reached +1.5R (median MFE vs median banked R):")
    for (lab, ds), g in b.groupby(["label", "ds"]):
        print(f"  {lab} {ds}: {len(g)} trades, MFE {g.mfe.median():.2f}R, banked {g.r.median():.2f}R, "
              f"gave back {100 * (1 - g.r.sum() / g.mfe.sum()):.0f}%")
    res.to_csv("research/exit_upgrade_results.csv", index=False)


if __name__ == "__main__":
    if "--report" in sys.argv:
        report()
    elif "--one" in sys.argv:
        sys.exit(main_one())
    else:
        print(run_job(sys.argv[1], sys.argv[2]).groupby("exit").r.agg(["count", "sum"]))
