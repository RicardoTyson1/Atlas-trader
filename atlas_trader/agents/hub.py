"""The agent hub: runs the five agents for a market and hands one combined read to the desk.

  direction  -> Market direction agent (daily / 4H / 1H bias)
  scout      -> Setup scout (Rick's 4 setups as desk alerts + the bot's own models from the Why log)
  manager    -> Live trade manager (open trades in R, read-only)
  risk       -> Risk agent (clear to trade or blocked, and why)
  research   -> Strategy researcher (16-year scorecard; nothing goes live until it passes)

Everything here is READ-ONLY: the hub never places, changes or closes a trade and never changes the bot's
config. Gold only to start (desk.yaml `agents.markets`).
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from . import direction, manager, researcher, risk_agent, scout

log = logging.getLogger("atlas.agents")


def _safe(name, fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001 - one agent failing must not take the desk down
        log.warning("agent %s failed: %r", name, e)
        return {"agent": name, "status": "error", "headline": f"{name} agent error: {type(e).__name__}"}


def consensus(d: dict, sc: dict, rk: dict) -> dict:
    """One line for the top of the panel. Advice only: the bot does not read this."""
    if rk.get("status") == "blocked":
        return {"call": "stand aside", "why": rk.get("headline")}
    alerts = sc.get("alerts") or []
    best = next((a for a in alerts if a["grade"] in ("A+", "A")), None)
    if best:
        return {"call": f"{best['side']} setup ({best['grade']})",
                "why": f"{best['label']} on {best['tf']} with a {d.get('bias')} bias. Desk alert only: not tested yet"}
    if d.get("bias") in ("bullish", "bearish"):
        side = "longs" if d["bias"] == "bullish" else "shorts"
        return {"call": f"wait for {side}", "why": d.get("call")}
    return {"call": "stand aside", "why": d.get("call") or "no clear direction"}


class AgentHub:
    def __init__(self, feed, cfg: dict | None = None):
        self.feed = feed
        self.cfg = dict(cfg or {})
        self.markets = list(self.cfg.get("markets", ["gold"]))
        self.alerts_file = Path(feed.state_dir) / "agent_alerts.json"
        self.results_csv = self.cfg.get("research_results", "research/scout_setups_16y_results.csv")

    def run(self, key: str = "gold", bot: dict | None = None) -> dict:
        if key not in self.markets:
            return {"enabled": False, "market": key,
                    "note": f"Agents cover {', '.join(self.markets)} for now."}
        f = self.feed
        now = f.clock()
        frames = {tf: f.bars(key, tf) for tf in ("1m", "5m", "1H", "4H", "1D")}
        price = float(frames["1m"]["close"].iloc[-1]) if len(frames["1m"]) else None
        bot = bot if bot is not None else f.bot()
        news = f.news(now)
        d = _safe("direction", lambda: direction.read({k: frames[k] for k in ("1D", "4H", "1H")}, now, price))

        def _scout():
            ins = f.inst(key) or {}
            session = f.bot_cfg.session if f.bot_cfg is not None else _default_session()
            found = scout.find(frames, session, d, now, key)
            rows = scout.log_and_score(self.alerts_file, found, frames["5m"], now, key)
            recent = [r for r in reversed(rows) if r.get("market") == key][:12]
            models = [x for x in f.decisions(15) if (x.get("symbol") or "") == (ins.get("symbol") or "")][:6]
            return {"agent": "scout", "status": "ok", "alerts": found, "recent": recent,
                    "watching": scout.watching(frames, now), "scorecard": scout.scorecard(rows),
                    "live_models": models, "mode": "desk alerts only until a setup passes the 16-year test",
                    "headline": (f"{len(found)} new setup(s)" if found else "No new setup on the last closed bars")}

        sc = _safe("scout", _scout)
        st, _ = f._runner_state()
        tracked = (st.get("extra") or {}).get("tracked", {})
        mg = _safe("manager", lambda: manager.read(bot, tracked, frames["1m"], frames["5m"], now, news,
                                                   (f.inst(key) or {}).get("symbol")))
        rk = _safe("risk", lambda: risk_agent.read(bot, news, now, f.bot_cfg))
        rs = _safe("research", lambda: researcher.read(self.results_csv, f.bot_cfg))
        return {"enabled": True, "market": key, "time": now.isoformat(), "consensus": consensus(d, sc, rk),
                "direction": d, "scout": sc, "manager": mg, "risk": rk, "research": rs,
                "note": "Agents advise and log. They never trade, and the bot does not read them yet."}


def _default_session():
    from ..config import load_config
    return load_config("config/default.yaml").session


