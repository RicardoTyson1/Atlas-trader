"""Risk agent: is the bot clear to take a new trade right now, and if not, why and until when.
Read-only: it reports the bot's own rules (cooldown, news blackouts, daily break, weekend, one position
per slot, pause / emergency stop) in one place. It never changes them."""
from __future__ import annotations

import pandas as pd

NY = "America/New_York"


def _break_or_weekend(now: pd.Timestamp, flat_by="16:50", reopen="18:05") -> tuple[str | None, str | None]:
    loc = now.tz_convert(NY)
    m = loc.hour * 60 + loc.minute
    fb = int(flat_by[:2]) * 60 + int(flat_by[3:])
    ro = int(reopen[:2]) * 60 + int(reopen[3:])
    wd = loc.weekday()
    if wd == 5 or (wd == 4 and m >= fb) or (wd == 6 and m < ro):
        return "weekend: market closed", "Sunday 18:05 NY"
    if fb <= m < ro:
        return "daily break: flat until the reopen", f"{reopen} NY"
    return None, None


def read(bot: dict, news: dict, now: pd.Timestamp, bot_cfg=None) -> dict:
    blocks, warns = [], []
    flat_by = reopen = None
    if bot_cfg is not None:
        flat_by = bot_cfg.session.flat_by.strftime("%H:%M")
        reopen = bot_cfg.session.reopen.strftime("%H:%M") if getattr(bot_cfg.session, "reopen", None) else "18:05"
    why, until = _break_or_weekend(now, flat_by or "16:50", reopen or "18:05")
    if why:
        blocks.append({"rule": "session", "why": why, "until": until})
    if bot.get("killed"):
        blocks.append({"rule": "emergency stop", "why": "kill switch is on: bot stopped", "until": "restart on the server"})
    if not bot.get("alive", True):
        blocks.append({"rule": "bot offline", "why": "bot state not updated in the last 3 min", "until": None})
    ctl = bot.get("controls") or {}
    if ctl.get("paused"):
        blocks.append({"rule": "paused", "why": "new entries paused from the desk", "until": "you un-pause"})
    if bot.get("locked_today"):
        blocks.append({"rule": "day lockout", "why": ctl.get("lockout_reason") or "desk guardrail", "until": "next NY day"})
    left = bot.get("cooldown_left_min")
    if left:
        blocks.append({"rule": "cooldown", "why": "30-min pause after a losing trade", "until": f"{left:.0f} min"})
    if news.get("blackout"):
        blocks.append({"rule": "news", "why": f"red-folder news: {news.get('next_title')}",
                       "until": f"{news.get('minutes_to')} min to the release"})
    elif news.get("minutes_to") is not None and 0 <= news["minutes_to"] <= 90:
        warns.append(f"{news.get('next_title')} in {news['minutes_to']:.0f} min: open trades get flattened 15 min before")
    pos = [p for p in (bot.get("account") or {}).get("positions", [])]
    mine = [p for p in pos if p.get("bot")]
    manual = [p for p in pos if not p.get("bot")]
    if mine:
        warns.append(f"{len(mine)} bot trade(s) open: each model slot takes one position at a time")
    if manual:
        warns.append(f"{len(manual)} manual trade(s) open on the same account: total risk is higher than one trade")
    longs = sum(1 for p in pos if p.get("side") == "long")
    shorts = len(pos) - longs
    if longs and shorts:
        warns.append(f"hedged: {longs} long and {shorts} short open at once")
    dd = bot.get("day_pnl_pct")
    if dd is not None and dd <= -3:
        warns.append(f"down {dd:.1f}% today: no day stop by your choice, sizing stays fixed (never size up)")
    status = "blocked" if blocks else "clear"
    head = ("Clear to trade" if not blocks else "No new entries: " + blocks[0]["why"])
    return {"agent": "risk", "status": status, "headline": head, "blocks": blocks, "warnings": warns,
            "risk_per_trade_pct": bot.get("risk_per_trade_pct"), "day_pnl_pct": dd,
            "losses_in_row": bot.get("losses_in_row"), "time": now.isoformat()}
