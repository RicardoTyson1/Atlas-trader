# Exit upgrade + setup verdict (pre-registered 2026-12-11)

Script: `research/exit_upgrade_study.py` (pass bar fixed in its docstring before running).
Data: G = GatesFX XAUUSD.R 5m 2023-03..2026-11; C = COMEX GC 5m 2010-06..2026-11 (A 2010-18, B 2019-26).
Costs: spread + slippage + $7/lot per side. Entries and initial stop unchanged; only exits vary.

## Result: 0 of 28 exit variants pass. Keep the live exits.

| setup | exit | trades | total R | G-A | G-B | C-A | C-B |
|---|---|---|---|---|---|---|---|
| smc_ob | **base** | 4554 | -620.7 | -128.2 | +10.4 | -276.6 | -226.3 |
| smc_ob | best alt (atr3) | 4600 | -762.3 | -160.7 | -35.4 | -342.9 | -223.4 |
| donchian_1h | **base** | 1759 | **+163.6** | +16.2 | +61.6 | +30.1 | +55.7 |
| donchian_1h | be1 | 1905 | +162.8 | +16.1 | +58.0 | +29.7 | +59.0 |
| donchian_1h | atr3 | 2178 | +141.3 | +8.3 | +50.0 | +37.3 | +45.8 |
| break_retest | **base** | 581 | -39.1 | +14.0 | +8.6 | -23.1 | -38.6 |
| break_retest | tp3 | 581 | -53.9 | -13.2 | +14.5 | -23.5 | -31.6 |
| sweep_evening | **base** (half at 1R + BE) | 121 | +3.6 | 0.0 | +8.4 | +7.4 | -12.3 |

Every breakeven, profit lock, ATR trail, fixed TP (2R/3R) and half-at-2R variant had LESS total R than
the live exit for every setup. Full table: research/exit_upgrade_report.txt on the server.

## Give-back is real, but it is the price of the big runners
Base trades that reached +1.5R: median best open profit 2.4-3.9R, median banked 0.9-1.3R, i.e. 53-64%
given back, on every setup and both data sets. Locking it in cuts the few trades that run 5-15R, and
those pay for everything else, so every lock variant earns less overall.

## Setup verdict (rule: KEEP = total R > 0 in both halves of G and C; WATCH = both G halves > 0 only;
REPLACE = a G half < 0)
- donchian_trend_1h: KEEP (positive in all four halves).
- session_break_retest: WATCH (positive on the broker data, loses on 16 yrs COMEX).
- session_sweep_evening: WATCH (121 trades in 16 yrs, too few to judge; G-A has no trades).
- smc_ob (all hours): REPLACE (G-A -128R; 16 yrs -503R). Its +17R live month came mostly from 2 trades.
Replacement search: no exit variant passed, so the library's 16-yr results stand (library_16y_report.txt):
only donchian_trend_1h passes. There is no tested replacement in the current library.
