# Specialist agents (Rick, 2026-12-18)

Five agents support the bot and feed the desk. They are plain code (fast, free, testable), **read-only**,
and cover **gold only** to start (`config/desk.yaml` → `agents.markets`). They advise and log. They never
place, change or close a trade, and the bot does not read them.

| Agent | What it does | Code |
|---|---|---|
| Market direction | Daily, 4H and 1H structure (BOS / CHoCH), premium or discount in the 20-day range, one call: bullish / bearish / ranging, with the price that flips it | `atlas_trader/agents/direction.py` |
| Setup scout | Watches for Rick's setups and posts each one as a desk alert with entry, stop, TP1, TP2. Grades A+ / A / B against the direction call; alerts against the bias are dropped. Logs every alert and scores it afterwards (`state/agent_alerts.json`). Also shows the bot's own models from the Why log | `agents/scout.py`, rules in `strategies/scout_setups.py` |
| Live trade manager | Every open trade in R: R now, R locked by the stop, R to target, best R and give-back, minutes open, next liquidity level, news warning | `agents/manager.py` |
| Risk | Clear to trade or blocked, and why: daily break, weekend, cooldown after a loss, news blackout, pause, kill switch, bot offline; warns on manual trades and hedges | `agents/risk_agent.py` |
| Strategy researcher | Scorecard of every idea and the 16-year pass bar. Reads `research/scout_setups_16y_results.csv` once the study has run | `agents/researcher.py` |

## The scout's setups (exact rules in `strategies/scout_setups.py`)
- **Break and retest:** a solid 5m candle closes through the latest 1H swing high/low, price comes back to the level within 2 hours and a candle closes back on the break side. Stop beyond the retest wick.
- **Change of character:** the 5m trend flips on a solid candle closing through the last swing. Stop beyond the extreme of the move it reverses.
- **3-day trend break:** a 4H trend that ran 3+ days with 2+ breaks of structure ends with a 4H close through its last swing. Stop beyond the break candle.
- **RSI overbought / oversold:** RSI(14) 5m at 20 or below (80 or above), then a reversal candle. Target is 50% of the move into the extreme.

Targets are 2.5R unless the setup has its own. Every rule uses completed candles only (tests:
`tests/test_scout_setups.py`, `tests/test_agents.py`).

## The rule
Nothing goes on the live bot until it passes the pre-registered 16-year test **and** Rick says yes.
`research/scout_setups_16y_study.py` was written before any run: 8 configs (4 setups × with/without the
direction filter), default parameters, no tuning afterwards. Pass bar: ≥ 200 trades, total R > 0 after
costs, profit in both halves (2010-18 / 2019-26) and in 4 of 6 periods; STRONG also t ≥ 2.5.

Run it on the research copy, never the live bot's folder:
```bash
cd /opt/atlas-research
until PYTHONPATH=.:research nice -n 19 python research/scout_setups_16y_study.py --one; [ $? -eq 3 ]; do :; done
PYTHONPATH=.:research python research/scout_setups_16y_study.py --report
cp research/scout_setups_16y_results.csv /opt/atlas-trader/research/   # the desk's research panel reads it
```

## Turning it off
`config/desk.yaml` → `agents.enabled: false`, then restart `atlas-desk`. The bot is not affected either way.
