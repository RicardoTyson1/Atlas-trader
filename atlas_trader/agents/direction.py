"""Market direction agent: daily, 4H and 1H bias for one market, with the reasons and what would
change the call. Same structure rules as the scout's `bias: htf` filter (agents/market.py)."""
from __future__ import annotations

import pandas as pd

from .market import completed, htf_bars, premium_discount, trend_states

WORD = {1: "up", -1: "down", 0: "range"}


def _tf_read(h: pd.DataFrame, k: int = 2) -> dict:
    if len(h) < 2 * k + 5:
        return {"trend": "unknown", "last_break": None, "swing_high": None, "swing_low": None, "run_days": None}
    ts = trend_states(h, k)
    last = ts.iloc[-1]
    brk = ts[ts["event"] != 0]
    lb = None
    if len(brk):
        e = brk.iloc[-1]
        lb = {"dir": WORD[int(e["event"])], "kind": "CHoCH" if bool(e["choch"]) else "BOS",
              "time": brk.index[-1].isoformat()}
    run_days = None
    if pd.notna(last["run_start"]):
        run_days = round((h.index[-1] - last["run_start"]).total_seconds() / 86400, 1)
    f = lambda v: None if pd.isna(v) else round(float(v), 2)   # noqa: E731
    return {"trend": WORD[int(last["trend"])], "last_break": lb, "swing_high": f(last["sh"]),
            "swing_low": f(last["sl"]), "run_days": run_days, "run_breaks": int(last["run_breaks"])}


def _done(h: pd.DataFrame, tf: str, now: pd.Timestamp) -> pd.DataFrame:
    """Drop a still-forming last candle (desk frames include it)."""
    if h is None or h.empty:
        return h
    if "avail" in h:
        return completed(h, now)
    span = {"1D": pd.Timedelta(days=1), "4H": pd.Timedelta(hours=4), "1H": pd.Timedelta(hours=1)}[tf]
    return h.iloc[:-1] if h.index[-1] + span > now else h


def read(frames: dict[str, pd.DataFrame] | pd.DataFrame, now: pd.Timestamp, price: float | None = None) -> dict:
    """`frames`: {"1D", "4H", "1H"} candles (the desk's own, 18:00 NY days), or one intraday frame with
    several weeks of history to build them from. Uses completed candles only."""
    if isinstance(frames, pd.DataFrame):
        base = frames
        frames = {tf: htf_bars(base, tf) for tf in ("1D", "4H", "1H")} if len(base) >= 100 else {}
        if price is None and len(base):
            price = float(base["close"].iloc[-1])
    frames = {tf: _done(frames.get(tf), tf, now) for tf in ("1D", "4H", "1H")} if frames else {}
    if not frames or any(f is None or len(f) < 9 for f in frames.values()):
        return {"agent": "direction", "status": "no data", "bias": "unknown", "reasons": ["not enough candles yet"]}
    if price is None:
        price = float(frames["1H"]["close"].iloc[-1])
    tfs = {tf: _tf_read(h) for tf, h in frames.items()}
    d, h4, h1 = tfs["1D"]["trend"], tfs["4H"]["trend"], tfs["1H"]["trend"]
    pdz = premium_discount(frames["1D"], price) if len(frames["1D"]) else None
    reasons, score = [], 0
    for tf, w in (("1D", 2), ("4H", 2), ("1H", 1)):
        t = tfs[tf]["trend"]
        score += w if t == "up" else -w if t == "down" else 0
        lb = tfs[tf]["last_break"]
        reasons.append(f"{tf} {t}" + (f" (last {lb['kind']} {lb['dir']})" if lb else ""))
    if d == h4 == "up":
        bias, call = "bullish", "daily and 4H both up: look for longs only"
    elif d == h4 == "down":
        bias, call = "bearish", "daily and 4H both down: look for shorts only"
    else:
        bias, call = "ranging", f"daily {d}, 4H {h4}: no agreement, stand aside or trade range edges"
    timing = None
    if bias != "ranging":
        want = "up" if bias == "bullish" else "down"
        timing = "1H agrees: timing is with you" if h1 == want else "1H is against: wait for 1H to turn back"
    if pdz:
        good = (bias == "bullish" and pdz["zone"] == "discount") or (bias == "bearish" and pdz["zone"] == "premium")
        where = (f"below the {pdz['days']}-day range" if pdz["pos"] < 0 else f"above the {pdz['days']}-day range"
                 if pdz["pos"] > 1 else f"{pdz['pos']:.0%} of the {pdz['days']}-day range")
        reasons.append(f"price in {pdz['zone']} ({where})"
                       + (": good location" if good else ": poor location for this bias" if bias != "ranging" else ""))
    inval = None
    if bias == "bullish" and tfs["4H"]["swing_low"] is not None:
        inval = {"price": tfs["4H"]["swing_low"], "why": "a 4H close below the last 4H swing low flips the 4H down"}
    elif bias == "bearish" and tfs["4H"]["swing_high"] is not None:
        inval = {"price": tfs["4H"]["swing_high"], "why": "a 4H close above the last 4H swing high flips the 4H up"}
    conviction = "high" if abs(score) == 5 else "medium" if abs(score) >= 3 else "low"
    return {"agent": "direction", "status": "ok", "bias": bias, "score": score, "conviction": conviction,
            "call": call, "timing": timing, "reasons": reasons, "invalidation": inval,
            "premium_discount": pdz, "timeframes": tfs, "price": round(price, 2), "time": now.isoformat()}
