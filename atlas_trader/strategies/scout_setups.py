"""The Setup scout's four setups, as exact rules (Rick, 2026-12-18). Desk alerts only until one passes
the pre-registered 16-year test (research/scout_setups_16y_study.py).

All four run on the entry chart (5m for gold) and use completed candles only. Each signal is decided at
the CLOSE of a bar and filled at the next bar's open by the engine / bot. Stops sit beyond structure, the
target is `rr` x risk (2.5 = the desk's minimum reward:risk) unless a setup says otherwise.

  break_retest  : a solid candle (body >= `body_frac` of range and >= `disp_atr` x ATR) CLOSES through the
                  latest confirmed 1H swing high (long) / low (short). Within `retest_bars` bars price comes
                  back to the broken level (within `retest_tol_atr` x ATR), and a candle closes back on the
                  break side, in the trade direction -> entry. A close `fail_atr` x ATR back through the
                  level cancels it. Stop: beyond the retest candle's wick and the level + `stop_buffer_atr`.
  choch         : change of character on the entry chart: the trend (from fractal swings, `swing_k` bars
                  each side) was down and a solid candle closes above the latest swing high (long), or
                  the mirror. Stop: beyond the extreme of the move it reverses + buffer.
  trend3d_break : a 4H trend that has run >= `trend_days` days with >= `min_breaks` breaks of structure
                  (higher highs and higher lows, or the mirror) ends with a 4H CLOSE through its latest
                  swing low (high). Entry when that 4H candle completes. Stop: beyond the break candle's
                  high (low) + `stop_buffer_atr` x the 4H ATR.
  rsi_extreme   : RSI(`rsi_period`) reaches <= `rsi_buy` (oversold) or >= `rsi_sell` (overbought, Rick's
                  bands 16.5-20 / 80-85), then within `wait_bars` bars a reversal candle (closes beyond the
                  previous candle's high/low, solid body) -> entry. Stop: beyond the lowest low (highest
                  high) of the last `stop_lookback` bars + buffer. Target: 50% of the move into the
                  extreme (Rick: "take profit at 50% of the move"), skipped if that pays < `min_target_r`.

`bias: htf` keeps only trades with the Market direction agent's call (daily AND 4H structure agree);
`bias: none` takes both sides. Risk outside `min_stop_atr`..`max_stop_atr` x ATR is skipped.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..agents.market import align, bar_delta, htf_bars, trend_states
from ..indicators import atr, rsi
from ._common import hours_mask
from .base import Strategy

SETUPS = ("break_retest", "choch", "trend3d_break", "rsi_extreme")


def htf_bias(df: pd.DataFrame, k: int = 2) -> np.ndarray:
    """+1 / -1 where daily and 4H structure agree (known at each bar's close), else 0."""
    d = align(df, trend_states(htf_bars(df, "1D"), k), ["trend"])["trend"].to_numpy(float)
    h4 = align(df, trend_states(htf_bars(df, "4H"), k), ["trend"])["trend"].to_numpy(float)
    return np.where((d == h4) & ~np.isnan(d), np.nan_to_num(d), 0).astype(int)


class ScoutSetups(Strategy):
    name = "scout_setups"
    uses_session_window = False
    defaults = {
        "setup": "choch",
        "bias": "none",               # none | htf
        "hours": "00:00-23:59",
        "rr": 2.5,
        "atr_period": 14,
        "body_frac": 0.6,
        "disp_atr": 1.0,
        "stop_buffer_atr": 0.2,
        "min_stop_atr": 0.5,
        "max_stop_atr": 4.0,
        # break_retest
        "retest_bars": 24,
        "retest_tol_atr": 0.25,
        "fail_atr": 0.5,
        # choch
        "swing_k": 3,
        # trend3d_break
        "trend_days": 3.0,
        "min_breaks": 2,
        "htf_max_stop_atr": 3.0,
        # rsi_extreme
        "rsi_period": 14,
        "rsi_buy": 20.0,
        "rsi_sell": 80.0,
        "wait_bars": 6,
        "stop_lookback": 12,
        "move_lookback": 48,
        "min_target_r": 1.0,
    }

    def __init__(self, session, **params):
        super().__init__(session, **params)
        if self.p["setup"] not in SETUPS:
            raise ValueError(f"scout_setups: setup must be one of {SETUPS}")

    # ------------------------------------------------------------------ main
    def generate(self, df: pd.DataFrame) -> pd.DataFrame:
        out = self._empty(df.index)
        if len(df) < 60:
            return out
        p = self.p
        a = atr(df, int(p["atr_period"])).to_numpy()
        sig, stop, tgt = getattr(self, "_" + p["setup"])(df, a)
        ok = hours_mask(df.index, self.session.timezone, p["hours"]) & np.isin(
            df.index.tz_convert(self.session.timezone).day_of_week, self.session.weekdays)
        if p["bias"] == "htf":
            ok &= (htf_bias(df) == sig)
        c = df["close"].to_numpy(float)
        risk = np.abs(c - stop)
        lim_hi = np.inf if p["setup"] == "trend3d_break" else p["max_stop_atr"] * a   # 4H setup: 4H ATR cap
        ok &= (sig != 0) & (risk >= p["min_stop_atr"] * a) & (risk <= lim_hi)
        sig = np.where(ok, sig, 0)
        out["signal"] = sig
        out["stop"] = np.where(sig != 0, stop, np.nan)
        out["target"] = np.where(sig != 0, tgt, np.nan)
        out["rr"] = np.where((sig != 0) & np.isnan(tgt), float(p["rr"]), np.nan)
        return self._finalize(out, df["close"])

    # ------------------------------------------------------------------ setups
    def _solid(self, o, h, l, c, a, side):
        rng = h - l
        body = side * (c - o)
        return (rng > 0) & (body >= self.p["body_frac"] * rng) & (body >= self.p["disp_atr"] * a)

    def _break_retest(self, df, a):
        p = self.p
        o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        st = align(df, trend_states(htf_bars(df, "1H"), 2), ["sh", "sl"])
        sh, sl = st["sh"].to_numpy(float), st["sl"].to_numpy(float)
        n = len(df)
        sig, stop, tgt = np.zeros(n, int), np.full(n, np.nan), np.full(n, np.nan)
        up_ok, dn_ok = self._solid(o, h, l, c, a, 1), self._solid(o, h, l, c, a, -1)
        live = {1: None, -1: None}          # side -> (level, bar of the break)
        used = set()
        buf, tol, fail, wait = p["stop_buffer_atr"], p["retest_tol_atr"], p["fail_atr"], int(p["retest_bars"])
        for i in range(1, n):
            if np.isnan(a[i]):
                continue
            for side, lvl, solid in ((1, sh[i], up_ok[i]), (-1, sl[i], dn_ok[i])):
                st_ = live[side]
                if st_ is not None:
                    L, b = st_
                    if i - b > wait or side * (L - c[i]) > fail * a[i]:
                        live[side] = None
                    elif i > b and (l[i] <= L + tol * a[i] if side > 0 else h[i] >= L - tol * a[i]) \
                            and side * (c[i] - L) > 0 and side * (c[i] - o[i]) > 0:
                        sig[i] = side
                        ext = min(l[i], L) if side > 0 else max(h[i], L)
                        stop[i] = ext - side * buf * a[i]
                        live[side] = None
                        continue
                if not np.isnan(lvl) and lvl not in used and solid and side * (c[i] - lvl) > 0 \
                        and side * (c[i - 1] - lvl) <= 0:
                    live[side] = (lvl, i)
                    used.add(lvl)
        return sig, stop, tgt

    def _choch(self, df, a):
        p = self.p
        o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        ts = trend_states(df, int(p["swing_k"]))
        ev, ch = ts["event"].to_numpy(), ts["choch"].to_numpy()
        n = len(df)
        sig, stop, tgt = np.zeros(n, int), np.full(n, np.nan), np.full(n, np.nan)
        last_ev = -1
        for i in range(n):
            if ev[i] != 0:
                side = int(ev[i])
                if ch[i] and last_ev >= 0 and not np.isnan(a[i]) and self._solid(
                        o[i:i + 1], h[i:i + 1], l[i:i + 1], c[i:i + 1], a[i:i + 1], side)[0]:
                    seg = slice(last_ev, i + 1)
                    ext = l[seg].min() if side > 0 else h[seg].max()
                    sig[i] = side
                    stop[i] = ext - side * p["stop_buffer_atr"] * a[i]
                last_ev = i
        return sig, stop, tgt

    def _trend3d_break(self, df, a):
        p = self.p
        h4 = htf_bars(df, "4H")
        ts = trend_states(h4, 2)
        h4a = atr(h4, int(p["atr_period"])).to_numpy()
        prev_trend = ts["trend"].shift(1).fillna(0).to_numpy()
        prev_start = ts["run_start"].shift(1)
        prev_breaks = ts["run_breaks"].shift(1).fillna(0).to_numpy()
        age_days = ((h4.index.to_series() + pd.Timedelta(hours=4) - prev_start).dt.total_seconds() / 86400).to_numpy()
        hit = (ts["choch"].to_numpy() & (prev_breaks >= p["min_breaks"]) & (age_days >= p["trend_days"])
               & (ts["event"].to_numpy() == -prev_trend))
        side = np.where(hit, ts["event"].to_numpy(), 0)
        hs, ls = h4["high"].to_numpy(float), h4["low"].to_numpy(float)
        st4 = np.where(side > 0, ls - p["stop_buffer_atr"] * h4a, hs + p["stop_buffer_atr"] * h4a)
        ok4 = (side != 0) & (np.abs(h4["close"].to_numpy(float) - st4) <= p["htf_max_stop_atr"] * h4a)
        ev = pd.DataFrame({"side": np.where(ok4, side, 0), "stop": st4, "avail": h4["avail"]}, index=h4.index)
        ev = ev[ev["side"] != 0]
        n = len(df)
        sig, stop, tgt = np.zeros(n, int), np.full(n, np.nan), np.full(n, np.nan)
        if ev.empty:
            return sig, stop, tgt
        close_t = pd.DatetimeIndex(df.index + bar_delta(df))
        pos = close_t.get_indexer(pd.DatetimeIndex(ev["avail"]))
        for k_, j in enumerate(pos):
            if j >= 0:
                sig[j] = int(ev["side"].iloc[k_])
                stop[j] = float(ev["stop"].iloc[k_])
        return sig, stop, tgt

    def _rsi_extreme(self, df, a):
        p = self.p
        o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        r = rsi(df["close"], int(p["rsi_period"])).to_numpy()
        n = len(df)
        sig, stop, tgt = np.zeros(n, int), np.full(n, np.nan), np.full(n, np.nan)
        wait, lb, mv = int(p["wait_bars"]), int(p["stop_lookback"]), int(p["move_lookback"])
        last_os = last_ob = -10**9
        for i in range(1, n):
            if r[i] <= p["rsi_buy"]:
                last_os = i
            if r[i] >= p["rsi_sell"]:
                last_ob = i
            if i < max(lb, mv) or np.isnan(a[i]):
                continue
            rng = h[i] - l[i]
            for side, last in ((1, last_os), (-1, last_ob)):
                if not (0 <= i - last <= wait):
                    continue
                if not (rng > 0 and side * (c[i] - o[i]) >= 0.5 * rng
                        and (c[i] > h[i - 1] if side > 0 else c[i] < l[i - 1])):
                    continue
                ext = l[i - lb + 1:i + 1].min() if side > 0 else h[i - lb + 1:i + 1].max()
                start = h[i - mv + 1:i + 1].max() if side > 0 else l[i - mv + 1:i + 1].min()
                s = ext - side * p["stop_buffer_atr"] * a[i]
                t = ext + 0.5 * (start - ext)
                if side * (t - c[i]) >= p["min_target_r"] * abs(c[i] - s):
                    sig[i], stop[i], tgt[i] = side, s, t
                    if side > 0:
                        last_os = -10**9
                    else:
                        last_ob = -10**9
                    break
        return sig, stop, tgt
