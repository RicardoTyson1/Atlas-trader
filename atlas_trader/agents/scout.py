"""Setup scout agent: finds Rick's setups as they form and turns each one into a desk alert with entry,
stop and targets. DESK ALERTS ONLY: none of these trade until it passes the 16-year test
(research/scout_setups_16y_study.py). Every alert is logged and scored afterwards (state/agent_alerts.json),
so the desk keeps an honest forward record per setup.

Grades (no C-grade alerts are shown):
  A+ = with the Market direction agent's bias AND price in the right half of the range (discount for
       longs, premium for shorts);
  A  = with the bias;
  B  = direction agent says ranging (no daily/4H agreement). Alerts against the bias are dropped.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

import numpy as np
import pandas as pd

from ..indicators import rsi as _rsi
from ..strategies.scout_setups import ScoutSetups
from .market import completed, htf_bars, trend_states

LABEL = {"break_retest": "Break and retest", "choch": "Change of character",
         "trend3d_break": "3-day trend break", "rsi_extreme": "RSI overbought / oversold"}
ENTRY_TF = {"break_retest": "5m", "choch": "5m", "rsi_extreme": "5m", "trend3d_break": "1H"}
FRESH_BARS = 3          # a signal on one of the last 3 closed bars is "new"
EXPIRE_H = 48
_lock = threading.Lock()


def _grade(side: int, direction: dict) -> str | None:
    b = direction.get("bias")
    if b == "ranging" or b == "unknown" or b is None:
        return "B"
    want = 1 if b == "bullish" else -1
    if side != want:
        return None
    pdz = direction.get("premium_discount") or {}
    good = (side > 0 and pdz.get("zone") == "discount") or (side < 0 and pdz.get("zone") == "premium")
    return "A+" if good else "A"


def find(frames: dict[str, pd.DataFrame], session, direction: dict, now: pd.Timestamp, key: str = "gold",
         rr: float = 2.5) -> list[dict]:
    """New setups on the last few CLOSED bars."""
    out = []
    for setup, tf in ENTRY_TF.items():
        df = frames.get(tf)
        if df is None or len(df) < 80:
            continue
        span = pd.Timedelta(minutes=5) if tf == "5m" else pd.Timedelta(hours=1)
        df = df[df.index + span <= now]                       # closed bars only
        sig = ScoutSetups(session, setup=setup, rr=rr).generate(df)
        recent = sig.iloc[-FRESH_BARS:]
        for t, r in recent[recent["signal"] != 0].iterrows():
            side = int(r["signal"])
            g = _grade(side, direction)
            if g is None:
                continue
            entry = float(df.loc[t, "close"])
            stop = float(r["stop"])
            risk = abs(entry - stop)
            tgt = float(r["target"]) if pd.notna(r["target"]) else entry + side * rr * risk
            out.append({
                "id": f"{key}:{setup}:{t.isoformat()}", "market": key, "setup": setup, "label": LABEL[setup],
                "tf": tf, "side": "long" if side > 0 else "short", "grade": g, "time": (t + span).isoformat(),
                "entry": round(entry, 2), "stop": round(stop, 2),
                "tp1": round(entry + side * min(2.0, abs(tgt - entry) / risk) * risk, 2),
                "tp2": round(tgt, 2), "rr": round(abs(tgt - entry) / risk, 2) if risk else None,
                "mode": "desk alert only (not tested yet)", "bias": direction.get("bias"),
            })
    return out


def watching(frames: dict[str, pd.DataFrame], now: pd.Timestamp) -> list[dict]:
    """What the scout is waiting for right now, in plain words."""
    w = []
    h1 = frames.get("1H")
    if h1 is not None and len(h1) >= 60:
        h4 = completed(htf_bars(h1, "4H"), now)
        if len(h4) >= 12:
            ts = trend_states(h4, 2).iloc[-1]
            if ts["trend"] != 0 and pd.notna(ts["run_start"]):
                days = (h4.index[-1] + pd.Timedelta(hours=4) - ts["run_start"]).total_seconds() / 86400
                up = ts["trend"] > 0
                lvl = ts["sl"] if up else ts["sh"]
                ready = days >= 3 and ts["run_breaks"] >= 2
                w.append({"setup": "trend3d_break", "label": LABEL["trend3d_break"],
                          "text": (f"4H trend {'up' if up else 'down'} for {days:.1f} days ({int(ts['run_breaks'])} breaks). "
                                   + (f"A 4H close {'below' if up else 'above'} {lvl:.2f} = trend break."
                                      if ready and pd.notna(lvl) else "Needs 3 days and 2 breaks to qualify."))})
        st = trend_states(h1[h1.index + pd.Timedelta(hours=1) <= now], 2).iloc[-1]
        if pd.notna(st["sh"]) and pd.notna(st["sl"]):
            w.append({"setup": "break_retest", "label": LABEL["break_retest"],
                      "text": f"1H levels to break and retest: {st['sh']:.2f} above, {st['sl']:.2f} below."})
    m5 = frames.get("5m")
    if m5 is not None and len(m5) >= 30:
        v = float(_rsi(m5["close"], 14).iloc[-1])
        zone = "oversold: watch for a bullish reversal candle" if v <= 20 else \
            "overbought: watch for a bearish reversal candle" if v >= 80 else "not at an extreme"
        w.append({"setup": "rsi_extreme", "label": LABEL["rsi_extreme"], "text": f"RSI(14) 5m = {v:.1f}, {zone}."})
        st5 = trend_states(m5, 3).iloc[-1]
        t = {1: "up", -1: "down", 0: "range"}[int(st5["trend"])]
        nxt = st5["sl"] if st5["trend"] > 0 else st5["sh"]
        if st5["trend"] != 0 and pd.notna(nxt):
            w.append({"setup": "choch", "label": LABEL["choch"],
                      "text": f"5m trend {t}: a solid close {'below' if st5['trend'] > 0 else 'above'} {nxt:.2f} = change of character."})
    return w


# ------------------------------------------------------------------ alert log + honest score
def _load(path: Path) -> list[dict]:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return []


def log_and_score(path: Path, new: list[dict], bars: pd.DataFrame | None, now: pd.Timestamp,
                  market: str = "gold") -> list[dict]:
    """Add new alerts (once each) and score open ones on 5m bars: stop first = -1R (also when stop and
    target are hit in the same bar), target = +RR, otherwise expires after 48 h at the close."""
    with _lock:
        rows = _load(path)
        seen = {r["id"] for r in rows}
        rows += [{**a, "result": None, "r": None} for a in new if a["id"] not in seen]
        if bars is not None and len(bars):
            for r in rows:
                if r.get("result") or r.get("market") != market:
                    continue
                t0 = pd.Timestamp(r["time"])
                after = bars[bars.index >= t0]
                side = 1 if r["side"] == "long" else -1
                risk = abs(r["entry"] - r["stop"])
                if not risk:
                    continue
                for _, b in after.iterrows():
                    hit_s = b["low"] <= r["stop"] if side > 0 else b["high"] >= r["stop"]
                    hit_t = b["high"] >= r["tp2"] if side > 0 else b["low"] <= r["tp2"]
                    if hit_s:
                        r["result"], r["r"] = "stop", -1.0
                        break
                    if hit_t:
                        r["result"], r["r"] = "target", round(abs(r["tp2"] - r["entry"]) / risk, 2)
                        break
                else:
                    if len(after) and now - t0 > pd.Timedelta(hours=EXPIRE_H):
                        r["result"] = "expired"
                        r["r"] = round(side * (float(after["close"].iloc[-1]) - r["entry"]) / risk, 2)
        rows = rows[-500:]
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, indent=1))
        tmp.replace(path)
        return rows


def scorecard(rows: list[dict]) -> list[dict]:
    out = []
    for setup, lab in LABEL.items():
        mine = [r for r in rows if r["setup"] == setup]
        done = [r for r in mine if r.get("r") is not None]
        rs = [r["r"] for r in done]
        out.append({"setup": setup, "label": lab, "alerts": len(mine), "scored": len(done),
                    "wins": sum(1 for x in rs if x > 0), "total_r": round(float(np.sum(rs)), 2) if rs else 0.0,
                    "avg_r": round(float(np.mean(rs)), 2) if rs else None})
    return out
