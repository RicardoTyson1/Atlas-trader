"""Trade journal + weekly keep/drop review (demo learning mode).

Every closed trade is appended to `state/journal.csv`. Every Friday after the 17:00 New York close
the runner sends a Telegram report built here: each STRATEGY with trades, win rate, net $ and
average R, for the week and for everything since the journal began. Keep/drop is decided per
strategy only (Ricardo, 2026-11-05), not per session.

Verdict per strategy (cumulative, never automatic: Ricardo decides):
  KEEP        >= MIN_TRADES trades and average R > 0
  DROP?       >= MIN_TRADES trades and average R < 0
  collecting  fewer than MIN_TRADES trades (too early to judge)
"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path

FIELDS = ["close_time", "strategy", "symbol", "side", "entry_time", "pnl", "risk_usd", "r"]
MIN_TRADES = 30
SESSIONS = [("Asia 18-02", 18 * 60, 2 * 60), ("London 02-08", 2 * 60, 8 * 60),
            ("NY morning 08-11", 8 * 60, 11 * 60), ("NY day 11-17", 11 * 60, 17 * 60)]


def append(path: str | Path, row: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with p.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})


FILL_FIELDS = ["close_time", "position_id", "strategy", "symbol", "side", "qty", "signal_price", "fill_entry",
               "init_stop", "last_stop", "fill_exit", "pnl", "source"]


def append_fill(path: str | Path, row: dict) -> None:
    """One closed trade's prices (state/fills.csv): the price the bot saw, the broker's fills and
    the stops. source = "fills" (broker order history) or "balance" (fallback, P/L only)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with p.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FILL_FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in FILL_FIELDS})


DECISION_FIELDS = ["time", "strategy", "symbol", "side", "stop", "result", "reason"]


def append_decision(path: str | Path, row: dict) -> None:
    """One entry decision (state/decisions.csv): every signal the bot acted on or skipped, with why.
    Shown on the desk's "Why" log. Never raises: a full disk must not stop trading."""
    try:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        new = not p.exists()
        with p.open("a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=DECISION_FIELDS)
            if new:
                w.writeheader()
            w.writerow({k: row.get(k, "") for k in DECISION_FIELDS})
    except OSError:
        pass


def tail(path: str | Path, n: int) -> list[dict]:
    """Last n rows of a CSV with a header line, without reading a big file into memory."""
    p = Path(path)
    if not p.exists():
        return []
    with p.open("rb") as f:
        header = f.readline().decode()
        f.seek(0, 2)
        size, block, data = f.tell(), 8192, b""
        while size > 0 and data.count(b"\n") <= n + 1:
            step = min(block, size)
            size -= step
            f.seek(size)
            data = f.read(step) + data
    lines = [ln for ln in data.decode(errors="replace").splitlines() if ln.strip()]
    if lines and lines[0] == header.strip():
        lines = lines[1:]
    rows = list(csv.DictReader([header] + lines[-n:]))
    return rows


def load(path: str | Path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    with p.open(newline="") as f:
        return list(csv.DictReader(f))


def session_of(ts: datetime) -> str:
    m = ts.hour * 60 + ts.minute
    for name, a, b in SESSIONS:
        if (a <= m < b) if a < b else (m >= a or m < b):
            return name
    return "other"


def _stats(rows: list[dict]) -> dict:
    pnl = [float(r["pnl"]) for r in rows]
    rs = [float(r["r"]) for r in rows if r.get("r") not in ("", None)]
    return {"n": len(rows), "win": 100.0 * sum(p > 0 for p in pnl) / len(pnl) if pnl else 0.0,
            "net": sum(pnl), "avg_r": sum(rs) / len(rs) if rs else 0.0}


def weekly_report(path: str | Path, now_local: datetime) -> str:
    rows = load(path)
    tz = now_local.tzinfo
    for r in rows:
        r["_entry"] = datetime.fromisoformat(r["entry_time"]).astimezone(tz)
        r["_close"] = datetime.fromisoformat(r["close_time"]).astimezone(tz)
        r["_key"] = r["strategy"]
    week_start = now_local - timedelta(days=7)
    week = [r for r in rows if r["_close"] >= week_start]
    keys = sorted({r["_key"] for r in rows})
    lines = [f"WEEKLY REVIEW {now_local:%Y-%m-%d}: {len(week)} trades this week, {len(rows)} since the journal began."]
    w = _stats(week) if week else None
    if w:
        lines.append(f"Week: {w['win']:.0f}% wins, net ${w['net']:,.0f}, avg {w['avg_r']:+.2f}R")
    if not keys:
        lines.append("No closed trades recorded yet.")
        return "\n".join(lines)
    lines.append("Strategy: this week // since start -> verdict")
    for k in keys:
        allk = [r for r in rows if r["_key"] == k]
        wk = [r for r in week if r["_key"] == k]
        a = _stats(allk)
        verdict = ("collecting" if a["n"] < MIN_TRADES else "KEEP" if a["avg_r"] > 0 else "DROP?")
        ws = _stats(wk) if wk else None
        week_txt = f"{ws['n']} tr ${ws['net']:,.0f}" if ws else "0 tr"
        lines.append(f"- {k}: {week_txt} // {a['n']} tr, {a['win']:.0f}% win, "
                     f"${a['net']:,.0f}, {a['avg_r']:+.2f}R -> {verdict}")
    lines.append(f"Verdicts need {MIN_TRADES}+ trades. Nothing is switched off automatically.")
    return "\n".join(lines)
