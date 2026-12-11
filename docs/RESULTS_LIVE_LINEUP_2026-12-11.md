# Live lineup study, 2026-12-11 (pre-registered: research/live_lineup_study.py)

Asked by Ricardo after the month review: test cutting Asia entries (18:00-02:00 NY) for reversal_trail_1m and
donchian_trend_1h, and test switching reversal_trail_1m off. Pass rules were fixed in the script before it ran.
Data: GatesFX XAUUSD.R 5m 2023-03 -> 2026-11 (halves at 2025-01-02), 1m 2025-10 -> 2026-11, COMEX GC 1H 16 yrs.
Costs: spread + slippage + $7/lot. Exits replayed as live.

## Q1: Asia cut (standalone trades, total R after costs)

| Model | Data | Asia entries | Other hours | Verdict |
|---|---|---|---|---|
| donchian_trend_1h | GatesFX half A / B | +9.9R (22) / +34.4R (32) | +4.8R / +28.2R | **FAIL**: Asia makes money |
| donchian_trend_1h | COMEX 2010-18 / 2019-26 | -3.2R (102) / +12.3R (99) | +34.1R / +43.4R | **FAIL** |
| reversal_trail_1m | 1m, 13 months (one half only) | -20.7R (273) | -6.9R (511) | Loses at all hours; see Q2 |

Keep donchian trading 24 hours.

## Q2: one main slot, live lineup, 1m period (halves at 2026-04-19)

| Variant | Half A | Half B | Total |
|---|---|---|---|
| live (smc_ob, reversal_1m, break_retest, sweep_evening) | +24.5R (514) | -35.2R (552) | -10.7R |
| **no_reversal** | **+37.3R (174)** | **-18.4R (178)** | **+18.9R** |
| reversal_no_asia | +35.0R (393) | -29.2R (424) | +5.8R |

**PASS**: without reversal_trail the lineup earns more in both halves (+12.8R and +16.8R).
reversal_trail itself lost -13.2R and -18.6R in the slot, and blocks smc_ob entries.

## Not pre-registered (for a follow-up decision only)
smc_ob at all hours lost on the 3.7-year 5m data: half A -127.9R (571 trades), half B +8.6R (518).
Its Asia entries lost in both halves (-58.0R, -32.5R); dropping them would give -69.9R / +41.1R.
That meets the same rule as Q1, but smc_ob was not part of this pre-registration, so it is only a lead.
It also sits against its live month (+17.1R in 17 trades, Asia +1.7R).
