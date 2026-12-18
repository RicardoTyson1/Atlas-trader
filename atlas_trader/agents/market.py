"""Shared market-structure tools for the agents (no look-ahead).

Used by the Market direction agent (live read) and by the scout setups (backtests), so the desk
and the 16-year tests read structure the same way.

Conventions: bars are indexed by their OPEN time; a bar is known at its close. Higher-timeframe
candles start at 18:00 New York (the CME trading day), like the desk.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NY = "America/New_York"
HTF_RULES = {"1H": ("1h", pd.Timedelta(hours=1)), "4H": ("4h", pd.Timedelta(hours=4)),
             "1D": ("1D", pd.Timedelta(days=1))}


def bar_delta(df: pd.DataFrame) -> pd.Timedelta:
    if len(df) < 2:
        return pd.Timedelta(minutes=1)
    return pd.Series(df.index).diff().dropna().mode().iloc[0]


def htf_bars(df: pd.DataFrame, tf: str, tz: str = NY) -> pd.DataFrame:
    """Higher-timeframe candles from intraday bars, on New York wall-clock time from 18:00 (4H candles
    start 18, 22, 2, 6, 10, 14 all year, through daylight-saving changes). Adds `avail`: when the candle
    is complete (its last base bar has closed). The newest candle may still be forming, so its `avail`
    is its nominal end; callers that need completed candles filter on it."""
    cols = ["open", "high", "low", "close", "volume"]
    if df.empty:
        return pd.DataFrame(columns=cols + ["avail"])
    rule, span = HTF_RULES[tf]
    idx = df.index if df.index.tz is not None else df.index.tz_localize("UTC")
    shift = pd.Timedelta(hours=6)                    # 18:00 -> midnight of the next day
    wall = idx.tz_convert(tz).tz_localize(None) + shift
    lab = wall.floor(rule)
    g = df.groupby(lab).agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    last_base = pd.Series(idx, index=idx).groupby(lab).max()
    start = (g.index - shift).tz_localize(tz, ambiguous=np.ones(len(g), bool), nonexistent="shift_forward")
    g.index = start.tz_convert("UTC")
    g["avail"] = last_base.to_numpy() + bar_delta(df)
    if len(g):                     # the newest candle may still be forming: complete at its nominal end
        g.iloc[-1, g.columns.get_loc("avail")] = max(g["avail"].iloc[-1], g.index[-1] + span)
    return g


def completed(h: pd.DataFrame, now: pd.Timestamp) -> pd.DataFrame:
    """Only candles that have closed by `now`."""
    return h[h["avail"] <= now] if "avail" in h else h


def trend_states(h: pd.DataFrame, k: int = 2) -> pd.DataFrame:
    """Structure at the close of every candle, using only that candle and earlier ones.

    Swing high/low = beyond the k candles on each side (confirmed k candles later). A close beyond
    the latest unbroken swing high (low) is a break: BOS if it is with the current trend, CHoCH if
    it flips it. Columns: trend (+1/-1/0), event (+1/-1/0 on break candles), choch (bool), sh, sl
    (latest confirmed swing high/low), run_start (time the current trend began), run_breaks (number
    of breaks in the current direction), run_origin (the swing the run started from)."""
    n = len(h)
    hi, lo, c = (h[k_].to_numpy(float) for k_ in ("high", "low", "close"))
    trend = np.zeros(n, int)
    event = np.zeros(n, int)
    choch = np.zeros(n, bool)
    sh = np.full(n, np.nan)
    sl = np.full(n, np.nan)
    run_start = np.full(n, -1, int)          # index position where the current run began
    run_breaks = np.zeros(n, int)
    run_origin = np.full(n, np.nan)
    cur_sh = cur_sl = np.nan
    sh_live = sl_live = False
    t, rs, rb, ro = 0, -1, 0, np.nan
    for j in range(n):
        i = j - k                                    # candle i is confirmed as a swing at close of j
        if i - k >= 0:
            if hi[i] > hi[i - k:i].max() and hi[i] >= hi[i + 1:j + 1].max():
                cur_sh, sh_live = hi[i], True
            if lo[i] < lo[i - k:i].min() and lo[i] <= lo[i + 1:j + 1].min():
                cur_sl, sl_live = lo[i], True
        if sh_live and c[j] > cur_sh:
            sh_live = False
            if t == 1:
                rb += 1
            else:
                choch[j] = t == -1
                t, rs, rb, ro = 1, j, 1, cur_sl
            event[j] = 1
        elif sl_live and c[j] < cur_sl:
            sl_live = False
            if t == -1:
                rb += 1
            else:
                choch[j] = t == 1
                t, rs, rb, ro = -1, j, 1, cur_sh
            event[j] = -1
        trend[j], sh[j], sl[j] = t, cur_sh, cur_sl
        run_start[j], run_breaks[j], run_origin[j] = rs, rb, ro
    out = pd.DataFrame({"trend": trend, "event": event, "choch": choch, "sh": sh, "sl": sl,
                        "run_start": _times(h.index, run_start), "run_breaks": run_breaks,
                        "run_origin": run_origin}, index=h.index)
    if "avail" in h:
        out["avail"] = h["avail"]
    return out


def _times(index: pd.DatetimeIndex, pos: np.ndarray) -> pd.DatetimeIndex:
    out = pd.Series(pd.NaT, index=range(len(pos)), dtype=index.dtype)
    ok = pos >= 0
    out[ok] = index[pos[ok]]
    return pd.DatetimeIndex(out)


def align(base: pd.DataFrame, htf: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Values of completed higher-timeframe candles as known at the CLOSE of each base bar."""
    close_t = base.index + bar_delta(base)
    left = pd.DataFrame({"t": close_t}, index=base.index)
    right = htf[cols + ["avail"]].sort_values("avail")
    m = pd.merge_asof(left.reset_index(), right, left_on="t", right_on="avail", direction="backward")
    m.index = base.index
    return m[cols]


def premium_discount(daily: pd.DataFrame, price: float, days: int = 20) -> dict | None:
    """Where price sits in the range of the last `days` completed days: premium above 50%."""
    d = daily.tail(days + 1).iloc[:-1] if len(daily) > days else daily.iloc[:-1]
    if len(d) < 3 or price is None:
        return None
    hi, lo = float(d["high"].max()), float(d["low"].min())
    if hi <= lo:
        return None
    pos = (price - lo) / (hi - lo)
    return {"high": round(hi, 2), "low": round(lo, 2), "eq": round((hi + lo) / 2, 2), "pos": round(pos, 3),
            "zone": "premium" if pos > 0.5 else "discount", "days": len(d)}
