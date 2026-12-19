# Setup scout: 16-year test of Rick's four setups (2026-12-19)

Pre-registered in `research/scout_setups_16y_study.py` (2026-12-18, before any run). COMEX gold 5m,
2010-06 to 2026-11, real costs, engine exits (stop / 2.5R target; RSI: 50% of the move).
Run on the server in a separate folder (/opt/atlas-agents-study), not the live bot.

**Result: 0 of 8 pass.** No setup goes to the bot. They stay desk alerts only.

| Setup | Filter | Trades | Win % | Avg R | Total R | Older half | Newer half | + periods | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| 3-day trend break | none | 384 | 29.9 | +0.025 | +9.5 | +29.8 | −20.3 | 5/6 | FAIL (newer half negative; t 0.30) |
| 3-day trend break | direction | 123 | 30.1 | +0.027 | +3.3 | +18.7 | −15.4 | 3/6 | FAIL |
| RSI extreme | direction | 400 | 35.5 | −0.177 | −70.8 | −30.8 | −40.0 | 0/6 | FAIL |
| Break and retest | direction | 913 | 26.0 | −0.268 | −244.9 | −153.4 | −91.5 | 0/6 | FAIL |
| Change of character | direction | 1,964 | 26.8 | −0.144 | −283.5 | −144.6 | −138.8 | 1/6 | FAIL |
| RSI extreme | none | 1,642 | 32.3 | −0.265 | −435.4 | −253.5 | −181.9 | 0/6 | FAIL |
| Change of character | none | 5,247 | 26.8 | −0.139 | −729.1 | −469.3 | −259.8 | 0/6 | FAIL |
| Break and retest | none | 2,953 | 24.0 | −0.336 | −991.7 | −563.1 | −428.5 | 0/6 | FAIL |

What it says:
- The direction filter (daily and 4H agree) cut the losses by 60-85% for every setup, but it never made one profitable.
- The 3-day trend break was the only one near break-even (+9.5R over 384 trades). It made money 2010-2021 and lost
  −25.5R in 2022-2024. That is not an edge (t = 0.30).
- Break and retest and change of character on 5m lose about 0.14-0.34R a trade. These are fast, small-stop setups,
  and costs plus 2.5R targets work against them, the same finding as the 1m break-retest test.

Per the pre-registration, nothing is tuned after the run. Any new version is a new idea with its own test.
