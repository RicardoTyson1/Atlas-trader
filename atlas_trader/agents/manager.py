"""Live trade manager agent: follows every open trade and explains it in R. READ-ONLY: it never moves a
stop or closes a trade (the bot's own trailing rules do that; all 28 exit tweaks tested 2026-12-11 lost).

Per trade: R now, R locked by the stop, R to target, best R reached and how much of it was given back,
minutes open, the next liquidity level in the trade's direction, and plain-words notes."""
from __future__ import annotations

import pandas as pd

from ..desk import analysis as A


def _f(x):
    try:
        return None if x in (None, "") else float(x)
    except (TypeError, ValueError):
        return None


def read(bot: dict, tracked: dict, bars1m: pd.DataFrame | None, bars5m: pd.DataFrame | None,
         now: pd.Timestamp, news: dict | None = None, symbol: str | None = None) -> dict:
    pos = [p for p in (bot.get("account") or {}).get("positions", []) if symbol is None or p.get("symbol") == symbol]
    levels = A.session_levels(bars5m, now) if bars5m is not None and len(bars5m) else []
    trades = []
    for p in pos:
        rec = tracked.get(str(p.get("id")), {})
        side = 1 if p["side"] == "long" else -1
        entry, px = _f(p.get("entry")), _f(p.get("price"))
        init, stop, tgt = _f(rec.get("init_stop")), _f(rec.get("stop")), _f(rec.get("target"))
        t = {"id": p.get("id"), "symbol": p.get("symbol"), "side": p["side"], "strategy": p.get("strategy"),
             "entry": entry, "price": px, "stop": stop, "target": tgt, "pnl": p.get("pnl"), "notes": []}
        opened = p.get("opened") or rec.get("entry_time")
        if opened:
            t0 = pd.Timestamp(opened)
            t0 = t0.tz_localize("UTC") if t0.tzinfo is None else t0
            t["minutes_open"] = round((now - t0).total_seconds() / 60)
        else:
            t0 = None
        risk = abs(entry - init) if entry is not None and init is not None else None
        if not risk:
            t["notes"].append("no stop on record for this trade (manual or recovered): R can't be measured")
            trades.append(t)
            continue
        if px is not None:
            t["r_now"] = round(side * (px - entry) / risk, 2)
        if stop is not None:
            t["r_locked"] = round(side * (stop - entry) / risk, 2)
            if t["r_locked"] >= 0:
                t["notes"].append(f"stop has locked {t['r_locked']:+.2f}R: this trade can no longer lose")
        if tgt is not None and px is not None and abs(tgt - entry) < 1e6:
            t["r_target"] = round(side * (tgt - entry) / risk, 2)
            t["r_to_target"] = round(side * (tgt - px) / risk, 2)
        if t0 is not None and bars1m is not None and len(bars1m):
            seg = bars1m[bars1m.index >= t0.floor("min")]
            if len(seg):
                best = seg["high"].max() if side > 0 else seg["low"].min()
                t["r_best"] = round(side * (best - entry) / risk, 2)
                if t.get("r_now") is not None and t["r_best"] >= 1.0:
                    gb = (t["r_best"] - t["r_now"]) / t["r_best"]
                    t["given_back_pct"] = round(100 * gb)
                    if gb >= 0.5:
                        t["notes"].append(f"gave back {gb:.0%} of a {t['r_best']:.1f}R run "
                                          "(normal for this bot: 53-64% on big runs, locking earlier tested worse)")
        if px is not None and levels:
            ahead = [x for x in levels if x.get("price") is not None and side * (x["price"] - px) > 0]
            if ahead:
                nxt = min(ahead, key=lambda x: abs(x["price"] - px))
                t["next_liquidity"] = {**nxt, "r_away": round(side * (nxt["price"] - entry) / risk, 2)}
        if news and news.get("minutes_to") is not None and 0 <= news["minutes_to"] <= 30:
            t["notes"].append(f"{news.get('next_title')} in {news['minutes_to']:.0f} min: "
                              "the bot flattens 15 min before red-folder news")
        if t.get("r_now") is not None and t["r_now"] <= -0.7:
            t["notes"].append("close to the stop: most losses come when a move fails right away")
        trades.append(t)
    if not trades:
        head = "No open trades"
    else:
        rs = [x.get("r_now") for x in trades if x.get("r_now") is not None]
        head = f"{len(trades)} open" + (f", {sum(rs):+.2f}R combined" if rs else "")
    return {"agent": "manager", "status": "ok", "headline": head, "trades": trades,
            "mode": "read-only: explains, never changes a trade", "time": now.isoformat()}
