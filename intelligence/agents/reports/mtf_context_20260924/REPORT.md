# Frozen MTF context diagnostic

Verdict: **STOP_NO_ROBUST_NET_EDGE**

One S1-entry/fixed-exit baseline versus alignment with the last completed 30-minute candle. All PnL is in bps of underlying exposure; option costs are approximate. No portfolio-return or live-readiness claim.

Chronological split: {'early': ['2024-10-08', '2025-09-23'], 'embargo': '2025-09-24', 'evaluation': ['2025-09-25', '2026-08-20']}. Later data was previously explored; this is not a pristine holdout.

## Evaluation results

| Symbol | Extra delay | Arm | Trades | Gross | Net floor | Net middle | Net stress |
|---|---:|---|---:|---:|---:|---:|---:|
| NSE_FUT_Nifty_50 | 0 | baseline | 1666 | -0.377 | -1.326 | -1.988 | -3.607 |
| NSE_FUT_Nifty_50 | 0 | mtf30 | 882 | -0.295 | -1.243 | -1.905 | -3.525 |
| NSE_FUT_Nifty_Bank | 0 | baseline | 1753 | -0.310 | -1.259 | -1.921 | -3.540 |
| NSE_FUT_Nifty_Bank | 0 | mtf30 | 944 | -0.378 | -1.326 | -1.988 | -3.608 |
| NSE_FUT_Nifty_50 | 1 | baseline | 1591 | -0.497 | -1.446 | -2.108 | -3.727 |
| NSE_FUT_Nifty_50 | 1 | mtf30 | 859 | -0.596 | -1.544 | -2.206 | -3.826 |
| NSE_FUT_Nifty_Bank | 1 | baseline | 1683 | -0.315 | -1.263 | -1.926 | -3.545 |
| NSE_FUT_Nifty_Bank | 1 | mtf30 | 921 | -0.518 | -1.467 | -2.129 | -3.748 |

## Paired daily comparison

Positive lift can mean fewer losing trades. It does not by itself establish profitable entries. Equal weight across both indices; no-trade sessions included.

| Extra delay | Cost | Baseline/day | Filter/day | Lift/day | 95% block interval |
|---|---|---:|---:|---:|---|
| 0 | tick_floor | -9.944 | -5.288 | 4.656 | [3.672438055757087, 5.638210114816871] |
| 0 | abdi_ranaldo | -15.045 | -8.013 | 7.032 | [6.00229121932748, 8.102307513704122] |
| 0 | corwin_schultz | -27.514 | -14.672 | 12.842 | [11.640406915198257, 14.092051581338776] |
| 1 | tick_floor | -9.969 | -6.030 | 3.939 | [2.8478087347442673, 4.912361264626801] |
| 1 | abdi_ranaldo | -14.854 | -8.685 | 6.168 | [5.048693455041121, 7.20408670673783] |
| 1 | corwin_schultz | -26.793 | -15.177 | 11.617 | [10.388369095515374, 12.789940328205883] |

## Boundaries

- Protocol, source/input hashes, full early/evaluation cells, all cost/delay sensitivities, and every trade are retained alongside this report.
- Two signal constructions, four delay/arm replays, eight instrument cells and three cost scenarios each; prior five proxy rules disclosed in protocol. No parameter search or discarded variant.
- These are candle-derived flow proxies on synthetic continuous futures. Price levels, option Greeks, lot sizes, actual spreads and fills are not validated execution evidence.
- OHLC stop/target ties use stop first; planned time exits assume the fourth close. Missing-minute execution paths are rejected. Subminute latency cannot be measured from minute bars.
- Basic input validation is not a RESEARCH_CLEAN certificate. No alpha candidates, global trial-counter changes, promotion, strategy registration or config changes.
- A positive diagnostic would require fresh data and formal research/approval gates; a failed screen ends this frozen comparison without retuning.

Reproduce: `.venv/bin/python research/data/research/mtf_context_study.py --run-once`
