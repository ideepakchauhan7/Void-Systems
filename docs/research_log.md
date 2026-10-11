# VOID SYSTEMS — Research Log (archive)

The dated research log that used to live in `CLAUDE.md`, moved out on 2026-09-25 to keep that file small.
The live, filterable copy is the **Research Log** database in Notion (page "VOID SYSTEMS Research").
This file is the verbatim backup so sessions without the Notion connector can still read it.
Entries are in their original order, which is roughly but not strictly chronological.
New entries go to Notion; add them here too only if you want the repo copy to stay complete.

## Index

01. 2026-08-30 — Intraday minute-candle lake built (n/a)
02. 2026-08-30 — Upstox candles are back-adjusted, not point-in-time (Lesson)
03. 2026-09-03 — Move 3: multiple testing pooled by hypothesis family (Gate rule)
04. 2026-09-04 — Gate defects #2 and #5: capacity vs book, universe benchmark (gate 8) (Gate rule)
05. 2026-09-04 — Capacity measured on the trimmed 10% for 30+ legs (Gate rule)
06. 2026-09-04 — Gate defects #3, #4, #6, #7 (Gate rule)
07. 2026-09-04 — Gate defect #9: era_stability (gate 9) (Superseded by gate defect #14)
08. 2026-09-04 — A8c: confirmation of the h5 cell (Fails on capacity outside 500 names)
09. 2026-09-04 — Move 6: decision on A8, alpha search stops (Shelved; revised by Move 6 REVISED)
10. 2026-09-04 — Capacity may be worked over several sessions (No verdict moved)
11. 2026-09-04 — Move 6 REVISED: small book removes two objections to A8 (8/9; point_in_time later closed (2026-09-07))
12. 2026-08-30 — Candidate promotion is gate-based (ranker rules) (n/a)
13. 2026-08-30 — Bar backtester connects the lake to the gates (n/a)
14. 2026-08-30 — Bank pairs, 1-minute and daily (REJECT all)
15. 2026-09-02 — NIFTY 50 same-sector pairs, 11 years (original A4) (Superseded by A4 re-run (not reproducible))
16. 2026-09-02 — A1: overnight/intraday decomposition (REJECT 12/12 on cost)
17. 2026-09-02 — A3: cross-sectional intraday reversal (gap fade) (REJECT 3/7)
18. 2026-09-02 — A3b: entry-timing test (Effect lives in first 5 minutes)
19. 2026-09-02 — Daily lake widened to 2,442 names; point-in-time universe (Lesson)
20. 2026-09-02 — A2: cross-sectional momentum, 12 cells (REJECT 4/7; re-run as A2d)
21. 2026-09-02 — Expired-instruments history on Upstox Plus (23 months only)
22. 2026-09-02 — A1b: index cells on real rolled futures (REJECT)
23. 2026-09-02 — A11: short ATM straddles (REJECT; no signal)
24. 2026-09-02 — A11b: delta-hedged straddles (REJECT; premium real, hedge eats it)
25. 2026-09-03 — A2b: beta-hedged momentum (REJECT 4/7)
26. 2026-09-03 — A2c: forensics on A2b, benchmark was wrong (~half of alpha was breadth premium)
27. 2026-09-03 — A4 re-declared and re-run (5/7; inverted by A4b)
28. 2026-09-03 — A4b: disjoint-universe confirmation (Not confirmed, sign flips)
29. 2026-09-03 — Move 1: MCX and currency cost regime (Cheaper per unit of vol)
30. 2026-09-03 — Move 1b: MCX/currency lake (One year of history max)
31. 2026-09-03 — Move 1c: one cell on MCX silver (REJECT 2/7)
32. 2026-09-04 — A3 spread estimated from bars (A3 fails at measured spread)
33. 2026-09-04 — Move 4: earnings dates are obtainable (Unblocked A8)
34. 2026-09-04 — A8: post-earnings drift, 12 cells (6/8 MORE_RESEARCH)
35. 2026-09-04 — A8b: confirmation of A8's h21 cell (Replicates; never measurable and tradable at once)
36. 2026-09-04 — NSE bhavcopy archive; survivorship correction (Real attrition ~4.6%/10y)
37. 2026-09-05 — Order path exercised end to end (paper_smoke) (Resting-order claim superseded by MFT-027)
38. 2026-09-05 — Paper-fill flags and risk limits (n/a)
39. 2026-09-05 — Gate defect #10: span test short-span route (Gate rule)
40. 2026-09-05 — Phase 3: F&O minute data, three silent data-destroyers (Lesson)
41. 2026-09-05 — F&O minute lake built; NFO session to 15:39 (Lesson)
42. 2026-09-05 — Option spread measured off the minute lake (Options cheapest even at stress)
43. 2026-09-05 — A12: variance premium within a session (REJECT; premium intraday, lost overnight)
44. 2026-09-06 — Brokerage model corrected per instrument class (A8 h5 +48.05 bps at 5M)
45. 2026-09-06 — pit_panel: survivorship-free price panel (Attrition 2.61%/yr upper bound)
46. 2026-09-07 — A8 best cell re-run point-in-time (8/9; fails deflated_sharpe)
47. 2026-09-07 — pyarrow installed; two-interpreter root cause (Lesson)
48. 2026-09-07 — Gate defect #11: one-trial family bypass, declared lineage (Gate rule)
49. 2026-09-07 — A13: cross-sectional intraday reversal on 875 names (REJECT; re-run 2026-09-22)
50. 2026-09-09 — MFT-016: hypothesis families frozen (Approval)
51. 2026-09-16 — Family #15 approved (A14 betting-against-beta) (Approval)
52. 2026-09-16 — A14: betting-against-beta (REJECT)
53. 2026-09-16 — Family #16 approved (A15 insider drift) (Approval)
54. 2026-09-16 — A15: insider-purchase drift (REJECT 5/9)
55. 2026-09-16 — A15b: matched-control forensics on A15 (Real alpha, cannot be shorted)
56. 2026-09-16 — A8d: matched control for PEAD (Survives control; 200-name claim withdrawn in A8e)
57. 2026-09-16 — A8e: real F&O eligibility list and lot sizes (Lot floor binds at this capital)
58. 2026-09-16 — Gate defect #12: position_granularity (gate 10) (Gate rule)
59. 2026-09-16 — A2d: momentum re-run point-in-time at 5M (10/10 then demoted by gate 13)
60. 2026-09-16 — A2e: disjoint-universe confirmation of A2d; gate defect #13 (Replicates; era test fails)
61. 2026-09-16 — A2f: equal-weight ensemble of long-only cells (Fails era and deflated Sharpe)
62. 2026-09-16 — A2g: risk-adjusted momentum (10/10 then demoted)
63. 2026-09-16 — A2h: forensics on gate 9 itself (Gate 9 was a power test)
64. 2026-09-17 — Gate defect #14 approved: era_stability tests difference (4 candidates PAPER_TRADE)
65. 2026-09-21 — Gate defect #13 was inert; fixed (No verdict moved)
66. 2026-09-19 — Candidate-scoped PIT data-quality gate approved (Approval)
67. 2026-09-07 — A8 has no available confirmation (data fact) (Shelved at 8/9)
68. 2026-09-22 — A13 exit time mislabelled; re-run (REJECT 4/10)
69. 2026-09-23 — Five retail order-flow scalps on a 1-minute proxy (All fail; do not buy tick data)
70. 2026-09-24 — Historical gate session window per exchange and date (Calibration)
71. 2026-09-25 — Paper validation replays an a2mom rebalance basket (MFT-134) (Governance)
72. 2026-09-25 — Slippage sweep on a2mom_12m1_quintile_longonly (MFT-132) (Survives 20 bps; t = 2 at ~40 bps)
73. 2026-09-26 — Family #17 approved (A16 delayed FII positioning, MFT-146) (Approval)
74. 2026-09-26 — A16: delayed FII index-futures positioning (REJECT 2/10; forecast absent, closed)
75. 2026-09-26 — Family #18 approved (A17 NIFTY turn-of-month, MFT-147) (Approval)
76. 2026-09-26 — A17: NIFTY turn-of-month (REJECT 7/10; test-era effect t = 2.01, eras unstable)
77. 2026-09-26 — Gate defect #15 proposed: deflated Sharpe mixes units (Proposal; would demote a2mom)
78. 2026-09-26 — Turn-of-month shadow ledger started (MFT-149) (Forward evidence; no orders)
79. 2026-09-26 — False-discovery-rate cross-family correction proposed (MFT-150) (Proposal; changes nothing today)
80. 2026-09-26 — Portfolio-of-candidates gate proposed (MFT-151) (Proposal)
81. 2026-09-26 — Gate defect #15 applied: deflated Sharpe per observation (MFT-148) (a2mom demoted to MORE_RESEARCH 9/10; 0 promotable)
82. 2026-09-26 — The engine cannot hold a book overnight; portfolio mode proposed (ADR 0002, MFT-152) (Finding + proposal)
83. 2026-09-26 — Pilot tier proposed (MFT-153) (Proposal; would admit a2mom only)
84. 2026-09-26 — a2mom forward holdout automated (MFT-154) (Scheduled; no orders)

---

## 01 · Intraday minute-candle lake built

*2026-08-30 · Data & infrastructure · Data lake · status: Reference*

**Intraday history backfill.** The rest of the research pipeline (`data/research/backfill.py`, `agents/layer3_data/historical_data_agent.py`, `historical_interval: "day"` in `config.yaml`) is wired for daily bars, which cannot validate a signal that decays in minutes-to-hours. `data/research/intraday_backfill.py` fills that gap — it pulls 1-minute candles from the Upstox V3 historical-candle API (minute data goes back to 2022-01) into `data/lake/normalized/market_data/intraday_<unit>_<interval>/`, chunked one calendar month per request (V3's limit for ≤15-minute intervals) and resumable through the same `BackfillState`/sqlite catalog `backfill.py` uses.

```bash
python3 -m data.research.intraday_backfill --dry-run                  # resolve + chunk plan, no network
ops/scripts/intraday_data_backfill.sh --start 2022-01-01               # full backfill, default universe
ops/scripts/historical_data_quality_gate.sh                            # audit the lake before backtesting
```

As of 2026-08-30 the lake holds **5,155,796 one-minute bars** (12 instruments, 2022-01-01 → 2026-08-29, ~904 MB) and the historical gate reports `RESEARCH_CLEAN` — day completeness 0.9999, coverage 0.996. Known and accepted: 2 defective bars upstream at Upstox (both `2024-06-25T09:15`, ICICIBANK and HDFCBANK, `low > open`), and `NIFTY MID SELECT` has 1,100 days against 1,155 for the rest, which is the entire coverage shortfall.

Default universe is `config.yaml: research_data.option_chain_equities/option_chain_indices` resolved to `NSE_EQ`/`NSE_INDEX` instrument keys via the instrument master — deliberately not `config.yaml: instrument_keys`, which holds F&O contract keys that expire monthly and aren't stable identifiers to hold years of history under. Override with `--symbols`/`--segment` or `--instrument-keys` directly. Default rate is a conservative 1 req/sec (`--rps`) to stay clear of Upstox's shared "Other Standard APIs" quota (50/sec, 500/min, 2000/30min) that historical candles share with other endpoints. `data/lake/` is gitignored — this is intentionally never committed.

## 02 · Upstox candles are back-adjusted, not point-in-time

*2026-08-30 · Data & infrastructure · Data lake · status: Reference*

**Upstox candles are back-adjusted, which is not the same as point-in-time.** Verified empirically against RELIANCE's 1:1 bonus (record date 2024-10-28): both price and volume are retroactively adjusted, so returns and turnover are continuous with no artificial gap. Good for mean-reversion work, but absolute levels are rewritten with hindsight — RELIANCE "at ₹1,330" in Oct 2024 really traded at ₹2,650. Anything keyed to absolute price (₹-denominated filters, round numbers, price-level position caps) inherits lookahead. Also watch special sessions: Diwali Muhurat (e.g. 2024-11-01) is a ~1-hour session that yields ~60 minute-bars instead of ~375 and ~1/7th the usual turnover; filter those before computing ADV or bar counts.

## 03 · Move 3: multiple testing pooled by hypothesis family

*2026-09-03 · Gate change · Gates · status: Current*

**The multiple-testing correction is pooled BY HYPOTHESIS FAMILY, and cross-family selection is charged separately (Move 3, 2026-09-03).** The deflated Sharpe's benchmark is an expected maximum under a *common null*. Pooling every document in the repo estimated a dispersion driven by real differences in cost drag and instrument class rather than by luck, and returned a benchmark Sharpe of **8.14** — not a threshold for anything. It had failed every candidate in the repo for a reason unrelated to any candidate, and it grew with each study. Two changes together:

- **Trials pool within `study.study`** (documents predating that block fall back to the `alpha_name` prefix). Per-family benchmarks now run **0.33–3.50** instead of a uniform 8.14. Correlated variants of one strategy correctly attract a small penalty, because running twelve near-identical cells is not twelve independent shots at noise.
- **The required probability rises with the number of families**, `1 − (1 − 0.95)/F` — a union bound, uncapped, so breadth cannot buy a pass. **F is a live count, not a constant: it was 10 when this was written and is 13 as of 2026-09-07, so the requirement has moved 0.995 → 0.99615.** This half is not optional: splitting the pool alone *lowers* every benchmark and would be a loosening rather than a correction, which `test_splitting_the_pool_alone_would_be_more_permissive` pins.

  **The consequence is easy to miss and it should shape what gets run: every new hypothesis family raises the bar for every EXISTING candidate.** Breadth is not free here. Running one more grid tightens the requirement on everything already recorded, so the cheap move is few well-chosen pre-declared cells and confirmation of what exists — not more search. A confirmation run is the asymmetric case: it is its own family with a trial count of one, which is why A4b and A8b are structured as they are.

**Net effect: 8 candidates now pass gate 2 (all A2/A2b momentum cells), and nothing became promotable** — they still fail `sample_size` (68–72 against 100) and `point_in_time`. A4's surviving cell correctly still fails at P = 0.4455. Note what this does *not* do: A2c showed roughly half of A2b's alpha was a benchmarking error, and this gate passing it is correct — selection bias is not the same defect, and catching the other one needs the universe-benchmark gate that does not exist yet.

## 04 · Gate defects #2 and #5: capacity vs book, universe benchmark (gate 8)

*2026-09-04 · Gate change · Gates · status: Current*

**Two more gates fixed 2026-09-04 (defects #2 and #5). There are now EIGHT.**

- **`capacity` asks whether the number is survivable, not whether it was reported.** It passed on `capacity_inr > 0`, so A2b cleared it with **₹7,242 of capacity against a ₹50M book** — a strategy that cannot absorb one order was being called tradable. It now compares capacity to the book: exactly, as `gross_notional / instruments_held`, when the document reports its breadth; otherwise against `MIN_CAPACITY_FRACTION_OF_BOOK` (2%, encoding "spreadable over ~50 legs"). **The exact test is often stricter** — Move 1c's single-instrument silver book passes the 2% fallback at ₹755,507 and fails the truth, which needs the whole ₹10M through one contract. 43 of 90 candidates now fail this gate.
- **`universe_benchmark` (new, gate 8) requires a book to beat a passive hold of its own universe.** A2c measured what its absence costs: A2b scored a 500-name equal-weighted book against NIFTY 50, and ~860 bps/yr of size-and-breadth premium it merely *inherited* was reported as selection alpha. An explicit caller assertion like `point_in_time_data` — a dollar-neutral book may declare it inapplicable with a reason, but **silence fails, because silence is what produced A2b.** Where declared applicable it requires a positive excess at `t >= 2.0`; A2c's own +547 bps/yr at t = 1.36 correctly does not clear it.

The two bite together by design: an excess that is significant *only* at untradable size is caught by `capacity`. Move 1c demonstrates both — it fails capacity on the exact per-leg test, and fails the benchmark at **−413.3 bps/yr against simply holding silver**, which is the sharper statement than "not significant".

Every existing document fails gate 8, correctly: none of them stated whether they beat their own universe. That is a true description of the evidence, not a scoring artifact.

## 05 · Capacity measured on the trimmed 10% for 30+ legs

*2026-09-04 · Gate change · Gates · status: Current*

**Capacity is measured on the thinnest leg AFTER trimming the least tradable 10%, for books of 30 or more holdings (2026-09-04).** The strict minimum over every leg describes a book's single worst name rather than the book, and it *penalises breadth*: a 300-name book is likelier to contain one thin name than a 30-name one, so diversifying scored worse. `capacity_inr` still records the strict minimum and `capacity_trimmed_inr` the trimmed one; documents predating the field keep the strict verdict, so no recorded result is silently rescored. Below `MIN_LEGS_FOR_TRIMMED_CAPACITY` = 30 a decile is one or two names and the strict rule stands — **a pair is only as tradable as its least liquid side and must never be judged on a trimmed figure.** This is the one capacity change that loosens rather than tightens: it moves A8's surviving cell from ₹39,104 to ₹449,575 against ₹140,056 required, i.e. 6/8 to 7/8. It does not make A8 tradable — `point_in_time` still fails and A8b's era finding is untouched by any capacity rule.

## 06 · Gate defects #3, #4, #6, #7

*2026-09-04 · Gate change · Gates · status: Current*

**Gate defects #3, #4, #6 and #7 fixed 2026-09-04 (operator-approved; `docs/gate_proposal.md` holds the plain-English write-up).**

- **`net_edge_bps` now scales with the holding period.** The hurdle is `max(10 bps, ANNUAL_RISK_FREE_RATE x holding period)` at 6.5%/yr: 10 bps at one session, **54 at 21 sessions, 155 at 60**. A2's +879 bps over a months-long hold and A3's +9.14 over one session are no longer the same kind of number. This one applies to EXISTING documents too, because `holding_period_minutes` was already recorded — nothing new had to be measured, so it corrects a misreading rather than rewriting history, and it is strictly tighter so it cannot wrongly promote. It bites immediately: `a8pead_h21_signed_neutral` (+10.62 vs 51.94) and `a8pead_h60_graded_neutral` (+110.61 vs 140.41) now fail.
- **`sample_size` counts decisions AND calendar span.** `MIN_OBSERVATIONS` falls 100 → **30**, with a new `MIN_TEST_SPAN_YEARS` = 3.0. A2's ~70 monthly rebalances over five out-of-sample years is real evidence and the old rule failed it structurally (100 needed ~17 years); five thousand trades inside one month is not evidence and the old rule passed it.
- **The deflated Sharpe is given decision DATES, not pooled trips.** `independent_observations` defaults to `outcome.test_rebalances` — bars on which the book actually changed, the quantity `extract_instrument_trades` already names as the honest proxy for independence. For A8 that is **951 rather than 6,975**. **The correction did NOT change A8's verdict, contrary to the prediction recorded when it was proposed**: the DSR saturates at P = 1.0000 for n ≥ ~700, so above that the gate reduces to "is the observed Sharpe above the selection benchmark". That saturation is a real remaining limitation and is not fixed by counting better.
- **`universe_benchmark` compares like with like.** Where a study reports `book_exposed_fraction` and `excess_annual_bps_while_exposed` with its t, the excess is measured over the sessions the book actually held something — an event book is flat between seasons and the benchmark never is. The always-invested figure stays in the detail string so poor deployment cannot hide behind a good headline. It is not an amnesty: `a8pead_h21_graded_longonly` still fails at **−1,277.9 bps/yr while invested, t = −1.77**.

**Documents predating a field keep the rule they were judged under**, for #4, #6, #7 and capacity — a study must be RE-RUN to be re-scored, so no recorded verdict moves silently. Only #3 is retroactive, and only because it needs nothing new.

**Net effect on A8 after re-running it under all five: `a8pead_h21_graded_neutral` and `a8pead_h5_graded_neutral` reach 7/8, failing `point_in_time` alone.** Four of the twelve cells improved, four worsened, and nothing became promotable.

## 07 · Gate defect #9: era_stability (gate 9)

*2026-09-04 · Gate change · Gates · status: Superseded*

**Gate defect #9 fixed 2026-09-04 — `era_stability`, the NINTH gate, and the first one added because the set would otherwise have promoted something known to be bad.**

A8 reached 7/8 failing `point_in_time` alone, so finishing the survivorship work would have read 8/8 and `PAPER_TRADE` — while A8b had already shown its drift is essentially absent before 2020. **No gate asked, and the walk-forward cannot**: `purged_walk_forward_splits` reserves the first half of the sample so the earliest split has real training data, so every test window sits in the late era. A8's 1.736 retention and its null early era are both true and describe different periods.

So the study must measure it and **silence fails**, as with `point_in_time` and `universe_benchmark`. Both halves must be positive and the WEAKER must reach `MIN_ERA_T` = 2.0. A t-statistic scales with the square root of the sample, so an effect significant at t = 5.7 overall should read about 4 in each half — clearing 2.0 is not demanding of a stable effect, and is exactly what an era-confined one cannot do. A8 measures it on the drift profile per era rather than by re-running the book: cheap, and it asks whether the *effect* survives rather than whether one construction captured it.

**The result separates the horizons, and that is the finding:**

| cell | early spread | t | late spread | t | gate |
|---|---|---|---|---|---|
| `h5_graded_neutral` | +26.0 bps | **2.10** | +82.2 | 6.55 | ✓ **8/9** |
| `h21_graded_neutral` | +15.9 | 0.95 | +171.0 | 7.04 | ✗ 7/9 |
| `h60_graded_neutral` | −3.6 | 0.58 | +245.0 | 6.99 | ✗ 5/9 |

**The five-session drift is era-stable; the 21- and 60-session drift is not.** A8's headline cell was the 21-session one, and it is the less defensible of the two. `a8pead_h5_graded_neutral` now reaches **8/9, failing `point_in_time` alone** and is the strongest candidate the programme has.

> **Superseded 2026-09-07 as to WHICH gate fails.** The cell was re-run on the survivorship-free `pit_panel` and `point_in_time` now PASSES; it is still 8/9, but the failing gate has moved to `deflated_sharpe`. See the 2026-09-07 entry below. The era reading below also improves — early-era t goes 2.10 → 4.07 — which resolves the "read the 2.10 with suspicion" caveat in the paragraph that follows.

**Read the 2.10 with suspicion.** `MIN_ERA_T` was set to 2.0 for consistency with `MIN_BENCHMARK_T` and justified by the sqrt(n) argument above — but A8b's early-era numbers were already known when it was chosen, so the threshold was not picked blind. h5 clears it by 0.10, which is not a margin to rely on, and the honest reading is that the short-horizon effect is *plausibly* era-stable rather than demonstrably so.

## 08 · A8c: confirmation of the h5 cell

*2026-09-04 · Confirmation · A8 PEAD · status: Current*

**2026-09-04 — A8c, confirmation of the cell gate 9 promoted (`earnings_confirmation_study --holding 5`). The five-session cell fails exactly where the 21-session cell failed, so gate 9 distinguished them on a dimension that does not decide the outcome.**

Gate 9 moved the candidate from `h21_graded_neutral` (7/9) to `h5_graded_neutral` (8/9), and nothing had ever been confirmed about the h5 cell — A8b's era split, disjoint universe and capacity sweep were all run on h21. That is the A4 situation exactly: a candidate believed because a *different* configuration was tested.

**The prediction recorded before the run was wrong on its headline.** It said the early-era h5 backtest would be materially weaker, because the drift measurement already differed threefold. Instead:

| era | edge | trips | test SR | train SR |
|---|---|---|---|---|
| early, 2015-09 → 2020-07 | **+69.09 bps** | 3,731 | +2.15 | **−0.57** |
| late, 2020-07 → 2025-06 | +64.03 | 3,270 | +2.48 | +2.00 |

The backtest is nearly era-flat. **What is not flat is the measurement it is supposed to reflect**: the good-minus-bad drift spread at five sessions reads +26.0 bps (t = 2.10) early against +82.2 (t = 6.55) late. A threefold gap in the effect and no gap in the book that trades it cannot both be clean descriptions of the same thing, and which one is misleading is not established here. The early cell also carries the **negative train Sharpe** that flagged A2b's beta bug and A8's own `signed` cells, and the ranker fails it on `purged_walk_forward` accordingly.

**Capacity kills it in the same place, and that is the verdict:**

| universe | edge | trips | test SR | capacity | required |
|---|---|---|---|---|---|
| 500 (A8's own) | +55.11 | 6,759 | +2.18 | ₹449,575 trimmed | ₹370,370 — clears by **1.21×** |
| 200 | +10.79 | 2,539 | +0.37 | ₹341,978 | ₹1,020,408 ✗ |
| 100 | **+2.96** | 1,181 | +0.07 | ₹2,617,985 | ₹2,272,727 ✓ |
| late era × 200 | +3.93 | 1,244 | +0.14 | ₹341,978 | ₹1,351,351 ✗ |
| late era × 100 | **−3.17** | 561 | −0.08 | ₹2,617,985 | ₹2,941,176 ✗ |

**The whole of h5's 8/9 rests on a 500-name book whose capacity clears by 1.21×.** Narrow it to something a desk could fill and the edge falls to +2.96 bps against a 12.90 bps hurdle, and in the late era at 100 names it is negative. Same shape as h21, same conclusion, reached without the era gate's help.

Two things confirmed rather than overturned: the disjoint universe replicates again (+61.26 bps, test SR 1.62 over 7,634 trips on 556 never-top-500 names) at ₹616 of capacity; and the point-in-time corrupt-name filter moves +55.11 → **+55.28**, so that exclusion is hygiene for the h5 cell as it was for h21.

**What this says about gate 9.** It is doing what it was built for — it stopped a promotion that survivorship work would otherwise have triggered — but it separated the two cells on era significance, and era significance is not what decides either of them. Both die on capacity. A gate that ranks candidates correctly on the wrong axis is still worth having and is not a substitute for the confirmation.

**Also worth recording: the new span test in `sample_size` bit immediately.** Each era half spans about 2.4 out-of-sample years against `MIN_TEST_SPAN_YEARS` = 3.0, so both h5 era cells failed it. That was read at the time as the rule working as intended, "because half a sample is not three years of evidence" — **superseded 2026-09-05 by gate defect #10 below, which judged that reading a tautology rather than an argument.** Both cells now pass `sample_size` on 464 and 312 distinct decision dates, and `a8b_era_late_h5_graded_neutral` moved 6/9 `REJECT` → **7/9 `MORE_RESEARCH`**. See defect #10 for why that is defensible and what it costs.

## 09 · Move 6: decision on A8, alpha search stops

*2026-09-04 · Decision · A8 PEAD · status: Superseded*

**2026-09-04 — Move 6, the decision on A8, and the end of the alpha search. Spread was eliminated as a suspect; capacity is the whole verdict.**

The last open question about A8 was whether `DEFAULT_SLIPPAGE_BPS` = 2.0 was defensible across 500 names including mid-caps, and it is answerable for this universe in a way A3's never was — A3 needed minute bars the desk holds for 12 instruments, this needs only the price level.

**Corwin-Schultz on daily bars was tried first and discarded as a failed measurement.** It returned a 27–52 bps half-spread rising monotonically down the liquidity deciles, and Abdi-Ranaldo degenerated to 0.00 on every name. A 27 bps half-spread on a stock trading ₹3.7bn a day is 54 ticks and impossible. The cause is that the estimator here was built for intraday windows and omits the overnight adjustment the paper requires for daily data, so the two-day range is dominated by volatility rather than spread. **Do not reuse `spread_estimator` on daily bars without that adjustment.**

**The tick floor is valid and it settles the question.** One NSE tick is ₹0.05; a half-tick per side across A8's 550 current members is **0.40 bps median, 1.06 mean**, and only 12% of names have a floor above the 2.00 bps assumed. The assumption is optimistic in the tail and not impossible anywhere that matters. **Spread is not what kills A8.**

**So capacity is the entire verdict, and it is exact.** Trimmed capacity ₹449,575 per leg across ~135 concurrent positions supports a book of roughly **₹60M**. Above that it cannot be filled; below 500 names it stops working (+2.96 bps at 100, −3.17 in the late era at 100). Every other suspect was eliminated: cost, spread, corrupt prints, universe selection, multiple testing.

**Decision: the alpha search stops. A8 is shelved, not promoted.** It stands at 8/9 and would not deserve promotion at 9/9 — `point_in_time` bites the bad-news leg that carries most of the effect, the era measurement and the backtest disagree threefold with no explanation, and the capacity margin is 1.21× on a rule this desk deliberately loosened. Thirteen studies, 121 pre-declared cells, one result that is real and too small and too thin to trade.

## 10 · Capacity may be worked over several sessions

*2026-09-04 · Gate change · Gates · status: Current*

**2026-09-04 — capacity may be worked over several sessions, and it changed nothing here. Recorded because the reasoning that motivated it was partly wrong.**

`capacity_inr` assumed a round trip happens in a single session at 1% of median daily notional. A position held for months plainly does not: a desk works the order over days. `execution_days(holding_bars)` gives one side of the round trip `holding // 3` sessions, capped at `MAX_EXECUTION_DAYS` = 10 — build, hold, unwind, so a third of the window per side, and capped because beyond a fortnight the signal that justified the position has moved on. The parameter defaults to 1, so no recorded result moves unless its study is re-run.

**It deliberately does NOT model passive posting.** Crediting resting orders needs fill-rate assumptions this desk cannot validate, and the tick-floor work showed spreads are not reliably measurable on daily bars either. Slicing over days is arithmetic; passive fills would be invention.

**Net effect on A8: none.** A five-session hold gets **one** execution day — there is nowhere to slice it — so the shelved h5 cell's capacity is unchanged at ₹449,575 and it stays at 8/9. h21 moves to ₹2,697,449 and h60 to ₹4,495,749, and neither changes its verdict, because both were already clearing capacity under the trimmed-decile rule and fail elsewhere.

**The framing that motivated this was loose, and the correction matters more than the change.** "Everything now dies on capacity" is not right. A8 at 500 names *passes* capacity; it dies because it NEEDS 500 names — narrowing the universe to something concentrated destroys the edge (+2.96 bps at 100 names). That is a signal-breadth problem, not a fill-rate one, and no execution modelling touches it. Where this fix will bite is a monthly book like A2, whose 87-session hold earns the full 10-day credit and a tenfold capacity multiple — those documents predate the field and would have to be re-run to collect it.

## 11 · Move 6 REVISED: small book removes two objections to A8

*2026-09-04 · Decision · A8 PEAD · status: Superseded*

**2026-09-04 — Move 6 REVISED. The operator's book is small, and that removes two of the three reasons A8 was shelved. Recorded as a correction, because the original verdict was stated without checking an assumption.**

Every backtest ran at the module default of ₹50M, and Move 6 then argued that a capacity margin of 1.21× "is not a margin to put money behind". **Capacity required scales with the book and the desk's is small, so that reasoning does not apply.** At ₹5M the h5 cell needs ₹37,037 per leg against ₹449,575 available — **12× covered, not 1.21×.**

The cost objection also fails, and it is bounded rather than merely smaller. Brokerage is `min(₹20, 0.03%)` **per order**, so below the ₹66,667 breakeven the rate stops falling and the penalty plateaus at **+5.81 bps** round trip however small the book gets. Re-run at ₹5M the cell reports **+50.83 bps against a 12.85 bps hurdle** (was +55.11 at ₹50M), test Sharpe 2.01, and reaches **8/9 failing `point_in_time` alone**.

**What still blocks it, and it is now the whole list:**

> **Superseded 2026-09-07: the first item below is CLOSED and a different gate now fails.** The point-in-time work was finished and the cell re-run on `pit_panel`; `point_in_time` passes, `deflated_sharpe` fails at P = 0.82 against 0.99615. The list is still two items long and the second is unchanged. See the 2026-09-07 entry below.

- **`point_in_time` is unattested**, and it bites the bad-news leg that carries most of the effect. This is the one gate nothing in the programme has ever passed — and it is now *buildable* from the bhavcopy archive.
- **The era measurement and the backtest disagree threefold with no explanation.** The h5 drift spread reads +26.0 vs +82.2 bps across eras while the book trading it reads +69.09 vs +64.03. Gate 9 passes it on the weaker era's t = 2.10 against a 2.0 threshold chosen with those numbers in view.

**The distinction that matters: those are EVIDENCE problems, not ECONOMICS problems.** At ₹50M the objection was that the strategy could not be filled. At small capital it can be, comfortably, and what remains is that two things about it are not adequately established. One of the two is closeable.

**A floor worth stating.** Below roughly ₹2M the book holds ~135 names at under ₹15,000 each, which at a median price of ₹629 is about twenty shares. Whole-share granularity then introduces rounding the backtester does not model, and below that the backtest stops describing anything tradable. **₹5M is comfortably clear of it; ₹500k is not.**

## 12 · Candidate promotion is gate-based (ranker rules)

*2026-08-30 · Reference · Gates · status: Reference*

**Candidate promotion is gate-based, not score-based.** `agents/research/alpha_candidate_ranker.py` enforces the eight gates below as *independently mandatory* — there is no weighted score, so a flattering Sharpe cannot buy its way past missing evidence, and a missing field fails its gate rather than defaulting to permissive. `PAPER_TRADE` requires all seven; ranking among survivors is by deflated-Sharpe probability, never raw Sharpe. Thresholds live at the top of that module (`MIN_NET_EDGE_BPS`, `MIN_DEFLATED_PROBABILITY`, `MIN_OBSERVATIONS`, `MAX_WALK_FORWARD_DECAY`, `MIN_EMBARGO_BARS`); changing one is a change to the firm's risk posture, not a tuning knob.

`agents/research/alpha_statistics.py` holds the Deflated Sharpe Ratio (Bailey & López de Prado) — standard library only, no scipy. The key call is `evaluate_deflated_sharpe(sharpe, all_trial_sharpes, n_obs, skew, kurtosis)`: **pass every candidate screened as a trial, including the losers.** Dropping them understates selection bias and inflates the survivors, which is the exact failure the gate exists to prevent. Note the DSR alone will not catch a tiny sample (a 3-trade backtest can post a Sharpe of 11); `MIN_OBSERVATIONS` is what catches that, which is why the gates must stay independent.

## 13 · Bar backtester connects the lake to the gates

*2026-08-30 · Reference · Research tooling · status: Reference*

**The bar backtester is what connects the lake to the gates.** `data/research/bar_backtester.py` is the only thing that reads the candle lake and produces evidence — the C++ `backtest_runner` consumes tick/L2 replay files, and `agents/research/backtest_runner.py` reads `sample_trades` handed to it inside a proposal. Neither touches candles. The intended split is: stage 1 screens fast over bars here with purged walk-forward CV; stage 2 re-runs survivors through the C++ same-path engine for execution and risk realism. **Do not bridge candles into the tick-replay format** — synthesizing L2 books from OHLC invents microstructure the data does not contain.

Costs come from `data/research/india_costs.py`, a Python mirror of the C++ header, cross-checked against `./build/test_india_transaction_costs` in `tests/unit/test_india_costs.py`. Change a rate in the header first; the test fails if the mirror drifts.

Two things the backtester enforces that are easy to get wrong: a position decided on bar `t` earns bar `t+1`'s return (acting on the signal's own bar is the classic way a bar backtest fabricates edge), and `signal_half_life_bars()` rejects the unit-root null with a Dickey-Fuller test before reporting a half-life — a random walk samples φ≈0.9998, inside `(0,1)`, and would otherwise report a confident half-life for a series with no mean to revert to.

## 14 · Bank pairs, 1-minute and daily

*2026-08-30 · Study · Pairs · status: Current*

**Empirical results, 2026-08-30 — bank pairs (HDFCBANK/ICICIBANK/SBIN/AXISBANK). Kept because they calibrate the gates, and because re-running them is expensive.**

*1-minute bars, ~9-minute holds:* all six pairs `REJECT`. HDFCBANK/ICICIBANK over 4.5 years: gross **+₹172,565**, statutory costs **−₹1,043,027**, net **−₹1,706,448** across 3,246 trades. Gross edge **0.53 bps per round trip against a ~4 bps floor**. Inverting the signal gives exactly symmetric PnL, so the direction is right and the horizon is wrong — cost drag, not a broken signal.

*Daily bars, 8–60 day holds, 3 lookbacks × 6 pairs = 18 trials:* the cost problem is **solved** — several pairs clear the net-edge gate outright, best at **+186.72 bps**. All 18 still `REJECT`, and the binding constraint has moved:

- **Selection bias.** With 18 trials the expected best-of-N Sharpe from pure noise is **0.986**. The top candidate's out-of-sample Sharpe is 1.15, giving P(skill) = 0.62 against the 0.95 requirement. It looks compelling — positive at all three lookbacks, +187 bps, passes cost and walk-forward — and it is not distinguishable from noise.
- **Sample size.** 5–25 trades per candidate against `MIN_OBSERVATIONS` = 100. Multi-week holds over 4.5 years cannot produce more.
- **No half-life.** The Dickey-Fuller test rejects mean reversion on the daily log spread for every pair.

*Portfolio of all six pairs as ONE strategy, with an Engle-Granger cointegration screen refit on each split's training window:* **the screen admits zero pairs in all five splits.** Engle-Granger t-statistics run −1.20 to −3.06 against a −3.34 critical value; not one bank pair is cointegrated on any training window. Unscreened, the book pools to 73 trades (portfolio pooling does fix the sample-size problem) but earns +8.73 bps and a **test Sharpe of 0.06 against a train Sharpe of 1.45** — near-total out-of-sample decay.

**Validated against a relationship that should be cointegrated if any is: NIFTY Bank vs NIFTY Fin Service, which share most of their constituents, show 0.990 log-price correlation and t = −2.62 — still not cointegrated.** All six index pairs fail too. This is the correlation-vs-cointegration distinction in the actual data: these names move together without their spread being stationary, so there is nothing to revert to.

**Conclusion for this universe and period: pairs trading Indian large-cap banks is not viable, at any horizon or parameter setting.** The 1-minute result failed on costs, the daily result failed on statistics, and the screen explains both — the premise was never satisfied.

Two caveats before this is treated as settled. Cointegration tests have low power over short samples, so 4.3 years failing to reject is weaker evidence than it looks; and `engle_granger_tstat` is unaugmented (no lagged difference terms), which biases it when residual differences are serially correlated.

## 15 · NIFTY 50 same-sector pairs, 11 years (original A4)

*2026-09-02 · Study · A4 Pairs · status: Superseded*

**2026-09-02 — NIFTY 50, 11 years of daily bars (130,299 bars, 50 names, `RESEARCH_CLEAN`).** Acting on those caveats changed the answer materially. With a longer sample, a wider universe, and pairs restricted to the same sector, **cointegration is found and it is stable**: at the 1% level 4–5 of 58 same-sector pairs are admitted per split against 0.6 expected by chance, and the same names recur — `MARUTI/M&M`, `MARUTI/EICHERMOT`, `M&M/EICHERMOT`, `TCS/HCLTECH`, `TCS/INFY`, `HDFCBANK/KOTAKBANK`.

| Screen | Trades | Net edge | Test SR | Train SR | Retention |
|---|---|---|---|---|---|
| 1% | 87 | **+29.79 bps** | 0.45 | 1.49 | 0.30 |
| 5% | 188 | −0.07 bps | 0.04 | 1.66 | 0.02 |
| none | 1060 | +13.86 bps | 0.27 | 1.27 | 0.21 |

Two things to take from this. **Screen strictness is the dominant parameter** — the pairs admitted between 1% and 5% are noise, and they destroy the edge entirely (+29.79 → −0.07 bps). And **walk-forward decay is now the binding failure**: every configuration retains only 21–30% of its training Sharpe against the 70% the gate requires. All three still `REJECT`.

Restrictions on that run: the panel is 1,921 aligned days rather than the full 2,723 (the inner join is bounded by whichever name has the fewest dates), and the universe is **today's** NIFTY 50 so it is survivorship-biased, which is why `point_in_time_data` is correctly `False`.

**Re-run over a pre-declared 27-cell grid (3 screens × 3 lookbacks × 3 entry thresholds), every cell emitting a candidate document.** The earlier run reported only 3 of the configurations actually tried, which understates the trial count the deflated Sharpe corrects for. Reporting all 27 reordered the results completely — the selection-bias benchmark rose from 0.171 to **0.5295**, and:

| Candidate | Net edge | Trades | P(skill) at 3 trials | at 27 trials |
|---|---|---|---|---|
| `screen1_lb120_z20` | +91.54 bps | 57 | 0.9990 | **0.8801** ✗ |
| `screen1_lb60_z20` | +29.79 bps | 87 | 0.9865 | **0.2494** ✗ |
| `noscreen_lb20_z20` | +11.52 bps | 2229 | 1.0000 | **0.9998** ✓ |

**17 of 27 pass the net-edge gate; exactly 1 passes the deflated Sharpe.** Every high-edge candidate is small-sample and dies under the correction; the only survivor is the modest-edge, high-turnover one whose 2,229 observations make it statistically defensible.

> **Superseded 2026-09-03 — do not cite the table above as evidence.** The run that produced it was never committed: `pairs_signal.py` held the signal and screen, and nothing held the grid, the sector grouping, or the documents, so the figures were **not reproducible**. `data/research/pairs_study.py` now declares all of it and the re-run does not confirm them — `noscreen_lb20_z20` comes back at **−10.92 bps and `REJECT`** against the +11.52 bps and `MORE_RESEARCH` recorded here. The pair sets differ (83 same-sector pairs against the earlier 58, a grouping that was never written down), so these are superseded rather than contradicted. See the A4 section below.

Two rules follow, and both are easy to violate accidentally:

- **Emit a document for every configuration tried, before looking at results.** A trimmed candidate list is the one way to make the multiple-testing correction lie, and the effect is not subtle: the same candidate went from 0.9865 to 0.2494 purely because the trial count became honest.
- **A large net edge on a small sample is the signature of noise, not of a good strategy.** Ranking by edge would have promoted `screen1_lb120_z20` at +91.54 bps over 57 trades; ranking by deflated probability correctly prefers +11.52 bps over 2,229.

## 16 · A1: overnight/intraday decomposition

*2026-09-02 · Study · A1 Overnight · status: Current*

**2026-09-02 — overnight/intraday decomposition, 12-cell pre-declared grid (`data/research/overnight_study.py`).** A daily bar is two returns, not one, and they are nothing alike. Splitting the panel into an interleaved open/close series (`data/research/overnight_signal.py`) so the engine's existing `t → t+1` rule does the decomposition, over 2,720 sessions of the NIFTY 50 daily lake:

| Panel | Overnight (close→open) | Intraday (open→close) | Combined |
|---|---|---|---|
| 50 cash names, 11y | **+13.85 bps**, t = +11.47 | −6.26 bps, t = −3.76 | +7.58 bps/session (+21.0%/yr) |
| 4 indices, 4.7y | **+7.63 bps**, t = +4.19 | −2.83 bps, t = −1.24 | +4.80 bps/session (+12.9%/yr) |

**The entire drift of the Indian cash market accrues overnight, and then some — the average intraday session is negative.** At t = +11.47 this is one of the strongest gross effects the desk has measured. **All 12 cells still `REJECT`, every one on cost.** The best is index-futures-proxy overnight at **−4.36 bps** net; the same trade in cash is **−20.83 bps**, because holding equity across the close is a *delivery* trade at 22.70 bps, not an intraday one at 4.00.

Three things worth keeping:

- **The gap is a factor, not a rounding error.** The least-bad cell needs ~+21.7 bps gross to clear the net-edge gate and produces +7.63. Execution improvements move bps; this needs a multiple.
- **The per-order brokerage tax is a small-book artifact, and it is worth knowing the breakeven.** Brokerage is `min(₹20, 0.03%)` *per order*, so the flat fee applies only above **₹66,667 per order**; below that you pay 3 bps a side. A ₹1M book across 50 names is ₹20k an order and pays 10.60 bps round trip intraday against the canonical 4.00; the same book at ₹50M pays 4.00. Size each child order above the breakeven and the tax disappears — it is not a reason to prefer few instruments, it is a reason not to research at toy notional.
- **The verdict is robust to book size.** Re-run at ₹10M and ₹50M gross, the best cell moves only −4.36 → −2.67 → −2.52 bps, and the best cash cell (`cash50_intraday_revert`) reaches exactly breakeven at +0.08. Every cell still fails the +10 bps gate by a wide margin at every size tested.
- **Conditioning on the previous segment adds nothing.** AR(1) φ of the segment-return series is *negative* (−0.118 overnight, −0.036 intraday), so `signal_half_life_bars` correctly returns None — there is no exponential decay to match a holding period to, and both `revert` and `momo` underperform the unconditional hold.

Two limits on this result. The deflated-Sharpe benchmark came back at **10.14**, which is meaningless here: it is driven by the dispersion of trial Sharpes, and these trials differ by cost drag rather than by signal, so the formula's common-null assumption does not hold. The net-edge gate fails all 12 independently, so the verdict stands regardless. And the universe is still today's NIFTY 50 — `interleave_open_close` outer-joins so a 2023 listing no longer truncates the panel from 2,720 sessions to 752, but that fixes the *truncation* half of survivorship, not the *selection* half. `point_in_time_data` stays False.

## 17 · A3: cross-sectional intraday reversal (gap fade)

*2026-09-02 · Study · A3 Reversal · status: Current*

**2026-09-02 — A3, cross-sectional intraday reversal, 9-cell pre-declared grid (`data/research/reversal_study.py`).** A1 established that the intraday segment costs 4.00 bps against 22.70 for anything carried overnight, so this holds open→close and is flat by the bell — which is also what makes the short leg legal without stock borrow. Dollar-neutral by construction (each side normalised to half the gross book), ranked rather than signed, ₹5&nbsp;cr book so the per-order brokerage artifact is absent. 2,720 sessions, 50 names.

| Signal | zscore | rank | quintile |
|---|---|---|---|
| **overnight gap** | **+8.00** | +5.56 | **+9.14 bps** |
| ret1d | −5.48 | −5.45 | −4.57 |
| ret5d | −5.54 | −6.15 | −6.42 |

**Fading the overnight gap intraday is the first thing in this repo to come out net-positive after the full cost stack.** Multi-day reversal (`ret1d`, `ret5d`) is uniformly negative, so the effect is specific to the gap, not to reversal generally — consistent with A1 finding that the overnight segment is where everything happens.

It still `REJECT`s at **3/7 gates**, and the failures are worth separating:

- **Net edge 9.14 bps misses the >10 gate by 0.86.** Gross is ~17.1 bps.
- **Multiple testing kills it on its own terms.** Pooled over all 21 trials the benchmark is 10.6 (the dispersion artifact again); but even against its *own* 9 cells the benchmark is **3.50 against an observed 3.169**, so P(skill) = 0.0006. It is not distinguishable from the best of nine noise draws. Do not rescue this by narrowing the trial set.
- **No half-life:** the cross-sectional relative log price fails the unit-root rejection for most names, because a survivorship-selected universe drifts. Note this is the *right* series to test — feeding a return series to an AR(1) half-life (as the `revert` cells effectively did) is a category error, since reversal implies φ&nbsp;<&nbsp;0 and no exponential decay exists.
- **It PASSES purged walk-forward at 0.795 retention** — the first candidate here to clear that gate cleanly, against 0.21–0.30 for the pairs work.

**The binding uncertainty is the spread, and this data cannot resolve it.** Slippage sweep on the best cell: **+9.14 / +5.14 / +1.14 / −2.86 / −10.86 bps** at 2 / 4 / 6 / 8 / 12 bps per side. Breakeven is ~6.6 bps a side; clearing the gate needs ≤1.6. Entry is at the *opening print* — the single worst moment to assume a tight spread, and precisely where bid-ask bounce would manufacture exactly this result. Candles carry no bid/ask, so `DEFAULT_SLIPPAGE_BPS` is an assumption, not a measurement.

A cost sweep is a sensitivity on one hypothesis, not new hypotheses — keep those runs out of `data/analytics/` so they do not inflate the trial count.

## 18 · A3b: entry-timing test

*2026-09-02 · Forensics · A3 Reversal · status: Current*

**2026-09-02 — A3b, entry-timing test (`data/research/entry_timing_study.py`). The gap fade is an opening-print effect, and it does not survive a five-minute delay.** 8 names with 1-minute bars, 1,150 sessions, 10 pre-declared cells (5 entry times × 2 constructions) plus a 09:15 control on the same universe so the delayed entries are not compared against A3's different panel.

Where the 09:15 book's gross edge accrues inside the session:

| Slice | Mean | t |
|---|---|---|
| **09:15 → 09:20** | **+19.94 bps** | **+12.03** |
| 09:20 → 09:30 | +2.19 bps | +2.20 |
| 09:30 → 09:45 | −0.83 bps | −0.91 |
| 09:45 → 10:00 | −0.82 bps | −1.13 |
| 10:00 → 15:29 | −3.23 bps | −1.30 |

**The whole effect is in the first five minutes; the remaining five hours and twenty minutes contribute −4.88 bps.** That is a cliff, not a decay curve — the shape bid-ask bounce at the opening print predicts, and the opposite of what liquidity pressure unwinding across a session would produce. The backtests agree: the 09:15 control nets −2.14 bps on this universe and every delayed entry is worse (−8.25 at 09:20, −9.18 at 09:30, −6.98 at 10:00), i.e. after 09:20 there is no gross edge left to pay costs with.

**What this does and does not establish.** It does not prove bid-ask bounce; a genuinely fast opening-imbalance unwind would look the same in candles. It does establish that the effect is only reachable by transacting at or within five minutes of the opening print, which is exactly where the tightness of `DEFAULT_SLIPPAGE_BPS` is least defensible. **Candles cannot separate the two readings, because both generate identical OHLC — only quote data can, and the desk has none and cannot backfill it.**

Note deliberately not run: a 09:15→09:30 hold would backtest at roughly **+14 bps net** (+22.13 gross less ~8 bps of cost) and would clear the net-edge gate. No candidate document was emitted for it, because its entire value rests on the transactability assumption this study just showed is load-bearing, and a passing document sitting in `data/analytics/` would outlive the caveat. Run it only alongside recorded quote data.

## 19 · Daily lake widened to 2,442 names; point-in-time universe

*2026-09-02 · Data & infrastructure · Data lake · status: Reference*

**2026-09-02 — the daily lake widened from 50 to 2,442 NSE equities** (4,291,838 bars, 747 MB, 2015-09-01 → 2026-08-31). Daily history costs **2 requests per name** (the backfill chunks by decade), so the whole thing took ~80 minutes at the conservative 1 rps. 23 of 2,465 produced nothing, mostly ETF units with `INF`-prefixed ISINs.

**`--segment` does not widen the universe.** It only resolves `--symbols`; passed alone the backfill silently falls back to the 12-instrument default from `config.yaml: research_data`. Pass `--instrument-keys` explicitly, built from the instrument master.

**The widened lake reports `PARTIAL` from the historical gate, and that is a scoping artifact rather than a defect.** `day_coverage` comes out at 0.9674 against the 0.99 threshold, which would set `alpha_allowed=false` and block the ranker entirely — so check before writing it (`--no-write`). The shortfall is illiquid names that do not print every session: the missing dates are **scattered singletons**, not the contiguous decade-shaped holes a fetch failure would leave, and the affected names run a median of ₹0.12–1.25M a day against RELIANCE's ₹12,055M. The gate already excuses *pre-listing* absence but deliberately counts trailing absence, on the theory that early-ending data is usually a fetch failure — true for 50 blue chips, false for an all-equity tail. This is the same family as the two calibrations the gate already carries. **Do not loosen the threshold**; scope what is audited instead.

**Two gates on one path.** The historical gate defaults to `--unit minutes` and writes every unit to the same `agents/signals/research_historical_data_quality.json`. The `RESEARCH_CLEAN` signal governing the pipeline was generated over the *minute* lake, while A1/A3/A3b are daily-bar studies — so they were gated by a report about a different dataset. Same "whichever ran last redefines data quality" hazard the live/historical split warns about, recurring between units.

**`data/research/liquid_universe.py` builds the point-in-time universe.** Trailing median notional and traded-day fraction over a 126-session window, `.shift(1)` so the universe applied from date t uses data through t-1 only, monthly rebalance, with index-style hysteresis (enter at rank ≤ target, leave only past target×(1+buffer)). Over the 2,442-name lake at target 500: 128 rebalances from 2016-02, size floating 500–570.

- **The survivorship gain is the whole point: 1,162 distinct names were members at some time, and 596 of them are not members today.** A static "top 500 by today's liquidity" would have dropped every one of those 596 — more than the entire current universe of 566. That is the selection bias `point_in_time_data` has been flagging all along.
- **`min_traded_fraction` is what keeps the `day_coverage` tail out.** A microcap that printed three times in six months, each in size, has a flattering median and is untradable; ranking on notional alone would admit it.
- Buffer width trades churn against breadth: turnover per rebalance runs 2.92% / 2.11% / 1.68% / 1.20% at buffers of 0 / 10 / 20 / 40%. The 20% default cuts churn 42% for an 11% larger book. Worth taking because it is pure cost with no alpha justification — but keep it in proportion, it is ~3 bps/yr against strategy turnover that costs multiples of that.

**Round trips are counted at book level by default, which breaks for a continuously held book.** `extract_trades` measures the whole book going flat → exposed → flat — correct for the segment and reversal studies, which square off every session, and nonsense for a momentum book that is never flat: it reports **one trade for eleven years**, collapsing both the edge per round trip and the sample-size gate. `extract_instrument_trades` measures a maximal same-sign run per name instead, enabled by `run_purged_walk_forward(per_instrument_trades=True)`. `run_backtest` now attributes cost and PnL per instrument to make that possible; summing across columns reproduces the old per-bar figures exactly, so no existing result moves.

**Pooled per-name trips are not independent observations, and `observation_basis` is where you say so.** A cross-sectional book rebalances hundreds of names against one signal on the same dates, so tens of thousands of trips can share a few hundred decisions. `build_evidence_document(observation_basis="rebalances")` feeds the sample-size gate the decision count instead; documents always carry `round_trips` and `rebalances` both. Passing pooled trips as `n_observations` for a cross-sectional strategy is exactly the inflation `MIN_OBSERVATIONS` exists to catch.

**Studies resolve their universe from the lake at runtime, so widening the lake silently redefined them.** After the backfill, A1's cash cells ran on 2,442 names instead of 50 — `cash50_intraday_revert` went from −6.53 to **+40.64 bps**, which is microcap bounce, not a discovery — and `capacity_inr` fell to **₹41**, since capacity is bounded by the thinnest leg. Pin with `--universe-file` (`data/universe/nifty50_daily_universe.txt` holds the 50 names A1 and A3 were recorded on; both reproduce exactly against it). Every document now records a `universe_fingerprint`; two results are only comparable when it matches.

## 20 · A2: cross-sectional momentum, 12 cells

*2026-09-02 · Study · A2 Momentum · status: Superseded*

**2026-09-02 — A2, cross-sectional momentum, 12-cell pre-declared grid (`data/research/momentum_study.py`).** The first test of the LOW-TURNOVER regime: monthly rebalance, `EQUITY_DELIVERY` at 22.70 bps paid ~12 times a year instead of every session, on the point-in-time liquid universe (1,162 names ever a member, ~557 at a time). 3 formation windows × 2 constructions × 2 legs.

**All 12 `REJECT`, best 4/7.** But the result that matters is not the ranking — **it is that the gate set cannot evaluate a low-turnover strategy at all**, and two of the passes are unearned:

- **`net_edge_bps` is holding-period-dependent, so gate 1 is trivially cleared and means nothing here.** The best cell reports **+879 bps**, but a round trip is holding a name for *months*; the figure is a multi-month holding return, not an edge over a 22.70 bps cost. Comparing it to A3's +9.14 bps over a one-session hold is meaningless. The >10 bps rule was written for short holds and silently assumes them.
- **`MIN_OBSERVATIONS` = 100 is unreachable at monthly rebalance.** 128 rebalances exist over the whole lake; walk-forward scores the second half, so ~64–72 land in test windows. **~17 years of history would be needed to reach 100.** Every monthly strategy fails this gate structurally, regardless of merit. Do not lower the threshold — recognise that the observation unit, not the number, is what does not fit.
- **The half-life diagnostic was wrong twice before it was right, and the fixes are the reusable part.** v1 fed the gate the cross-sectional *dispersion* of formation returns — how spread out the cross-section is, not how long a signal persists. v2 varied the forward *horizon* at zero lag and waited for the IC to halve; the curves **rose** (12-1 ran −0.0135 at 1 day to +0.0515 at 89) because a longer forward window carries more return variance, so that measures accumulation, not decay — and it manufactured a 1.08-session half-life out of an IC of 0.0011. v3 holds the forward window fixed at one month and varies the **lag** between formation and measurement, which isolates staleness. An AR(1) fit on the signal itself is a fourth trap: a 12-month formation return sampled daily shares 251 of 252 sessions with the previous day's, so its autocorrelation is ~1 **by construction**.

  With it measured properly the gate now passes for the right reason on the slow cells and fails correctly on the fast one. 12-1: IC 0.0320 (t=2.25) → 0.0353 → 0.0259 → **0.0036** at 126 sessions, half-life **90**, against an 87-session hold. 6-1: IC 0.0326 (t=2.81), still 0.032 at 126, so **126+** as a lower bound. 3-1: IC 0.0202 at **t=1.84**, not significant, so **no half-life is reported at all** — `MIN_IC_T` = 2.0 exists because both earlier versions happily produced a decay curve from noise, which is precisely how this gate gets passed by a signal that never predicted anything.

What genuinely fails is worth keeping: **43 trials now**, benchmark 9.51 (the dispersion artifact again); and `point_in_time`, which for momentum is the worst bias of all — the instrument master has no delisted names, so the losers that kept losing are absent entirely, flattering the long leg and starving the short.

Two further reasons not to read the headline numbers as encouraging. **Walk-forward retention runs 1.25–2.00** — test Sharpe *exceeds* train, and since nothing is fitted that is regime, not skill: every test window sits in the post-2020 bull market. And the **`longonly` cells rank highest precisely because they carry full market beta**; their Sharpe is not comparable to a neutral book's. The short leg is not a modelling detail either — carrying a short in Indian cash equity for weeks needs SLB borrow, thin outside the largest names, unlike A3's intraday shorts which square off before the close.

Three bugs were found and fixed by running this, all of which had produced confident nonsense first (±1,000s of bps): the daily lake's decade-chunk timestamps made a joined panel carry a row per *(date, convention)* — 6,261 rows for 2,725 sessions — now normalised in `load_bars`; `longonly_weights` ignored `construction`, making two declared cells one hypothesis; and `net_edge_bps` was a plain mean of per-trade bps, which explodes when a z-scored book stakes ₹0.26 on a name near the mean. It is now notional-weighted (identical for equal-stake books) and `drop_dust` removes untradable weights at source.

## 21 · Expired-instruments history on Upstox Plus

*2026-09-02 · Data & infrastructure · Data lake · status: Reference*

**2026-09-02 — expired-instruments history is available on Upstox Plus, and the measured extent decides what it unblocks.** `data/research/expired_instruments.py` + `futures_series.py`. NIFTY 50 returns **101 expiries, 2024-10-03 → 2026-09-01 — 23 months, not years**, at 1-minute resolution, with 282 option strikes per expiry. Two API details cost time: the documented daily interval `days` returns 400 (the API wants `day`), and Cloudflare rejects urllib's default user agent with error 1010, a 403 that looks exactly like an auth failure. Public v3 historical candles need **no** token, which is why the equity backfill ran on a stale one; every expired-instruments call needs a live-mode token, and they expire daily.

**23 months unblocks per-session strategies and nothing slower.** ~480–560 sessions gives ~240–290 test round trips for something trading every session — past `MIN_OBSERVATIONS`. A6/A9/A10 hold for days-to-weeks and get a few dozen; **they stay blocked**. A11 (variance risk premium, daily rebalance) becomes testable. Note the inversion: a short window suits *fast* strategies, so options — not futures — is where this history pays.

**Splicing futures contracts end-to-end would have invented +63 bps per roll, ~21 rolls a year — roughly 1,300 bps/yr of fabricated return with a systematic sign.** `continuous_series` never computes a return across a roll: every return comes from one contract, and the series is rebuilt from returns, so levels are synthetic and returns exact. A1's segment split forces a second precaution — on a roll date the previous close belongs to the *old* contract, so the overnight return is taken against the *new* contract's own previous close (contracts overlap, so it exists). The roll rule is a fixed number of sessions before expiry; rolling on whichever contract had more volume reads the future.

## 22 · A1b: index cells on real rolled futures

*2026-09-02 · Study · A1 Overnight · status: Current*

**A1b — the six index cells re-run on real rolled futures. Every one still `REJECT`s, and the useful finding is about precision, not the verdict.**

| Cell | proxy 4.7y | proxy 23m | real futures |
|---|---|---|---|
| overnight_uncond | −4.36 | −9.96 | −10.94 |
| overnight_momo | −3.57 | −2.21 | −6.63 |
| intraday_momo | −13.95 | −10.56 | −5.41 |

Over the **matched** window the proxy-vs-real difference averages **−0.46 bps with no systematic sign** (cells range −5.17 to +5.15), so the index proxy was not systematically flattering — the caveat was right to carry but the error it warned of did not materialise. What did move things is **noise at these sample sizes**: 233–289 trades leaves individual cells unstable to roughly ±5 bps, which means A1's "least bad cell at −4.36" was never precise to two decimals. **The verdict survives anyway** — every cell sits 15–30 bps below the +10 requirement, an order of magnitude beyond the wobble. Futures do not rescue the segment strategies, and the cheapest cost floor on the desk is now measured rather than assumed.

## 23 · A11: short ATM straddles

*2026-09-02 · Study · A11 Straddles · status: Current*

**2026-09-02 — A11, short ATM straddles, 9-cell pre-declared grid (`data/research/straddle_study.py`). The first strategy on this desk to fail on SIGNAL rather than on cost.** 100 NIFTY expiries, 2024-10 → 2026-09, model-free: P&L is the change in the straddle's own quoted premium, no Black-Scholes and no implied-vol solve.

| Entry | ATM | one strike below | one above |
|---|---|---|---|
| 5 sessions | +1.1 | **+8.4** | −5.6 |
| 3 sessions | −0.6 | +4.6 | −5.3 |
| 1 session | −6.2 | −2.6 | −9.0 |

**Not one cell is distinguishable from zero** — every t-statistic falls between −1.29 and +0.79, so the best cell at +8.4 bps carries p ≈ 0.43 over 100 trades. There is no detectable variance risk premium in NIFTY weekly options over this window.

**Costs came to 1.1 bps of notional**, which settles the correction above empirically: options really are the cheapest instrument on the desk per unit of exposure. And the spread worry was wrong — sweeping option slippage from 10 to 100 bps per side of premium moves the ATM cell only from +1.6 to −1.1 bps, because a 1.5%-of-spot premium makes even a 100 bps spread worth 1.5 bps of notional. **Every earlier study died on the cost floor; this one dies on having no signal.**

Three limits, and the middle one matters most:

- 23 months and 100 expiries; walk-forward scores the second half, so ~50 land in test against a required 100. Sample size fails structurally, exactly as in A2.
- **The test is under-powered by design.** An unhedged straddle carries directional risk that swamps the volatility premium, which is why the t-statistics are near zero whatever the sign. A delta-hedged version isolates the premium and would have far better signal-to-noise — and the rolled futures series now exists to hedge with. Read this as "not detected", never as "not there".
- Volatility premia are regime-dependent; 2024–2026 contained no crash, which is when short-vol both earns most and loses everything.

## 24 · A11b: delta-hedged straddles

*2026-09-02 · Study · A11 Straddles · status: Current*

**2026-09-02 — A11b, the same nine straddle cells delta-hedged daily in futures (`black_scholes.py` + `straddle_study.py --hedged`). The premium is real; the hedge that reveals it costs more than it pays.**

A11 said "not detected, never not there", because an unhedged straddle's directional risk swamps the volatility premium. Hedging removes it, and the difference is stark:

| Pooled over 9 cells, 900 straddle-trades | Gross | SD | t |
|---|---|---|---|
| Unhedged | −0.58 bps | 91.0 | −0.19 |
| **Delta-hedged** | **+4.61 bps** | **57.4** | **+2.35** |

**Hedging cuts variance 60.2% and makes gross positive in 9 of 9 cells against 4 of 9 unhedged.** So there *is* a variance risk premium in NIFTY weekly options — the earlier null was a power problem, exactly as suspected.

**And it is not harvestable.** Delta-hedging costs **6.9–10.0 bps of notional** against a premium of 4.61, so every cell nets negative (−1.5 to −6.2 bps). That matches the a-priori estimate of 4–8 bps for hedging almost exactly. **The hedge is simultaneously what reveals the premium and what consumes it** — a third distinct failure mode, alongside the cost floor that killed the fast strategies and the gate mismatch that made the slow ones unjudgeable.

Do not over-read the t of +2.35: the nine cells share the same 100 expiries, so pooling is pseudo-replication and no individual cell exceeds t = 1.21. **The verdict does not depend on it** — even taking +4.61 bps at face value, the hedging cost exceeds it. Worth testing next: rehedging less often trades cost against tracking error and there is an optimum, but it would have to more than halve the cost to matter.

## 25 · A2b: beta-hedged momentum

*2026-09-03 · Study · A2 Momentum · status: Current*

**2026-09-03 — A2b, cross-sectional momentum with the market beta hedged out, 12-cell pre-declared grid (`beta_hedge.py` + `beta_hedged_momentum_study.py`). The hedge works exactly as intended, and what it uncovers is that A2's result was never about the market.**

A2's twelve cells split into two unreadable families: `neutral` needs SLB borrow the desk cannot get, and `longonly` ranked highest *because* it carried full market beta. Shorting NIFTY futures against the long book fixes both — no borrow, and the market component removed rather than footnoted. The cash leg pays 22.70 bps delivery, the hedge 6.10 bps futures, mixed per column. The index level stands in for the future on A1b's licence (matched-window proxy-vs-real difference −0.46 bps, no systematic sign); 11 years of daily `NSE_INDEX|Nifty 50` were backfilled for it.

**The hedge is measurably doing its job.** Realised beta of the book's own test PnL against the index:

| Book | Realised beta | Correlation | Net alpha/yr |
|---|---|---|---|
| unhedged (A2 `longonly`) | **+1.160** | +0.698 | +2,908 bps |
| `unit` hedge (short gross 1:1) | +0.182 | +0.153 | +1,861 bps |
| `beta` hedge (trailing estimate) | **+0.046** | +0.039 | +1,715 bps |

The estimated book beta averages 1.158 against a realised 1.160, so the estimator is calibrated, and `beta` mode achieves near-perfect neutrality where `unit` leaves +0.18 residual. That settles the grid's one real question: **estimating beta is worth its own error if you want neutrality**, though `unit` scores higher in raw return purely by keeping residual beta in a bull sample.

**And the alpha does not come from the market.** Regressing the index out of each book leaves residual alpha of +1,866 / +1,718 / +1,698 bps — essentially unchanged across all three. The hedge removed the market *return*, not the result. So the enormous figure A2 reported was never beta, and hedging cannot explain it away. **All 12 cells still `REJECT`, best 4/7**, failing deflated Sharpe (benchmark 8.97, the dispersion artifact again, across 61 trials), sample size (68–72 rebalances against 100 — structurally unreachable at monthly cadence, exactly as in A2) and point-in-time.

**What is left is liquidity and survivorship, and the liquidity half is measurable.** Re-running the best cell on narrower point-in-time universes (a sensitivity, deliberately not written to `data/analytics/`):

| Target size | Members | Per name | Capacity | Net alpha/yr | Realised beta | Test SR |
|---|---|---|---|---|---|---|
| 500 (declared) | 566 | ₹442k | **₹7,242** | +1,716 bps | +0.046 | +1.05 |
| 200 | 222 | ₹1.14M | ₹140,755 | +1,009 bps | +0.046 | +0.62 |
| 100 | 111 | ₹2.27M | ₹140,755 | +714 bps | +0.020 | +0.42 |
| 50 | 54 | ₹4.55M | ₹1.18M | +869 bps | +0.002 | +0.45 |

**Roughly half the headline is the illiquid tail** — the same effect that moved A1's `cash50_intraday_revert` from −6.53 to +40.64 bps when the lake widened. What survives at large-cap scale is ~+870 bps/yr at Sharpe 0.45, still too good to take at face value, and the only remaining explanation the data cannot rule out is **survivorship**: the instrument master holds no delisted names, so a name that was top-50 liquid in 2017 and died in 2020 is absent from the selection pool entirely and can never enter the book before collapsing. That is unfixable without delisted history and is precisely what `point_in_time_data=False` encodes.

Three things worth keeping beyond the verdict:

- **The capacity gate does not compare capacity to book size.** `alpha_candidate_ranker.py` passes it on `capacity_inr > 0`, so **₹7,242 of capacity for a ₹50M book PASSES**. Every A2b cell clears gate 6 on a number that says the strategy is untradable. Same family as the net-edge denominator problem: the gate asks whether the field was reported, not whether it is survivable.
- **An unbounded rolling beta produced confident nonsense first.** With `MIN_BETA_SESSIONS` at 60 of 126, a name present for under half the window is regressed against the index *masked to its own sparse sessions*; when those are quiet the denominator collapses. Book beta reached **8.687**, which would have shorted ₹434M of futures against a ₹50M cash book. The tell was in the train windows — every `beta` cell posted a *negative* train Sharpe against a positive test one. Fixed by requiring 100 of 126 sessions and **discarding** rather than clipping any |beta| > 3.0: a beta of 8.7 is a failed measurement, not a high-beta stock, and clipping keeps asserting the name is extreme when the truth is that it is unknown. After the fix train Sharpes are +0.05 to +0.67 and test alphas moved less than 0.2%.
- **`load_bars` was silently swallowing parquet read failures.** The lake mixes `.jsonl` and `.parquet` depending on whether the writing interpreter had pyarrow, and the venv does not — so an instrument whose data sits on disk returned an *empty frame* and a study would have run on a silently missing leg. It now raises. This is why the first A2b run aborted rather than reporting a hedgeless book as a hedged one.

## 26 · A2c: forensics on A2b, benchmark was wrong

*2026-09-03 · Forensics · A2 Momentum · status: Current*

**2026-09-03 — A2c, forensics on A2b's residual alpha (`benchmarks.py`; the rest is scratch analysis, deliberately emitting no candidate documents). The benchmark was wrong. Roughly half of what A2b called market-neutral alpha is a size-and-breadth premium a NIFTY 50 short does not remove.**

A2b left exactly one named suspect, survivorship, and it turned out to be innocent. Four eliminations, in order:

- **The lake is 100% survivors, and that is not a partial bias — it is total.** Of 2,442 names over 2,725 sessions, **not one stops printing before the panel ends.** Zero at every threshold from 21 to 504 sessions. The lake covers the complete `type=EQ` set from the live instrument master (2,442 of 2,465), so every currently-listed mainboard equity is present and every one survives by construction. There is nothing in-data to measure.
- **But survivorship cannot explain the number, on arithmetic.** A held name going to zero costs the book 0.93% of gross (target 500) or 9.09% (target 50). Erasing the alpha needs **21–27% of the book annihilated every year**, against a real delisting rate for top-500 NSE liquidity well under 1%. And the direction is wrong anyway: momentum's long leg buys *winners*, so a company on its way to delisting sits in the bottom quintile and would never have been held. The classic "the losers that kept losing are absent" argument bites the **short** leg, which A2b does not have.
- **Corrupt bars carry none of it.** The panel does contain impossible prints — 66 names have a close-to-close move above 50%, and 60 name-sessions move more than +200%, which NSE circuit limits make impossible. Removing every name-month that contained such a bar *while held* **raises** the alpha (+26.70% → +27.00%); removing every name that ever had one anywhere in eleven years leaves +25.66% (target 500) and **+22.50%, higher again**, at target 50. The top ten contributors max out at 16–25% daily moves, i.e. at the circuit limit and entirely plausible.
- **Concentration is not the story either, and the obvious statistic misleads.** "Top 5% of name-months supply 86–91% of the total" is a share of a *net* figure and overstates fragility badly. On the positive contributions the effective count (1/HHI) is **186 names of 400 profitable** at target 500 and 27.9 of 56 at target 50. A bootstrap resampling **by name** — the honest unit, since the book's outcome is a draw from the names it might have picked — gives a 90% interval of **[+22.7%, +30.8%]** and **[+11.2%, +31.4%]**. Neither comes near zero. (Resampling by *month* gives [+10.5%, +43.2%], which is what a naive time-series bootstrap reports and is far too wide; note the two err in opposite directions.)

**What was actually wrong is the benchmark.** A2b's realised beta of +0.046 against NIFTY 50 is true and misleading: NIFTY 50 is cap-weighted and fifty names deep, while the book is equal-weighted out of five hundred. Scored against an equal-weighted hold of its own universe over the same rebalance calendar:

| Target | Momentum book | **Equal-weight universe** | NIFTY 50 | Selection excess | t |
|---|---|---|---|---|---|
| 500 | +27.26% | **+17.17%** | +8.59% | **+10.09%** | **+2.74** |
| 200 | +20.67% | +15.20% | +8.59% | +5.47% | +1.36 |
| 50 | +19.72% | +11.91% | +8.59% | +7.81% | +1.41 |

The universe's own beta to NIFTY 50 is only **1.08**, so leverage does not explain the +8.6pp gap between holding 500 names equally and holding the large-cap index — it is a size-and-breadth premium, and shorting NIFTY 50 futures leaves every rupee of it in the book. A2b's headline decomposes as roughly **+8.6% index (correctly hedged away) + 8.6% breadth premium (not hedged at all) + 10.1% selection**.

**And the part that is genuinely momentum is significant only where it is untradable.** t = +2.74 in the 500-name universe, whose capacity is ₹7,242; t = +1.36 and +1.41 in the universes a desk could actually trade. That is the same verdict the gates reached, now with a mechanism attached rather than three failed thresholds.

Two rules follow:

- **Score a long-only book against an equal-weighted hold of its own universe, never against an index.** `data/research/benchmarks.py` does this on the strategy's own rebalance calendar. Anything else charges the selection with returns it did not generate and credits it with returns it merely inherited — and the error is worth ~860 bps a year here, which is most of the apparent result.
- **Hedge with an instrument that matches the book's breadth.** If a broad equal-weighted book is to be hedged at all, NIFTY 50 futures are the wrong contract; `NSE_INDEX|NIFTY MID SELECT` is in the lake and a blend is the obvious next construction. This is the concrete follow-up A2c leaves open.

## 27 · A4 re-declared and re-run

*2026-09-03 · Study · A4 Pairs · status: Superseded*

**2026-09-03 — A4 re-declared and re-run (`pairs_study.py` + `portfolio_half_life_bars`). The repo's best candidate was not reproducible; written down and re-run, it inverts, and a different cell takes its place.**

A4 was the only study whose module was never committed. Written down — 27 cells (3 screens × 3 lookbacks × 3 entry thresholds), a declared NSE sector grouping yielding **83 same-sector pairs**, the same 50-name daily panel over 2,720 sessions — it produces a materially different answer:

| Cell family | Pairs traded | Best net edge | Half-life | Stationary fraction |
|---|---|---|---|---|
| `screen1` (1% Engle-Granger) | 6 | +66.32 bps | 34.7 sessions | 0.50 |
| `screen5` (5%) | 14 | **+98.05 bps** | 68.3 sessions | **0.64** |
| `noscreen` | 83 | **−9.04 bps**, all nine negative | **none** | **0.25** |

**`a4pairs_screen5_lb20_z25` reaches 5/7 and `MORE_RESEARCH`** — +55.04 bps over 142 observations, passing net edge, walk-forward, half-life and capacity, failing only deflated Sharpe and point-in-time. It is now the best candidate in the repo, and unlike its predecessor it is reproducible from a committed module.

**The unscreened cells invert.** Every one is negative, `noscreen_lb20_z20` at −10.92 bps against the +11.52 recorded earlier. Do not read that as one number being wrong and the other right: the pair sets differ and the earlier grouping cannot be recovered. Read it as what an uncommitted study is worth as evidence.

**The half-life gate now does real work, and it is the reason the unscreened cells fail on more than cost.** A portfolio of pairs has a *distribution* of half-lives, not one — the pairs are independent bets and concatenating their spreads means nothing. So each traded pair is tested on its own with the same Dickey-Fuller guard the single-pair path uses, the book's figure is the **median over the pairs that demonstrably revert**, and it is **None when fewer than half of them do**. At `noscreen` only 21 of 83 pairs reject the unit-root null, so the book has no reversion horizon and the gate fails for a stated reason rather than a blank field.

Three things worth keeping:

- **An absent measurement is not a failed test, and the ranker cannot tell them apart.** A4 previously failed `signal_half_life` because the field was missing. Implementing it correctly did not rescue the candidate — it demoted it, and promoted a screened cell instead. Fixing a diagnostic to see what it says is not the same as fixing it to pass.
- **Measure the diagnostic over what the book TRADED, not what it declared.** `WalkForwardOutcome.active_units` now records which pairs a screen actually admitted per split. Scoring a 1% screen that admits six pairs against all eighty-three would describe a book that was never run.
- **The inner-join truncation recurs, and it is silent.** `align_closes` inner-joins because one pair can only act where both legs traded — correct for a pair, ruinous for a fifty-name panel: JIOFIN listed 2023-08-21, and requiring every name present cut 2,720 sessions to **752** for every pair, including ones with eleven years of common history. The first re-run reported that panel without complaint. Outer-join and gate on `MIN_NAMES_PER_SESSION`; each pair's backtest sees only its own two columns, and a missing leg yields a non-finite z-score that `positions_from_zscore` already treats as flat.

## 28 · A4b: disjoint-universe confirmation

*2026-09-03 · Confirmation · A4 Pairs · status: Current*

**2026-09-03 — A4b, out-of-sample confirmation of A4's surviving cell (`pairs_confirmation_study.py`). It does not confirm. The sign flips.**

`a4pairs_screen5_lb20_z25` reached 5/7 and `MORE_RESEARCH`, failing `point_in_time` (genuine) and `deflated_sharpe`. The second cannot be improved by more analysis of the same fifty names — the deflation exists *because* 27 configurations were screened, and re-reading the same data does not undo it. The only thing that counts as evidence rather than another trial is the strategy reproducing on names it was never searched over.

So: one cell, nothing tuned. The same 5% screen, 20-session window, 2.5σ entry, applied to the 50 most liquid NSE equities **not** in the A4 universe (`data/universe/confirmation50_daily_universe.txt`, selected by trailing notional, fund units excluded by ISIN prefix, zero overlap enforced in code).

| | A4 (own universe) | **A4b (disjoint)** |
|---|---|---|
| Net edge | +55.04 bps | **−57.62 bps** |
| Round trips | 142 | 200 |
| Test Sharpe | +0.93 | **−0.39** |
| Train Sharpe | +0.76 | +0.80 |
| Half-life | 68.3 sessions | 70.3 sessions |
| Stationary fraction | 0.64 | 0.53 |

**The reversion property survives and the profit does not.** Half-life and stationary fraction transfer almost exactly, so the pairs really do revert on the new universe — the strategy simply does not make money on them. Train Sharpe is *positive* on the confirmation universe (+0.80) against a test Sharpe of −0.39, which is the shape of a rule that fits whatever window it is shown and predicts nothing.

A4b `REJECT`s at 3/7. **The repo again has zero candidates above `REJECT` except `a4pairs_screen5_lb20_z25` itself, which this test says not to believe.**

Two things to carry forward:

- **A confirmation test is only worth running if nothing may be tuned, and that has to be enforced rather than intended.** The overlap check between the two universes is a hard failure in code, and a test asserts the confirmed cell is one A4 actually declared — a configuration invented for the confirmation would be a 28th trial wearing a 1st's label.
- **The prior was right and it was worth recording before the run.** Within A4's `screen5` family the edge rose monotonically as the trade count fell (450 trades at −2.77 bps, 308 at +9.78, 142 at +55.04), which is the small-sample signature this file already warns about. Writing the expectation down first is what makes the result informative instead of a surprise to be explained away.

Also fixed while running it: `spread_series` and `hedge_ratio` took `np.log` of raw prices, and the lake carries eight zero closes (MAZDOCK pre-listing placeholders). `log(0)` is −inf, which propagated into the rolling z-score. It degraded safely to a flat position, but a zero close is a missing price rather than a price of zero, and it is now masked before the log rather than filtered after it.

## 29 · Move 1: MCX and currency cost regime

*2026-09-03 · Measurement · Commodities & FX · status: Reference*

**2026-09-03 — Move 1: MCX and currency are a materially cheaper cost regime, and every contract tested beats NSE equity on cost per unit of volatility.** Four instrument classes added to `india_transaction_costs.h` and its Python mirror. Arithmetic and a price probe only — no study, no candidate documents, no trial budget spent.

Every one of the 107 cells assumed the equity stack. Currency derivatives carry **neither STT nor CTT**; commodities pay CTT at **a fifth** of the equity-futures STT rate. Round trip at ₹10L per leg:

| Class | bps | | Class | bps |
|---|---|---|---|---|
| **currency_futures** | **0.59** | | currency_options | 7.85 *(premium)* |
| **commodity_futures** | **2.19** | | commodity_options | 15.66 *(premium)* |
| equity_intraday | 4.00 | | equity_delivery | 22.70 |
| equity_futures | 6.10 | | equity_options | 24.06 *(premium)* |

**But statutory cost was never the binding constraint — the spread is, and the decisive figure is cost divided by daily volatility**: how much of a typical day's move one round trip consumes. Measured from live daily bars, with the spread approximated at one tick (a floor, not a measurement):

| Contract | Statutory | 1 tick | All-in | Daily vol | **Cost / vol** |
|---|---|---|---|---|---|
| **SILVER** | 1.77 | 0.04 | **1.81** | 411 bps | **0.0044** |
| GBPINR | 0.16 | 0.19 | 0.36 | 57 bps | 0.0063 |
| GOLD | 1.77 | 0.07 | 1.83 | 286 bps | 0.0064 |
| CRUDEOIL | 1.77 | 1.17 | 2.94 | 322 bps | 0.0091 |
| USDINR | 0.16 | 0.26 | 0.43 | 43 bps | 0.0099 |
| ZINC | 1.77 | 1.20 | 2.97 | 76 bps | 0.0392 |
| **NIFTY (equity intraday)** | 3.57 | 0.33 | 3.90 | 83 bps | **0.0470** |
| NIFTY futures | 5.68 | 0.02 | 5.70 | 83 bps | 0.0686 |

**Silver is 10.7× better than NIFTY intraday; even the worst commodity tested (zinc) beats it.** The mechanism differs by asset: currency wins on cost (no transaction tax at all), metals win on the tick being negligible against price (₹1 on ₹229,549 is 0.04 bps) while carrying 3–5× NIFTY's volatility.

**What this changes.** The **>10 bps minimum viable edge is an equity number**, derived from the equity floor. On a cost-per-risk basis the equivalent threshold in silver, gold or currency futures is roughly **1–3 bps per round trip**. The 31 per-session cells that died on the equity floor did so at a cost/vol of 0.047; the same arithmetic at 0.0044 is a different question entirely. **This is the first result in the programme that reopens rather than closes something.**

Four caveats, and the third is the one that costs work:

- **One tick is a floor on the spread, not a measurement.** MCX is far thinner than NIFTY. The ranking is robust where the tick is tiny (silver 0.04 bps, gold 0.07 — even ten ticks is immaterial) and **fragile for natural gas at 3.61 bps per tick**, where a three-tick spread would triple the all-in cost.
- **A lower floor is not an edge.** Nothing here says a strategy exists; it says a smaller one would suffice.
- **There is no research lake for these.** The public v3 historical endpoint serves MCX and NCD with **no token** (verified), but contracts expire monthly, so a usable series needs the rolled-continuous treatment `futures_series.py` already gives indices, extended to MCX/NCD. Expired-instrument coverage for these segments is unmeasured.
- **MCX trades a different session** — up to ~23:30 IST. The historical data quality gate judges bars against 09:15–15:30 and would flag an entire legitimate MCX session as out-of-session. Same family as the Diwali Muhurat and index-zero-volume calibrations it already carries; needs one more. *(Still open after 2026-09-24: the per-exchange session window deliberately leaves MCX unmapped, because Upstox's MCX timing history is today's rule back-applied.)*

## 30 · Move 1b: MCX/currency lake

*2026-09-03 · Data & infrastructure · Commodities & FX · status: Reference*

**2026-09-03 — Move 1b, the MCX/currency lake (`commodity_backfill.py`). Ten rolled continuous series exist; only two are long enough to research on, and the wall is structural.**

| Series | Sessions | Span | Contracts used |
|---|---|---|---|
| **MCX_FUT_SILVER** | **236** | 2025-09-16 → 2026-08-27 | 4 of 5 |
| **MCX_FUT_GOLD** | **212** | 2025-10-16 → 2026-08-27 | 4 of 6 |
| NCD_FUT_USDINR | 183 | 2025-09-26 → 2026-08-27 | 7 of 24 |
| NCD_FUT_EURINR / GBPINR | 125 | 2025-09-26 → 2026-08-27 | 7 of 24 |
| MCX_FUT_COPPER | 85 | | 1 of 5 |
| MCX_FUT_CRUDEOIL | 75 | | 3 of 6 |
| MCX_FUT_NATURALGAS | 70 | | 2 of 6 |
| MCX_FUT_ALUMINIUM / ZINC | 46 / 42 | | 1 of 5 |

**The public v3 endpoint serves MCX_FO and NCD_FO with no token — but only for contracts that have not yet expired.** An expired contract returns 400, and expired contracts also leave the instrument master. Since a contract lists roughly eleven months before expiry, the reachable history is **about one year, and no more**, no matter how the request is framed. Walk-forward scores the second half, so silver and gold yield ~120 test sessions against `MIN_OBSERVATIONS` = 100 — marginal — and **nothing else clears it at all**.

**Deeper history is not available, and the token is not the reason.** Tried 2026-09-03 with a working live-mode token — the NIFTY control returned its usual 101 expiries and RELIANCE 23, so the credential was fine. The expired-instruments API simply does not cover these segments:

| Attempt | Result |
|---|---|
| `MCX_FO\|SILVER`, `MCX_INDEX\|GOLD`, and every other format | `Invalid Instrument key`. The Upstox docs state it outright: **"Expiries is currently not available for the MCX."** |
| `NCD_FO\|1769` (a valid live USDINR contract) | **`FnO api is not supported`** — currency is excluded too |
| `NSE_COM\|1` (GOLD), `NSE_COM\|3` (SILVER) | **Works**, but returns only 3–4 expiries spanning ~3 months, *worse* than the year the public endpoint already gives free |
| NSE_COM live contracts, public endpoint | **0 bars, 0 volume.** NSE's own commodity segment does not trade, so its history would be worthless even if deeper |

**So one year is the ceiling for MCX and currency, structurally.** Only silver (236 sessions) and gold (212) are researchable at all, and only marginally: ~120 and ~106 test sessions against `MIN_OBSERVATIONS` = 100. Do not plan a grid here — a single pre-declared cell on silver is the honest size of what this data supports.

**The roll machinery earned its place immediately.** Splicing contracts end-to-end would have invented **+216.2 bps per roll in USDINR** and −25.4 in natural gas. At roughly twelve rolls a year the USDINR figure alone is ~2,600 bps/yr of fabricated return with a systematic sign — larger than the index case that motivated `futures_series.py`, because the currency curve carries the full interest-rate differential.

Four things learned that are not obvious from the docs:

- **A `from_date` before roughly 2020 is rejected with UDAPI1148 "Invalid date range"** on these segments, whatever the contract's listing date. Requesting 2015 for a 2025-listed contract fails.
- **A stale instrument master is an asset here, not a defect.** `instruments.json` is from 2026-05 and still lists contracts that have since expired; those are unreachable now, but a master refreshed *between* expiries would capture different ones. Refreshing it drops history rather than adding it.
- **A 400 on one contract must not abort its underlying.** The first build failed all ten series because each underlying's oldest contract had expired and the error was fatal. A 400 is now "not served, skip"; anything else still retries and raises, because a shorter series caused by a network blip would be a shorter *lake* with nothing downstream saying so.
- **Currency needs 24 listed contracts to yield 7 usable ones.** The far-dated expiries have not started trading, so contract count in the master is a poor proxy for coverage.

## 31 · Move 1c: one cell on MCX silver

*2026-09-03 · Study · Commodities & FX · status: Current*

**2026-09-03 — Move 1c, one declared cell on MCX silver (`silver_segment_study.py`). The prediction was written down first and it held: underpowered, no significance, and the point estimate is a bull market rather than an edge.**

One cell, not a grid — 236 sessions cannot support twelve hypotheses, and a grid's winner would be rejected by the deflated Sharpe on arithmetic before the data said anything. Unconditional long the overnight segment, parameter-free by design so nothing could be quietly fitted.

**The measurement (no candidate document, no trial budget):**

| Series | Overnight | t | 95% CI | Intraday | t |
|---|---|---|---|---|---|
| SILVER (236 sessions) | **+33.04 bps** | +1.31 | [−16.24, +82.33] | +1.64 | +0.19 |
| GOLD (212) | +12.97 bps | +0.68 | [−24.24, +50.17] | +0.35 | +0.08 |

Both metals put essentially all their drift in the overnight segment and nothing intraday — **directionally the same shape A1 found in NSE equities**, where the split was +13.85 vs −6.26 bps. Neither is significant, exactly as predicted.

**Do not read +33 bps as an edge.** Silver rose ~80% over the sample, and an unconditional segment hold on a *single* instrument over *one* year cannot distinguish "the overnight segment carries the drift" from "silver went up and most of the move happened to land overnight." With one name there is no cross-section to difference the market out of, which is the same trap A2 fell into with beta and A2c with the breadth premium. The equity result had 50 names and 2,720 sessions behind it; this has one and 236.

**The declared cell `REJECT`s at 2/7** — net edge −20.18 bps, test Sharpe −1.86 against train +1.68. It passes sample size (118 observations) and capacity, and the walk-forward inversion on 118 observations is not interpretable either way.

Two things worth keeping:

- **`capacity_inr` is meaningless on a rolled continuous series, and it fails silently.** `continuous_series` rebuilds levels from returns, so silver reads ~180 from a base of 100 while the contract really trades near ₹229,000. Anything multiplying price by volume is then wrong by that factor: capacity came back as **₹544** against a true **₹755,507**, a 1,390× error, and it *passed* the capacity gate either way. `commodity_backfill` now writes a `scale.json` sidecar beside each series and the study rescales; with no sidecar it reports no capacity rather than a wrong one. **A1b's index-futures cells used the same rolled series and carry the same defect.**
- **Writing the prediction into the module before the run is what made the null informative.** "Underpowered, expect no significance, the effect size is the point" was recorded in source and in the candidate document before any data was touched. Without that, a t of +1.31 on the desk's newest and cheapest instrument is exactly the number someone talks themselves into.

## 32 · A3 spread estimated from bars

*2026-09-04 · Measurement · A3 Reversal · status: Current*

**2026-09-04 — A3's spread, estimated from the bars we already have (`spread_estimator.py`). A3 does not clear its gate at the measured spread, and the measurement is not clean enough to close it either.**

A3's verdict turned on one unmeasured number: the half-spread at the 09:15 print. Recording quotes forward would have taken weeks of calendar time, and it was unnecessary — the spread is estimable from high/low/close alone, which is what that literature exists for. Two independent estimators plus the tick floor, on the 1-minute lake, windowed to the five minutes A3b showed carry the entire effect. **A measurement, not a hypothesis: no candidate document, no trial budget.**

| Window | Corwin-Schultz | Abdi-Ranaldo | Median **half**-spread |
|---|---|---|---|
| **09:15–09:19 (A3 entry)** | 5.27–6.93 | **0.00–5.12** | **3.13 bps** |
| 12:00–12:30 (validation) | 1.95–2.49 | 1.81–2.34 | 1.13 bps |

**The validation window is what makes the rest readable.** Mid-session the two estimators agree within ~10% across all eight names, so the implementation works on this data. At the open they diverge badly and **Abdi-Ranaldo degenerates to zero on 3 of 8 names** — the opening five minutes violates the bid-ask-bounce model both estimators assume, because it is dominated by trend as the gap is priced in.

**Reading it off A3's existing sweep** (+9.14 / +5.14 / +1.14 / −2.86 / −10.86 bps at 2 / 4 / 6 / 8 / 12 bps per side — the sweep *is* the answer once the spread is known): at 3.13 bps per side A3 nets **+6.89 bps against a required >10**. The gate-clearing boundary is ~1.6 bps per side.

**So A3 fails, and the failure is not decisive.** Corwin-Schultz is biased upward in high-volatility windows and the open is the most volatile stretch of the session, so 3.13 is an upper bound. But the correction needed to rescue A3 is exactly **2×**, and the validation window cannot bound the bias *at the open* — it measures a calm window where no such bias applies. The opening figure is 2.8× the mid-session one; how much of that ratio is spread and how much is volatility bias is precisely what these estimators cannot separate.

Two things this does settle:

- **The 09:15→09:30 variant, deliberately never run, would face the same spread.** It backtested at roughly +14 bps gross on a 2 bps assumption; at 3.13 it is not obviously above the gate either. The caveat against running it stands.
- **A short recording now has a precisely specified purpose.** Not "characterise the opening spread" but "distinguish 1.6 from 3.1 bps on eight names" — a single number with a 2× decision boundary, which needs days rather than months. That is the fallback, and it is now cheap because the question is narrow.

## 33 · Move 4: earnings dates are obtainable

*2026-09-04 · Data & infrastructure · A8 PEAD · status: Reference*

**2026-09-04 — Move 4: earnings dates ARE obtainable, free, and deep enough. A8 (PEAD) is unblocked (`earnings_calendar.py`).** Scoping only — no study run, no trial budget spent.

NSE's `corporates-financial-results` endpoint serves quarterly-results filings by date window, back past the daily lake's own 2015-09 start:

| Window | Rows | Lake names covered | Distinct events after dedup |
|---|---|---|---|
| 2016Q1 | 1,972 | 767 | 933 |
| 2020Q1 | 3,007 | 963 | 1,813 |
| 2024Q1 | 3,482 | 1,304 | **2,001** |

**Roughly 75,000 events over the lake's span**, against `MIN_OBSERVATIONS` = 100. **The sample-size wall that structurally killed A2 does not exist here** — that is the whole reason PEAD was worth scoping ahead of the other untested families.

Three fields make it usable rather than merely present:

- **`broadCastDate` is 100% populated in every year tested and carries a time** (`23-Mar-2016 17:49:41`). **66% of 2024Q1 events landed at or after the 15:30 close**, so they are not tradable until the next session's open. Getting that off by one session puts the event-day jump on the wrong side of the entry, which turns a measurement of the *drift* into a measurement of the *jump* — and would flatter the strategy.
- **`isin` is 100% populated** and joins straight onto the lake's `NSE_EQ_<ISIN>` directory names. No symbol mapping, so a rename cannot silently drop a company.
- `exchdisstime` is the better field where present but thins to 72% by 2024, so `broadCastDate` is the primary.

Two access details that cost time: NSE rejects a bare request and needs a browser user agent **plus cookies from a prior page visit**; the warm-up request itself returns **403 and that is fine**, because the cookies are set regardless. Written directly against the endpoint rather than through a community wrapper, per the rule on third-party dependencies.

Two things to handle before the study, both already implemented: a company files standalone *and* consolidated results for one quarter, and may revise later — that is **one** event, dated by the **earliest** dissemination, because that is when the market learned the number. Dating it later would place the news after the price had already moved and understate the drift.

One limit worth stating: **coverage grows over time**, 767 lake names in 2016 to 1,304 in 2024. That is a real property of the filing record rather than a defect, but the early sample is thinner and a study spanning the full period should not assume constant breadth.

## 34 · A8: post-earnings drift, 12 cells

*2026-09-04 · Study · A8 PEAD · status: Current*

**2026-09-04 — A8, post-earnings-announcement drift, 12-cell pre-declared grid (`earnings_signal.py` + `earnings_study.py`). The drift is real, large and highly significant; two cells reach 6/8 and `MORE_RESEARCH`, the best the programme has produced. It took three defective runs to get a number worth reporting, and those three are the more valuable half of this entry.**

The full backfill gives **67,564 distinct events, 2015-06 → 2025-02**. NSE's record stops dead after the Jan–Feb 2025 season — later months carry only defaulters filing years late — while the lake runs to 2026-08, so `calendar_coverage_end` cuts the panel at **2025-06-06** (the last dense season plus a full drift window). Run past it, the final walk-forward split would score a book holding nothing and call it decay. 13,102 events survive scoring and the point-in-time liquid universe, over 724 names.

**The surprise measure is the market's own reaction, not SUE** — no analyst consensus is available to this desk. Each event scores as its market-adjusted announcement-session return over the name's own trailing 60-session abnormal-return volatility, shifted one session so the reaction is excluded from the volatility it is divided by. **Entry is at the close of the reaction session**, which the backtester earns from the next bar, so the announcement jump is outside the trade by construction.

**The drift accumulates monotonically and is not outliers** (`drift_profile`, a measurement — no document, no trial spent). Horizon 0 is the jump the book never earns:

| horizon | good | bad | **spread** | median | t |
|---|---|---|---|---|---|
| **0** *(jump, not earned)* | +271.7 | −249.4 | **+521.1** | +353.4 | 107.9 |
| 1 | +14.6 | −20.3 | +34.9 | +16.7 | 7.8 |
| 5 | +9.7 | −45.4 | +55.1 | +35.0 | 6.1 |
| 21 | +10.1 | −88.2 | +98.4 | +86.7 | 5.7 |
| 60 | −92.1 | −245.2 | **+153.0** | +182.0 | 6.1 |

By 60 sessions the drift is **29% of the announcement jump**, mean and median agree, and every horizon runs t = 5.7–7.8. Note the *levels* are negative at long horizons in both legs: the event names are large caps measured against a cross-sectional mean over 2,375 names including the microcap tail, which is A2c's breadth premium again — it cancels in the spread, which is why the spread is the statistic.

**`a8pead_h21_graded_neutral` (+80.99 bps, 6,975 round trips) and `a8pead_h5_graded_neutral` (+55.11, 6,759) reach 6/8.** They pass the gates that killed everything before:

| Gate | h21_graded_neutral |
|---|---|
| net_edge_bps | +80.99 vs >10 ✓ |
| **deflated_sharpe** | **P = 1.0000 vs required 0.99545**, benchmark 1.190 over 12 trials ✓ |
| purged_walk_forward | 1.736 retention vs ≥0.70 ✓ |
| **sample_size** | **6,975 vs 100** ✓ |
| signal_half_life | 21-session hold vs 21-session horizon ✓ |
| capacity | ₹39,104/leg vs ₹140,056 needed (₹50M over 357 legs) ✗ |
| point_in_time | ✗ |
| universe_benchmark | declared inapplicable, long/short ✓ |

`graded` beats `signed` in every pairing, so the **magnitude** of a surprise carries information and not only its direction. Net edge rises with the hold (+55 → +81 → +111 bps for `graded_neutral`) because cost is paid once per event while the drift keeps accruing — the opposite of every per-session cell in this file.

**Do not read the deflated Sharpe as the strong result it looks like.** At the observed Sharpe it returns **P = 0.9822 at n = 100 and 1.0000 at n ≥ 700**, so the pass is carried by the observation count. Those 6,975 observations are pooled per-name round trips, and Indian results arrive in four seasons a year: thousands of trips share a few dozen market-wide days. They are separate decisions about separate firms, which is why `observation_basis="trades"` is right, but they are **not** independent draws and the gate is treating them as such.

**THREE DEFECTIVE RUNS FIRST. Each produced confident nonsense, and each is a trap the next event study will hit.**

- **Rescaling the live book to a constant gross every session.** Caught in design, never run. No desk resizes four hundred delivery positions because one new event fired, and charging 22.70 bps on the whole book every session is thousands of bps a year of drag the *modelling* incurs and the strategy does not.
- **Cohort budgeting — the fix that was worse than the problem.** Giving each reaction session's cohort `gross/H` to divide among its members means a company reporting on a quiet day gets up to **a hundred times** the stake of one reporting at a season peak. Bet size was set by how many *other* companies happened to file that day. `signed` cells came back at **+2,200 to +5,500 bps**; only the absurdity of the number caught it. Every event now gets the same stake, sized from the 95th percentile of concurrent live events **over the training window**, and held unchanged to expiry so turnover happens at entry and exit only.
- **67 names carrying prints NSE could not have traded, and the data-quality gate passes them correctly.** `INE959A01019` sits at ₹0.15 for six sessions then prints ₹553.35 — a **3,688× session "return"**; `INE806C01018` dips ₹153 → ₹2.85 → ₹147 for one session. 209 such bars in 4.29M. **That is a rate of 5e-5 against `CLEAN_MAX_JUMP_RATE` = 0.001, so the lake is genuinely `RESEARCH_CLEAN` by the gate's own thresholds — and those 209 bars destroyed two-thirds of this grid.** With them in, the 21-session drift spread reads **+8,361 bps at t = 1.0** (one outlier wearing a finding's clothes); without, **+98.4 bps at t = 5.7**. A rate that is negligible in aggregate is not negligible for a book holding hundreds of names for weeks. `drop_impossible_names` excludes the whole name — a single-bar spike filter cannot see a placeholder *block*, and masking the bar would leave the series asserting a level the market never traded.

  **This is a gate calibration, not a gate failure.** Do not lower `CLEAN_MAX_JUMP_RATE`; a cross-sectional book with long holds needs a per-name screen that a lake-wide rate cannot provide.
- **And a fourth, already recorded once:** capacity was first measured over names *ever* a liquid-universe member (**₹654**) rather than members *today* (**₹39,104**, median ₹2.21M). A2 hit this and wrote it down; it was reintroduced here anyway.

**What this does NOT establish, and the list is long enough to matter:**

- **`point_in_time` is False and for PEAD it bites hardest on the leg that should work best.** The drift profile shows the bad-news leg carries most of the effect (−245 bps at h60 against −92 for good news), and the instrument master holds no delisted names — so every company that announced badly and then died is absent entirely.
- **Every `longonly` cell fails gate 8, by −1,584 to −2,969 bps/yr against an equal-weighted hold of its own universe.** An event book sits in cash whenever no event is live and the benchmark never does. The gate is right to ask the passive-hold question and the honest number goes to it; `excess_annual_bps_while_exposed` is recorded beside it as a diagnostic, not as an appeal.
- The `signed` cells post **negative train Sharpe against positive test Sharpe** (retention −2.40 to −5.86). Nothing is fitted, so that is regime rather than overfitting, but it is the same shape that flagged A2b's beta bug and it is not understood here.
- The `net_edge_bps` figures for the `longonly` cells (+323 to +822 bps) are gate defect #3 again: a "round trip" at a 60-session hold is a quarter-long holding return. Read the `neutral` cells' +17 to +111 bps instead, and never beside A3's +9.14 over one session.
- The 67 excluded names are chosen using the full sample, which a live desk could not do — though a live desk would also not have received a print of ₹0.15 for a ₹553 stock.
- **No out-of-sample confirmation on a disjoint universe.** A4 reached 5/7 and A4b inverted it to −57.62 bps. That test has not been run here, and until it is, 6/8 means what A4's 5/7 meant.

## 35 · A8b: confirmation of A8's h21 cell

*2026-09-04 · Confirmation · A8 PEAD · status: Current*

**2026-09-04 — A8b, confirmation of A8's surviving cell (`earnings_confirmation_study.py`). The drift is real and it replicates on names A8 never touched — and it lives almost entirely after 2020 and in the illiquid tail. There is no point on the curve where it is both measurable and tradable.**

One cell, `a8pead_h21_graded_neutral`, taken exactly as declared; `declared_cell()` raises if anyone edits it into a configuration A8 never ran, so "nothing was tuned" is checkable rather than claimed. The era split emits documents because it is a genuine out-of-sample evaluation; the rest are **sensitivities and emit nothing**, per the rule A3's slippage sweep established.

**The era split refutes the prediction that was recorded before the run.** A8's twelve cells all share one 2015–2025 sample, and the expectation written into the module was decay, PEAD being a forty-year-old published anomaly. The opposite happened:

| era | edge | trips | test SR | train SR | h1 | h5 | **h21 drift spread** |
|---|---|---|---|---|---|---|---|
| early, 2015-09 → 2020-07 | +99.06 | 3,951 | +1.57 | **−0.85** | +9.9 (t=1.76) | +26.0 (t=2.10) | **+15.9 (t=0.95)** |
| late, 2020-07 → 2025-06 | +81.73 | 3,498 | +1.83 | +1.37 | +58.4 (t=8.77) | +82.2 (t=6.55) | **+171.0 (t=7.04)** |

**At the horizon A8 trades, the early era's drift is indistinguishable from zero.** The full-sample +98.4 bps at t = 5.72 is a blend of a null decade-half and a very strong one. The early cell's backtest still reports +99.06 bps, which is exactly the disconnect to distrust: a large edge on a measurement that is not significant, with a **negative train Sharpe against a positive test one** — the shape that flagged A2b's beta bug. The ranker agrees, failing it on `purged_walk_forward` for a non-positive train Sharpe (5/8); the late cell reaches 6/8 like its parent.

**Two eliminations, both clean.** The point-in-time corrupt-name filter — masking each name from its first impossible print rather than excluding it outright — moves the result from **+80.99 to +81.07 bps**. The exclusion is hygiene, not a load-bearing hindsight choice. And the effect is **not specific to A8's names**: on 556 names that were *never* top-500 members, the drift comes back at **h21 +119.6 bps, t = 5.16** over 12,342 events. The signal generalises.

**What kills it is that significance and capacity never hold at once.** Capacity rises as the universe narrows and the edge falls with it:

| universe | edge | trips | test SR | capacity | required | h21 drift |
|---|---|---|---|---|---|---|
| 500 (A8's own) | +80.99 | 6,975 | +1.59 | ₹39,104 | ₹140,056 ✗ | +98.4 (t=5.72) |
| 200 | +34.65 | 2,606 | +0.63 | ₹341,978 | — | — |
| 100 | **+7.91** | 1,212 | +0.10 | ₹2,617,985 | — | — |
| never-top-500 (556 names) | +45.85 | 8,270 | +0.66 | **₹616** | — | +119.6 (t=5.16) |
| **late era × 200** | +48.14 | 1,309 | +1.01 | ₹341,978 | ₹462,963 ✗ **0.74×** | **+100.5 (t=2.96)** |
| **late era × 100** | +53.10 | 589 | +0.78 | ₹2,617,985 | ₹1,086,957 ✓ **2.4×** | **+68.5 (t=1.49)** |

The last two rows are the whole verdict. Crossing the two findings — the effect is post-2020 *and* concentrated in smaller names, which in the Indian market is plausibly one phenomenon rather than two — the late era at 200 names has a significant drift and fails capacity at 0.74×; at 100 names it clears capacity 2.4× and the drift is **no longer distinguishable from zero (t = 1.49)**, on 589 trades with a negative train Sharpe. **Every configuration is either measurable or tradable, never both.** That is A2c's verdict on momentum arriving again by a different route, and it is why A8 is not promotable rather than merely un-promoted.

Three things to carry, and the last is a process point:

- **A walk-forward over one era does not test era stability.** Five purged splits all inside 2015–2025 gave 1.736 retention while half the sample carried no effect at all. The gate is doing what it says; it simply does not ask this question, and nothing else in the gate set does either.
- **The late era × 100 row is NOT a candidate.** It is a slice chosen after seeing the era result — a post-hoc cut with a flattering number on 589 observations, which is the exact signature this file warns about. It is a hypothesis for a pre-declared test, not evidence, and it emitted no document precisely so it cannot be mistaken for one.
- **The disjoint-universe test reported "no events" on its first run, and that was a bug in the test rather than a finding.** The already-universe-restricted event set was intersected with a disjoint band, which is empty by construction. `build_events` now returns the unrestricted scored events alongside the traded ones, because every sensitivity that varies the universe has to start from those.

## 36 · NSE bhavcopy archive; survivorship correction

*2026-09-04 · Data & infrastructure · Data lake · status: Reference*

**2026-09-04 — the NSE bhavcopy archive (`bhavcopy_backfill.py`), and a correction. Survivorship is REAL but far smaller than the raw counts suggest, because ISINs churn on splits.**

2,777 daily bhavcopies backfilled, 2015-06 → 2026-09, 2,783 sessions, 261 MB, free and tokenless. NSE's official end-of-day record: every security that traded on a date with OHLC, volume, turnover and ISIN. `build_notional_panel` writes it in the same npz layout `liquid_universe` uses, so a point-in-time turnover panel is a drop-in for the lake-derived one — 3,812 names against the lake's 2,442. The trading calendar is *discovered* (a 404 on a weekday is a holiday) rather than hardcoded, because a holiday list goes stale and the archive does not.

**THE CORRECTION, AND IT MATTERS.** The obvious measurement — ISINs in the archive that are absent from the lake — reads 1,370 names, 43.6% of 2015's traded universe, declining monotonically to 11.8% by 2025. That shape looks exactly like survivorship and **it is mostly not**. An ISIN changes when a company splits its stock: BAJFINANCE `INE296A01016` → `INE296A01032`, HDFCBANK `...026` → `...034`, and the same for TATASTEEL, BRITANNIA and KOTAKBANK. Every one is alive, enormous, and in the lake under its *new* ISIN. Counting them as missing counts a share split as a corporate death.

Measured properly, on the 108 most liquid names as of 2016-06-30:

| measure | count | share |
|---|---|---|
| ISIN absent from the lake | 25 | 23% |
| symbol no longer trading anywhere | 20 | 19% |
| **genuinely ceased to exist** | **~5** | **~4.6% over ten years** |

The 25 decompose into splits (alive), mergers where holders received stock rather than nothing (CAIRN into Vedanta, HDFC into HDFC Bank, BHARATFIN into IndusInd), renames, and about five real failures — JETAIRWAYS, HDIL, RCOM, RELCAPITAL, DISHTV. **That is ≈0.45%/yr, which is precisely what A2c assumed when it argued survivorship could not explain momentum's alpha. A2c's arithmetic stands.**

Both easy measures overcount in opposite directions: ISIN-based counts splits as deaths, symbol-based counts renames as deaths. Neither is the attrition rate, and quoting either as one is the mistake this entry exists to prevent.

**What the archive is good for today, and what it is not.**

- **Membership and liquidity — safe now.** Turnover is rupees exchanged and needs no corporate-action adjustment, so a point-in-time liquid universe from this panel is survivorship-free and immediately correct. At target 500 it admits 1,413 names ever-member against the lake-derived 1,162.
- **Returns — not yet.** These are raw as-traded prices. Verified on RELIANCE's 1:1 bonus, ex-date 2024-10-28: `PrvsClsgPric` 2,655.70 against a close of 1,334.35, a naive **−49.8%** "return". Upstox candles are the opposite — back-adjusted, so returns are right and levels are rewritten. **The two must never be mixed**, and nothing in the module emits a price panel precisely so one cannot be used by accident.
- **Following one company needs an identity chain.** Because ISINs churn, a study tracking a name across a split sees a delisting followed by a new listing. That map does not exist yet.

Two format eras: legacy `cm<DD><MON><YYYY>bhav.csv.zip` and UDiFF `BhavCopy_NSE_CM_..._F_0000.csv.zip`, overlapping through 2024, so the cutover sits inside the overlap where either answers rather than at an edge where neither might.

`agents/research/backtest_runner.py` supplies the evidence, but does **not** itself perform purged walk-forward CV — it passes `purged`/`embargo_bars` through from the proposal and defaults them absent, so the gate stays closed until a backtest genuinely purges with an embargo. Never set `purged: true` to make the gate pass.

## 37 · Order path exercised end to end (paper_smoke)

*2026-09-05 · Engine & paper · Engine · status: Superseded*

**2026-09-05 — the order path has now been exercised end to end, and it surfaced a limitation that matters more than the coverage gap it closed.**

`strategies/diagnostics/paper_smoke_strategy.h` is a **diagnostic, not an alpha** — registered in the factory under `paper_smoke`, constructible only when `paper_trade` is set, capped at 50 intents, one symbol. It exists because nothing that emits an intent had ever driven `strategy → OrderIntent → IExecutionGateway → RiskGate → OMS → fill`. Running the real `trading_firm` binary against a synthetic replay gives **2 orders, 49 requote amends, 1 fill** — the requote/amend path that had been live and untested since the OBI strategy was deleted.

**A RESTING ORDER CAN NEVER FILL IN PAPER MODE.** `PaperExecutionGateway::maybe_fill` is called only from `submit`; `amend` merely reprices the OMS record, and nothing re-evaluates an open order against later books. An order either is marketable at the instant it is submitted or it never trades, however far the market subsequently moves through it. Two consequences:

- **Passive posting cannot be validated in paper at all.** A strategy that rests limits would report zero fills no matter how good it was, and the execution-scheduling work CLAUDE.md recommends (child-order slicing, passive posting) therefore has no paper harness today. This is a bigger gap than the optimistic-fill flags below.
- `crosses_limit` under `paper_limit_fill_requires_price_through` needs the limit **strictly through** the touch — buying *at* the ask does not fill. That is correct and conservative, and it is why the smoke strategy prices one full spread through when it deliberately takes liquidity.

> **Superseded 2026-09-10 (MFT-027), and not noticed here until 2026-09-24.** `PaperExecutionGateway::reevaluate_open_orders` now re-checks every open order against each new book, so **a resting paper order DOES fill** once the market trades through it, subject to the same strictly-through rule. The two consequences above and the `min_fill_rate` note below no longer hold as written: passive posting has a paper harness. The stale belief cost something real — `paper_smoke` kept a second, crossing order "because the quote can never fill", and on 2026-09-24 (MFT-101) both filled, ending long 2 from a strategy meant to hold 1. Fixed: the cross now reprices the one resting order (`test_paper_smoke_holds_at_most_one_share`).

**Three engine defects fixed while doing this**, all of which made a safety guarantee untrue rather than merely untested:

- `make_strategy` ignored its name argument entirely — there was no dispatch structure at all. It now dispatches and remains fail-safe: an unrecognised name, or a diagnostic name in a **live** config, still yields `ObserveOnlyStrategy`.
- `is_supported_strategy` was dead code called only from the unit tests, so a config naming an unconstructible strategy ran observe-only in silence — exactly what the factory comment promised would not happen. Now called from all three construction sites. Note it must be emitted **after `logger_.start()`**: the first version logged from the constructor, where the writer thread does not yet exist, and the warning was silently dropped.
- **`observe_only` was parsed, hot-reloadable, set `true` in `config.yaml`, and enforced nowhere.** The empty strategy library was the only thing making it true in practice. It now guards the `on_book` call, checked inside the loop because config is hot-reloadable.

**Two known coverage gaps from the mid-frequency rebase**, both waiting on the first new strategy:

- **`latency_regression.cpp` measured `rdtsc` overhead rather than the code under test — FIXED 2026-09-04.** Its `full_pipeline` loop consumed nothing, so `-O3` deleted the body and reported a p99 of **16 ns, lower than the 48 ns of `tick_parse` which is its own first stage**. The other three benchmarks accumulate into a `volatile sink` for exactly this reason; that one and `memory_pool` did not. With the outputs consumed, `full_pipeline` reads **179 ns** — above the sum of its stages, which is what a pipeline must be.

  Two things it still does NOT do, both now stated in the source. Its thresholds (5,000 / 100,000 ns) remain loose enough to pass almost anything, so it detects catastrophe rather than regression. And **the SPSC benchmark runs producer and consumer on the SAME THREAD**, so there is no cross-core cache-line handoff — which is the entire cost of a real queue. It prints 1.75 billion msg/sec and that figure must never be quoted as a production capability; it is an upper bound on a degenerate case. The average now prints as `0.5706` rather than the `0` integer division produced, because "0 ns" reads as a broken measurement rather than a fast one.
- **The engine's requote/amend and `quote_cooldown_ms` paths — COVERAGE RESTORED 2026-09-05.** The two tests deleted with the OBI strategy are back, driven by `paper_smoke`: `test_strategy_requotes_existing_order_instead_of_hitting_open_cap` (one submit, then repricing in place as the bid walks, with `max_open_orders: 1` never contended) and `test_quote_cooldown_limits_requotes`. The cooldown test carries a **positive control** — the same moving book with the cooldown off must produce amends — so a strategy that silently emitted nothing cannot pass it. Note `obi_snapshot_msg` varies only the ask, so a bid-priced quote would emit once and never requote; `moving_bid_snapshot` walks the bid instead.

## 38 · Paper-fill flags and risk limits

*2026-09-05 · Engine & paper · Engine · status: Current*

**2026-09-05 — the paper-fill flags were dishonest in `config.yaml` and honest in the code, and one of them does nothing at all.**

`infrastructure/config/config.h` already defaults to `paper_limit_fill_requires_price_through = true` and `min_fill_rate = 0.05`. **`config.yaml` overrode both to the permissive value** (`false` and `0.0`), so the file, not the engine, was what made paper P&L beat reality and disabled the fill-rate anomaly check. Both now match the code's own defaults. The smoke run reproduces unchanged under them — `orders=2, fills=1, amends=98 over two runs` — which is the point: the end-to-end fill was demonstrated under the conservative settings, not bought with the permissive ones.

**`paper_market_slippage_bps` is inert for limit orders, and a mid-frequency strategy will use limits.** `maybe_fill` applies `apply_slippage` only on the `fill_on_ltp_` **market**-order branch; a marketable limit fills at `intent.price` and a crossing limit without `fill_on_ltp` fills at the opposite touch. Verified rather than assumed — the fill price is `10260` paise at both 0 and 2 bps. It is set to 2 to match research's `DEFAULT_SLIPPAGE_BPS`, but **do not read a paper limit-order fill as slippage-modelled**; it is not.

**`min_fill_rate: 0.05` now interacts with the resting-order defect above, and the interaction is correct but will surprise.** `RiskGate` starts checking after 20 submits, and a passive strategy in paper can never fill — so the *first passive strategy tested will be rejected with `FillRateAnomaly`* after its twentieth order. That is the anomaly detector working; it is also a second reason passive posting has no paper harness.

**Risk limits are now deliberate rather than token-sized, and the shapelessness is unfixed.** `max_position_qty` 10 → **100**, `max_single_order_qty` 2 → **25** (four child slices per name), `max_order_value` ₹500,000 → **₹50,000** — sized against the ₹5M book Move 6 revised settled on, whose per-name stake is ~₹37,000 across ~135 legs. `max_gross_exposure` stays at **₹2M** and `daily_loss_limit` at **₹15,000**: raising a limit is a loosening and nothing trades yet, so that decision waits for a strategy. **A quantity cap cannot express a notional book** — 100 shares is ₹63,000 in a median ₹629 name and ₹10,000 in a ₹100 one, so the cap binds hardest exactly where it matters least. `RiskGate` has no per-name notional cap, no holding-time cap and no overnight guard; the values above are a tightening, not a fix.

## 39 · Gate defect #10: span test short-span route

*2026-09-05 · Gate change · Gates · status: Current*

**2026-09-05 — gate defect #10, the span test. THE ONLY CHANGE TO THE GATE SET THAT LOOSENS IT, and it moved a recorded verdict. Both facts are the reason this entry is long.**

`MIN_TEST_SPAN_YEARS` = 3.0 was written against daily bars and monthly rebalances, where three out-of-sample years is cheap. It is not cheap everywhere: **the expired-options record starts 2024-10, so the whole F&O sample is 23 months and walk-forward scores half of it. No F&O study could ever pass, whatever it found.** That is a gate closing an instrument class rather than judging a candidate — structurally the same failure `MIN_OBSERVATIONS` = 100 had for monthly strategies, and it had to be settled on its merits *before* any F&O study ran against it rather than after one failed.

Span was protecting two different things and only one still needs it. **Clustering** — 5,000 trades inside one month — is real, and `MIN_TEST_SPAN_YEARS_FLOOR` = 1.0 stops it with no appeal available. **Regime coverage** was span's other job, and span was the only test of it when the rule was written. It no longer is: **gate 9 (`era_stability`) splits the sample and requires the weaker half to stand alone.** A 1.5-year sample gives two ~9-month eras — a weak regime test, but a measured one rather than one assumed from the calendar.

So below 3.0 years there is now **one alternate route, with three conditions that must all hold**: span at or above the 1.0-year floor; `independent_observations` (**distinct decision dates, never pooled trips**) at or above `MIN_DECISION_DATES_SHORT_SPAN` = 120; and the document must report both, because silence keeps the strict rule. 120 is anchored, not round — a year is ~252 sessions and walk-forward scores half, so the route is open only to a strategy that decided on very nearly every session of a test window at least a year long. **A monthly book over 18 months has 18 decisions and cannot use it, correctly**, because span is the right question to ask of a monthly book. `test_pooled_trips_cannot_open_the_short_span_route` pins the other half: A8's 6,975 per-name trips cluster into a few dozen reporting seasons and must not open this door.

**What it cost, stated plainly. Two documents moved and one verdict changed.** `a8b_era_early_h5_graded_neutral` stays `REJECT` (5/9, still failing its negative train Sharpe). **`a8b_era_late_h5_graded_neutral` moved 6/9 `REJECT` → 7/9 `MORE_RESEARCH`**, now failing `capacity` and `point_in_time` only. Nothing became promotable; the corpus is still 107 candidates and **0 promotable**.

Three things about that movement, because it is the sharpest test of whether this change was right:

- **It is defensible on its own merits, independent of F&O.** 312 distinct decision dates over 2.44 years is *denser* evidence than A2's 70 monthly rebalances over 5.4 years, which passes. The old rule ranked those two the wrong way round.
- **It fails `capacity` by half a percent** — ₹473,749 available against ₹476,190 required — and that is at the module default of ₹50M. At the small book Move 6 revised settled on it clears ~10×, which puts this cell in the same position as its parent: **8/9 on capital this desk actually has, failing `point_in_time` alone.** That is the same effect sliced, not a new finding, and must not be read as one.
- **The perverse incentive was checked and does not bite here.** If splitting a sample can convert a span failure into a pass, gate 9's own machinery could manufacture `sample_size` passes. It cannot gain anything in this case — the parent `a8pead_h5_graded_neutral` already passes on its full span, so the split cells are strictly weaker documents. Watch for it where a parent fails span and its halves would not.

## 40 · Phase 3: F&O minute data, three silent data-destroyers

*2026-09-05 · Data & infrastructure · Data lake · status: Reference*

**2026-09-05 — Phase 3, F&O minute data. Three silent data-destroyers were in the path before a single bar was fetched, and none of them would have raised anything.**

- **`Client.candles` called `.dt.normalize()` on every timestamp and then deduplicated.** A `1minute` request would have returned a **daily** series — one bar per session, the other 374 discarded — with no error anywhere. The normalize is *correct* for `day`, where one bar per session is the invariant the daily lake needs, so it now applies only there. `is_daily_interval` is a whitelist (`day`/`week`/`month`) rather than a `"minute" in interval` test: an unrecognised interval is treated as intraday, because keeping too much resolution is recoverable and flattening a minute series is not.
- **`options_backfill` wrote `ts` as `"%Y-%m-%d"`**, throwing the time away again immediately *after* the client preserved it.
- **The daily and minute lakes shared one out-dir and one `expiry=<date>.jsonl` naming scheme.** With the new resume-by-file default, a minute run into the daily directory would have **skipped every expiry and reported success having fetched nothing**. Output is now interval-scoped (`options/1minute/`), and resume exists because a minute pull is thousands of requests on a token that expires daily.

**`continuous_minute_series` is a sibling of `continuous_series`, not a patch to it.** The daily one decomposes each *row* into an overnight and an intraday segment, which is only meaningful when a row is a session; on a minute index it reads 375 overnight gaps a day (`test_the_daily_construction_treats_every_minute_as_its_own_session` pins that it produces >3 rows per calendar session). The minute version keeps the invariant that matters — **every return is measured between two bars of the same contract** — as a plain bar-to-bar close return, which subsumes the daily version's special overnight handling. **Rolls happen at a session boundary, never mid-session**, and the roll flag is set on the session's first bar only so roll counts stay meaningful. Levels stay synthetic; each bar's open/high/low is rescaled by the same factor as its close, so intrabar shape survives exactly.

**The historical gate is unit-scoped, and this one was blocking the whole repo.** Every unit wrote the same three paths, so auditing the minute lake silently redefined data quality for the daily-bar studies the ranker gates on — the "two gates on one path" hazard, recurring between units. Artifacts are now `historical_data_quality_<unit>_<interval>_*`, and **the canonical governing signal is written only on `--promote-signal`**. That default is not tidiness: a lake mid-backfill reads `PARTIAL`, `PARTIAL` sets `alpha_allowed=false`, and that blocks **every candidate in the repo**. Deliberately *not* done: making the canonical signal the worst classification across units. It sounds conservative and is wrong — it would block eleven years of daily evidence because a minute lake being filled today is incomplete.

**`--promote-signal` is a decision, not a flag to pass by habit — who and when, stated explicitly (MFT-013, 2026-09-08).** It overwrites the ONE signal `alpha_candidate_ranker.py` checks first, for the whole repo, for every unit. Use it only: (1) as the role that owns the research data pipeline and the ranker's gating (Quant Researcher, per this backlog item's own `owner_role`) — not as a side effect of an ad hoc audit; (2) only after confirming with `--no-write` that the unit just audited reflects a *complete* backfill, not one still running — a mid-backfill `PARTIAL` promoted deliberately is exactly the failure mode the opt-in default exists to prevent; (3) never for the `days` unit reflexively believing it is inert if unpromoted — `agents/research/alpha_candidate_ranker.py::DATA_QUALITY_PATHS` falls through to `agents/signals/research_historical_data_quality_days_1.json` *before* several other paths, and that per-unit file is written on **every** run of the `days` unit regardless of `--promote-signal`. Promoting the wrong unit, or promoting a partial backfill, cannot be undone by *not* running the command again — the stale signal stays canonical until someone re-promotes over it, which is exactly what this task found sitting in the repo: a canonical signal generated 2026-08-30 over a 12-instrument lake, unrefreshed since, while the real minute lake had grown to 879 instruments.

**Re-running the historical gate against the real lake found a severe, previously-undiscovered memory defect — not a data problem, a scalability bug in the gate itself.** `DayStats` kept a `set[str]` of every full ISO timestamp string seen per (instrument, date) to detect duplicates. At the actual current lake scale — 879 minute-lake instruments, ~1,150 trading days, up to 375 bars/day — that is on the order of a million `DayStats` objects each retaining up to 375 separate Python string objects never released until the entire multi-year audit finished. **This froze a 15GB development machine mid-run.** Fixed by recognising that `stats` is already keyed by `(instrument, date_key)`, so every timestamp within one `DayStats` shares the same calendar date — the only remaining distinguishing information for a minute-or-coarser candle is minute-of-day, an integer in `[0, 1439]`. A single fixed-width bitmask (`seen_minute_mask: int`) replaces the per-day string set for any timestamp that parses; a small fallback `set[str]` handles the rare unparseable case separately, since those are cheap by construction (`CLEAN_MAX_*` already gates their rate near zero). Validated at 8 and 100 real instruments before attempting the full lake: peak RSS 126 MB and 212 MB respectively — essentially flat, not exploding — and the full 879-instrument run was then re-attempted memory-capped (`systemd-run ... -p MemoryMax=4G`) rather than trusted blind a second time. **Full result: `PARTIAL`, 879 instruments, 344,053,677 bars, day_completeness 0.9936, day_coverage 0.9993, duplicate_rate 3.280e-03 (genuine, cross-checked bit-for-bit identical against the pre-fix algorithm on the same 100-instrument subset), 7 short-session dates.** Promoted as the corrected canonical signal, replacing a stale `RESEARCH_CLEAN`/`alpha_allowed=true` claim recorded over a 12-instrument snapshot — the correction makes the ranker's gate *more* conservative, not less.

**The same fix, re-run against the `days` lake, surfaced a second and different memory cost — 2,460 instruments over 11 years is ~6.6M `DayStats` objects, 6.5x more than the minute lake's ~1M, because daily history simply spans far more calendar time even though each day holds only one bar.** Writing real `days`-unit artifacts (not `--no-write`) ballooned to ~3GB before being killed deliberately. Root cause: `unparseable_timestamps_seen: set[str] = field(default_factory=set)` gave **every** `DayStats` object its own eagerly-allocated empty set, and an empty CPython set is not free (~216 bytes) — at 6.6M objects that alone cost ~1.4GB for a field the overwhelming majority never use. Made lazy (`set[str] | None = None`, allocated only on the first actual parse failure for that instrument-day): measured on a real 1,000-instrument subset, peak RSS dropped **1.17GB → 821MB (−31%)** and wall time **63.3s → 52.3s**. Full `days`-unit result: `PARTIAL`, 2,460 instruments, 4,304,541 bars, day_coverage 0.9628 (the documented illiquid-tail scoping artifact, not a defect) — peak RSS ~2.0GB under the same memory cap, matching the subset extrapolation exactly. Its own artifact, `agents/signals/research_historical_data_quality_days_1.json` — named as `alpha_candidate_ranker.py`'s second `DATA_QUALITY_PATHS` fallback but never actually written in this repo's history — now exists for the first time.

**A parallelization attempt was tried, measured, and reverted — kept here as a documented dead end rather than silently dropped.** The audit looked embarrassingly parallel across instruments (each dataset only produces keys scoped to its own instrument, so a `ProcessPoolExecutor` split has zero cross-worker key collisions), and a correctness test proved workers=1 and workers=4 produce byte-identical output. Measured on the real 1,000-instrument `days` subset, it made everything **worse**: 2-4 workers ran at 110-115% CPU (barely more than one core ever active), took *longer* wall time than sequential (73s vs 52.3s), and used *more* peak memory (1.3-1.6GB vs 821MB). **The bottleneck is not compute, it is IPC** — each worker must pickle its entire local `stats` dict of hundreds of thousands of `DayStats` objects through a pipe, and the parent must unpickle and reconstruct every one again, which is strictly more total object-construction work than doing it once. A design that would actually help exists (workers returning small per-instrument aggregates instead of the full per-day object graph) but needs re-architecting `summarize_lake()`/`identify_short_session_dates()` to work incrementally, since short-session detection needs cross-instrument alignment by date — a correctness-sensitive change this task's scope did not warrant. Reverted rather than shipped a `--workers` flag whose only measured effect was to make the tool slower and heavier.

**Operational note that cost a scheduling decision: the expired-instruments endpoint and the public candle endpoint share one quota** — 2,000 requests per 30 minutes, i.e. **1.11 rps sustained**. The 875-name equity minute backfill at 1 rps is already 1,800/30min, so it and the options pull cannot run together. The token-gated job takes priority, because the token expires daily and the public endpoint needs none. ATM±5 across 101 expiries is 2,323 requests (`--plan` prints the budget with no token and no network) — about 39 minutes at 1 rps.

## 41 · F&O minute lake built; NFO session to 15:39

*2026-09-05 · Data & infrastructure · Data lake · status: Reference*

**2026-09-05 — the F&O minute lake is built, and auditing it found a session-hours change that breaks the cash/options join.**

**4,959,560 one-minute option bars**, 2,197 contracts (ATM±5, calls and puts) across 100 NIFTY weekly expiries, 2024-09-25 → 2026-09-01, 477 distinct sessions, ~1.6 GB in `data/lake/normalized/options/1minute/`. Quality is good on its own terms: **zero invalid OHLC bars**, 2.3% zero-volume minutes (expected — a wing strike does not print every minute), and no expiry below 40% of the median bar count.

**Two classes of out-of-session bar, and only one of them was already known.**

- 2024-11-01, 1,320 bars from 18:00 — **Diwali Muhurat**, exactly the special session the historical gate is already calibrated for.
- **Every session from 2026-08-03 onward runs to 15:39 instead of 15:29.** The break is clean: all 22 sessions on or after that date have the tail, and every session before it ends at 15:29. **NSE extended the equity-derivatives session by ten minutes on 2026-08-03.**

**Cash did NOT move, and that is the part with teeth.** `NSE_INDEX|Nifty 50` and RELIANCE both still end at 15:29 through August 2026, checked bar by bar. So **for the last ten minutes of every session since 2026-08-03, options trade with no underlying cash print.** Consequences a study must handle rather than discover:

- **A delta hedge cannot be struck in that window** — the futures/spot leg has no bar. A11b's rehedging construction would silently reuse a stale spot and report a hedge it could not have placed.
- **Any options-vs-underlying join loses ten minutes a session**, and an inner join would drop them silently while an outer join leaves the underlying NaN. This is the `align_closes` trap in a new place.
- **"The closing bar" is now two different times** depending on the instrument and the date. A study computing a close-to-close return across 2026-08-03 is comparing a 15:29 mark to a 15:39 one.

**The historical data-quality gate would flag all of it as corrupt.** It judges bars against 09:15–15:30, so every post-2026-08-03 F&O session reads as out-of-session — the same family as the Muhurat and MCX calibrations it already carries, and the third instance of the same lesson: **the gate's session window is per-segment and per-era, not a constant.** No calibration is added yet because the options lake sits outside `market_data/` and the gate does not audit it; if options are ever moved under that root, this must be added first or the gate will report a false `REJECTED`.

> **Resolved 2026-09-24 as to the out-of-session check.** The gate now reads a per-exchange, per-date window from `research/data/universe/session_timings.json`, and NFO bars to 15:39 after 2026-08-03 are in-session. The bar-count expectation is still 375 — see the 2026-09-24 entry below.

## 42 · Option spread measured off the minute lake

*2026-09-05 · Measurement · Options · status: Current*

**2026-09-05 — the option spread, measured off the new minute lake (`option_spread_measurement.py`). It cannot be pinned, and the F&O direction survives its own worst case anyway. A measurement: no candidate document, no trial budget.**

The plan's whole case for options rested on **50 bps per side of premium**, assumed and never measured, and it named this as the one number most likely to invalidate the direction. A11 swept option slippage and barely moved — but A11 held to expiry, and a book doing ten round trips a day pays the spread ten times.

**The estimators disagree by 3x and the reason is structural, so this is a range, not an estimate.** 60 ATM contracts over the 30 most recent expiries, mid-session 11:00–14:00, traded bars only:

| half-spread, bps of premium | median | mean | p25 | p75 |
|---|---|---|---|---|
| Corwin-Schultz | **102.7** | 115.2 | 63.7 | 160.6 |
| Abdi-Ranaldo | 32.3 | 122.8 | **0.0** | 191.7 |
| tick floor (hard) | 3.5 | 5.4 | 2.1 | 5.1 |

Corwin-Schultz infers a spread from the high-low range and so conflates spread with volatility — and an option premium is several times more volatile than its underlying, so the upward bias A3 already recorded is *worse* here. Abdi-Ranaldo returned exactly 0.00 on **24 of 60** contracts, the same degeneracy A3 hit at the open. On equities the two agreed within 10% mid-session; **that validation does not transfer to options**, and mid-session windowing does not rescue it because the bias is instrument-specific rather than time-of-day.

**The decision does not need the point estimate, which is the useful result.** Converting to underlying notional — statutory *and* spread are both charged on premium, so both scale by the measured 0.575% premium/spot before they can sit beside a cash figure:

| assumption | half-spread | all-in bps of notional | cost/vol | RT/day |
|---|---|---|---|---|
| tick floor | 3.5 | 0.18 | 0.0022 | 92.8 |
| Abdi-Ranaldo median | 32.3 | 0.51 | 0.0061 | 32.5 |
| the plan's assumption | 50.0 | 0.71 | 0.0086 | 23.3 |
| Corwin-Schultz median | 102.7 | 1.32 | 0.0159 | 12.6 |
| Corwin-Schultz p75 | 160.6 | 1.99 | 0.0239 | 8.4 |
| **2× Corwin-Schultz (stress)** | 205.5 | **2.50** | **0.0301** | **6.6** |
| NIFTY cash intraday (1 tick) | — | 4.33 | 0.0521 | 3.8 |
| NIFTY futures (1 tick) | — | 6.12 | 0.0738 | 2.7 |

**At twice the upward-biased upper bound, options still cost 2.50 bps of notional against cash's 4.33 and support 6.6 round trips a day against 3.8.** The plan's 50 bps assumption was optimistic by roughly 2×, and it did not matter: the ranking is unchanged across the entire plausible range, floor to stress. **This is the "what would make me stop" condition from the plan, and it is not met.**

Two things this does not say. It does not say the spread is 102.7 or 3.5 bps — only quote data could, and the desk has none. And a cheaper cost floor is still **not an edge**: it says a smaller one would suffice, exactly as Move 1 said of MCX.

## 43 · A12: variance premium within a session

*2026-09-05 · Study · A11 Straddles · status: Superseded*

> **Superseded 2026-10-05 by log 139.** The delta hedge had the wrong sign (it doubled the exposure), and three smaller defects; the corrected figures and verdict are there. The text below is kept as run.

**2026-09-05 — A12, the variance premium harvested WITHIN a session (`intraday_straddle_study.py`). One pre-declared cell. The prediction was wrong on both of its reasons, and the correction explains A11b's number for the first time.**

One cell, not a grid: 23 months cannot support twelve hypotheses and a grid's winner would be rejected by the deflated Sharpe on arithmetic before the data said anything (Move 1c). Short ATM straddle on the nearest weekly expiry, opened 11:00 and covered 15:29 the same session, delta-hedged every 15 minutes in the index, ₹5M gross, 472 sessions.

**The prediction, recorded in source before the run, said gross would be near zero and plausibly negative** — for two reasons: that A11b's +4.61 bps accrued over five sessions so a 4.5-hour slice should earn about a twenty-sixth of it, and that an intraday-only seller bears the quiet part of the variance while never keeping the overnight premium. **Both were wrong.**

| component | mean bps | sd | t |
|---|---|---|---|
| straddle leg | +3.262 | 29.28 | 2.42 |
| hedge leg | +1.363 | 16.18 | 1.83 |
| **GROSS** | **+4.625** | 41.30 | **+2.43** |
| cost (at the pessimistic declared spread) | −5.589 | 2.66 | — |
| **NET** | **−0.964** | 41.19 | −0.51 |

**The entire premium A11b measured over a five-session hold is available inside a single session** — +4.625 against +4.61, at almost the same t. That is a 26× miss on the scaling argument.

**And it is not an entry/exit artifact, which was the obvious suspicion.** A3b's lesson is that an effect flat in the horizon is microstructure, so that was tested directly (a sensitivity, no cells emitted):

| window | hours | gross bps | t | **bps/hour** |
|---|---|---|---|---|
| 11:00–12:00 | 1.00 | +1.131 | 1.69 | 1.13 |
| 11:00–13:00 | 2.00 | +2.367 | 2.07 | 1.18 |
| 11:00–15:29 | 4.48 | +4.625 | 2.43 | **1.03** |
| 13:00–15:29 | 2.48 | +2.857 | 2.11 | 1.15 |
| 14:30–15:29 | 0.98 | +2.146 | 2.71 | **2.18** |

**It scales cleanly at ~1.0–1.2 bps of notional per intraday hour**, so it is a real time-accruing premium and not a bounce. The last hour runs at roughly double the rate, which is the one part unexplained here.

**Put those together and A11b's number finally has a mechanism.** Intraday accrues ~1 bps/hour, so five sessions of intraday time is ~22 hours and ought to yield ~+23 bps — yet A11b measured +4.61 over exactly that hold. **The overnight segments must therefore be giving back roughly 18 bps, which is precisely what A1 predicts**: the overnight segment is where this market moves, and a short straddle carried across the close bears the gap. **The variance premium is earned intraday and largely surrendered overnight.** That is a mechanism-level explanation of a number this repo has carried since A11b as a bare measurement.

**It still does not trade, and the cost structure is why.** Cost is charged per ROUND TRIP while the premium accrues per HOUR, so a 4.48-hour hold pays 5.59 bps to earn 4.63. Across the whole measured spread range the cell is never significant: **+1.25 bps (t = 0.66) at the tick floor**, +0.21 at the plan's 50 bps assumption, −0.96 at the declared Corwin-Schultz median, −3.26 at the stress point. The declared cell `REJECT`s — it misses the >10 bps net-edge hurdle by an order of magnitude at every point in the range.

**0.62 bps of that cost — 11% of the total — is flat brokerage on the rehedges alone**, eighteen executed orders each paying ₹20 whatever the size of the delta adjustment. The first version of this study accumulated the hedge notional and charged one order's brokerage on the sum, which understated it by exactly that much. It makes A11b's open question sharper rather than answering it: **rehedge frequency is a real cost lever here in a way a percentage-only fee model cannot show.**

**Two things deliberately NOT done, because both would be post-hoc.**

- **The obvious extension is a full-session hold.** Cost is per round trip and the premium is per hour, so 09:20→15:29 buys ~1.7 more hours for no extra cost — arithmetic suggests ~+6.3 bps gross against the same ~4.9 bps. **It was not run.** It is a configuration chosen after seeing this result, which is the exact signature this file warns about, and it must be pre-declared to count. Note also that A3b showed the first minutes are where the gap is priced and where the transactability assumption is weakest, so an 09:20 entry is a *different* trade rather than a longer one.
- **No candidate document was emitted.** `build_evidence_document` wants a `WalkForwardOutcome` over a close panel and a straddle book is not one; the plumbing is not built. That is a stated limitation, not a trimmed loser — the cell fails gate 1 by an order of magnitude and is reported in full here.

**A structural note that applies to every F&O study, found before running this one.** The options record spans 1.933 years, and `purged_walk_forward_splits` reserves the first half, leaving a test window of **0.961 years against `MIN_TEST_SPAN_YEARS_FLOOR` = 1.0.** Gate defect #10 removed the 3.0-year barrier for F&O and left a 1.0-year one that blocks the same class by 4%. **The floor was not moved**: it was set three commits earlier with these numbers in view, and lowering it to clear a study of one's own is the failure this repo documents most often. It is recorded as an open decision, not resolved.

## 44 · Brokerage model corrected per instrument class

*2026-09-06 · Cost model · Cost model · status: Current*

**2026-09-06 — the brokerage model was wrong, and it was wrong in the only place this desk operates. Corrected in the header and mirror; A8 re-run.**

`india_transaction_costs.h` charged `min(₹20, 0.03%)` for **every** instrument class. The broker does not charge that. Published per-class rates:

| class | modelled | actual |
|---|---|---|
| equity delivery | min(₹20, 0.03%) | **flat ₹20, no percentage** |
| equity intraday | min(₹20, 0.03%) | min(₹20, **0.10%**) |
| equity futures | min(₹20, 0.03%) | min(₹20, **0.05%**) |
| equity options | min(₹20, 0.03%) | **flat ₹20, no percentage** |

**The error is invisible above the cap and large below it, which is exactly why eleven years of ₹50M backtests never surfaced it.** The canonical bps table quoted throughout this file is measured at ₹10L a leg, where only the flat ₹20 binds — it is **unchanged**: intraday 4.00, futures 6.10, options 24.06, delivery 22.70. But a ₹5M book across ~135 legs places a **₹37,000** order, where the model charged ₹11.10 against a real ₹20. **At that size brokerage plus its GST is ~67% of the whole cost stack**, so an 80% understatement of it is not a rounding error.

`kBrokerageFlatOnly` keeps `min(flat, pct × notional)` as the single formula: a class with no percentage alternative sets the percentage high enough that the flat fee always binds. Clearer than special-casing the arithmetic per class, and it keeps the C++/Python mirror check meaningful.

**Commodity and currency brokerage is NOT verified** and stays at the old assumption behind `kUnverifiedBrokeragePct`. Those classes are unused — MCX was ruled out on cost, currency never pursued — so it is a known gap rather than a live error, and it must be checked before any study touches them.

**What it costs the recorded results:**

- **A8's h5 cell at ₹5M: +50.83 → +48.05 bps**, test Sharpe 2.01 → 1.90, against a 12.85 bps hurdle. **It still clears by ~3.7×**, so Move 6 revised's conclusion stands — with less margin than recorded. Note Move 6 revised's "+5.81 bps brokerage plateau" was computed on the wrong model and is superseded by this.
- **A12: cost 4.94 → 5.59 bps, net −0.32 → −0.96.** Already `REJECT`; now honestly priced.
- Nothing at ₹50M moves at all.

**The general lesson, which is not about any one broker.** Every cost figure in this file is quoted per unit of notional, and brokerage is the one component that is *per order* rather than per rupee. That makes it the only component whose bps cost depends on how the book is *sliced*, and this desk slices small. Two consequences worth keeping: below the ₹20 cap brokerage is purely proportional, so **child-order slicing is free** — but above it, slicing multiplies a flat fee and is not. And a strategy that rehedges frequently pays the flat fee every time regardless of how small the adjustment is, which is what A12 measured.

## 45 · pit_panel: survivorship-free price panel

*2026-09-06 · Data & infrastructure · Data lake · status: Reference*

**2026-09-06 — `pit_panel.py`: the survivorship-free price panel, and a correction to A2c's arithmetic. `point_in_time_data=True` is now sayable for a returns-based study.**

Every study in the programme has failed gate 5, all for one reason: prices come from the Upstox lake, which is built from the live instrument master, which holds no delisted names. The bhavcopy archive has those companies. What it lacks is adjusted prices — and `bhavcopy_backfill` deliberately emits no price panel so raw as-traded prices cannot be used by accident. This module supplies the two missing pieces.

**The identity chain, and both halves of it.** CLAUDE.md already recorded that "ISIN-based counts splits as deaths, symbol-based counts renames as deaths." Both are now handled: ISIN changes are linked *within* a symbol (a split issues a new ISIN — 402 entities span more than one), and renames are linked through the *surviving ISIN* across a symbol change (**ADANIGAS → ATGL**, **ADANITRANS → ADANIENSOL**, **AEGISCHEM → AEGISLOG**). Result: 4.74M bhavcopy rows over 2,783 sessions resolve to **3,390 entities**, with 596 carrying a corporate-action adjustment.

**Two implementation traps, both caught by their symptoms rather than by reading.**

- **Gating a new entity on ANY gap shattered every illiquid name.** A microcap that stops printing for a month is one company, not two; treating each run as new produced 10,335 "entities" sharing 3,885 ids, which `pivot_table` then silently merged. An id-uniqueness check now raises, because a collision merges two companies' prices into one column — worse than any bias this module removes.
- **The gap was measured in PANEL SESSIONS, which is only meaningful on a full panel.** On a narrower slice a four-year gap reads as one session. It is calendar days now, so the unit does not depend on what else is in the frame.

**The validation is the load-bearing part.** Upstox back-adjusts at the vendor; this back-adjusts from NSE's own action record. Two independent routes to the same return, so disagreement means this panel is wrong. Over 40 overlapping names with 250+ common sessions: **median max absolute return difference 0.0000**, and 3 names with any return off by more than 0.5%. Levels are deliberately not compared — both are back-adjusted to their own last date and the lakes end on different dates.

**What it measures, and it corrects a recorded assumption.** A PIT liquid universe at target 500 built from this panel gives **1,292 ever-members against the lake-derived 1,162**, of which **188 are absent from the Upstox lake entirely** — names every study so far was structurally unable to hold. Attrition among members, after renames are removed, is **2.61%/yr**.

**A2c assumed "well under 1%" for top-500 liquidity when it argued survivorship could not explain momentum's alpha. The measured figure is 2.61%.** Two things follow, and the second matters more than the first:

- **2.61% is still an upper bound**: mergers are not yet separated from failures, and the "no successor" list plainly contains them (ABIRLANUVO into Grasim, ALBK into Indian Bank, ADVANTA into UPL). Holders received stock, not zero. The true failure rate is below 2.61% and above A2c's 0.45%.
- **A2c's conclusion is not overturned, but its margin is smaller than recorded.** It needed 21–27% of the book annihilated annually to erase momentum's alpha, so 2.61% does not threaten it. The direction argument also stands: momentum buys winners, and a company on its way to delisting sits in the bottom quintile.

**What this does NOT yet do.** The panel exists and validates; **no study consumes it yet.** A8 loads prices through `load_bars` from the Upstox lake, so re-running it point-in-time needs that source swapped, not merely the universe. Until that is done no document may assert `point_in_time_data=True`, and the corpus stands at 107 candidates, 0 promotable.

> **Superseded 2026-09-07 — a study now consumes it.** `earnings_study.py` gained `--price-source {lake,pit}` and A8's surviving cell was re-run through the panel, so `point_in_time_data=True` is now sayable and has been said once. Still 0 promotable. See the 2026-09-07 entry below.

## 46 · A8 best cell re-run point-in-time

*2026-09-07 · Study · A8 PEAD · status: Current*

**2026-09-07 — A8's best cell re-run on the survivorship-free panel. `point_in_time` PASSES, and that is the first time anything in this programme has. The cell is still 8/9, because the failing gate moved to the deflated Sharpe.**

> **Reproducibility.** The `--price-source pit` wiring and the evidence document came in on 6047cba and are **on master as of this merge** — the note that previously stood here said they were not, which was true when written and is not now. The numbers below reproduce from master.

`pit_panel.py` existed and validated but nothing consumed it, because A8 loads prices through `load_bars` from the Upstox lake — so the source had to be swapped, not merely the universe. `momentum_study.load_closes_pit` / `pit_notional_panel` / `pit_isin_aliases` do that, and `earnings_study.py` gained `--price-source {lake,pit}` plus `--only <cell>` so one cell can be re-run without emitting eleven fresh trials it never intended to run.

`a8pead_h5_graded_neutral` at ₹5M, lake against pit:

| | lake | pit |
|---|---|---|
| net edge | +48.05 bps | **+35.50 bps** (hurdle ~12.5, still clears) |
| test Sharpe | 1.90 | **1.51** |
| round trips | 6,759 | **8,681** (+245 event-names the Upstox lake never held) |
| early-era t | +2.10 | **+4.07** |
| `point_in_time` | ✗ | **✓** |
| `deflated_sharpe` | ✓ | **✗** — P(skill) 0.82 against 0.99615 required (0.8579 after gate defect #11 below; still a fail) |

**Two things moved in opposite directions, and conflating them would misread the result.**

- **The drift is MORE significant survivorship-free, not less.** Early-era t goes 2.10 → 4.07 on 8,681 trips rather than 6,759, because 245 event-names the live instrument master had dropped came back into the book. That directly resolves the "read the 2.10 with suspicion" caveat recorded when gate 9 promoted this cell: the threshold was chosen with A8b's numbers in view and h5 cleared it by 0.10, which was not a margin to rely on. At 4.07 it is.
- **The honest test Sharpe is lower**, 1.90 → 1.51, and that is what fails the multiple-testing correction over A8's 13 cells. Survivorship was flattering the Sharpe while *masking* the early-era effect — the same direction A8's own point-in-time filter showed at a smaller scale.

**This does not make A8 worse; it makes the remaining obstacle a different kind of thing.** `point_in_time` was an evidence gap that could be closed by building something, and it was closed. `deflated_sharpe` is a penalty for having searched twelve configurations, and **it cannot be closed by more analysis of the same data** — re-reading the sample is what created the penalty. The DSR also saturates above n ≈ 700, so counting observations more carefully does nothing either.

**The route that looks obvious is a confirmation run — and the reasoning below was WRONG in a way worth keeping, because chasing it is what found gate defect #11.** The argument was: a single pre-declared cell on names the search never saw is its own hypothesis family with a trial count of one, so its benchmark is minimal. That is true, and it is a gate BYPASS rather than a route — a one-trial family has a benchmark of exactly 0.0, so the same cell passes at P = 1.0000 purely by being relabelled. See gate defect #11 below, which closes it. A confirmation is still the right KIND of evidence; it must now beat the parent family's 1.14 benchmark on its own Sharpe rather than inherit a zero one. The pieces partly exist — A8b showed the drift generalises to 556 **never-top-500** names at t = 5.16 — but A8b tested **h21 on the lake** while the surviving cell is **h5 on the pit panel**, and `earnings_confirmation_study.py` argues a universe swap is the wrong test for A8 anyway.

**The prior for that run should be A4b, and it is not encouraging.** A4 reached 5/7, its confirmation inverted the sign (+55.04 → −57.62 bps), and this file's own lesson was that the reversion property transferred while the profit did not. An inverted A8 confirmation is a real possibility and would be worth having anyway: it would close the programme's best candidate honestly instead of leaving it shelved at 8/9 indefinitely.

## 47 · pyarrow installed; two-interpreter root cause

*2026-09-07 · Data & infrastructure · Research tooling · status: Reference*

**2026-09-07 — `pyarrow` is now installed in the venv (operator-approved), and the reason is the THIRD instance of one root cause: this repo has two Python interpreters that disagree.**

`data_lake.write_parquet_or_jsonl` picks its format from whether the **writing** interpreter has a parquet engine. `python3` (system) has pyarrow 24.0.0; `.venv/bin/python` had none. The backfill runs under `python3` and all research runs under the venv, so the minute lake had grown to **15,468 parquet files against 14,061 jsonl, with 505 instruments unreadable by the interpreter every study uses.** `load_bars` raised on the first one, correctly — it is built to refuse rather than return a short column.

**This is the same defect as the pandas split, in a third guise.** First the two interpreters disagreed about `pct_change` padding and therefore about A8's returns; then about which was the documented test command; now about what format the lake is written in. **Anything that depends on "which python ran it" is a reproducibility bug waiting to surface**, and the pattern is worth checking for before adding any new environment-sensitive behaviour.

**Format is not cosmetic here — it decided whether the backfill fits on disk.** Parquet is **~10× smaller**: median 0.14 MB against 1.33 MB per file, 2.07 GB against 14.27 GB in total. An all-jsonl 875-name minute lake projects to **~60 GB against 64 GB free**; all-parquet is nearer 4 GB.

`pyarrow` is declared in no requirements file because the repo has none. It is a real dependency of the *lake*, not merely of a tool: data already on disk cannot be read without it.

**`liquid_universe.build_notional_panel` globbed `*.jsonl` only**, so those 505 instruments were silently absent from the liquidity ranking while their data sat on disk. It reads parquet now, and still raises on an unreadable file rather than degrading to a short column.

**`bar_backtester.load_resampled_panels` is what makes a wide intraday study possible at all.** `load_bars` returns every instrument's full OHLCV frame in one dict — measured, one name is 432,905 one-minute rows and 20.8 MB, so 875 names is **~18.2 GB against ~8.8 GB free**, and it does not complete. The new loader reads one instrument, resamples it, keeps the two columns a cross-sectional study consumes, and drops it before the next. Measured on 60 real names: **peak RSS 0.81 GB, 128 s, projecting to ~31 minutes and a ~202 MB panel for all 875.**

It returns **two panels at different resolutions on purpose**: `closes` at the requested interval, and `daily_notional` summed per SESSION, because `per_leg_capacity_inr` asks what a day traded rather than what a bucket did. The join is **outer** — inner-joining a wide panel lets one thin name delete a bar for all 875.

**Resampling is not a memory compromise, it is the tradable resolution.** The cost floor supports roughly four round trips a session in cash equity, so 15-minute bars offer 25 decision points against an economics that can use four. Fitting in RAM is a side effect. `resample_intraday` groups by `(session, bucket)` rather than calling `resample()`, because a plain resample bins on absolute time and will produce a bar opening at 15:29 and closing the next morning.

## 48 · Gate defect #11: one-trial family bypass, declared lineage

*2026-09-07 · Gate change · Gates · status: Current*

**2026-09-07 — gate defect #11. A one-trial family has a selection benchmark of ZERO, so relabelling a document was a mechanical way past the deflated Sharpe. Found while preparing an A8 confirmation that would itself have exploited it.**

The plan was to confirm `a8pead_h5_graded_neutral` on a disjoint universe, on the reasoning that a confirmation is its own hypothesis family with a trial count of one, so its benchmark is minimal. **That reasoning is correct and it is the bug.** The benchmark is an expected maximum over a family's trials; over one trial it is exactly 0.0, and any positive Sharpe then clears the gate.

Demonstrated on a recorded document rather than argued. Same cell, same evidence, only the family label differs:

| `a8pead_h5_graded_neutral` (pit) | benchmark | P | verdict |
|---|---|---|---|
| inside its own A8 family | 1.1956 | 0.8198 | FAIL |
| relabelled as a family of one | **0.0000** | **1.0000** | PASS |

**It is already in the corpus.** The A8b era cells sit in two-trial families whose benchmarks read **0.0931 and 0.1236** against their parent's **1.1956**, and pass at P = 1.0000 — including `a8b_era_late_h5_graded_neutral`, recorded above at 7/9 `MORE_RESEARCH`. This is the perverse incentive gate defect #10 flagged ("watch for it where a parent fails and its halves would not"), arriving in a different gate. **The union bound does not protect against it**: raising the required probability is useless when the benchmark has collapsed and P saturates at 1.0000.

**The fix is declared lineage.** A document that confirms or re-slices another cell sets `confirms: <parent alpha_name>` and is measured against the PARENT's trial pool. A confirmation is not an independent hypothesis — the configuration it tests was chosen by searching its parent's family, and re-running it on fresh data does not un-happen that search. It makes the *evidence* better, which shows up as a higher Sharpe, and that is the honest way to clear this gate.

Three details that are deliberate:

- **Silence still means "independent hypothesis", but NAMING an absent parent fails.** A document declaring `confirms` against a cell not in the corpus cannot have its pool built, and falling back to its own one-trial family is exactly the permissive default this gate set refuses.
- **A confirmation still counts as its own family in `n_families`**, so the union bound keeps its stricter value. Collapsing it there too would be a loosening, and this fix must not carry one in with it.
- **The gate detail names the parent** when pooling happened, because that is the whole difference between an earned pass and a relabelled one.

**Second fix, same commit: a re-run SUPERSEDES its earlier document rather than accumulating as a trial.** The ranker globbed `backtest_*.json` with no dedupe by `alpha_name`, so the pit re-run of A8's h5 cell was pooled as a thirteenth trial **alongside its own lake twin**, and then measured against it. Accumulating punishes re-measuring a cell more honestly: it raised that family's benchmark from 1.1417 to 1.1956 purely because the study was re-run. Newest per `alpha_name` wins.

**Net effect on the corpus: 108 documents → 106, A8's family 13 trials → 12, benchmark 1.1956 → 1.1417, and the pit h5 cell moves P = 0.8198 → 0.8579 against 0.99615 required.** It still fails, and that is the point — **the double-count was real but was never what blocked A8.** Nothing became promotable.

**THE FIX SHIPPED INERT, AND THE CORRECTION IS THE REUSABLE PART.** `confirms` was read only from the document ROOT, and no study writes it there. `earnings_confirmation_study` and `pairs_confirmation_study` have both recorded **`study.confirms`** since they were written, each naming the correct parent — so after the fix landed, every derivative document in the corpus was *still* scored as an independent hypothesis against its own two-trial family, which is exactly what the fix was for. A gate change is not done when the gate changes; it is done when the documents it judges actually reach it.

That the documents already carry the field is what decides whether this may apply retroactively. **They do not predate it — the ranker was not looking.** So it is a correction rather than a new requirement: no re-run is needed, and reading the field can only RAISE a benchmark, so it cannot promote anything that was previously failing.

**What it moves, and the answer is worth recording because the opposite would have been easy to assume:**

| cell | benchmark before | after |
|---|---|---|
| `a8b_era_late_h5_graded_neutral` | 0.124 | **1.291** |
| `a8b_era_early_h5_graded_neutral` | 0.124 | 1.220 |
| `a8b_era_late_h21_graded_neutral` | 0.093 | 1.167 |
| `a8b_era_early_h21_graded_neutral` | 0.093 | 1.139 |

**A tenfold rise in the bar, and not one verdict changes.** `a8b_era_late_h5_graded_neutral` stays 7/9 `MORE_RESEARCH`; the corpus stays 106 documents, 13 families, **0 promotable**. Their Sharpes run 1.57–2.48 and clear even the pooled benchmark, so those gate-2 passes were **earned rather than manufactured**. The defect is real — the pit h5 cell flips from 0.8198 to 1.0000 on relabelling alone — but these particular documents never depended on it. **Finding a bypass does not mean everything that could have used it did**, and assuming otherwise would have written a correction into this file that the numbers do not support.

**What this means for the A8 confirmation, which is now NOT the cheap win it was described as.** Under lineage pooling a confirmation is scored against A8's own twelve trials, so it must post a Sharpe genuinely above the 1.14 benchmark rather than inherit a zero one. That is the correct bar and it is a much higher one. Note also `earnings_confirmation_study.py`'s own argument, which stands: **a disjoint-universe swap is the wrong test for A8 specifically** — A4's pairs were chosen by a screen fitted to those names, whereas A8 selected nothing per name, so a universe swap re-draws little and adds a liquidity confound.

## 49 · A13: cross-sectional intraday reversal on 875 names

*2026-09-07 · Study · A13 Intraday XS · status: Superseded*

**2026-09-07 — A13, cross-sectional intraday reversal on 875 names (`intraday_reversal_study.py`). ONE PRE-DECLARED CELL. The last untested class is now closed, and the prediction written into the module before the lake existed was right in both halves.**

The minute lake was widened from 12 instruments to 875 specifically to make this testable — a cross-sectional signal over eight names is not a cross-section, it is a handful of correlated bets wearing a portfolio's clothes. Formation 11:00→13:00 (purely intraday, so the overnight gap A3/A3b own is excluded by construction rather than by argument), entry 13:00, exit 15:15, quintile, direction −1.0, min 200 live names, ₹5M gross. 28,880 fifteen-minute bars × 875 names, 1,160 sessions, 2022-01 → 2026-09.

**The prediction, recorded in source before any data was read: "Gross positive but small; net negative. Expected verdict: REJECT."** Both halves hold.

| | early era | late era |
|---|---|---|
| gross quintile spread, bps/session | **+0.22** | **+1.78** |
| t | +0.20 | **+2.22** |
| sessions | 577 | 577 |

**THE DECISIVE NUMBER IS THE GROSS, AND IT IS NOT THE NET.** The module declared in advance what would separate the two possible findings: *a gross edge materially above 10 bps that dies only on cost* would say the effect is real and needs a cheaper instrument (Move 1's MCX situation); *a gross edge near zero* says the class is closed. It is near zero — averaging about **1 bps per session against a >10 bps hurdle**, so **even at ZERO cost the cell fails by an order of magnitude.** No execution improvement, cheaper instrument or cost model touches that.

**Do NOT read the −30.24 bps net edge as the cost verdict; most of it is a book-size artifact and the file already warns about it.** ₹5M spread over 316 concurrent legs is **₹15,823 per leg — 4.2× BELOW the ₹66,667 brokerage breakeven** — so the flat ₹20 dominates:

| leg size | round trip |
|---|---|
| A13's ₹15,823 | **29.32 bps** |
| the ₹66,667 breakeven | 12.80 bps |
| ₹10L (the canonical figure quoted throughout this file) | 6.20 bps |

So −30.24 ≈ 1 gross − 29.3 cost. That cost is *real for this desk at this book size* and is exactly A1's lesson — "it is not a reason to prefer few instruments, it is a reason not to research at toy notional" — but it is **not what closes the class**. The gross is.

**The one thing worth not dismissing.** The late era reads +1.78 bps at t = +2.22, which is marginally significant, against +0.22 at t = 0.20 early. So there may be a faint and recent cross-sectional intraday reversal. It is **an order of magnitude below tradable** at any cost structure this desk can reach, and `era_stability` correctly fails on the weaker half.

**`REJECT` at 3/9** — passing `sample_size` (580 distinct decision dates over 2.32 years, via defect #10's short-span route), `capacity` (₹515,072 trimmed against ₹15,823 needed — the one gate a 316-leg book at ₹5M clears comfortably) and `universe_benchmark` (declared inapplicable: dollar-neutral and flat by the bell). It fails net edge, deflated Sharpe, walk-forward, half-life, point-in-time and era stability.

Two notes on reading the failures. **The Sharpe of −21.28 is arithmetic, not a defect**: a dollar-neutral quintile held 2¼ hours a day has an annualised volatility of a couple of percent against a ~10%/yr cost drag, so the magnitude is large by construction — measured in the smoke pass, where even at *zero* slippage it reads −6.8. And `signal_half_life` is absent because fewer than half the names reject the unit-root null on the cross-sectional relative log price, which is the honest "no half-life to report", the same outcome A3 recorded.

**`point_in_time` is False for a narrower reason than usual**: the *universe* is point-in-time (875 names on trailing liquidity), but the *prices* come from the Upstox minute lake, built from the live instrument master, which holds no delisted name. `pit_panel` closes this for daily bars and has no minute equivalent.

**A13 cost the programme something measurable, and this is the first time that has been visible.** It adds a fourteenth hypothesis family, so the union bound moves the required probability **0.99615 → 0.99643** for *every* candidate in the corpus. Nothing changed verdict, but the note added near the top of this file is now demonstrated rather than argued: **breadth is not free, and running one more study tightens the requirement on everything already recorded.**

**Corpus: 107 documents, 14 families, 0 promotable.**

## 50 · MFT-016: hypothesis families frozen

*2026-09-09 · Governance · Governance · status: Current*

**2026-09-09 — MFT-016: new hypothesis families are FROZEN at 14, by Head of
Trading decision (Deepak Chauhan).** A13 above is the demonstration this freeze
exists to act on: adding one family moved the required probability for every
one of the other 106 candidates, from 0.99615 to 0.99643, whether or not that
family's own result went anywhere. Breadth is a cost charged to the whole
corpus, not a free look at one more idea, and this stops it being paid without
a conscious decision.

**Effective now: no new alpha study may introduce a family — a new
`study.study` label, or a new prefix for a document predating that field —
without Head of Trading's own named, dated approval recorded as a new entry
here, in the same form as this one.** `agents/research/alpha_candidate_ranker.py::FROZEN_HYPOTHESIS_FAMILY_COUNT`
pins the count at 14; `tests/unit/test_alpha_candidate_ranker.py::test_hypothesis_family_count_is_frozen`
recomputes the real count from `data/analytics/` on every run and fails the
moment a new family lands, whether or not anyone remembered to ask first. Raise
the constant only in the same change that records the approval — never alone,
and never to silence a failing test.

This freezes the *family count*, not research itself: confirmation studies,
era splits, and further cells within an existing family (all already handled
by lineage pooling, see gate defect #11 above) are unaffected and add no new
family. What requires approval is specifically a new *hypothesis* — a new
signal, instrument class, or construction that would open its own trial pool.

## 51 · Family #15 approved (A14 betting-against-beta)

*2026-09-16 · Governance · A14 BAB · status: Current*

**2026-09-16 — MFT-100 (number session-assigned, reconcile with the backlog tracker): hypothesis family #15 approved, Head of Trading (Deepak Chauhan). Family: A14, betting-against-beta (BAB).**

Background: A8's only remaining confirmation route (a forward test on NSE's earnings-filing record) was checked again today and is confirmed dead rather than lagging — the trickle since early 2025 is defaulters filing years-overdue results (one period ended 2019, one 2021), not the season resuming. That closed route (a) outright, so this is route (b): opening a new family rather than waiting on data that will not arrive.

**Approval recorded here per MFT-016's own requirement, before any new candidate document was written.** `FROZEN_HYPOTHESIS_FAMILY_COUNT` moves 14 → 15 in the same change; `test_hypothesis_family_count_is_frozen` will fail until both this entry and the constant exist together. This raises `family_adjusted_threshold`'s required probability for every one of the other 13 families from **0.99643 → 0.99667** — the cost MFT-016 exists to make visible before it is paid.

**Why BAB, chosen over quality, value or accruals anomalies:** this desk has no fundamental-data pipeline — no earnings, book value, or accruals feed, only price and volume — so any factor needing balance-sheet data is unbuildable without first solving a data problem exactly like the one that just closed A8's route. Beta is estimated from returns alone. Betting-against-beta is also specifically documented in this market: Agarwalla, Jacob, Varma & Vasudevan (IIMA, 2014), "Betting Against Beta in the Indian Market" — a BAB factor earns significant positive returns in India and is reported to dominate the size, value and momentum factors over their sample, though the paper attributes a good share of the CAPM alpha to the profitability factor, which this desk cannot separate out for the same fundamental-data reason. Read the result below with that confound in view, not as a clean read of leverage aversion alone.

**Reuses the vetted estimator rather than a new one.** The signal is `beta_hedge.trailing_betas` unchanged — the same 126-session trailing OLS beta against NIFTY 50, with the 100-session minimum and the |beta|>3 discard-not-clip rule A2b's book-beta-of-8.69 bug forced into existence. Re-deriving beta estimation for this family would risk reintroducing a bug this desk already found and fixed once.

## 52 · A14: betting-against-beta

*2026-09-16 · Study · A14 BAB · status: Current*

**2026-09-16 — A14 run: `bab_signal.py` + `bab_study.py`, 2 pre-declared cells (`bab_rank_neutral`, `bab_rank_longonly`). The betting-against-beta anomaly is not present in this data, and where the headline number looks best it is a mislabelled version of A2c's breadth premium, not selection.**

Point-in-time from the first run, learning A8's lesson directly rather than re-discovering it: prices and the universe both come from `pit_panel` (the same survivorship-free, corporate-action-adjusted panel A8's confirmed cell now uses), so `point_in_time_data=True` from the start. 1,291 names ever a member of the 500-target universe, 132 monthly rebalances, 2015-06 → 2026-09.

**The information coefficient is the whole story, and it says there is nothing here.** Zero-lag rank IC of trailing beta (126-session, NIFTY 50) against one-month forward return: **+0.0040 at t = +0.26**, against `MIN_IC_T` = 2.0. Not weak — indistinguishable from zero. No half-life is reported, correctly: there is nothing to decay. Split into eras it does not even hold a consistent sign — **early (62 dates) t = +0.90, late (64 dates) t = −0.68** — a signal wandering around zero, not a decaying one.

**Both declared cells `REJECT`, and neither is close:**

| cell | edge vs hurdle | deflated Sharpe | walk-forward | universe benchmark | era | gates |
|---|---|---|---|---|---|---|
| `bab_rank_longonly` | +382.30 vs 183.89 bps ✓ | P=0.9575 vs 0.99667 ✗ | 1.127 retention ✓ | **−669.4 bps/yr, t=−2.01 ✗** | early +0.90 / late **−0.68** ✗ | 5/9 |
| `bab_rank_neutral` | **−277.52 vs 257.37 bps ✗** | P=0.0079 ✗ | **train Sharpe −0.248 ✗** | n/a (dollar-neutral) ✓ | same, ✗ | 4/9 |

**`bab_rank_longonly`'s +382 bps headline is A2c's breadth premium wearing a different hypothesis's clothes.** Scored against an equal-weighted hold of the exact same point-in-time universe on the exact same rebalance calendar (A2c's corrected methodology, applied from the first run rather than bolted on after the fact): the low-beta book returned **14.7%/yr against the universe's own 21.4%/yr — underperforming its own passive benchmark by 669 bps/yr at t = −2.01**, significant and in the direction *opposite* the hypothesis. Low-beta selection did not merely fail to add value here; it cost value relative to not selecting at all. The +382 bps `net_edge_bps` figure is real but is almost entirely the universe's own drift, the same size-and-breadth effect that inflated A2b's momentum book before A2c's benchmark caught it — caught here on the first run because the benchmark was built in from the start.

**`bab_rank_neutral` fails on its own terms, independent of any benchmark question.** Net edge is negative outright, and train Sharpe is negative (−0.248), which is the same shape A2b's beta bug and A8's early-era cells carried — the ranker fails it on `purged_walk_forward` for exactly that reason before the deflated Sharpe is even worth reading.

**Read against the literature search that picked this hypothesis: this sits inside the range the search itself flagged as contested.** The academic record for India is genuinely mixed — one strand finds a low-volatility/BAB premium, another finds the opposite and reports support for CAPM instead. Neither this desk's construction nor its estimator matches the IIMA paper's Bayesian-shrinkage beta exactly, so this result and that paper's are not strictly comparable; no citation is added here as authoritative. What this run adds is a specific, reproducible, point-in-time measurement on this desk's own liquid-500 universe and its own 126-session rolling-OLS beta: **no detectable relationship, and where a positive number appeared, a size confound explains it rather than a genuine anomaly.**

**Corpus: 109 documents, 15 families, 0 promotable.** MFT-016's cost is realised immediately: the required deflated-Sharpe probability for every one of the other 13 families is now 0.99667, up from 0.99643 before this family opened — paid whether or not A14 found anything, which it did not.

## 53 · Family #16 approved (A15 insider drift)

*2026-09-16 · Governance · A15 Insider · status: Current*

**2026-09-16 — MFT-101 (number session-assigned, reconcile with the backlog tracker): hypothesis family #16 approved, Head of Trading (Deepak Chauhan). Family: A15, insider-purchase drift on SEBI PIT disclosures.**

**Approval recorded here per MFT-016's own requirement, before any candidate
document was written.** `FROZEN_HYPOTHESIS_FAMILY_COUNT` moves 15 → 16 in the
same change; `test_hypothesis_family_count_is_frozen` fails until both this
entry and the constant exist together. This raises `family_adjusted_threshold`'s
required probability for every one of the other 15 families from **0.99667 →
0.99688** — the cost MFT-016 exists to make visible before it is paid, and A14
above is the reminder that it is charged whether or not the new family finds
anything.

**Why an event family again, rather than another factor.** A8 (PEAD) is the only
thing this programme has produced that reached 8/9, and it did so because an
information event with a *date* gives thousands of independent decisions where a
monthly factor gives seventy. A14 was the last factor-shaped idea buildable
without a fundamental-data pipeline, and it returned an IC of +0.0040 at
t = +0.26. The remaining price-only factors are variations on things already
closed (A2 momentum, A13 reversal, A14 beta). **The binding scarcity on this desk
is dated events, not signals.**

**Scoping done before approval was sought (a measurement — no candidate
documents, no trial budget).** NSE's `corporates-pit` endpoint serves Regulation
7(2) insider disclosures by broadcast-date window, free and tokenless behind the
same cookie warm-up `earnings_calendar.Client` already implements:

| window | rows | distinct symbols |
|---|---|---|
| 2016 Q1 | 7,689 | — |
| 2020 Q1 | 8,072 | — |
| 2024 Q1 | 4,630 | — |
| 2026 Q1 | 4,056 | 389 |
| 2026 Jun → Sep | **0** | 0 |

Roughly **50,000 open-market purchase events over eleven years**, the same order
as A8's 67,564 — so the sample-size wall that structurally killed A2 does not
exist here either.

Four fields make it usable rather than merely present, all verified at 100%
coverage in 2016, 2020 and 2026:

- **`date` is a broadcast timestamp carrying a time** (`31-Mar-2020 23:55`), so
  A8's entry rule transfers directly: a disclosure at or after 15:30 is not
  tradable until the next session's open. Getting that off by one session
  measures the jump instead of the drift and flatters the strategy.
- **`acqMode` separates `Market Purchase` from `ESOP`, `Pledge Creation`,
  `Inter-se-Transfer` and `Off Market`.** Only open-market purchases carry
  information; an ESOP vesting is a payroll event and a pledge is a financing
  one. This split is load-bearing, not a filter of convenience — the literature's
  result is on open-market buys specifically.
- **`personCategory` separates Promoters / Promoter Group / Director / KMP /
  Employees**, which is the declared split between the two cells below.
- **`did` is a unique disclosure id**, so revisions dedup the way A8's
  standalone-plus-consolidated filings did.

**Two data defects found in the same scoping pass, both stated before the study
rather than after it.**

- **There is no `isin` field.** The earnings feed had ISIN at 100% and joined
  straight onto the lake's directory names; this has `symbol` only, so the join
  must run through `pit_panel`'s symbol↔ISIN identity chain. That chain already
  exists and already handles both failure directions (a split issues a new ISIN;
  a rename keeps it), but it is now load-bearing for a second consumer.
- **The composition of the record itself shifts hard across eras.** Open-market
  purchases run 888 of 7,689 rows in 2016 Q1 against 1,927 of 4,056 in 2026 Q1,
  with ESOP moving 2,349 → 574 the other way. **This is a specific hazard for
  gate 9**: an era split here risks measuring a changing *filing regime* rather
  than a changing effect, which is not a question `era_stability` can distinguish
  on its own. Whatever the split says must be read with that in view.

**The literature prior, and the part of it that should worry us.** A 2015–2024
NSE/BSE event study of PIT-disclosed insider purchases reports economically
meaningful and statistically significant positive abnormal returns, with a
**90-day CAAR of +6.67%** — and reports the effect as "more pronounced for
promoter trades and **small-cap firms**." That second clause is A8b's
measurable-or-tradable-never-both trap named in advance, and it is why capacity
is measured at 500 / 200 / 100 names from the first run rather than bolted on
after a flattering headline, exactly as A14 did with the universe benchmark.

**The forward-confirmation risk is known and is the reason this is approved with
eyes open.** The insider feed's last record is **31-Mar-2026**; June through
September 2026 return zero rows. That is the same shape that killed A8's
confirmation route. Two things distinguish it, and neither is reassuring enough
to ignore:

- At 5.5 months the cliff is **not yet distinguishable from a reporting lag**,
  where A8's sat eighteen months old and still at 4% of a season when it was
  re-checked. Re-probe before assuming either reading.
- **The control says the failure is feed-specific, not site-wide.** The same
  cookie-warmed client returns **620 rows from `corporates-corporateActions` for
  Aug–Sep 2026**. So NSE's corporate-filings API family is alive and current; it
  is the *financial-results* feed and now the *insider* feed that have stopped
  being populated. Do not plan around a general NSE outage, because there is not
  one.

**Trial budget: TWO pre-declared cells, and the reason is A8's position rather
than a preference.** A8's h5 cell sits at 8/9 failing `deflated_sharpe` alone,
and it fails it because twelve configurations were searched — a penalty no
further analysis of the same sample can undo. The declared cells are
`a15insider_promoter_neutral` and `a15insider_allinsider_neutral`: open-market
purchases only, dollar-neutral, 60-session hold, on the point-in-time liquid-500
universe with prices from `pit_panel`, differing only in whether the event set is
restricted to Promoter/Promoter Group. Two rather than one is deliberate — a
one-trial family carries a selection benchmark of exactly **0.0** and would clear
gate 2 mechanically, which is gate defect #11's bypass arriving through the front
door instead of through a relabelled confirmation. Two cells produce a real
benchmark, as A14's did.

**Point-in-time from the first run**, learning A8's lesson directly rather than
re-discovering it: prices and universe both come from `pit_panel`, so
`point_in_time_data=True` is earned rather than deferred.

## 54 · A15: insider-purchase drift

*2026-09-16 · Study · A15 Insider · status: Current*

**2026-09-16 — A15 run: `insider_calendar.py` + `insider_study.py`, 2 pre-declared cells (`a15insider_promoter_neutral`, `a15insider_all_neutral`). Both `REJECT` at 5/9. The pre-registered prediction was wrong in BOTH of its halves, and the way it was wrong is the finding: there is a large, highly significant drift here and it is entirely in insider SELLING, not in the purchases the family was approved to test.**

181,545 open-market equity disclosures, 2015-11-19 → 2026-04-30, 2,050 symbols; **176,285 (97%) resolved to a `pit_panel` column** through the point-in-time ticker timeline, which is the join this feed needs because it carries no ISIN. 74% landed at or after the 15:30 close and are entered from the next session accordingly. Point-in-time from the first run — prices and universe both from `pit_panel` — so `point_in_time_data` passes rather than being deferred as it was for A8.

**THE DECLARED CELLS, and they are not close:**

| cell | edge vs hurdle | test SR | train SR | net exposure | gates |
|---|---|---|---|---|---|
| `a15insider_promoter_neutral` | **−141.16** vs 151.83 ✗ | −0.35 | +0.72 | 27.2% short | 5/9 |
| `a15insider_all_neutral` | **−246.79** vs 152.31 ✗ | −0.63 | +0.46 | 29.2% short | 5/9 |

Both fail `net_edge_bps`, `deflated_sharpe` (P = 0.0000 — the family benchmark is a mild 0.103 over two trials, and a negative Sharpe fails it regardless), `purged_walk_forward` (retention −0.487 and −1.361: negative test Sharpe against positive train, the shape that flagged A2b's beta bug), and `era_stability`. They pass `sample_size`, `signal_half_life`, `capacity`, `point_in_time` and `universe_benchmark`.

**THE DRIFT IS REAL, AND IT IS IN THE WRONG LEG.** The profile is a measurement — no documents, no trial budget — and for the all-insider set it rises monotonically to **+192.3 bps at 60 sessions**. Decomposed honestly:

| all-insider | buy leg | t | sell leg | t | spread | Welch t |
|---|---|---|---|---|---|---|
| h1 | +10.7 | 3.77 | −8.5 | −7.00 | +19.2 | 6.22 |
| h5 | +9.3 | 1.48 | −29.6 | −10.46 | +38.9 | 5.64 |
| h21 | −19.5 | −1.60 | −115.0 | −19.84 | +95.5 | 7.07 |
| **h60** | **−13.9** | **−0.66** | **−206.1** | **−20.70** | **+192.3** | **8.31** |

**Insider buying predicts essentially nothing beyond one session (t = −0.66 at h60); insider selling predicts −206 bps of underperformance at t = −20.70.** The literature prior that justified opening this family says the opposite — that purchases are informative precisely because sales carry liquidity, diversification and tax motives that purchases do not. On this desk's survivorship-free panel that is backwards, and the asymmetry is not marginal: it is the entire effect.

**Read that against `point_in_time`, because the two are connected.** The sell leg is exactly the leg the Upstox lake cannot see — it holds no delisted name, so a company whose insiders sold before it collapsed is absent. A8 recorded this as a prediction ("`point_in_time` bites hardest on the leg that should work best"); A15 is the same phenomenon measured from the other side, and it is the first result in the programme whose headline depends on having built `pit_panel`.

**THE PROMOTER CELL — PREDICTED STRONGER, IS NOISE.** The module recorded in advance that the promoter restriction should beat the all-insider set, because employee disclosures are dominated by small routine trades. At h60 the promoter spread is **+14.4 bps at Welch t = 0.34**, with *both* legs negative (buy −82.0 at t = −3.38, sell −96.4 at t = −2.79). Restricting to the category the literature calls most informative is where the effect vanishes entirely. That is not a weaker version of the result, it is the opposite of the prediction.

**A STATISTIC DEFECT FOUND BY RUNNING THIS, AND DELIBERATELY NOT FIXED.** `drift_profile`'s `t_stat` is computed on pooled `[good, −bad]`, whose mean is NOT the difference of leg means when the legs differ in size. A8's legs were near-balanced so this never mattered; **A15's run 3.6:1** and it bites hard — the pooled t reads **17.48** where the correct Welch test on the spread reads **8.31**, and in the promoter table `spread_bps` and `t_stat` disagree in SIGN at h60 (+14.4 against t = −0.77). The Welch figures above are a scratch measurement reported alongside, **not a rescoring**: changing shared measurement code mid-study to change one's own numbers is the failure this file documents most often, and every recorded A8 number was produced under the pooled statistic. Flagged as a real defect deserving its own decision, not patched here.

**WHY THE BOOK CANNOT HARVEST WHAT THE MEASUREMENT SEES, and it was predicted.** The record is 43,504 buys against 138,041 sells. `leg="neutral"` SIGNS the stake; it does not ENFORCE neutrality — so the book carries a **27–29% net short tilt** across an eleven-year bull sample, which is a large directional drag with nothing to do with insiders. That tilt was written into the module before the first backtest, together with the reason it was not "fixed": positions persist 60 sessions, so demeaning new entries would not neutralise the live book anyway, and rebuilding A8's position machinery would touch the one piece of shared code whose three defects were found the hard way.

**Capacity is NOT the binding constraint here, which makes A15 different from A8.** The sweep (a sensitivity — no documents):

| universe | promoter edge | all edge | trimmed capacity |
|---|---|---|---|
| 500 | −141.16 | −246.79 | ₹1.41M / ₹1.27M |
| 200 | −696.73 | −550.63 | ₹11.70M / ₹8.69M |
| 100 | −497.69 | −450.80 | ₹32.17M / ₹29.52M |

Both cells clear `capacity` comfortably at every size — the gate that killed A8 — and get **worse** as the universe narrows. A8b's measurable-or-tradable-never-both trap is not what is happening here; the construction is simply wrong for the event set.

**Era: the effect is post-2020, as it was for A8.** `all_neutral` reads early t = −1.30 against late t = **+30.56**; `promoter_neutral` reads early +0.34 against late −3.28. Gate 9 correctly fails both. The pre-declared caveat applies and is now load-bearing rather than theoretical: **the composition of the filing record itself shifts across eras** (open-market purchases 888 of 7,689 rows in 2016Q1 against 1,927 of 4,056 in 2026Q1), so part of what gate 9 is measuring here is a changing filing regime rather than a changing effect, and nothing in the gate set can separate the two.

**THE OBVIOUS NEXT CELL IS NOT RUN, AND MUST NOT BE RUN AS A RESCUE.** A short-only or leg-normalised construction, entered on sell disclosures alone, plainly backtests better than either declared cell — the measurement above says so directly. **It is a configuration chosen after seeing this result**, which is the exact signature this file warns about (A12's full-session hold, A8b's late-era × 100 slice). It would have to be pre-declared, and before anyone declares it, three things make it a poor bet: an equity short held 60 sessions needs SLB borrow that is thin outside the largest names and is not modelled anywhere in this repo; the effect is post-2020 only; and the sell leg's −206 bps is measured on a survivorship-free panel where a meaningful part of it is names that stopped trading, which a live short cannot always exit at the last printed price.

**The feed cliff is confirmed rather than suspected.** Re-probed the same session: insider disclosures return **0 rows for the current month, the prior month and the quarter back**, while the `corporates-corporateActions` control on the same warmed session returns **262**. So NSE's filing API is alive and the PIT feed specifically stopped at 2026-04-30 — the same failure that ended A8's confirmation route, arriving five months in rather than eighteen. `insider_calendar --probe` re-measures it in one call; re-check before treating it as permanent.

**Corpus: 113 documents, 16 families, 0 promotable.** MFT-016's cost is realised again and is now visible in the gate text itself: the required deflated-Sharpe probability reads **0.99687** for every family, up from 0.99667 before A15 opened — paid, as with A14, whether or not the new family found anything tradable. It did not.

## 55 · A15b: matched-control forensics on A15

*2026-09-16 · Forensics · A15 Insider · status: Current*

**2026-09-16 — A15b, forensics on A15 (matched-control measurements; `a15_*.py` scratch analysis, deliberately emitting NO candidate documents). THE ALPHA IS REAL AND IT CANNOT BE SHORTED. It survives every confound this desk knows how to test, passes gate 9's stability requirement on the spread at 500 names, and dies on an external fact: India has 46 SLB-eligible stocks and ~208 single-stock futures.**

**FIRST, A CORRECTION TO THE A15 ENTRY ABOVE, because it was wrong in the direction that matters.** That entry reported "insider buying predicts essentially nothing beyond one session (t = −0.66 at h60)" and concluded the literature prior was backwards. **The raw buy leg is confounded, and controlling for the confound reverses the reading.** Insiders buy after falls: the buy leg's trailing-60 abnormal return is **−265.3 bps at t = −11.72**, and falling names keep falling. The unconditional −19.1 bps is that drag cancelling a real positive signal. The A15 entry's leg table is arithmetically correct and its *interpretation* of the buy leg is not; read it with this entry.

**THE REVERSAL CONFOUND IS LARGE AND IT CUTS BOTH WAYS.** What these names did BEFORE the disclosure, universe 500:

| leg | trailing-60 | t | forward-60 | t |
|---|---|---|---|---|
| sell | **+218.5** | 20.03 | −209.6 | −21.00 |
| buy | **−265.3** | −11.72 | −19.1 | −0.91 |

Insiders sell after a run-up and the stock gives back almost exactly what it gained; they buy after a fall. A book long-buys/short-sells is therefore *mechanically* long recent losers and short recent winners — a reversal factor — and the raw spread cannot distinguish that from information. **This is A2c's error in a new place**: a known factor arriving wearing a hypothesis's clothes.

**THE MATCHED CONTROL IS WHAT SEPARATES THEM, and it is the design this desk should reuse.** Every event is compared to non-event names in the SAME session, the SAME universe and the SAME trailing-60 quintile. That holds the reversal state, the date and the liquidity band fixed, so what remains is the insider's own contribution — and it cancels A2c's breadth premium exactly, which matters because the *levels* here are badly contaminated by it (abnormal return is measured against a cross-sectional mean including the microcap tail, which is why the late era reads −562 bps for names that did nothing wrong).

| universe | leg | vs matched control | t |
|---|---|---|---|
| 500 | **buy** | **+161.1 bps** | **+7.63** |
| 500 | sell | −67.0 | −6.75 |
| 200 | buy | +108.8 | +3.55 |
| 200 | sell | −93.3 | −8.08 |

**Controlled for reversal, the BUY leg is the stronger and more significant one** — the opposite of the raw reading, and consistent with the literature that justified opening the family.

**NEITHER LEG IS ERA-STABLE. THE SPREAD IS.** Matched and quintile-balanced:

| universe | era | buy | t | sell | t |
|---|---|---|---|---|---|
| 500 | early | +219.7 | 8.00 | +109.9 | 8.27 |
| 500 | late | −3.5 | −0.11 | −355.9 | −25.05 |

The buy leg works only pre-2020. The sell leg **reverses sign with high significance on both sides** — insider-sell names *outperformed* their matched controls early (t = +8.27) and collapsed late (t = −25.05). Read as separate signals, both are unusable, and a desk cannot know which regime it is in ex ante.

**But both legs move TOGETHER — both positive early, both negative late — which is a large time-varying common component, and a dollar-neutral book removes exactly that.** So the spread is the statistic, and gate 9's test belongs on it:

| universe | era | matched spread | Welch t |
|---|---|---|---|
| **500** | **early** | **+109.7 bps** | **3.60** ✓ |
| **500** | **late** | **+352.4 bps** | **10.24** ✓ |
| 200 | early | +47.0 | **1.14** ✗ |
| 200 | late | +363.4 | 7.27 |

**At 500 names both eras are positive and the weaker reaches t = 3.60, which is what gate 9 requires.** At 200 names the early era is 1.14 and it fails. That is A8b's measurable-or-tradable-never-both, reached by a completely different route — and it is now the **THIRD** family to hit it after A2c (momentum significant only in the ₹7,242-capacity universe) and A8b (PEAD measurable at 200 names, tradable at 100, never both).

**WHAT KILLS IT IS NOT STATISTICS, IT IS BORROW, and the numbers are external and checkable.** A 60-session short in NSE cash equity needs SLB, and **as of 2026-09-15 there are 46 SLB-eligible stocks** (≈370 sit on the platform; 46 are actually available). The practical alternative is single-stock futures, which need no borrow, cost 6.10 bps against 22.70 for delivery, and roll cleanly — but NSE lists **~208** of them, drawn by rule from the top 500 by market cap and traded value with a median quarter-sigma order size of at least ₹75 lakh. **That is the 200-name universe, and the 200-name universe is precisely where the early era fails at t = 1.14.**

So the constraint is exact rather than approximate: **the effect lives in names 200–500 by liquidity, and India provides no way to hold those short for three months.**

> **Superseded 2026-09-16 as to WHICH names — see the A8e entry below.** "~208 single-stock futures" was right in count and wrong in composition: the real list was read from the instrument master and **60 of its 210 names sit in the 201–500 turnover band**, while 40 of the top-200 names carry no future. The 200-name row above is a turnover proxy, not the shortable set. **A15b's era table HAS now been re-run on the real set and the conclusion survives its own correction**: the ssf early era reads **+78.0 bps at t = 1.72** against the 200-proxy's 1.14 — the correction moves it in the favourable direction, as the composition predicted, and not far enough. Gate 9 still fails. Read "the 200-name universe" throughout this entry as "a 200-name liquidity proxy"; `python3 -m data.research.insider_forensics` now reports the real `ssf` row beside it.

**THE HONEST SUMMARY OF WHAT A15 FOUND.** There is a genuine, confound-controlled, era-stable, point-in-time, market-neutral effect worth **+110 to +350 bps per 60-session round trip** against a ~152 bps hurdle, on ~37,000 events over eleven years, surviving a matched-control design that removes reversal, date, liquidity band and the breadth premium simultaneously. It is the best-evidenced result this programme has produced — better than A8's, because A8 never had a matched control. **And there is no instrument in this market that expresses it.**

**THREE THINGS THAT FOLLOW, and the third is the one that should change what gets researched.**

- **The matched-control design should be standard for every future event study**, and it is cheap. A8's drift profile compares good-news to bad-news events with no control for what those names were already doing; had it been run this way, the part of PEAD that is momentum would have been visible in 2026-09-04 rather than never. This is a better diagnostic than anything currently in the gate set, and gate 9 in particular would be sharper measured on a matched spread than on raw levels.
- **`drift_profile`'s pooled `t_stat` is genuinely misleading at unbalanced legs** and A15 is the second entry to say so. Still not patched, for the reason given above: every recorded A8 number was produced under it.
- **THE DESK'S BINDING CONSTRAINT IS ITS SHORTABLE UNIVERSE, NOT ITS SIGNALS.** Three independent families have now found real cross-sectional alpha that exists only in the mid-cap band, and all three died there. That is not three coincidences, it is one structural fact: **the effects live where the borrow does not.** Before any further cross-sectional equity family is approved, the question to ask FIRST is whether the effect survives inside ~200 names — because if it does not, the study's outcome is already determined and the trial budget is spent for nothing. A15 cost every other family a move from 0.99667 to 0.99687 to learn something that a breadth pre-check would have predicted.

**All of it is reproducible from a committed module.** `data/research/insider_forensics.py` runs the three measurements above and reproduces the era table bit for bit; the scratch versions that produced the first pass differed slightly in sections 1 and 2 (pooled rather than quintile-balanced controls, and a trailing window offset by one session), and the committed figures — which are the better method and the slightly STRONGER result — are the ones quoted here. A4 is why this is committed rather than left in a scratch directory.

**Not done, and deliberately: no candidate document was emitted for any of this.** The matched-control book is a construction chosen after seeing A15's results, and running it as a cell would be the post-hoc rescue this file warns about most often. If it is ever to be tested it must be pre-declared — and it should not be, until someone identifies an instrument that can short names 200–500 for sixty sessions. **That is a broker and market-structure question with a price, not a research task.**

## 56 · A8d: matched control for PEAD

*2026-09-16 · Forensics · A8 PEAD · status: Current*

**2026-09-16 — A8d, the matched control A8 never had (`earnings_forensics.py`; a measurement — no candidate documents, no trial budget). PEAD SURVIVES IT ALMOST PERFECTLY, which is the strongest validation any result in this programme has received. A8's evidence is materially better than it was this morning and its VERDICT is unchanged, because the effect is still only reachable at a breadth this market cannot short.**

Every number behind `a8pead_h5_graded_neutral` — the leading candidate at 8/9 — came from `drift_profile`, which compares good-news to bad-news events and **controls for nothing**. It never asks what those names were already doing. A15b had just shown that omission can invert a reading completely, and the confound is *more* likely here than there: **A8's surprise measure IS the announcement session's abnormal return**, so "good news" means, by construction, a large positive move on session t. If those names were already drifting, part of A8's drift is momentum rather than under-reaction.

**The design point that decides validity: the match is on the trailing 60-session abnormal return ending at t−1, NOT at t.** A8's score is session t's own return, so a window including t would match partly on the signal and control away the effect under test. `earnings_forensics.demo()` pins exactly that — the jump is inside the window at t and outside it at t−1.

**THE RESULT. The drift is essentially untouched.**

| universe | h | raw spread | t | matched spread | t | survives |
|---|---|---|---|---|---|---|
| 500 | 5 | +62.0 | 7.05 | **+61.3** | 6.95 | **99%** |
| 500 | 21 | +85.0 | 4.95 | **+85.7** | 4.98 | **101%** |
| 200 | 5 | +44.5 | 3.47 | +43.4 | 3.39 | 98% |
| 200 | 21 | +74.3 | 2.93 | +71.7 | 2.83 | 97% |

**Post-earnings drift is not momentum in disguise.** Contrast A15, whose buy leg *inverted* under the identical test. The raw h5 spread of +62.0 at t = 7.05 also sits close to A8's own recorded +55.1 at t = 6.1, so the pipeline reproduces the original finding before controlling it.

**And the control REPAIRS a reading A8's own entry had to apologise for.** Raw, the h21 legs are +(−18.6) and −103.6 — *both negative*, which A8 explained as the breadth premium ("event names are large caps measured against a cross-sectional mean including the microcap tail"). Matched, they read **+40.7 and −45.0**: a positive good leg and a negative bad leg, which is what PEAD is supposed to look like. The contamination was real, the explanation was right, and the matched control removes it rather than arguing around it.

**GATE 9 ON THE MATCHED SPREAD CONFIRMS GATE 9's ORIGINAL CHOICE, on a basis it did not have at the time.**

| universe | h | early | late | verdict |
|---|---|---|---|---|
| 500 | 5 | +43.3 (t=3.38) | +77.3 (t=6.36) | **PASS** |
| 500 | 21 | +19.6 (t=0.76) | +146.1 (t=6.33) | FAIL |
| **200** | **5** | **+45.3 (t=2.29)** | **+40.9 (t=2.48)** | **PASS** |
| 200 | 21 | +33.0 (t=0.86) | +103.3 (t=3.13) | FAIL |

h5 is era-stable and h21 is not, exactly as gate 9 said in 2026-09-04 — but now measured against a control group rather than against the other leg, and now **also at 200 names**, which is the band A15b established as the only shortable one. This is the first time anything in the corpus has been era-stable inside the tradable universe.

> **WITHDRAWN 2026-09-16 — see the A8e entry below.** The 200-name row is a turnover proxy, not the tradable universe. Re-run on the real F&O list the h5 early era reads **t = 1.61 and gate 9 FAILS**. Nothing in the corpus is era-stable inside the set this desk can actually short.

**THEN THE BACKTEST AT THAT BREADTH KILLS IT.** `h5_graded_neutral`, pit source, ₹5M (a sensitivity: written to a scratch directory, NOT to `research/data/analytics/`, so it spends no trial budget):

| target | trips | net edge | test SR | train SR | retention | vs 12.85 bps hurdle |
|---|---|---|---|---|---|---|
| 500 | 8,681 | **+35.50** | 1.51 | 1.13 | 1.34 | ✓ 2.8x |
| **200** | 3,308 | **+4.27** | 0.16 | 0.84 | 0.19 | ✗ |
| 100 | 1,543 | +8.61 | 0.23 | 0.48 | 0.49 | ✗ |

The 500-name row reproduces the recorded pit figures (+35.50 bps, test Sharpe 1.51) exactly, so the sensitivity is trustworthy. **The effect is era-stable at 200 names and the book that trades it nets +4.27 bps against a 12.85 hurdle.** A measured drift and a tradable book are again not the same thing.

**THE BORROW ARITHMETIC IS FAR MORE FORGIVING HERE THAN FOR A15, AND IT DOES NOT HELP.** A five-session hold charges borrow for 0.0198 of a year instead of A15's 0.238. Headroom at 500 names is 35.50 − 12.85 = 22.65 bps, and borrow falls on half the gross, so the **breakeven borrow rate is ~22.8%/yr** — against A15's 1.6–2.2%. Rate is not the obstacle. **Coverage is:** NSE lists ~208 single-stock futures and **46 SLB-eligible stocks**, so there is no mechanism to short names 200–500 at all, at any price. A8's edge lives at 500 names; the market provides borrow for at most 208.

**Long-only does not rescue it either, and this was checked rather than assumed.** The matched good-news leg alone at 500 names is +28.5 bps with eras +20.7 (t = 2.09) and +36.2 (t = 3.77) — it *passes* gate 9. But ~28.5 bps gross against a 12.85 hurdle and ~25 bps of delivery cost at this book size leaves nothing, and A8's `longonly` cells already fail gate 8 by −1,584 to −2,969 bps/yr against a passive hold of their own universe. At 200 names the matched long leg is +12.5 bps with eras +9.1 (t = 0.59) and +15.4 (t = 1.24), failing gate 9 outright.

**SO A8's STATUS: EVIDENCE MATERIALLY STRONGER, VERDICT UNCHANGED.** It now passes a control no other result in this corpus has faced, its era stability is confirmed on a matched basis at both breadths, and its leg signs are finally interpretable. It still fails `deflated_sharpe` — twelve searched configurations, uncloseable without confirmation data that no longer exists — and it still cannot be shorted where it works.

**THE FOURTH INSTANCE, AND THE POINT AT WHICH IT STOPS BEING A COINCIDENCE.** A2c (momentum significant only at ₹7,242 capacity), A8b (measurable at 200, tradable at 100, never both), A15b (era-stable at 500, not at 200), and now A8d (era-stable at 200, but the book nets +4.27 there). **Four families, four different signals, one wall.** The recommendation A15b made is now a finding rather than a suggestion: **the desk's binding constraint is its shortable universe, not its signal quality, and any future cross-sectional equity study should be required to state up front whether its effect survives inside ~200 names — because if it does not, the outcome is already determined before the study runs.**

**What is NOT done, deliberately.** No document was emitted for any of this, and the universe sensitivities were written to a scratch directory on purpose. The matched-control construction is a diagnostic, not a strategy — turning it into a book would be a configuration chosen after seeing these results, which is the post-hoc rescue this file warns about most often.

## 57 · A8e: real F&O eligibility list and lot sizes

*2026-09-16 · Measurement · A8 PEAD · status: Current*

**2026-09-16 — A8e / Move 7: the real F&O eligibility list, measured rather than proxied (`fno_eligibility.py`, `earnings_forensics.py --ssf`). A measurement — no candidate documents, no trial budget. THE "200-NAME UNIVERSE" EVERY ENTRY ABOVE ARGUES ABOUT DOES NOT EXIST. The shortable set is a different 210 names, A8's era-stability at that breadth does not survive the correction, and the constraint that actually binds is LOT SIZE, which nothing in this file had considered.**

A15b and A8d both concluded with a breadth argument — the alpha lives in names 200–500, India lists ~208 single-stock futures, therefore it cannot be shorted. **That argument used the top 200 by trailing turnover as a stand-in for "the names this desk could short", and the stand-in is wrong in both directions.** The list is free and sitting in the instrument master this repo already ships.

**WHICH NAMES. 211 NSE single-stock futures (210 resolve to a `pit_panel` entity; NIFTYFPI is an index). By trailing-126-session turnover rank:**

| rank band | SSF names |
|---|---|
| 1–100 | 78 |
| 101–200 | 72 |
| **201–500** | **60** |

**So 60 shortable names sit inside the 201–500 band A15b called unreachable, and 40 of the top-200 names carry no future at all.** The proxy was not a conservative approximation of the truth; it was a different set of comparable size.

**WHAT THAT DOES TO A8, AND IT GOES THE WRONG WAY.** A8d's headline was that `h5_graded_neutral` is era-stable *inside* the tradable universe — the first time anything in the corpus managed that. Re-run on the actual set:

| universe | h5 matched spread | t | early | t | late | t | gate 9 |
|---|---|---|---|---|---|---|---|
| 500 | +61.3 | 6.95 | +43.3 | 3.38 | +77.3 | 6.36 | PASS |
| **200 (the proxy)** | +43.4 | 3.39 | **+45.3** | **2.29** | +40.9 | 2.48 | **PASS** |
| **ssf (the real set)** | +40.8 | 2.91 | **+34.6** | **1.61** | +45.8 | 2.48 | **FAIL** |

**The proxy was flattering, and A8d's single most important claim is withdrawn.** h21 fails at both breadths as before (ssf early t = 0.09), so the h5-versus-h21 separation gate 9 found is unaffected — what is affected is the claim that h5 clears it where a book could trade.

**Read the generosity of the test before reading the failure.** The eligibility list is TODAY'S, applied back to 2015; NSE recomputes it on the 16th of each month, so this book holds names that were not F&O-eligible for most of the sample (SWIGGY, ATHERENERG, WAAREEENER, PREMIERENE listed years after the panel starts). That is lookahead in the *favourable* direction. **It fails anyway — which is why reconstructing the historical monthly eligibility circulars is NOT worth doing.** A negative result under a generous assumption does not need a stricter one.

**AND THEN THE CONSTRAINT NOBODY HAD MEASURED. A FUTURE TRADES IN LOTS.** Priced from the tokenless public candle endpoint, one contract of each of the 210 names:

| one lot of notional | |
|---|---|
| min (VEDL, 1,150 × ₹264) | **₹303,140** |
| median | **₹660,082** |
| max (LAURUSLABS, 850 × ₹1,979) | ₹1,681,980 |

**A8 needs ~135 concurrent legs. At this desk's ₹5M book that is ₹37,037 per leg — and the CHEAPEST single-stock future in India is 8× that.** Zero of 210 names have a lot that fits. The book tops out at **~8 concurrent legs**, not 135:

| book | per leg at 135 names | names whose lot fits | max legs at the median lot |
|---|---|---|---|
| **₹5M** (this desk) | ₹37,037 | **0 of 210** | **8** |
| ₹20M | ₹148,148 | 0 of 210 | 30 |
| ₹50M | ₹370,370 | 2 of 210 | 76 |

**A 135-leg SSF book needs roughly ₹89M of gross — eighteen times this desk's capital.** *(Corrected below by gate defect #12: ₹89M is the ONE-LOT-PER-LEG point, where the marginal name is mis-weighted by up to 100%. Weights become expressible at ~₹890M.)* And A8's edge is a breadth effect: it reads +35.50 bps at 500 names, +4.27 at 200, and the whole of A8b/A8c says concentrating it destroys it. A book of eight names is not a narrower version of A8; it is a different strategy with no evidence behind it.

**THIS SUPERSEDES THE VEHICLE-SWAP SENSITIVITY RUN EARLIER THE SAME DAY.** Charging `EQUITY_FUTURES` (6.10 bps) instead of `EQUITY_DELIVERY` (22.70) moved A8's 200-name h5 cell from −0.62 to +16.04 bps against a 12.90 hurdle, and was read as the cost objection being solvable by changing instrument. **It is arithmetic on a book that cannot exist** — it sizes 200 continuous positions out of ₹5M, which single-stock futures cannot express at any price. The cost model was right and the position model was fiction. Do not cite that table.

**WHAT IS ACTUALLY AVAILABLE, since the data question was asked at the same time.** SSF price data is reachable **tokenless** on the public v3 endpoint — verified on RELIANCE, DIXON and KAYNES, 48–53 daily bars each. But only **three expiries are listed at a time**, and the public endpoint serves unexpired contracts only, so it reaches **~3 months** of rolled history per name. Deeper history needs the token-gated expired-instruments API, where this file already records RELIANCE returning 23 expiries — **~2 years, not the 11 the pit panel holds.** So even had the statistics survived, an SSF backtest would run on a fifth of the sample, and `MIN_TEST_SPAN_YEARS` would be in play exactly as it was for F&O in gate defect #10.

**THE CORRECTION TO THE STANDING CONCLUSION, AND IT IS THE PART THAT SHOULD CHANGE BEHAVIOUR.** A15b and A8d closed with "the desk's binding constraint is its shortable universe, not its signal quality," and recommended that every future cross-sectional study state up front whether its effect survives inside ~200 names. **That recommendation was built on the proxy and is now wrong in its specifics.** Three separate things bind, and they are not the same constraint:

- **Borrow coverage** — 46 SLB names, 210 SSF names. Real, and the SSF set is the wrong 210, not the top 210.
- **Lot granularity** — ₹303k minimum per position. **This is the binding one at this desk's capital, and it is the one no entry in this file had measured.** It is indifferent to how good the signal is.
- **Capital** — a broad SSF book is a ₹89M strategy. That is an operator question with a number attached, not a research task.

**A15b RE-RUN ON THE REAL SET, and it is the one case where the correction could have gone the other way.** A15's alpha lives in names 200–500 and 60 SSF names are there, so the real list should help it where it hurt A8. It does, and not enough:

| universe | early spread | t | late spread | t | gate 9 |
|---|---|---|---|---|---|
| 500 | +109.7 | 3.60 | +352.4 | 10.24 | PASS |
| 200 (the proxy) | +47.0 | **1.14** | +363.4 | 7.27 | FAIL |
| **ssf (the real set)** | **+78.0** | **1.72** | +398.8 | 6.70 | **FAIL** |

**The direction was predictable from the composition and the magnitude was not enough.** A15b's conclusion survives its own correction — but it now rests on a measured t of 1.72 on the actual shortable set rather than on the false claim that the set does not reach the band at all. The mechanism also changes on the real universe: the matched BUY leg, which A15b established as the significant one at 500 names (+161.1, t = 7.63), falls to **+56.6 at t = 1.64** on SSF, while the sell leg strengthens to −164.0 (t = −13.69). What is tradable there is mostly the short side, which is the leg A15's own entry warned carries survivorship-sensitive names a live short cannot always exit.

**And the lot floor bites A15 harder than A8.** A15 holds 60 sessions with ~73 disclosures firing per session, so on the SSF set essentially every eligible name is live at once — ~160 concurrent legs, not a subset. At the median ₹660k lot that is **~₹107M of gross against this desk's ₹5M**, twenty-one times over — and ₹107M buys one lot per leg, not a weighting; see gate defect #12. (An earlier figure of 4,389 legs was wrong: it multiplied events per session by the hold, ignoring that same-name positions net. Legs are bounded by universe size.)

**The pre-check a new cross-sectional family should have to pass is therefore not "does it survive inside 200 names" but "does it survive inside the 210 SSF names AND at the number of legs the book can actually hold".** `fno_eligibility.ssf_member_mask` makes the first half a one-line test; the second half is `book / 660,082`. Applied to the corpus as it stands, every cross-sectional equity result here — A2c, A8b, A15b, A8d — was searching a space this desk cannot trade, and four families' worth of trial budget was spent finding that out the long way.

**Reproducible: `python3 -m data.research.fno_eligibility` prints the names, bands and lot notionals; `python3 -m data.research.earnings_forensics` now reports the `ssf` universe alongside 500 and 200. Both carry `--demo` self-checks — `fno_eligibility`'s pins the two parsing rules that decide membership (index futures excluded from the single-stock list; a renamed name reachable only through its earliest entity symbol), and the SSF mask being false where a name has no price, without which a fixed name set claims membership over sessions before the company listed.**

## 58 · Gate defect #12: position_granularity (gate 10)

*2026-09-16 · Gate change · Gates · status: Current*

**2026-09-16 — gate defect #12, `position_granularity`, the TENTH gate. Added for the same reason gate 9 was: the set would otherwise promote something already known to be unexecutable. Approved by Deepak Chauhan, Founder.**

**`capacity` tests a CEILING and nothing tested the FLOOR.** `capacity_inr` is the notional one leg can ABSORB, so the capacity gate asks "is my per-leg stake small enough for the market to fill?" An instrument also has a smallest expressible position — one share in cash equity, one **LOT** in futures — and a book fails just as completely when its per-leg stake is too SMALL to buy one unit. A book needs `floor <= per_leg <= ceiling`, and for nine gates only the ceiling was ever checked.

**A8e made it concrete rather than hypothetical.** The cheapest NSE single-stock-futures lot is ₹303,140 and the median ₹660,082, against the ₹37,037 per leg a ₹5M book spreads over A8's ~135 legs. **Capacity passes all of it** — ₹37,037 is far below what the market absorbs — and zero of 210 names have a lot that fits. A8's h5 cell stands at 8/9 failing `deflated_sharpe` alone; close that gate and the set reads **9/9 and `PAPER_TRADE`** for a book no instrument in this market can hold.

**The threshold is set by ROUNDING, not affordability, which is why it is ten units and not one.** A leg that affords 1.4 lots trades 1 — a 29% mis-weighting the backtester does not model. `MIN_POSITION_UNITS_PER_LEG` = 10 caps whole-unit rounding at 10%. This is the same floor this file already recorded in prose for cash equity — *"below roughly ₹2M the book holds ~135 names at under ₹15,000 each, which at a median price of ₹629 is about twenty shares… the backtest stops describing anything tradable"* — now enforced rather than remembered.

**AND IT CORRECTS THE A8e ENTRY'S OWN CAPITAL FIGURE, upward by 10×.** A8e said a 135-leg SSF book "needs roughly ₹89M of gross". That is the **one-lot-per-leg** point, where every name is held at whatever weight its lot happens to imply and the marginal name is mis-weighted by up to 100%:

| book | median lots per leg at 135 legs |
|---|---|
| ₹5M *(this desk)* | **0.06** |
| ₹20M | 0.22 |
| ₹50M | 0.56 |
| ₹89M *(A8e's figure)* | **1.00** |
| **₹890M** | **10.0 — the first point the weights are expressible** |

**A broad SSF book is a ₹890M strategy, not a ₹89M one.** Read the A8e entry's ₹89M and A15b's ₹107M as absolute floors at which the book becomes possible rather than sizes at which it becomes sane.

**WHAT IT DOES NOT DO, and this is the load-bearing half.** It is scored **only when the document reports `min_position_inr`**, and **no document in the corpus does**, so every recorded verdict is provably unmoved. This is deliberate and it is not timidity: a universally-failing tenth gate would shift `recommend`'s `passed >= total - 2` threshold and flip `a8b_era_late_h5_graded_neutral` from 7/9 `MORE_RESEARCH` to 7/10 `REJECT` **with nothing re-measured**. Gate defect #3 was applied retroactively only because `holding_period_minutes` was already recorded; this needs a measurement nothing has, so the rule stands — **a study must be RE-RUN to be re-scored.**

**The omission is not a loophole a new study can take.** `build_evidence_document` DERIVES the field when the caller leaves it None — one share at the **median** close across the book's legs (median, not mean, so one ₹48,000 name cannot claim the whole book is coarse). Any study that re-runs through the shared builder gets it automatically and correctly. **A study trading anything with a lot must pass it explicitly as `lot_size x price`**, because one share is then a fiction: ₹3.0 lakh against a median share price near ₹629 is a factor of ~480, and silently deriving the share price for a futures book would produce exactly the false pass this gate exists to prevent.

**The gate correctly does NOT fire for cash equity at this desk's size** — one share at ₹629 against ₹37,037 a leg is 59 units — which is the test that it catches a real constraint rather than manufacturing a failure. Both directions are pinned: `test_a_lot_based_book_that_cannot_buy_one_unit_per_leg_is_rejected` asserts capacity still PASSES on the same evidence (that is the whole point), `test_a_cash_equity_book_at_the_desks_size_is_not_penalised`, `test_a_document_predating_the_field_keeps_the_nine_gates_it_was_judged_under`, and `test_whole_unit_rounding_error_is_what_sets_the_threshold`. 79 of 79 ranker tests pass.

**Corpus: 113 documents, 16 families, 0 promotable — unchanged, as it must be.**

**The general lesson, which is the reusable part.** Every gate in this set was written against CASH EQUITY, where the smallest position is one share and therefore never binds at any book size this desk would run. The moment an instrument with a contract unit enters the picture, a gate that silently assumes divisibility stops describing the world. **Before pointing any existing gate at a new instrument class, ask which of its assumptions were free in equity and are not free there** — granularity is the one that just surfaced; expiry, roll and margin are the obvious next three, and none of them has a gate either.

## 59 · A2d: momentum re-run point-in-time at 5M

*2026-09-16 · Study · A2 Momentum · status: Current*

**2026-09-16 — A2d: the twelve declared momentum cells re-run point-in-time at ₹5M (`momentum_study.py --price-source pit`). `a2mom_12m1_quintile_longonly` passes ALL TEN GATES and is the FIRST `PAPER_TRADE` recommendation this programme has produced in sixteen families. It must not be promoted, and the reasons are below. No new family — a re-run supersedes, so the trial count stays 12.**

**THE PRE-REGISTERED PREDICTION WAS WRONG IN BOTH HALVES, and that is the first thing to record.** Written down before the run: *"`era_stability` fails… I expect 7/9 or 8/9, failing era_stability, possibly universe_benchmark on the pit panel."* **`universe_benchmark` passes for all six long-only cells, and `era_stability` passes for one.** The reasoning behind the prediction — A2's own note that "every test window sits in the post-2020 bull market" — was about raw returns, and the statistic gate 9 actually scores here is the excess OVER the universe, which a bull market lifts on both sides. The prediction mistook a regime argument about levels for one about differences.

**WHY IT WAS 4/9 BEFORE, AND WHY THAT WAS NOT A VERDICT.** Momentum was written off 2026-09-02 and has sat at 4/9 since. Four of its five failures were artifacts of never having been re-run, and the gate details said so in their own words:

| gate | recorded | what it actually was |
|---|---|---|
| `sample_size` | 68 vs 100 | *"test_span_years not reported, so the count-only rule this document was written under still applies"* — the rule became 30 observations over 3 years in defect #4. It has **71 over 5.6** |
| `capacity` | ₹7,242 vs ₹1M | measured at **₹50M**, with the ever-member bug, and no `instruments_held`. At ₹5M over 106 legs it reads **₹4,212,713 against ₹47,170 — 89× clear** |
| `universe_benchmark` | silent | A2c had already MEASURED it and no document carried the number |
| `point_in_time` | false | `pit_panel` did not exist when A2 ran |
| `era_stability` | silent | genuinely unmeasured — the one real unknown |

**A stale failure and a real one are indistinguishable in the ranker's output, and the difference here was four gates.** That is the reusable lesson: after any gate change or data rebuild, a recorded verdict is a claim about the OLD gate set, and the corpus needs re-reading rather than re-citing.

**THE CORROBORATION IS THE STRONGEST IN THE CORPUS.** A2c measured the selection excess at **+10.09%/yr, t = 2.74**, on the Upstox lake, in scratch analysis, in September. This run measures **+10.06%/yr, t = 3.24**, on the survivorship-free `pit_panel`, inside a committed study, writing the number into the document. **Two independent price panels, different code paths, agreeing to three decimal places.** Survivorship is therefore not what produces it — the panel that contains the delisted names gives the same answer as the one that does not.

| | book | equal-weighted own universe | excess | t |
|---|---|---|---|---|
| full sample, 122 months | **23.03%/yr** | 12.97%/yr | **+10.06%/yr** | **+3.24** |

**And the era split is stable in EFFECT SIZE, not merely in significance** — which is what separates this from A8 and A15, both of which were post-2020-only:

| era | mean monthly selection excess | t | n |
|---|---|---|---|
| early, → 2021-09 | **+77.0 bps** | +2.12 | 61 |
| late, 2021-09 → | **+67.3 bps** | +2.59 | 61 |

The weaker t comes from variance, not from the effect fading; the early era is if anything the *stronger* one. That is the opposite shape to every other event result in this file.

**ALL TEN GATES, with the margins:**

| gate | result |
|---|---|
| net_edge_bps | +825.11 vs >178.48 *(a 69-session hold; read the +10.06%/yr excess instead — see defect #3)* |
| deflated_sharpe | P = 0.9999 vs 0.99687, observed 1.290 against a 0.707 benchmark over 12 trials |
| purged_walk_forward | retention 1.459 |
| sample_size | 71 observations over 5.6 out-of-sample years |
| signal_half_life | 69-session hold vs 112-session half-life (IC 0.0393 at t = 2.85) |
| capacity | ₹4,212,713 per leg vs ₹47,170 required — **89×** |
| position_granularity | ₹47,170 buys **138.8** shares at a ₹340 median close *(gate defect #12, and it correctly does not bite in cash)* |
| point_in_time | attested, `pit_panel` |
| universe_benchmark | **+1006.2 bps/yr, t = +3.24** |
| era_stability | early **+2.12**, late +2.59 |

**IT MUST NOT BE PROMOTED, AND HERE IS THE WHOLE LIST.**

- **NO OUT-OF-SAMPLE CONFIRMATION. This is exactly A4's position before A4b inverted it.** A4 reached 5/7 and was the best thing in the repo; one disjoint-universe run took it from +55.04 to −57.62 bps. Nothing here has been tested on names it was not searched over. Until that is done, 10/10 means what A4's 5/7 meant. **This is the single most important sentence in this entry.**
- **GATE 9 HAS NO MULTIPLE-TESTING CORRECTION, and this candidate is the one cell of twelve that cleared it.** The deflated Sharpe corrects selection on SHARPE; nothing corrects selection on era stability. Worse, **the other five long-only cells all share one shape and this one does not**: 12m1_zscore 3.02/1.75, 6m1_quintile 2.63/1.48, 3m1_quintile 2.59/1.23, 6m1_zscore 2.95/1.01, 3m1_zscore 1.97/0.96 — **every one strong early and weak late, and only `12m1_quintile` has late above early.** Either the twelve-month window and the quintile construction are genuinely the robust pair (the canonical academic window, and the construction less sensitive to outliers — a real prior), or this is the cell where noise happened to land the right way. **The data here cannot separate those two readings.** Flagged as a probable gate defect #13 and deliberately NOT patched: changing a measurement rule in the same session that its output decides one's own result is the failure this file documents most often.
- **The weaker era clears by 0.12.** `MIN_ERA_T` = 2.0 was set 2026-09-04 against A8's numbers, so unlike A8's own 2.10 it was not chosen with these in view — but a 0.12 margin is not a margin to put money behind.
- **Test Sharpe EXCEEDS train (1.29 against 0.88, retention 1.459).** Nothing is fitted, so that is regime rather than overfitting, and it is the shape that flagged A2b's beta bug. It is partly defused by the benchmark being relative — a bull market lifts book and universe together — but it is not explained.
- **The `neutral` cells are not the same finding and must not be cited as support.** `a2mom_12m1_quintile_neutral` reaches 9/10 failing era stability, and every neutral cell needs SLB borrow for 106 short legs against a 46-name SLB list. **Only the LONG-ONLY cell is executable**, which is also why it escapes everything A8e found: long-only needs no borrow, and cash shares have no lot.
- **`MFT-022` blocks registration regardless.** No name may enter the factory without a promotion evidence pack approved and dated by Head of Trading — never a Claude Code session. `PAPER_TRADE` is the ranker's recommendation, not a decision.

**WHY THIS ONE ESCAPED THE WALL THAT KILLED THE OTHER FOUR.** A2c, A8b, A15b and A8d each found real cross-sectional alpha and each died on the shortable universe or the lot floor. This cell is **long-only in cash equity**: no borrow, so the 46-SLB / 210-SSF constraint is irrelevant; shares are divisible, so gate defect #12's ₹303k lot floor is irrelevant; and at ₹5M its capacity clears 89× where at ₹50M it did not. **The desk's small book is what makes it viable, which is the exact inverse of every capacity argument recorded before it.**

**THE ONE NEXT STEP, and nothing else should be run first: a disjoint-universe confirmation of `a2mom_12m1_quintile_longonly`, nothing tuned.** `pairs_confirmation_study.py` and `earnings_confirmation_study.py` both show the pattern to follow — `declared_cell()` raising on any configuration the parent never ran, and a hard overlap check in code. Under lineage pooling (defect #11) it is scored against A2's own 12 trials and must beat the 0.707 benchmark on its own Sharpe, not inherit a zero one. **Record the prior first: A4b inverted.** *(That sentence originally read "the base rate for confirmations in this programme is one for one against" and was WRONG — A8b's disjoint-universe test replicated at t = 5.16. Corrected in the A2e entry below, which makes the record two replications and one inversion.)*

**Corpus: 111 distinct candidates, 16 families, 1 promotable** — the first time that last number has not been zero. The twelve lake-era `a2mom` documents are superseded rather than deleted, so the audit trail survives; the ranker takes newest per `alpha_name` and the trial count stays 12.

## 60 · A2e: disjoint-universe confirmation of A2d; gate defect #13

*2026-09-16 · Confirmation · A2 Momentum · status: Current*

**2026-09-16 — A2e: the confirmation of A2d's 10/10 cell (`momentum_confirmation_study.py`). THE EFFECT REPLICATES AND ITS ERA STABILITY DOES NOT. The pre-registered prediction was right in both halves this time. `a2mom_12m1_quintile_longonly` is no longer promotable, and the reason it stopped being promotable is a new gate — defect #13 — because nothing in the set could previously demote a candidate its own confirmation contradicted.**

One cell, nothing tuned, on **1,480 names ranked beyond the top 500 at EVERY rebalance** — never a member, so genuinely untouched by A2 rather than merely absent on the last date. `declared_cell()` raises on any configuration A2 never declared and `assert_disjoint()` is a hard failure, both following A4b.

| | parent (A2d) | **confirmation (1,480 fresh names)** |
|---|---|---|
| selection excess over its own universe | +10.06%/yr | **+8.64%/yr** |
| t | +3.24 | **+2.55** |
| book vs universe | 23.03% vs 12.97% | 18.93% vs 10.30% |
| era early | +77.0 bps/mo, t = **2.12** | +62.1 bps/mo, t = **1.63** |
| era late | +67.3 bps/mo, t = 2.59 | +58.3 bps/mo, t = 2.06 |
| gate 9 | PASS | **FAIL** |

**THE GOOD HALF IS REAL AND SHOULD NOT BE UNDERSOLD. This is NOT A4b.** A4's confirmation inverted the sign (+55.04 → −57.62 bps) and killed the hypothesis. Here the excess **replicates and stays significant at t = 2.55 on 1,480 names the search never saw.** Cross-sectional momentum selection in Indian equities is a real effect, it is not a survivorship artifact (two independent price panels agree), and it is not confined to the liquid band. That is now established about as well as this desk can establish anything.

**THE BAD HALF IS DECISIVE FOR PROMOTION, and the arithmetic rules out the easy excuse.** The obvious defence is that 1,480 illiquid names are simply noisier, so the t falls while the effect holds. **The standard errors say otherwise** — they are nearly identical across the two universes:

| era | parent mean / t → SE | confirmation mean / t → SE |
|---|---|---|
| early | 77.0 / 2.117 → **36.4** | 62.1 / 1.633 → **38.0** |
| late | 67.3 / 2.594 → **25.9** | 58.3 / 2.064 → **28.2** |

**The t fell because the EFFECT is ~20% smaller outside the top 500, not because the measurement is noisier.** So the parent's gate-9 pass — which cleared the 2.0 threshold by 0.12 — does not replicate on fresh names, and the pre-run worry was the right one: gate 9 carries no multiple-testing correction, `12m1_quintile` was the single cell of six whose late era beat its early era, and that pattern did not survive contact with data it had not been selected on.

**A CORRECTION TO WHAT THIS FILE SAID YESTERDAY ABOUT CONFIRMATIONS.** The A2d entry recorded "the base rate for confirmations in this programme is one for one against." **That was wrong and it understated the record.** A8b's disjoint-universe test REPLICATED (h21 +119.6 bps at t = 5.16 on 556 never-top-500 names); A4b inverted. With A2e the record is **two replications and one inversion**, not one loss out of one. The claim was made from memory of the most vivid case.

**GATE DEFECT #13 — A FAILED CONFIRMATION DID NOT DEMOTE ITS PARENT. THE ELEVENTH GATE.**

The ranker scores every document independently, so a candidate keeps its verdict whatever its own confirmation found. **This has now happened twice and the first time was papered over in prose:**

- **A4** reached 5/7 and stayed above REJECT after A4b inverted it. This file had to write, in words, that the repo's best candidate was one "which this test says not to believe" — because no gate could say it.
- **`a2mom_12m1_quintile_longonly`** read **10/10 `PAPER_TRADE`** with its own confirmation failing `era_stability`, the single gate whose pass had made it promotable.

That is gate defect #9's situation for the third time: **the set recommending promotion of something already known not to replicate.** So a confirmation that fails a gate its parent PASSED is now a failing gate on the parent. Three deliberate asymmetries:

- **Silence does not fail.** An unconfirmed candidate is a different and lesser problem than a contradicted one, and failing silence would move every recorded verdict in a corpus holding two confirmations. It is scored only where a confirmation exists.
- **A clean confirmation adds no PASS.** Replicating once is not evidence of promotability on its own, and a symmetric gate would let a candidate bank a free pass for a test it was always expected to survive.
- **A gate the parent ALREADY fails is not a contradiction** — the parent was being judged on it either way.

**Net effect: `a2mom_12m1_quintile_longonly` moves 10/10 `PAPER_TRADE` → 10/11 `MORE_RESEARCH`, failing `confirmation` alone. A4's surviving cell picks the gate up retroactively and stays `REJECT` (5/10 → 5/11). No other document is touched, because no other document has a confirmation. Corpus: 112 candidates, 16 families, back to 0 promotable.**

**WHERE THIS LEAVES MOMENTUM, stated so it is not read as a death.** The hypothesis is in better shape than it has ever been and is not promotable:

- **Established:** a real, survivorship-free, point-in-time selection excess of +8.6 to +10.1%/yr over an equal-weighted hold of its own universe, significant on two disjoint universes, in a long-only cash book that needs no borrow, has no lot floor, and clears capacity 89× at ₹5M. It escapes every wall A8e found.
- **Not established:** that the effect is stable enough across eras to survive gate 9 anywhere but the one cell it was selected in.

**The honest next question is NOT another backtest.** Both universes agree the effect is there and agree it is weaker and less era-stable than the single flattering cell suggested. A third backtest on a fourth slice would add a number, not evidence. What would change the answer is either **a pre-declared cell at a horizon or construction chosen BEFORE seeing these era splits** — which is a new trial and must be approved under MFT-016 — or accepting ~+9%/yr as the honest expectation and deciding whether a book that cannot clear gate 9 is one this desk wants to run. **That second one is a Head of Trading decision, not a research task.**

## 61 · A2f: equal-weight ensemble of long-only cells

*2026-09-16 · Study · A2 Momentum · status: Current*

**2026-09-16 — A2f: the ensemble cell (`momentum_ensemble_study.py`). THE PREDICTION HELD. An equal-weighted blend of A2's six long-only cells does not diversify away the era instability, confirming it is a common factor rather than six idiosyncratic selection quirks — and the blend fails on its own account too. A further cell within the existing A2 family (Deepak Chauhan, Founder, 2026-09-16, selecting the "new A2 momentum cell" option); MFT-016 was not invoked because no new family opens.**

**One declared cell, chosen for a stated reason before running: equal weight across all six of A2's declared long-only cells** (`MEMBER_CELLS` is read programmatically from `GRID`, pinned by a self-check, so it cannot silently diverge from what A2 actually ran). The prediction was written into the module before any data was touched: *"era stability STILL FAILS, because the shared early-strong pattern in five of six cells looks like a common factor, and diversification does not remove a common factor."*

| | early | t | late | t | gate 9 |
|---|---|---|---|---|---|
| ensemble | +81.9 bps/mo | **+2.87** | +44.5 bps/mo | **+1.80** | **FAIL** |
| parent (`12m1_quintile`) | +77.0 | +2.12 | +67.3 | +2.59 | PASS |
| confirmation (A2e) | +62.1 | +1.63 | +58.3 | +2.06 | FAIL |

**The blend is not a weaker version of the parent — it is a DIFFERENT failure shape.** The parent barely cleared on its weak (early) era; the ensemble clears its strong (early) era comfortably and fails on the SAME side (late) the confirmation failed on. Averaging six cells produced neither the parent's shape nor a diversified improvement — it produced the shape five of the six members already had. That is the mechanism working exactly as the prediction argued: a common late-era weakness across constructions and formation windows cannot be diversified away by blending those same constructions and windows, because it is not idiosyncratic to any one of them.

**The excess itself replicates a third time** — +8.49%/yr at t = 3.35, against the parent's +10.06% (t=3.24) and the confirmation's +8.64% (t=2.55). Three measurements, three price/universe/construction combinations, all in the 8.5–10.1%/yr band. **The size of the effect is no longer in serious doubt. Its era stability is now doubted three separate ways.**

**The cell also fails on its own terms, independent of the prediction.** `deflated_sharpe` fails outright — P = 0.5728 against 0.99687 required, observed Sharpe 1.086 against a benchmark of 0.739 that has now risen to reflect **14 trials in the A2 family** (12 original + the confirmation, which shares A2's `study.study` label and entered the pool + the ensemble itself). **This is MFT-016's cost arriving inside a single family**: A2 now carries more searched configurations, and every remaining A2 cell's bar rose a little as a direct result of running this one. `signal_half_life` is also unscored — an ensemble of three different formation windows has no single IC curve to measure a half-life from, and the field was correctly left absent rather than reporting one arbitrarily.

**A SIDE EFFECT WORTH RECORDING: gate defect #13 (2026-09-16, same day) independently caught a THIRD historical contradiction while scoring this.** `a8pead_h5_graded_neutral` — the h5 cell recorded as A8's leading candidate — now also fails `confirmation`, because both of A8b's era-split children (`a8b_era_early_h5_graded_neutral`, `a8b_era_late_h5_graded_neutral`) fail `capacity`, `point_in_time` and `purged_walk_forward`, gates the parent passes. This was always true — the A8b entry itself recorded the early-era cell's negative train Sharpe in September — but until today's gate no mechanical check said so; it lived only in the prose warning readers to distrust the number. A8 was already blocked on `deflated_sharpe`, so this changes no verdict, but it is the gate doing exactly what it was built for a second time in the same session, on a case nobody was specifically looking for.

**Corpus: 113 candidates, 16 families, 0 promotable.** No new family opened; A2's trial pool is 14, up from 12 before today.

**WHERE THIS LEAVES MOMENTUM. Three eras-split readings — the parent, the disjoint-universe confirmation, and the diversified ensemble — now agree on the same two things: the selection excess is real at roughly +8.5 to +10%/yr, and it is not stable enough across regimes to clear gate 9 anywhere except the one construction that was selected for having cleared it.** That is no longer a single cell's bad luck; it is the same finding reached three independent ways. **The honest conclusion is that A2's twelve-cell grid does not contain an era-stable long-only construction, and searching for one inside the same six constructions (this ensemble) does not find one either.**

**What would still move this, and what would not.** A genuinely different construction — not a re-blend of the same six, but a different formation logic (e.g. risk-adjusted / volatility-scaled momentum, which the literature treats as addressing exactly this kind of regime instability rather than a re-weighting of the same signal) — would be a new trial inside the SAME family (needs no MFT-016 approval, since A2 already exists) but should be pre-declared and run with its own recorded prediction, not chosen after seeing this result. **A fourth re-blend of the existing six would not**; the ensemble already tested that direction and it is answered.

## 62 · A2g: risk-adjusted momentum

*2026-09-16 · Study · A2 Momentum · status: Current*

**2026-09-16 — A2g: risk-adjusted (volatility-scaled) momentum, the construction A2f's closing paragraph named (`momentum_riskadjusted_study.py`). IT IS A BETTER SIGNAL ON EVERY MEASURE AND IT IS NOT ERA-STABLE EITHER. The cell reached 10/10 `PAPER_TRADE` — the second in the programme's history — and its own disjoint-universe confirmation failed gate 9 and demoted it, exactly as A2e demoted A2d hours earlier. THE VALUE IS THE FALSIFIED MECHANISM, not the verdict. A further cell inside the existing A2 family; no MFT-016 approval needed and none sought.**

A2f closed by naming the one direction left: *"a genuinely different construction — not a re-blend of the same six, but a different formation logic (e.g. risk-adjusted / volatility-scaled momentum)... should be pre-declared and run with its own recorded prediction."* This is that cell, and it was run exactly that way.

**THE MECHANISM IT TESTED, stated before running.** All six declared long-only cells rank on RAW formation return, which is systematically larger for high-volatility names — so a raw 12-1 winner list carries a **high-volatility tilt**, and a high-vol tilt is exactly the kind of exposure whose relative performance flips with regime. Dividing the formation return by the name's own trailing volatility removes the tilt while keeping the momentum ordering. **If the era instability IS the high-vol tilt, removing it fixes gate 9. If the instability is a property of momentum selection itself, nothing changes.** That is a real fork with a falsifiable answer, which is what distinguishes it from a seventh re-blend.

Note it is NOT A2's `zscore` construction. That standardises the formation return ACROSS the cross-section (one scalar per date); this standardises WITHIN each name by that name's own risk (one scalar per name per date). Only the second selects on risk.

**THE COST WAS MEASURED BEFORE IT WAS PAID, AND THAT TECHNIQUE IS THE REUSABLE PART.** Running this adds a 15th trial to A2's pool, raising the deflated-Sharpe benchmark for every A2 cell — including the 10/11 incumbent, which passes gate 2 at P = 0.99974 against 0.99687 required, a margin of 0.0003. Rather than discover the consequence afterwards, the counterfactual was computed first by re-scoring the incumbent with a hypothetical 15th Sharpe in the pool:

| 15th trial's Sharpe | benchmark | incumbent's P | incumbent |
|---|---|---|---|
| −0.50 | 0.9663 | 0.97936 | **DEMOTED** |
| 0.00 | 0.8330 | 0.99802 | survives |
| **0.88** | **0.7251** | **0.99982** | survives — *and improves* |
| 1.29 | 0.7469 | 0.99969 | survives |
| 1.80 | 0.8343 | 0.99797 | survives |
| 2.20 | 0.9383 | 0.98670 | **DEMOTED** |
| 3.00 | 1.2041 | 0.70614 | **DEMOTED** |

**The benchmark rises with the VARIANCE of the pool's Sharpes, not merely with their count** — `expected_max_sharpe` multiplies by `sqrt(sharpe_variance_across_trials)`. So a *mediocre* new cell (SR ≈ 0.88, near the pool's mean) pulls the dispersion in and **raises** the incumbent's P to 0.99982, while a spectacular one (SR ≥ 2.0) destroys it. Only an extreme result in either direction moves anything. The realised Sharpe was **1.332**, inside the predicted safe band, and the incumbent survived at 0.99950 exactly as computed. **Before spending a trial against a pool that already contains a passing candidate, compute what that trial does to the incumbent. It is minutes of arithmetic and it needs no new data.**

**THE PRE-REGISTERED PREDICTION, and all three parts are worth keeping because two held and the important one did not.**

1. *"Selection excess lands in the SAME +8.5 to +10 %/yr band."* **HELD, and more exactly than intended: +10.06 %/yr, t = 3.09** — the same figure to two decimals as A2d's +10.06 (t = 3.24). Two different signals selecting from the same universe produce the same excess.
2. *"Era stability ~40% — IF the instability is the high-vol tilt, removing it helps."* **HELD ON THE PARENT UNIVERSE AND FAILED ON CONFIRMATION.** See below; this is the finding.
3. *"Book overlap with A2d must be below 80%, or the transform is inert."* **HELD at 74.6%** — the transform genuinely reselects roughly a quarter of the book, so this is independent evidence and not a near-duplicate wearing a new name. The guard was built in precisely so an inert transform could not be reported as a new result.

**THE SIGNAL IS GENUINELY BETTER. That is not in doubt and it is not enough.**

| | A2d (raw) | **A2g (risk-adjusted)** |
|---|---|---|
| IC at lag 0 | 0.03932 (t = 2.85) | **0.04184 (t = 3.19)** |
| IC at lag 21 | 0.04162 (t = 3.10) | **0.04629 (t = 3.68)** |
| IC at lag 126 | 0.01323 (t = 1.03) | **0.02074 (t = 1.81)** |
| half-life | 111.8 sessions | **125.4 sessions** |
| test Sharpe | 1.290 | **1.332** |
| era early / late | 2.12 / 2.59 | **2.22 / 2.26** |

**Stronger IC at every lag, a longer half-life, a higher Sharpe, and — the part that made it 10/10 — a BALANCED era profile.** A2d's eras run 2.117 / 2.594, late-strong, clearing the weaker side by 0.117. A2g's run 2.218 / 2.257, nearly equal, clearing by 0.218. That balance is what an era-stable effect is supposed to look like, as against one that merely clears.

**AND THE CONFIRMATION SAYS THE BALANCE DOES NOT TRANSFER.** Same declared cell, nothing tuned, on the **1,480 names never in the top 500 at any rebalance** (`disjoint_membership` and the hard `assert_disjoint` reused from A2e rather than reimplemented):

| | parent (A2g) | **confirmation, 1,480 fresh names** |
|---|---|---|
| selection excess | +10.06 %/yr | **+7.48 %/yr** |
| t | +3.09 | **+2.02** |
| test Sharpe | 1.332 | **1.368** |
| era early | 83.1 bps/mo, t = **2.22** | 65.8 bps/mo, t = **1.92** |
| era late | 53.5 bps/mo, t = **2.26** | 26.8 bps/mo, t = **0.88** |
| gate 9 | PASS | **FAIL** |

**THE MECHANISM IS FALSIFIED, and that is the result this entry exists to record.** The high-volatility tilt is NOT what destabilises cross-sectional momentum on this desk's data. Removing it produced a better signal by every measure a signal can be measured by — and the era instability came back unchanged on names the search had never seen. Whatever drives it is a property of momentum selection itself, not of the risk profile of the names momentum happens to pick.

**Do not read the confirmation as a weak book.** Its own test Sharpe is **1.368, HIGHER than the parent's 1.332** — the book makes money on illiquid names. What does not replicate is the **selection excess over its own universe** and its stability across eras. That distinction is A2c's lesson arriving again: a book's return and a book's selection alpha are different quantities, and only the second is the hypothesis.

**Gate defect #13 did its job again, automatically.** `a2rav_12m1_quintile_longonly` moved **10/10 `PAPER_TRADE` → 10/11 `MORE_RESEARCH`**, failing `confirmation` alone, with no human noticing required. Both A2 long-only leaders now sit in identical positions — 10/11, each failing only because its own confirmation contradicts it.

**WHERE MOMENTUM NOW STANDS, after five independent era readings.**

| reading | construction | era verdict |
|---|---|---|
| A2d | raw 12-1 quintile, parent universe | PASS (weaker era clears by 0.117) |
| A2e | same cell, 1,480 disjoint names | FAIL (early 1.63) |
| A2f | equal-weight ensemble of six cells | FAIL (late 1.80) |
| **A2g** | **risk-adjusted, parent universe** | **PASS (clears by 0.218)** |
| **A2g-conf** | **risk-adjusted, 1,480 disjoint names** | **FAIL (late 0.88)** |

**The pattern is now unambiguous and it is not about which construction is used: EVERY cell passes gate 9 on the universe it was selected in and FAILS on names it was not.** Two constructions, one ensemble, five readings. The selection excess itself is beyond doubt — it has now replicated at +7.5 to +10.1 %/yr across five measurements on three universes with two different signals — and its era stability has never once survived contact with fresh data.

**WHAT WOULD AND WOULD NOT MOVE THIS NOW.**

- **A sixth backtest would not.** Five readings agree. A different formation window, a different tail fraction, a sector neutralisation — each would produce another cell that passes on its own universe and fails on fresh names, because that is what the last five did. **The search inside A2 is finished**, and continuing it costs every other family a benchmark rise for an answer already known.
- **What is genuinely unanswered is WHY the excess is era-unstable while remaining highly significant in aggregate.** That is a forensic question of the A2c/A15b kind — a matched-control decomposition of where the excess accrues by era and by liquidity band — not another cell. It emits no candidate documents and spends no trial budget. It is the honest next research step if one is wanted.
- **The decision that does not need more research at all**: the selection excess is real, survivorship-free, point-in-time, long-only in cash equity — no borrow, no lot floor, capacity clear 89× at ₹5M — and it does not clear gate 9 anywhere it was not selected. **Whether a book with that profile is one this desk runs is a Head of Trading decision.** A2e said this already; A2g is the evidence that a better construction does not dissolve the question.

**One shared-code change, deliberately additive.** `momentum_signal.information_coefficients` gained a `signal: pd.DataFrame | None = None` keyword so a transformed signal's IC can be measured on identical machinery rather than duplicating the Spearman loop per construction. Defaulting to None keeps all six existing callers byte-identical — verified by asserting the default path and an explicit same-signal path return equal frames — so it cannot move a recorded half-life. This is the *permitted* form of the change the A15 `drift_profile` entry refused: that one would have altered A8's recorded numbers, this one provably alters nothing.

**Corpus: 115 candidates, 16 families, 0 promotable.** A2's trial pool is 16, up from 14 — the new cell and its confirmation both carry A2's `study.study` label and both correctly entered the pool. `a2ens_longonly_equal` fell further to P = 0.5674 as a direct result, which is MFT-016's cost operating inside a family for the second time.

## 63 · A2h: forensics on gate 9 itself

*2026-09-16 · Forensics · Gates · status: Current*

**2026-09-16 — A2h: forensics on gate 9 itself (`momentum_era_forensics.py`; a measurement — no candidate documents, no trial budget). MOMENTUM'S PROBLEM IS NOT ERA INSTABILITY. Five entries in this file have called it that and the diagnosis is wrong. In all four A2 readings the two eras are statistically INDISTINGUISHABLE from each other; what actually differs is the strength of the effect between the liquid-500 and everything below it. A proposed gate defect #14 is stated and DELIBERATELY NOT IMPLEMENTED.**

**THE INCONSISTENCY THAT PROMPTED THIS.** Five readings have been scored on gate 9 and the failures do not line up: **A2e failed the EARLY era; A2f and A2g' failed the LATE era.** A genuine time-decay fails late every time. Failing early once and late twice is the signature of a threshold being crossed by sampling noise rather than of an effect that dies.

**WHAT GATE 9 ACTUALLY ASKS.** `alpha_candidate_ranker` takes `weaker = min(|early_t|, |late_t|)` and requires it to reach `MIN_ERA_T` = 2.0. **Each half is tested against ZERO, independently; the two halves are never compared to each other.** That is a test of whether each era is separately significant — a POWER test — and not a test of whether the effect CHANGED, which is what "era stability" means in words.

The arithmetic consequence was never written down. A t-statistic scales with sqrt(n), so halving a sample divides each half's t by about sqrt(2). **A perfectly CONSTANT effect therefore needs an overall t of at least 2.83 before both halves can reach 2.0 at all** — and more in practice, because each half must also survive its own sampling variation. Gate 9's founding argument said "an effect significant at t = 5.7 overall should read about 4 in each half", which is correct, and is exactly why the gate works for A8's t = 5.7 and silently becomes a coin flip at A2's t = 3.1.

**THE MEASUREMENT. The two eras never differ, in any reading.**

| reading | overall t | early t | late t | gate 9 | early−late | **difference t** | halves differ? |
|---|---|---|---|---|---|---|---|
| A2d raw / parent | 3.24 | 2.12 | 2.59 | PASS | +9.7 bps | **0.22** | no |
| A2e raw / disjoint | 2.55 | 1.63 | 2.06 | FAIL | +3.8 | **0.08** | no |
| A2g riskadj / parent | 3.09 | 2.22 | 2.26 | PASS | +29.7 | **0.67** | no |
| A2g' riskadj / disjoint | 2.02 | 1.92 | 0.88 | FAIL | +39.0 | **0.85** | no |

**Welch two-sample t on the early-minus-late difference runs 0.08 to 0.85 across all four.** Not one reading provides evidence that the effect changed between eras. The largest gap in the corpus — A2g's 83.1 vs 53.5 bps/mo, which reads as a dramatic decay — is t = 0.67, which is nothing.

**THE SPLIT SWEEP, AND IT DOES NOT SAY WHAT THE ABOVE MIGHT SUGGEST.** Re-splitting each series at all 75 admissible boundaries rather than only the midpoint:

| reading | gate 9 passes at |
|---|---|
| A2d raw / parent | **63%** of boundaries |
| A2g riskadj / parent | **33%** |
| A2e raw / disjoint | **1%** |
| A2g' riskadj / disjoint | **0%** |

**Read both halves of this together, because either alone misleads.**

- **The two PASSES are boundary-dependent and should not be relied on.** A2d passes at 63% of split points and A2g at 33% — so A2g's 10/10 in particular rested on a midpoint that happens to fall in the more favourable third of boundaries. Neither pass is a robust property of the series.
- **The two FAILURES are robust — at 1% and 0% — but NOT because of era instability.** They fail at essentially every boundary, and their halves still do not differ from each other. Both facts hold at once for one reason: **the effect on the disjoint universe is uniformly weaker**, so neither half clears 2.0 wherever the line is drawn. Their overall t's are 2.55 and 2.02, at or below the 2.83 floor, so they *cannot* pass by construction.

**SO THE DIAGNOSIS CHANGES, AND THIS IS THE ENTRY'S POINT. Gate 9 conflates two different failures:** "the effect changed between eras" and "the effect is too weak to detect in either era". **Every A2 reading is the second kind.** A2e's own standard-error decomposition already established the mechanism and this confirms it from a second direction: the excess outside the top 500 is roughly 20–25% smaller with near-identical standard errors, and a 20% smaller effect is exactly enough to lose half-sample significance. **The liquidity band is the variable, not the calendar.**

Five entries in this file — A2d, A2e, A2f, A2g and the A2g confirmation — describe this as era instability. **That framing is superseded.** The underlying verdicts do not move, but the reason recorded against them was wrong, and anyone planning further work from "momentum decays over time" would be planning against a phenomenon that is not there.

**PROPOSED GATE DEFECT #14, STATED AND NOT IMPLEMENTED.** The fix the above suggests is that `era_stability` should test whether the halves DIFFER (a two-sample test) rather than whether each separately clears zero — or should test both. **It is deliberately not built, and the reason is the rule this repo breaks least often: changing a measurement rule in the same session that its output decides one's own result is the failure documented most often here.** A2d flagged a probable defect in gate 9 and declined to patch it on exactly these grounds; A15 declined to patch `drift_profile` on the same grounds. This session's own candidate is one of the two the change would rescue, which is the strongest possible reason for someone else to decide it.

Three things whoever decides it should weigh, because the change is **not** obviously an improvement:

- **A pure difference test is LOOSER and would promote things it should not.** Two eras that are both null differ by nothing and would pass. Any replacement must require the effect to exist *and* to be stable — `min(|early_t|, |late_t|) >= something` AND `|difference_t| < something` — never merely the second.
- **It would move recorded verdicts, and one of them is this session's.** `a2rav` and `a2mom` both sit at 10/11 failing `confirmation`, where the contradicting gate is `era_stability` on their confirmations. If gate 9's statistic changes, gate defect #13's input changes with it and both could read 11/11. **That is a promotion arriving through a measurement change, which is precisely the shape MFT-022 exists to prevent.**
- **The split-sweep fragility argues for a STRICTER gate too.** A pass that holds at 33% of boundaries is not a pass anyone should trade on. Requiring robustness across split points would tighten gate 9 rather than loosen it, and would fail A2g where the midpoint passed it.

**WHAT DOES NOT CHANGE.** Corpus unchanged at **115 candidates, 16 families, 0 promotable**. Gate 9 is untouched, `MIN_ERA_T` is untouched, every recorded verdict stands exactly as scored. `a2mom_12m1_quintile_longonly` and `a2rav_12m1_quintile_longonly` remain 10/11 `MORE_RESEARCH`.

**AND THE STRATEGIC READING, which is why this was worth measuring.** The desk's five momentum readings do not show an effect that decays. They show an effect that is **strong and stable in the liquid 500 (overall t = 3.09–3.24, halves indistinguishable) and materially weaker below it (t = 2.02–2.55, halves also indistinguishable)**. That is a *capacity* statement, and this desk has met it four times before under other names — A2c, A8b, A15b, A8d. The difference is that here it lands in the desk's favour rather than against it: **the book that works is the liquid-500 long-only cash book, which is the one this desk can actually trade** — no borrow, no lot floor, capacity clear 89× at ₹5M. The confirmation was never evidence that the parent is wrong; it is evidence that the effect is smaller on names the parent does not hold.

**Whether gate defect #13 should treat a weaker-but-same-signed result on a DIFFERENT population as a contradiction is now the sharpest open question in the gate set, and it is not one this session may answer about its own candidate.**

## 64 · Gate defect #14 approved: era_stability tests difference

*2026-09-17 · Gate change · Gates · status: Current*

**2026-09-17 — gate defect #14 APPROVED, Head of Trading (Deepak Chauhan). `era_stability` now tests whether the two eras DIFFER, not whether each is separately significant. Approval recorded here BEFORE the ranker was changed.**

**The decision and what it was made on.** A2h showed gate 9 asks a power question under a stability label. Two further measurements (`momentum_era_forensics.py`, no documents, no trial budget) settled it before approval was sought:

| measurement | result |
|---|---|
| **power** — simulated CONSTANT effects at each reading's own mean and noise | a perfectly stable effect the size of A2d's passes old gate 9 **38%** of the time; A2g-sized **33%**; confirmation-sized **8–18%** |
| **split-half** — the liquid-500 partitioned BY NAME (sha1 of entity id), same liquidity band, zero overlap | half A: +51.7 bps/mo, t = 2.04, **FAIL**; half B: +79.1, t = 3.41, **PASS** — while the two halves' excesses do not differ (Welch t = −0.80 raw, −0.89 risk-adjusted) |

**Two random halves of one population drew opposite verdicts.** Paired with gate defect #13, that means a parent is demoted whenever its confirmation draws the losing side of a coin flip — the gates could not separate a real contradiction from sampling noise at this effect size. The probability a genuinely stable A2-sized effect survives parent-plus-confirmation under the old rule is roughly 0.38 × 0.18 ≈ **7%**.

**The corrected rule, applied when both eras report `mean_bps`, `t_stat` and `n_periods`:**

- **both eras positive** (`t_stat > 0`) — a sign flip is still a failure;
- **the effect exists**: the two eras pooled reach `t >= MIN_ERA_T` (2.0). This is what stops the change being the loosening A2h warned of — two null eras differ by nothing and would otherwise pass;
- **the eras do not differ**: Welch two-sample `|t| < MIN_ERA_T` on early − late. Each era's standard deviation is recovered exactly from its recorded mean, t and n.

**Documents that do not record `mean_bps` and `n_periods` for both eras keep the old rule** — the same "a document keeps the rule it was judged under" principle as defects #4, #6, #7 and #12. It needs nothing new measured where the fields exist, which is why it applies to those documents retroactively, on defect #3's precedent.

**Consequences, simulated on a scratch copy of the ranker before approval and shown to the approver:** 14 of 115 candidates move, **all in the A2 momentum family**. No A8, A15, A4, A13, A14 or other document changes verdict — A8's h21 drift, genuinely confined to one era, still fails. Four read `PAPER_TRADE`: `a2mom_12m1_quintile_longonly`, `a2rav_12m1_quintile_longonly`, and their two disjoint-universe confirmations.

**What this approval does NOT do.** It promotes nothing. `PAPER_TRADE` is the ranker's recommendation; MFT-022 still requires a filled promotion evidence pack approved and dated by Head of Trading, then five clean paper sessions, before any name enters the strategy factory. The two confirmation cells are evidence about the parents on lower-liquidity names; whether they are also strategies is a separate question the pack must answer.

**Conflict of interest, stated.** The session that proposed this change built one of the candidates it promotes, and said so when asking. The decision was the Head of Trading's, taken on the simulated consequences for the whole corpus rather than on the candidate.

## 65 · Gate defect #13 was inert; fixed

*2026-09-21 · Gate change · Gates · status: Current*

**2026-09-21 — gate defect #13 WAS INERT, and the gate that made it inert was the one approved two days earlier. Fixed; no verdict moved. A bug fix in the conservative direction, not a new gate and not a threshold change.**

The candidate-scoped PIT gate admits a candidate only when an executable replay binds its exact evidence document. **Neither A2 confirmation has one**, so both are ineligible — and `rank_candidates` used to `continue` past an ineligible document *before* scoring it. `scored_gates` therefore held no entry for the child, `contradicting_confirmations` read `scored.get(child) -> []`, found nothing broken, and **could not fire**. The gate built to stop promoting a contradicted candidate was doing nothing for **the only promotable candidate in the corpus**.

**It was harmless when found, and that is the whole reason to distrust it.** `a2conf_a2mom_12m1_quintile_longonly` passes all ten gates when scored, so there was no contradiction to miss. A future failing confirmation would have been invisible — which is precisely the A4b situation gate defect #13 exists to prevent, arriving by a route nobody had looked down.

**The fix is one line of control flow: score EVERY document, rank only the eligible ones.** Eligibility decides what may be RECOMMENDED, never what may be OBSERVED about a pair. Verified end to end rather than by unit test alone: perturbing the confirmation's late era to negative moves the parent **10/10 `PAPER_TRADE` → 10/11 `MORE_RESEARCH`** with `failed_gates: ['confirmation']`, and the document was restored with its sha256 re-checked.

**Note the direction it fails in, because it is a real judgement and not an obvious one.** A confirmation that is itself data-quality-blocked can now demote its parent. That is the conservative side and it matches this gate set's standing rule that absence of evidence is failure — but a blocked document's gate results were never themselves cleared, so the gate detail now **says so explicitly** (`"(itself data-quality blocked)"`), and an approver can see that the contradiction came from a document that was never vetted. Pinned by `test_an_ineligible_confirmation_is_still_scored_and_still_demotes` and `test_an_eligible_contradiction_is_not_labelled_data_quality_blocked`; 90 of 90 ranker tests pass.

**Corpus: 115 documents, 16 families, 1 promotable — unchanged**, as it must be for a fix whose only effect is to let a gate see a document it could not previously see.

**The reusable lesson, which is not about this gate.** Gate defect #11 shipped inert once already ("a gate change is not done when the gate changes; it is done when the documents it judges actually reach it"). This is the same failure in a new place: a gate was correct, and a *filter added elsewhere for an unrelated reason* starved it of input. **When a new eligibility or routing rule is added, check every gate that reads across documents rather than within one** — those are the ones a filter can silently disarm, and nothing in the output says a gate did not run.

## 66 · Candidate-scoped PIT data-quality gate approved

*2026-09-19 · Governance · Gates · status: Current*

**2026-09-19 — candidate-scoped PIT data-quality gate APPROVED, Founder (Deepak Chauhan). Approval recorded here BEFORE the ranker was changed.**

The global historical quality signal remains a platform-health block and must remain visible; it may not be rewritten, suppressed, or relabelled to rescue a candidate. A candidate may be assessed against a narrower quality scope only when an independently generated report binds the exact candidate evidence document by SHA-256 to the exact point-in-time dataset and validation evidence it used. Missing scope, stale hashes, unknown candidates, incomplete reconciliation, or any non-clean scoped classification fail closed. The scoped gate may change a research recommendation, but it does not register a strategy, start paper trading, satisfy MFT-022, or authorize live activation.

## 67 · A8 has no available confirmation (data fact)

*2026-09-07 · Decision · A8 PEAD · status: Current*

**2026-09-07 — A8 has no available confirmation, and the reason is a DATA fact rather than a research one. Measured, because the standing plan assumed otherwise.**

A8's h5 cell sits at 8/9 failing `deflated_sharpe` alone, and that gate cannot be cleared by re-reading the same sample — searching twelve configurations is what created the penalty. Three routes existed on paper. **All three are now closed.**

- **A disjoint universe** is the wrong test for A8 specifically, per `earnings_confirmation_study.py`'s own argument: A4's pairs were chosen by a screen fitted to those names, whereas A8 selected nothing per name, so a universe swap re-draws little and adds a liquidity confound. And after gate defect #11 it must beat the parent's 1.14 benchmark rather than inherit a zero one.
- **More analysis of the same data** cannot work, by construction.
- **A forward test in time** was the remaining hope and the honest one — the same declared cell on events the search never saw. **It is not available.** NSE's `corporates-financial-results` record still stops dead after the Jan–Feb 2025 season, checked again today:

| window | distinct events |
|---|---|
| 2024 Jan–Apr *(control)* | **2,210** |
| 2025 Jan–Feb *(last dense)* | **2,132** |
| 2025 Mar–Jun | **92** |
| 2025 Jul–Oct | 32 |
| 2025 Nov – 2026 Feb | 43 |
| 2026 Mar–Jun | 7 |
| 2026 Jul–Sep | 4 |

**The control matters: the client still returns 2,210 distinct events for a 2024 window, so this is the record and not a broken fetch.** And the shape settles the interpretation — **2025 Mar–Jun is eighteen months old and still at 4% of a season.** A reporting lag would have filled by now; this is a cliff, so the endpoint stopped being populated rather than running behind.

**So A8 is stuck at 8/9 with no route, and the blocker is that the data required to confirm it does not exist.** That is a different statement from "not yet confirmed", and it should not be re-planned as though a confirmation were merely pending. Reopening it needs either NSE's record resuming, or a paid earnings feed — an operator decision with a price, not a research task.

**Also corrected today: the A3 quote recording is NOT worth doing, and this file has recommended it more than once.** The recording was scoped to settle one number — 1.6 against 3.1 bps of half-spread — which addresses `net_edge_bps`. But A3's best cell fails **six** gates: net edge, deflated Sharpe, half-life, point-in-time, universe benchmark and era stability. Even a perfect spread measurement moves it from 3/9 to 4/9, and its deflated Sharpe is P = 0.0006 against its own nine cells, which the recording cannot touch. **Scoping a measurement to the gate you happen to be thinking about, without checking what else fails, is how a cheap-looking task turns out to buy nothing.**

## 68 · A13 exit time mislabelled; re-run

*2026-09-22 · Study · A13 Intraday XS · status: Current*

**2026-09-22 — A13's exit time was mislabelled, corrected, and A13 re-run. Verdict unchanged (`REJECT`); the "faint and recent" late-era reading from 2026-09-07 does not survive the correction and should not be cited.**

`bar_backtester.resample_intraday` labels a 15-minute bucket by its FLOOR
(start) time, which is the standard left-labelled candle convention — but its
`close` is the LAST print in that bucket, up to 14 minutes AFTER the label. This
was never wrong as a general aggregation (formation and entry shift together by
the same ~14 minutes with no lookahead), but A13's declared `EXIT_TIME = "15:15"`
was documented as "before the closing auction, and before the 15:29/15:39
ambiguity" — and the bucket labelled "15:15" spans 15:15–15:29, so its close WAS
that print. The cell exited exactly on the print it was built to avoid.

**Fix: `EXIT_TIME` moved to `"15:00"`** (bucket 15:00–15:14, closing on the 15:14
print, genuinely before the auction). `resample_intraday`'s docstring now states
the label/close relationship explicitly, and two tests pin it
(`test_a_buckets_close_is_not_the_price_at_its_label`,
`test_a13_exit_bucket_closes_before_the_sessions_final_print`) so no future study
built on this function repeats the mistake. This is a bug fix aligning the code
with the configuration's own stated intent, not a tuning pass on a result — the
same category as the gate-defect corrections above — so A13 was re-run rather
than left standing on the old document, which is now superseded.

| | 2026-09-07 (exit on the 15:29/15:39 print) | 2026-09-22 (exit before it) |
|---|---|---|
| net edge | −30.24 bps | **−32.19 bps** |
| gross edge (backed out; same 29.32 bps cost at this leg size) | ≈ −0.92 bps | **≈ −2.87 bps** |
| era_stability late | **+1.78 bps, t = +2.22** | **−2.14 bps, t = −2.83** |
| era_stability early | +0.22 bps, t = +0.20 | −0.18 bps, t = −0.17 |
| test / train Sharpe | −21.19 / −19.75 | −21.19 / −19.75 (unchanged) |
| instruments held, capacity, round trips | 316 legs, ₹515,072 trimmed, 193,844 | unchanged |

**The 2026-09-07 entry's "one thing worth not dismissing" — a late-era spread of
+1.78 bps at t = +2.22, read as "there may be a faint and recent cross-sectional
intraday reversal" — does not survive the correction and should not be cited.**
Under the true exit time the late era is not merely insignificant, it is
significantly *negative*. The number that looked like a faint signal was
partly the closing-auction print riding along inside the "before the close"
leg, which is exactly the confound the module's own gate-9 discipline exists to
catch and which the exit-time bug hid from it.

**`REJECT` at 4/10** (gate count moved 9→10 since 2026-09-07 for unrelated
reasons — gate defect #12, `position_granularity`, was added 2026-09-16, and
this cell passes it comfortably; gate defect #14's two-sample `era_stability`
test was approved 2026-09-17). Isolated from those additions by scoring the OLD
document under today's ten-gate set, it reads 3/9 — the same three gates it
originally passed (`sample_size`, `capacity`, `universe_benchmark`) and the same
six it failed, `era_stability` included. **The fix changed the numbers and one
qualitative reading (the late-era sign), not the verdict**, which was never
close: gross remains near zero against a >10 bps hurdle either way, and
`deflated_sharpe` fails at P = 0.0000 regardless of what the required threshold
is. Corpus: 115 documents (114 distinct `alpha_name`s), 16 families, 0
promotable — unchanged, superseded-document count moved 14→15.

## 69 · Five retail order-flow scalps on a 1-minute proxy

*2026-09-23 · Study · Order flow · status: Current*

**2026-09-23 — five retail order-flow scalps tested on a 1-minute proxy (`orderflow_proxy_study.py`; a measurement — no candidate documents, no trial budget). NONE clears cost, and none has a gross edge to clear it with. The prediction recorded in the module before the run held on every cell. Do not buy tick data to re-test these five.**

The five are the standard retail order-flow playbook for 1-lot index options: OFI momentum (S1), absorption fade at PDH/PDL/VWAP (S2), liquidity-sweep fade (S3), CVD divergence (S4), one-lot tape scalp (S5). 1–5 minute holds, 5–8 bps stops, trading only 09:20–11:14 and 13:30–15:09. All rules and constants are fixed in the module.

**The data had to be built first, and it is new.** Neither Upstox nor any vendor sells F&O trade-level history — Upstox's finest history is 1-minute bars (no seconds), and vendors report that **NSE bars them from reselling historical tick data**. The only exact source is NSE Data & Analytics' Historical Order & Trade Data (every order event plus trades carrying both order numbers, so aggressor side is exact; pricing not public). `expired_instruments.py --interval 1minute` now builds **continuous 1-minute NIFTY and BANKNIFTY futures with open interest**: 176,135 / 171,260 bars, 471 / 458 sessions, 2024-09 → 2026-08-20, 22 / 21 contracts, zero NaNs, 1-minute return correlation with the index 0.86 / 0.83. `oi_change` is measured within one contract only, like returns (pinned by a new test). **It is written to `lake/normalized/futures/`, deliberately outside `market_data/`**: 14 sessions since 2026-08-03 run to 15:39 and the historical gate would read them as corrupt *(its out-of-session check no longer would as of 2026-09-24; the 375-bar completeness expectation still assumes the cash session)*. Two data facts a user of it must handle: each session's first bar carries the OVERNIGHT OI change (up to 273k on roll days against a p99 of 59k), and the series stops where the last expired contract does — the live contract is not in the expired-instruments API.

**Buy/sell volume is a proxy**, bulk volume classification: `Phi(r / sigma)` on each bar's own return. On 1-minute bars that makes signed volume nearly a function of the bar's return, so S1 and S5 are, in substance, short-horizon momentum. Stated in the module before the run.

**Cost, in bps of the underlying for a 1-lot ATM option at delta 0.5:** 0.95 (tick-floor spread) / 1.61 (Abdi-Ranaldo) / 3.23 (Corwin-Schultz).

| pooled, both indices | trades | hit | gross bps | t | net @ tick floor |
|---|---|---|---|---|---|
| S1 OFI momentum | 8,854 | 0.381 | **−0.28** | **−5.47** | −1.23 |
| S2 absorption fade | 498 | 0.454 | −0.10 | −0.39 | −1.04 |
| S3 sweep fade | 2,022 | 0.474 | −0.06 | −0.41 | −1.00 |
| S4 delta divergence | 245 | 0.384 | −0.41 | −1.15 | −1.36 |
| S5 one-lot tape | 2,703 | 0.452 | −0.15 | −1.47 | −1.09 |

**No hit rate beats the random-entry control with the same exit geometry (0.45–0.47 at ~0.0 bps)** — the win rates this playbook advertises are set by where the stop and target sit, not by the signal. Both eras are near zero in every cell. The best single cell, S2 on BANKNIFTY at +0.26 bps (t = 0.84), is noise.

**S1's significant loss is bid-ask bounce, and that is the reusable finding.** 1-minute close-to-close autocorrelation is −0.046 / −0.039, while open-to-close is ≈0.00 — so the reversal lives in the closing prints, not in prices a book can trade. A rule that buys an up-bar is buying the ask side of the bounce. The inverted rule would gross ~+0.28 against a 0.95 floor, fails by 3×, and was not run because it would be chosen after seeing this result. **Any future 1-minute study must measure autocorrelation open-to-close before reading a negative IC as mean reversion.**

**What this does not settle.** A proxy can hide what exact aggressor data would show, and 1-minute bars cannot see inside the minute. But the point that decides it is arithmetic rather than signal: at a 5–8 bps target, cost is 12–40% of every winner, so the signal would need to predict direction far better than anything measured at this horizon in this programme (A13 ~1 bps per session; bank pairs 0.53 bps). **Recommendation recorded: do not buy NSE order-level data to re-test these five.**

## 70 · Historical gate session window per exchange and date

*2026-09-24 · Data & infrastructure · Data lake · status: Reference*

**2026-09-24 — the historical gate's session window is now per exchange and per date (commit 2e648a82; approved by Deepak Chauhan, Head of Trading). A calibration, not a threshold change: no recorded verdict moves.**

The gate judged every bar against a constant 09:15–15:29, and the F&O lake entry above recorded why that is wrong: NFO has run to 15:39 since 2026-08-03, so every post-change options session would read as out-of-session. The fix reads change points from `research/data/universe/session_timings.json`, built from Upstox `/v2/market/timings` by `upstox_market_info.py --build-timings`. Weekly samples since 2015-06, filled in day by day wherever two samples disagreed; ~600 calls.

**Eleven years contain exactly one change:** NFO and BFO move to a 15:39 last bar on 2026-08-03. NSE, BSE, CDS and BCD never change. The market-data lake the ranker gates on is NSE cash and indices, whose window equals the old constant, so its classification cannot move.

Three decisions worth keeping:

- **MCX is excluded.** Upstox reports 23:30 for January 2018, when MCX closed at 23:55 in winter, so its "history" is today's rule back-applied. Unmapped segments keep the constant window. The MCX calibration recorded under Move 1 therefore stays open.
- **A window that ends before it starts is discarded.** Muhurat 2024-11-01 reports NFO as 18:00 → 15:30. Special sessions stay the job of the data-driven short-session detection, which the weekly sampling would miss anyway.
- **The lookup costs nothing per bar.** Rows arrive grouped by instrument and date, so the window is looked up once per group and nothing is added to `DayStats`. That matters in a file whose memory history is recorded above.

**Still not per-segment: the 375-bar expectation.** Completeness is `min(bars, 375) / 375`, so a post-2026-08-03 F&O day missing its last ten bars still scores complete. It only matters if an F&O lake is ever audited, and it is recorded rather than fixed because nothing audits one today.

**The Upstox APIs that supplied the timings, measured the same day (`upstox_market_info.py`).** Most of them keep little history. OI, change in OI, PCR and max pain cover **live expiries only, over a rolling ~1–3 weeks**. FII/DII start **2026-04-01**. Fundamentals return **exactly four periods**, restated, with no filing date, so they are **not point-in-time and must never enter a backtest**. News covers **7 days**. Timings is the one endpoint with real history. Deeper free equivalents already exist or are one backfill away: the F&O bhavcopy on disk (2019–2025, every strike with OI, only index futures parsed so far), NSE participant-wise OI (FII/DII/client positioning since ~2012), and NSE's shareholding master (point-in-time, broadcast-dated). None is backfilled, **because a study on any of them opens a new hypothesis family under MFT-016**. The recorder runs from crontab at 16:15 IST on weekdays (Fridays add `--fundamentals`) and appends each day's timings to the calendar. Its only irreplaceable output is intraday full-chain PCR. Two documentation errors: `competitors` wants `NSE_EQ|<isin>`, not an ISIN; a relative expiry keyword with a past date returns null.

## 71 · Paper validation replays an a2mom rebalance basket (MFT-134)

*2026-09-25 · Governance · A2 momentum · status: Current*

**2026-09-25 — MFT-134 decided by Deepak Chauhan, Head of Trading: the five MFT-102 paper sessions each replay an `a2mom_12m1_quintile_longonly` rebalance basket through `RiskGate → OMS` during a live-feed session, so one campaign validates the strategy's orders and the infrastructure together.** Record: `docs/mft_readiness/evidence/mft-134-2026-09-25.md`.

Why: a monthly rebalance, held for about 3 months, would see at most one real rebalance in five consecutive daily sessions. The two options not chosen were a campaign spanning a real rebalance date, which spends calendar time, and infrastructure-only sessions plus a separate dry run, which never tests the strategy inside a session.

Only sessions that replay the basket count toward the five. `paper_smoke` sessions remain infrastructure evidence. This decision does not register anything. Replay code is strategy code, so MFT-022 still requires the approved promotion pack before any factory entry. The basket choice, the pass criteria and the session shape remain open and need their own records. The instrument scope this depends on was built the same day (MFT-137: 564 `NSE_EQ` keys, fingerprint `03fd1c3ebf16`, 0 unresolved).

## 72 · Slippage sweep on a2mom_12m1_quintile_longonly (MFT-132)

*2026-09-25 · Sensitivity · A2 momentum · status: Current*

**2026-09-25 — MFT-132: the parent's declared cell re-run unchanged at 2, 5, 10 and 20 bps of slippage per side (`momentum_slippage_sweep.py`). THE SELECTION EXCESS SURVIVES 20 BPS NET OF ALL COSTS AT t = 2.40, AND SIGNIFICANCE IS LOST ONLY AROUND 40 BPS PER SIDE, ABOUT 100× THE MEASURED 0.40 BPS MEDIAN HALF-SPREAD.** A sensitivity, not a candidate: no document in `data/analytics/` (corpus still 131 files), no trial spent. Output archived at `docs/mft_readiness/promotion_evidence_pack/evidence/slippage_sweep_a2mom_20260925.json`. Record: `docs/mft_readiness/evidence/mft-132-2026-09-25.md`.

**The parent's +10.06%/yr is GROSS, which the pack never said.** `universe_benchmark` comes from `benchmarks.held_period_returns`, which charges no cost at all, so re-running the cell at higher slippage leaves it unchanged. The sweep therefore also charges each month's book return the costs the backtester books for that month's rebalance (statutory plus slippage, per fill, over the ₹5M capital). The universe hold is still charged nothing, so the net figure is a lower bound.

| slippage/side | net_edge bps/RT | test Sharpe | cost drag bps/yr | **net excess bps/yr** | **net t** |
|---|---|---|---|---|---|
| 2 (parent) | 825.11 | 1.290 | 126.9 | **850.6** | **2.758** |
| 5 | 820.10 | 1.282 | 142.7 | 831.5 | 2.698 |
| 10 | 811.75 | 1.269 | 169.2 | 799.8 | 2.600 |
| 20 | 795.06 | 1.243 | 222.1 | 736.5 | 2.402 |

Break-even slippage per side (linear fit; beyond 20 bps it is extrapolated): net t = 2.0 at **~40 bps**; net excess zero at **~141 bps**; `net_edge_bps` meets its 178.48 hurdle at ~389 bps. Each bp of slippage costs ~5.3 bps/yr of excess on a one-way turnover of 4.8× capital a year. The 2026-09-17 share-based replay (`momentum_net_validation.py`, 2021–2026 only) measured 4.4 bps/yr per bp between 2 and 4 bps. That run is independent, and the slopes agree.

**The prediction was wrong on its middle claims.** Written in the module before the run: net excess above +8%/yr and t above 2.5 at 20 bps. Measured: +7.37%/yr at t = 2.40. Turnover is 4.8× a year, not the 3–4× assumed, and costs at the parent's own 2 bps take 127 bps/yr and 0.47 of t off the gross figure (~116 bps/yr of it statutory). The break-even (>100 bps) and hurdle claims were right.

**Reproduction.** Fingerprint `03fd1c3ebf16` matches, and at 2 bps `net_edge_bps` (825.11) and test Sharpe (1.290) match the parent exactly. **The gross excess does not quite match: +1004.2 bps/yr, t = 3.229, against the parent's +1006.2, t = 3.243.** Only the early-era book moved (76.7 against 77.0 bps/mo, early t 2.102 against 2.117). The benchmark, the late era, 2,783 sessions and 1,291 members are identical. Cause: `research/data/lake/reference/pit_panel/` was rebuilt 2026-09-19 12:49 through 2026-09-18, and the sweep cuts it back to the parent's last session (2026-09-04). No record or hash pins the panel the parent ran on, and the candidate-scoped PIT gate binds the evidence document's sha256 but not the panel's. The sensitivity is a difference between slippage levels on one panel, so it is unaffected; the 0.2% drift in the gross reading is recorded rather than explained.

## 73 · Family #17 approved (A16 delayed FII positioning, MFT-146)

*2026-09-26 · Governance · A16 FII positioning · status: Current*

**2026-09-26 — MFT-146: hypothesis family #17 approved by Deepak Chauhan, Head of Trading, who wrote the approval line into CLAUDE.md himself before any document was emitted. Family: A16, delayed FII index-futures positioning.** The session drafted the specification and did not record the approval; the permission check refused that, which is the MFT-016 rule working as intended.

The scope is the one signal in the reviewed proposal (`intelligence/agents/reports/participant_oi_feasibility_20260925/HYPOTHESIS_PROPOSAL.md`), made concrete in `research/data/research/fii_positioning_study.py` and committed with its prediction before the run (`00f1a896`). There is one declared cell and no grid.

**The cost to the incumbent was computed before approval (A2g rule).** The required deflated-Sharpe probability moves from 0.996875 to 0.997059 for every family. `a2mom_12m1_quintile_longonly` reads P = 0.9995, so it keeps passing, and would until F ≈ 100. `FROZEN_HYPOTHESIS_FAMILY_COUNT` moves 16 → 17 in the same change as the document.

**Two ceilings were declared in the module before the run.** `point_in_time_data` is false, because the reports have no publication timestamp and their vintages are unverified. `position_granularity` cannot pass at INR 5M, because one NIFTY lot is ~INR 17 lakh.

## 74 · A16: delayed FII index-futures positioning

*2026-09-26 · Study · A16 FII positioning · status: Current*

**2026-09-26 — A16 run: `fii_positioning_study.py`, one declared cell `fiipos_x5_sign_niftyfut`. THE EFFECT IS ABSENT. The stop rule closes the specification. The prediction written into the module before the run held on every claim.** Evidence: `docs/mft_readiness/evidence/mft-146-2026-09-26.md`.

The signal is x_t = q_t − q_(t−5), where q is FII net-long share of aggregate NSE index-futures OI, from 1,727 audited participant reports for 2019–2025. The target is NIFTY open(t+2) → open(t+7) less risk-free accrual. There are 342 non-overlapping slots: 195 development (2019–2022), 146 test (2023–2025) and 1 purged. Index opens cover every session, the futures return tracks the index target at r = 0.993, and x is positive on 50.3% of slots, so the null is not a data artefact.

**Primary forecast test** (controls: lagged 5-session NIFTY return and an expiry-in-window flag; fitted on development only):

| | slope on x | t |
|---|---|---|
| development | −0.0109 | **−0.93** |
| test, refitted with controls | +0.0005 | **+0.06** |

The out-of-sample R² of the full model over the controls is +0.0105. That clears one of the two declared conditions, but the test slope is nowhere near t = 2.0, so the effect is ABSENT. The zero-lag rank IC is +0.012 (t = 0.22). No half-life exists to report.

**The tradable cell REJECTs at 2/10.** It trades sign(x) in front NIFTY futures, one contract per trade, at a 9.73 bps round trip.

| gate | result |
|---|---|
| net_edge_bps | −23.32 vs >12.90 ✗ |
| deflated_sharpe | P = 0.0000 ✗ |
| purged_walk_forward | train Sharpe −0.30 ✗ (test −1.00) |
| sample_size | 146 decision dates over 3.0 years ✓ |
| signal_half_life | no significant IC ✗ |
| capacity | INR 1,327M per leg ✓ |
| position_granularity | 2.9 lots per leg vs 10 ✗ |
| point_in_time | not attested (publication vintages) ✗ |
| universe_benchmark | −1,179 bps/yr vs long hold, t = −1.26 ✗ |
| era_stability | early t = −0.43, late t = −1.84 ✗ |

**Not a candidate, and not to be followed up:** the 42-session-lag IC reads t = 1.67. It is a post-hoc slice of a closed specification. Under the proposal's stop rule there is no sign flip, no new threshold, no other participant category and no shorter lag. Reopening positioning research would need a new family.

**Corpus: 131 documents in `data/analytics/` (116 trials after 15 superseded), 17 families, 1 promotable: a2mom, still 10/10 at the new threshold.**

## 75 · Family #18 approved (A17 NIFTY turn-of-month, MFT-147)

*2026-09-26 · Governance · A17 turn-of-month · status: Current*

**2026-09-26 — MFT-147: hypothesis family #18 approved by Deepak Chauhan, Head of Trading, who added the approval line to CLAUDE.md himself.** The study `research/data/research/turn_of_month_study.py` was committed with its prediction before the run (`f13de141`). It has one declared cell and no grid.

Before approval, the session checked the effect on the incumbent: the required probability moves to 0.997222, and a2mom read 0.9995 under the current rule. It also declared one ceiling in advance: `position_granularity` fails at INR 5M, because one NIFTY lot is ~INR 17 lakh. `FROZEN_HYPOTHESIS_FAMILY_COUNT` moves 17 → 18.

## 76 · A17: NIFTY turn-of-month

*2026-09-26 · Study · A17 turn-of-month · status: Current*

**2026-09-26 — `tom_m1p3_long_niftyfut`, long NIFTY from the close of day −2 to the close of day +3 around each month end, charged at futures costs. REJECT 7/10. The effect is real in 2021–2026 (matched-control excess t = +2.01) and absent in 2015–2020 (t = −0.08). The prediction was wrong on two of its claims.** Evidence: `docs/mft_readiness/evidence/mft-147-2026-09-26.md`.

The sample is 130 windows: 62 development (2015-11 → 2020), 67 test (2021 → 2026-08) and 1 straddling the boundary. Muhurat and the 2024 DR-drill sessions are excluded from the calendar.

| | gross window, bps | matched control, bps | excess t |
|---|---|---|---|
| development | 14.9 | 17.8 | −0.08 |
| test | **59.1** | 6.8 | **+2.01** |

| gate | result |
|---|---|
| net_edge_bps | +49.40 vs >10.32 ✓ |
| deflated_sharpe | P = 1.0000 under the current rule ✓ (0.9794 under defect #15, entry 77) |
| purged_walk_forward | train Sharpe +0.08, test +0.89 ✓ |
| sample_size | 67 windows over 5.5 years ✓ |
| signal_half_life | the unshifted excess over all 130 windows has t = 1.17, so there is no half-life ✗ |
| capacity | ✓ |
| position_granularity | 2.9 lots vs 10 ✗ (declared before the run) |
| point_in_time | index returns on a fixed calendar ✓ |
| universe_benchmark | +640 bps/yr over the matched control, t = +2.01 ✓ |
| era_stability | early t = +0.68, late +1.76, pooled +1.62 < 2.0 ✗ |

**The index proxy flatters the future by ~10 bps a window.** Over the 83 windows the futures panel covers (2019–2025), the index averages 62.5 bps and the front future 52.7 bps (r = 0.994). The net edge on real futures would be ~39 bps. That still clears the hurdle, but it is not the headline figure.

**The prediction, checked.** Right: the window grosses more than the drift, the net edge clears its hurdle, and granularity fails. Wrong: the test-era excess reaches t = 2.01, and `universe_benchmark` and `deflated_sharpe` pass. Right in substance, though the gate that caught it differs: the effect is era-confined, and `era_stability` fails on the pooled t, not on a Welch difference (|t| = 0.5).

**What it would take, recorded rather than pursued.** The only untouched data is forward, from 2026-09 onward, at 12 windows a year. SIP-flow growth after 2020 is a plausible reason for the late-era effect, but it is a story told after seeing the result, not a finding. The window, the control and the instrument must not be tuned. The cell cannot reach PAPER_TRADE at a INR 5M book: 10 lots needs ~INR 17M.

## 77 · Gate defect #15 proposed: deflated Sharpe mixes units (MFT-148)

*2026-09-26 · Gate change · Gates · status: Superseded (approved and applied the same day, entry 81)*

**2026-09-26 — PROPOSED, not approved, not implemented.** `deflated_sharpe_ratio` receives annualised Sharpes and multiplies by √(n−1), where n counts observations (months, windows or event dates). The Mertens/Lo statistic needs both on the same basis, so the z-score is inflated by √(observations per year).

Measured on the corpus (sensitivity only, no rescoring): **none of the 10 documents that pass today would pass after the fix.** `a2mom_12m1_quintile_longonly` goes from 0.9995 to 0.9410, against 0.99722. Its confirmation goes to 0.9631, and the new turn-of-month cell to 0.9794. The fix makes the gate stricter.

The session that found this did not apply it, because it would decide the programme's one live candidate. Write-up: `docs/gate_proposal.md` § gate defect #15. Output: `docs/mft_readiness/evidence/mft-148-dsr-units-sensitivity-2026-09-26.txt`. Needs the Head of Trading's decision.

**Correction, same day.** The measurement covered only the 10 passing documents that report `test_span_years`. Eight more pass today without it. Six A2b monthly cells, estimated at 12 observations a year, all fail after the fix; the best is 0.9924 (`mft-148-a2b-estimates-2026-09-26.txt`). Two A8b h21 era cells need a re-run to be rescored. "None passes" therefore holds for every document that can be rescored.

## 78 · Turn-of-month shadow ledger started (MFT-149)

*2026-09-26 · Data & infrastructure · A17 turn-of-month · status: Current*

**2026-09-26 — `research/data/research/tom_shadow_ledger.py` records each turn-of-month window as it completes, using the study's own window, control and cost code unchanged.** It is forward evidence for A17, whose only untouched data is the future. It places no orders, registers nothing (MFT-022 untouched) and emits no candidate document.

Only windows entered on or after 2026-09-26 count. The first enters at the close on 2026-09-28 and completes on 2026-10-05. The ledger is append-only (`intelligence/agents/reports/shadow_ledger/tom_m1p3_long_niftyfut.jsonl`); each window is written once, with the time it was recorded.

A weekday 16:30 cron job refreshes the NIFTY daily index (one request) and then runs the ledger. The log is `runtime/tom_shadow_ledger.log`, and the cron command was tested in a bare shell.

A confirmation needs its own declared study once enough windows exist. At 12 a year, that is years, not months.

**A8 cannot be shadowed.** NSE's results record held 4 events in Jul–Sep 2026 (entry 67), so there is nothing forward to record.

## 79 · False-discovery-rate cross-family correction proposed (MFT-150)

*2026-09-26 · Gate change · Gates · status: Current*

**PROPOSED, not approved, not implemented. Direction: looser.** This replaces Bonferroni (`1 − 0.05/F`) with Benjamini–Hochberg across families' best documents; within-family deflation is unchanged.

**Measured, it changes nothing today** (`mft-150-fdr-sensitivity-2026-09-26.txt`):
- Under the current deflated-Sharpe rule, the same six family leaders pass either way (all p ≈ 0).
- Under gate defect #15, nothing passes either way, even at q = 0.10; the best is p = 0.0076.

It matters only once several families hold moderate evidence. Write-up: `docs/gate_proposal.md`.

## 80 · Portfolio-of-candidates gate proposed (MFT-151)

*2026-09-26 · Gate change · Gates · status: Current*

**PROPOSED, not approved, not implemented. Direction: looser** for components that fail alone.

A declared `study.portfolio_of` document would be scored in two tiers. Each component must pass the honesty gates alone: point-in-time, net edge, capacity, sample size and both era halves positive. The combined series must pass the statistical gates. The trial pool is the union of the components' pools, so a portfolio is never a zero-trial family.

**No combined series was computed**, not even as a sensitivity. Any combination of existing candidates is chosen after their results are known, so history can only reject a portfolio; a pass has to come from forward data. Write-up: `docs/gate_proposal.md`.

## 81 · Gate defect #15 applied: deflated Sharpe per observation (MFT-148)

*2026-09-26 · Gate change · Gates · status: Current*

**2026-09-26 — Gate defect #15 was approved by Deepak Chauhan (Head of Trading), who added the approval line to CLAUDE.md himself, and is now implemented. `a2mom_12m1_quintile_longonly` falls from PAPER_TRADE 10/10 to MORE_RESEARCH 9/10. It fails `deflated_sharpe` alone, at P = 0.941 against 0.997222. Nothing in the programme is promotable.** Evidence: `docs/mft_readiness/evidence/mft-148-2026-09-26.md`.

**Why it demotes.** The Mertens/Lo statistic is z = (SR − SR*)·√(n−1) / √(1 − γ₃·SR + (γ₄−1)/4·SR²), with SR measured per observation. a2mom's n is 71 monthly rebalances, but the ranker gave it the annualised Sharpe of 1.290. That multiplied the signal term by √12.6 = 3.55 and also distorted the higher-moment term. On a consistent basis:
- the monthly Sharpe is 0.363 against a selection benchmark of 0.215;
- z = 1.56, so P = 0.941.

The benchmark itself is right: it is the expected best of 16 momentum trials. The error was in how much confidence 71 months could buy.

**What passing would take.** At the same observed Sharpe, 222 monthly observations (18.5 years; 71 exist). Or an annualised Sharpe of ~1.69 on the current 71 months (observed 1.29). Neither is reachable by re-analysis.

**Implementation.**
- `alpha_candidate_ranker.per_observation_scale` returns k = √(n / test_span_years). The candidate's Sharpe and its family pool are divided by k before `evaluate_deflated_sharpe`.
- The `deflated_sharpe` block records `annualised_sharpe` and `sharpe_basis`, and the gate detail names the basis.
- Documents without `test_span_years` (the six A2b cells and the two A8b h21 era cells, among older ones) keep the old basis until re-run, per the standing rule. None is a candidate.
- Two new unit tests pin the basis. The full suite passes, 983 tests.

**Downstream, not decided here.**
- The a2mom promotion pack now carries a notice that Section 1 no longer holds.
- MFT-102's replay sessions (MFT-134) and MFT-141–143 were scoped around a PAPER_TRADE candidate. Whether to keep the replay as infrastructure evidence is the Head of Trading's call.
- MFT-150 (FDR) and MFT-151 (portfolio gate) are now unblocked. Neither changes today's verdicts: under the corrected rule the best rescorable family leader is turn-of-month at p = 0.0206; A2b's estimated corrected p is 0.0076, while the ranker still scores it on the legacy basis until it is re-run.

## 82 · The engine cannot hold a book overnight; portfolio mode proposed (ADR 0002, MFT-152)

*2026-09-26 · Decision · Engine · status: Current*

**2026-09-26 — Found while choosing the desk's next step. The research programme's firmest conclusion is that only days-to-months holds survive costs, and the engine is intraday-only.** Four controls, each correct for intraday trading, make any held book impossible:
- `auto_eod_flatten` at 15:20;
- `max_position_holding_time_sec` 7200, which makes a position reduce-only after 2 hours;
- `allow_live_start_with_open_positions=false`;
- `daily_loss_limit` of INR 15,000 (0.30%), which triggers the kill switch and `flatten_all`. An equal-weight 100-name book would trip it about 4 sessions in 10.

On top of that, the product is the engine-global `"I"` (MIS), which the broker itself squares off.

The a2mom pack's "no holding-time cap, no overnight guard" predates MFT-039/040. Had a2mom been registered, it would have been flattened on day one.

**Proposed (not approved, no code changed):** a per-strategy portfolio profile. It brings delivery product, profile-scoped flatten and holding caps, journal-backed start-up reconciliation, and portfolio drawdown limits in place of the intraday P&L stop. The kill switch blocks orders without auto-liquidating a delivery book. **The intraday profile is unchanged.** Every step is CORE-AUTH. Full design: `docs/adr/0002-portfolio-mode-for-held-books.md`.

## 83 · Pilot tier proposed (MFT-153)

*2026-09-26 · Gate change · Gates · status: Current*

**PROPOSED, not approved. Direction: looser for deployment, not for belief.** A candidate that passes every gate except `deflated_sharpe`, with P ≥ 0.90, a bounded failure mode (long-only), a running frozen forward holdout and a working held-book execution path, may run at its **tested** size under stops. It scales only as the combined record raises P.

**Size is not the lever.** Delivery brokerage is a flat INR 20 per order, so a2mom's cost drag is ~1.6%/yr at INR 50L, 2.0% at 25L and 3.5% at 10L. A shrunk pilot is a different strategy.

**Stops.**
- **Relative:** trailing-12-month excess below −10%. The backtest's excess tracking error is ~7.3%/yr, so this fires ~0.6%/yr if the edge is real and ~8.5%/yr if it is zero.
- **Absolute drawdown:** left for the Head of Trading to set.
- **Malfunction circuit:** 4σ day.

**It admits `a2mom_12m1_quintile_longonly` only.** Write-up: `docs/gate_proposal.md` § pilot tier.

## 84 · a2mom forward holdout automated (MFT-154)

*2026-09-26 · Data & infrastructure · A2 momentum · status: Current*

**2026-09-26 — `infrastructure/ops/scripts/momentum_forward_refresh.sh` runs the chain the frozen a2mom holdout (`momentum_forward_holdout.py`, cutoff 2026-09-17) depends on:**
1. bhavcopy (last 10 days);
2. corporate actions (last 60 days);
3. `pit_panel` rebuild;
4. observer.

It fails fast, so the observer never reads a half-built panel. It runs at 20:45 IST on weekdays from cron; the log is `runtime/momentum_forward_refresh.log`. It was verified in a bare environment: exit 0, 6 post-cutoff sessions, source hashes verified, status `ACCUMULATING_FIRST_COMPLETE_MONTH`. The first complete monthly decision follows the September month-end.

No orders are placed. **Side effect:** each run rebuilds the PIT panel that every study reads. The MFT-132 note on unpinned panel hashes applies: studies should record the panel hash they ran on.

## 85 · Portfolio-profile risk limits approved and applied (MFT-046)

*2026-09-26 · Governance · Gates · status: Current*

**Approved by Deepak Chauhan, Head of Trading, 2026-09-26.** Record: `docs/mft_readiness/evidence/mft-046-portfolio-limits-2026-09-26.md`, committed first (`f9f288ad`). Written to `config.yaml` through `ConfigManager` in a separate commit (`0ecbe06a`); pre-change copy in `runtime/config_backups/`.

| Field | Value | On breach |
|---|---|---|
| `portfolio_capital_inr` | 5,000,000 | the denominator for both limits |
| `portfolio_max_drawdown_pct` | 25 | freeze the delivery book for review; never auto-sell |
| `portfolio_max_day_loss_pct` | 7 | same |

The calibration is in the record: absolute drawdown is a capital-review trigger (about 3–4 reviews in 10 years), not an edge test. **These values stop delivery orders failing closed.** Nothing runs under them yet:
- `execution_profiles` is empty;
- no strategy is registered (MFT-022);
- the relative stop (−12.5% trailing-12-month excess) belongs to the MFT-153 monitor, not `config.yaml`.

The intraday ₹15,000 `daily_loss_limit` is unchanged.

## 86 · Shadow relative stop on the a2mom forward holdout (MFT-157)

*2026-09-26 · Data & infrastructure · A2 momentum · status: Current*

**`research/data/research/momentum_relative_stop_monitor.py`** reads the holdout's hash-sealed `decisions.jsonl`. It measures the book's trailing net excess over the equal-weighted hold of its own universe, with drifting weights, delivery statutory cost and 2 bps slippage per rebalance. It then writes `relative_stop.json` next to the ledger.
- **Stop:** −12.5% over 252 sessions, as calibrated in the MFT-046 record. Before 252 forward sessions exist, the window is everything observed so far, which can only fire earlier.
- **When it runs:** as the last step of `momentum_forward_refresh.sh`, weekdays at 20:45.
- **Status today:** `NO_FORWARD_DECISION_YET`. The first forward decision (2026-09-30) is written after the first October session.
- **Check on real data:** replayed on the June–August 2026 in-sample decisions, it produced 62 sessions and plausible returns (book daily volatility 0.89%, universe 0.72%).

Advisory only. The pilot tier it would serve (MFT-153) is not approved; a breach is a report for the Head of Trading.

## 87 · Share-count risk caps reject the a2mom delivery basket (MFT-158)

*2026-09-26 · Measurement · A2 momentum · status: Current*

Sizing the last three real a2mom decisions (2026-06-30, 07-31, 08-31; ₹5M across 104–106 legs of ~₹47k) against RiskGate:

| Cap | Result |
|---|---|
| `max_single_order_qty` 25 | 73–78 legs need more than 25 shares; entry needs **885–1,143 orders instead of ~105**, about 10× the brokerage the backtest charged |
| `max_position_qty` 500 | 8–12 legs (prices ₹13–94) are refused; the largest needs ~3,700 shares |
| notional caps | fit |

This corrects MFT-134's "risk caps admit the book". **Slicing is not a fix:** a 10× order count breaks the cost basis the candidate was judged on. The proposed fix is portfolio-profile share-count caps, with values by MFT-046 record. That is a decision for the Head of Trading; see MFT-158.

## 88 · a2mom replay route, basket and session shape approved (MFT-141, MFT-142)

*2026-09-26 · Governance · A2 momentum · status: Current*

**Approved by Deepak Chauhan, Head of Trading, 2026-09-26.** Records: `docs/mft_readiness/evidence/mft-141-2026-09-26.md` and `mft-142-2026-09-26.md`.

- **Route (MFT-141):** the five MFT-102 sessions run **before** pack approval. They use a paper-only `basket_replay` diagnostic built like `paper_smoke`, under a recorded exception to MFT-022.
  - It emits only from a frozen basket file.
  - It never carries a strategy name or the a2mom name.
  - The factory test widens by exactly one type.
  - Nothing is registered or promoted. Pack approval still needs a promotable candidate or an approved pilot tier (MFT-153).
- **Basket and shape (MFT-142):**
  - the basket is the holdout's first forward decision (2026-09-30), hash-sealed and sized at 95% of ₹5M;
  - five sessions: enter → restart and hold → kill drill (freeze) → re-emit or delta → liquidate;
  - nine clean-session criteria, set before the first session.

This changes the order of a promotion step, not a gate or threshold. **Still blocking the build (MFT-143):** the share-count caps (MFT-158) and MFT-143's own CORE-AUTH record.

## 89 · Delivery share caps approved and applied (MFT-158)

*2026-09-26 · Governance · A2 momentum · status: Current*

**Approved by Deepak Chauhan, Head of Trading, 2026-09-26.** Record: `docs/mft_readiness/evidence/mft-158-2026-09-26.md` (`685b95a4`), committed before the code (`a3c3b4a0`) and before the config write (`d2b600db`).

`Delivery` orders now use `portfolio_max_single_order_qty` and `portfolio_max_position_qty`, both 50,000, in place of 25 and 500.
- **Why 50,000:** it is the ₹100k `max_symbol_notional` at a ₹2 price, the lowest seen in 24 months of baskets. Those baskets needed up to 22,171 shares a leg.
- **The rupee caps still bind:** ₹50k per order and ₹100k per name, priced off the live book.
- **Unset** falls back to the global caps; intraday is unchanged.

The loosening applies to delivery orders only, and removes the last engine-side obstacle to entering the ₹5M a2mom basket in one order per leg. The replay harness (MFT-143) is next.

## 90 · Paper basket-replay path built (MFT-143)

*2026-09-26 · Engine & paper · A2 momentum · status: Current*

The paper-only `basket_replay` diagnostic, the session builder and the MFT-142 scorer are committed (`5c1a2661`; authorization `7edec827`; evidence `docs/mft_readiness/evidence/mft-143-2026-09-26.md`).
- **Engine dry run:** a whole basket entered as delivery, one order per leg; after a restart it was restored exactly, with zero orders.
- **On the real 2026-08-31 decision:** 105 legs, none out of scope, 97.85% invested at reference prices.

**Findings:**
- the MFT-022 factory test had never named `recovery_drill`, and now names every diagnostic;
- **paper charges equity-intraday costs on delivery fills** (about 4 bps against 22.7 bps a round trip), so no replay session counts until MFT-159 is fixed. The same defect would flatter any paper P&L of a held book.

## 91 · Paper now charges delivery costs on delivery fills (MFT-159)

*2026-09-26 · Cost model · A2 momentum · status: Current*

**Before this change, paper P&L for a held book was flattered:**
- every paper fill was charged equity-intraday rates;
- every fee counted as intraday P&L, judged by the intraday `daily_loss_limit`, and was invisible to the portfolio equity;
- a restart dropped the accumulated fees.

**Fixed in `6d8ba5cc`:**
- delivery fills pay the delivery stack;
- delivery fees stay on the delivery book;
- fees are journaled and survive restarts.

**Measured on the MFT-143 engine dry run:** 17.1 bps one-way on a buy of ₹45k legs (10 STT, ~1.5 stamp, ~5 brokerage), matching `india_costs` to 15 paise over 60 fills.

**Consequence for any paper record of a2mom:** read it only from sessions after this commit. MFT-142 criterion 8 now passes on real engine output, so replay sessions can count.

## 92 · Flattens report and retry positions without a book (MFT-156)

*2026-09-26 · Engine & paper · Engine · status: Current*

Every flatten used to skip a position whose symbol had no book, silently: the kill paths, EOD, square-off, the overnight guard and the portfolio liquidation. After a restart that covers most of a 105-name delivery book. The skipped symbols are now pending: each is retried alone on its first valid book, reported on `/internal/risk_metrics`, and dropped only by a portfolio acknowledgement. Code `de495d1b`; evidence `docs/mft_readiness/evidence/mft-156-2026-09-26.md`. MFT-142 session 5 (liquidation) can now be judged.

## 93 · MFT-102 token requirement: measured per session, not declared (MFT-067)

*2026-09-26 · Governance · Gates · status: Current*

**Approved by Deepak Chauhan, Head of Trading, 2026-09-26 (option a).** This is a promotion-criterion change (the MFT-102 validator), not a gate threshold. Record: `docs/mft_readiness/evidence/mft-067-2026-09-26.md`.

**Why:**
- The validator required `token_refresh_test_passed` in every session. Since MFT-130 that field was only an operator declaration, which the pack's §7a audit forbids, so no session could pass.
- An Upstox token lasts until 03:30 the next morning (checked from the token's own claims), so it cannot expire mid-session.

**What replaced it:**
- **Per session:** `token_valid_through_session`, measured: the token's `exp` is after the session end, and no authentication failure is found in the session.
- **Once per campaign:** an expiry drill. It ran 2026-09-26 and passed:
  - 5 refusals, `HTTP 401 UDAPI100050`;
  - 0 orders;
  - the engine exited with code 4, without crashing;
  - no token in any file.

**Found by the drill:** the feed writes the rejection reason to stdout only; `system.log` records a bare `feed_disconnect`. The measurement therefore also reads the session's engine output. Code `e6056369`.

## 94 · Brokerage once per order; feed errors in system.log; paced orders on idle (MFT-160, MFT-161)

*2026-09-26 · Engine & paper · Engine · status: Current*

Three small engine fixes (`c8b20bb9`; authorizations `0a94ce43`):
- **Brokerage.** Paper charged brokerage twice after any config hot reload. `PositionPnL`'s brokerage is now set the same way at startup and on reload: 0 in paper, where the gateway charges it; the configured value in live. Live P&L now carries brokerage from the start of the session. It still carries no statutory costs (MFT-054).
- **Feed errors.** The live feed now logs through the engine's logger, so a rejected token appears in `system.log` as `upstox_feed_error` with its reason. Before, it went only to stderr, found by the MFT-067 drill.
- **Paced orders.** Paced delivery orders are also released on idle polls, so a quiet feed no longer holds them.

## 95 · FDR across families and the pilot tier approved (MFT-150, MFT-153)

*2026-09-26 · Gate change · Gates · status: Current*

**Approved by Deepak Chauhan, Head of Trading, 2026-09-26**, in session chat, answering questions put to him. Record: `docs/mft_readiness/evidence/mft-150-153-decision-brief-2026-09-26.md`.

**MFT-150.** Benjamini–Hochberg at q = 0.05 replaces Bonferroni (`1 − 0.05/F`) as the cross-family rule.
- **Direction: looser**, bounding the share of false promotions rather than the chance of one.
- **Effect today: none.** Under gate defect #15 nothing passes either rule; a2mom's confirmation is at p = 0.037 against a BH threshold of 0.011.
- It was decided while no candidate sits in the band it moves.

**MFT-153.** The pilot tier, option A:
- **Who qualifies:** a candidate passing every gate except `deflated_sharpe`, with P ≥ 0.90, long-only, a running frozen forward holdout, and a working held-book path. Today that is a2mom only.
- **Size and stops:** it runs at the tested ₹5M under the approved stops (25% drawdown and 7% day freeze; −12.5% relative stop).
- **Two details chosen:**
  - the relative stop **freezes the book and recommends exit**; you decide, and nothing is liquidated automatically;
  - **each scaling stage needs your sign-off** by name, with an MFT-046 record; the ranker only marks eligibility.

**Not implemented yet.** The ranker's BH rule and its `PILOT_ELIGIBLE` class are the next work. The research gates themselves are unchanged, and nothing is marked `PAPER_TRADE`.

## 96 · BH cross-family rule and the pilot tier implemented (MFT-150, MFT-153)

*2026-09-26 · Gate change · Gates · status: Current*

Implements log 95.

**MFT-150.** `alpha_statistics.fdr_required_probability` applies Benjamini–Hochberg at q = 0.05 over each family's best document. The ranker now scores every document first, then sets the cutoff.
- **The first version was stricter than Bonferroni.** On the real corpus it required P = 1.0 of everyone: two pre-#15 documents on the annualised basis sit at p = 0, which made k* = 2 and p(k*) = 0.
- **The fix:** the cutoff is floored at Bonferroni, so it is never stricter. A test pins this case.
- **Re-rank:** nothing changes. a2mom is `MORE_RESEARCH`, P = 0.941 against 0.997222.
- **Caveat:** until those two documents are re-run, they occupy BH ranks 1–2 and lower the rank-3 line for everyone else, from 0.0028 to 0.0083. Nobody benefits today (rank 3 is at 0.0206).

**MFT-153.** `pilot_assessment` computes a pilot status beside the recommendation.
- **Status values:** `PILOT_ELIGIBLE` on four measured checks (every gate but `deflated_sharpe`; P ≥ 0.90 per observation; `study.leg == longonly`; a fresh, hash-verified frozen forward holdout). `FROZEN_RECOMMEND_EXIT` on a relative-stop breach.
- **Stages:** `stage_eligible` is only marked; changing the book needs sign-off and an MFT-046 record.
- **The rules:** the promotion-pack README gains the pilot route, and the relative-stop monitor is now the pilot's edge stop.
- **Re-rank:** a2mom is `PILOT_ELIGIBLE`, stage `pilot`. Its research recommendation is unchanged.

## 97 · The desk terminal shows the delivery book (MFT-162)

*2026-09-26 · Engine & paper · Engine · status: Current*

The desk terminal (`live_dashboard.py`) predated portfolio mode. One reading was **wrong**: its daily-loss bar measured total P&L, but the engine judges `daily_loss_limit` on intraday P&L only. A ₹41,500 day made of ₹40,000 delivery and ₹1,500 intraday read 277% of the ₹15,000 limit, where the engine sees 10%.

- **Engine (CORE-AUTH, read-only):** `/internal/risk_metrics` publishes `intraday_pnl_paise` and a `portfolio` object (lock and reason, equity, peak, day baseline, the 25%/7% limits, paced-queue depth). Positions carry `product`. No order or risk decision changed.
- **Dashboard:**
  - header: `BOOK LOCKED` and `FLATTEN PENDING n`;
  - view 3: CNC/MIS, the delivery book against its limits, pending flattens, the CNC share caps;
  - view 5: pilot status and the relative stop.
- Needs an engine rebuild and restart before Monday's rehearsal. Record: `docs/mft_readiness/evidence/mft-162-2026-09-26.md`.

## 98 · Desk views for a portfolio desk (MFT-163)

*2026-09-26 · Engine & paper · Engine · status: Current*

The desk terminal gains the readings a held-book desk works from. Everything is dashboard-only and read from existing files.
- **Header:** the market clock, the token's remaining life, the MFT-102 campaign score and unacknowledged alerts.
- **View 6 (BOOK):** rebalance progress leg by leg; concentration; execution quality (fill VWAP against the touch the order was sized on, and fees against india_costs); and the forward test against its own universe.
- **View 7 (DESK):** campaign scoreboards, reconciliation status, control actions and alert acknowledgement.

**Why it matters for a2mom:** execution quality is the first place the cost model's 2.0 bps slippage assumption is measured. In paper it measures book depth, not market impact.

**N/A with a reason:** sectors (no map), broker holdings (MFT-155) and broker funds. Record: `docs/mft_readiness/evidence/mft-163-2026-09-26.md`.

## 99 · Live tick data-quality gate run on a full session (MFT-012)

*2026-09-27 · Data & infrastructure · Data quality · status: Current*

The live-capture gate (`data_quality_gate.py`) has run on a real full-length session for the first time: MFT-102 session 1, 2026-09-25, NIFTY futures, 22,499 s. It reads **`OPS_ONLY`, on breadth alone** (1 instrument against 500). Every feed-health measure passes the clean thresholds: coverage 0.99997, 0 disconnects, max gap 9.4 s, 0 stale, 0 parse errors.

- **Session ticks live in the run directory** (`<run_dir>/ticks/`), not the `config.yaml` recording dir, so pass `--tick-root`. The same applies to basket-replay sessions.
- **The CLI no longer writes the governing signal by default.** It used to overwrite `research_data_quality.json` (read by `paper_universe_tuner`) and `data_quality_latest.json` on every run. Those writes now need `--promote-signal`, as in the historical gate. No decision was affected: the signal read `OPS_ONLY` before and after, and it was restored.
- This does not close a2mom's live-capture row, which needs a basket-replay capture (MFT-143). Record: `docs/mft_readiness/evidence/mft-012-2026-09-27.md`.

## 100 · The daily reconciliation report, per session (MFT-051)

*2026-09-27 · Engine & paper · Engine · status: Current*

The canonical reconciler (`full_reconcile.py`) has produced its first report for a real session: MFT-102 session 1, 2026-09-25. It reads `paper_local_only`, with net P&L −₹31.20, and that equals the engine's own realized P&L to the paisa.

Three defects would each have made the report wrong for an a2mom session:
- it read only `logs/trades.log` and named the report by the run date, but session scripts log to `<run_dir>/logs/`;
- a past date would have been compared against today's broker trades;
- every fill was costed as equity intraday, so a delivery book's STT (charged on both sides) was understated.

All three are fixed, and `upstox_paper_validation.sh` now writes the reconciliation report and the live-tick DQ artifact after every session.

**Still not evidenced: broker reconciliation.** A paper session has no broker record to compare against. Record: `docs/mft_readiness/evidence/mft-051-2026-09-27.md`.

## 101 · Gate defects #16 and #17: the deflated Sharpe on one series, and on the selection excess for long-only books (MFT-165)

*2026-09-27 · Gate change · Gates · status: Current*

Approved by Deepak Chauhan (Head of Trading) in session chat, 2026-09-27, after a gate audit showed him the reproduction. **a2mom stays `MORE_RESEARCH` 9/10 and is no longer pilot-eligible: P = 0.8805 against the MFT-153 floor of 0.90**, down from 0.9410.

- **#16. The moments came from a different series than the Sharpe.**
  - `build_evidence_document` took the Sharpe from the book's P&L and the skew/kurtosis from pooled per-name round trips.
  - a2mom stored skew +1.66 from 2,072 trips. Its monthly book return reads −0.41.
  - Positive skew narrows the Mertens/Lo standard error. Reproduced exactly (Sharpe 1.290112747752299, P 0.9410), then with the book's own moments: P = 0.8695.
- **#17. A long-only book was deflated on its total return,** which is 0.95 correlated with its own universe (beta 1.09).
  - The multiple-testing correction lives only in gate 2, so it must judge what the selection adds.
  - Long-only A2 cells now declare their net out-of-sample excess per rebalance period over an equal-weighted hold of their own universe. The universe is charged no cost, so the excess is conservative.
  - Neutral cells declare their net book return per period.
- **The mechanism.** Documents carry a `deflation_series` block: Sharpe per observation, n, skewness and kurtosis, all measured on one series.
  - The ranker scores the candidate on it, and scores each trial in the pool on its own block, falling back to annualised / k for a trial not yet re-run.
  - Documents without the block keep the #15 rule until re-run.
- **Also fixed:**
  - the four A2 studies take `--end-date`, defaulting to 2026-09-16, so an unflagged run cannot read the a2mom forward holdout (cutoff 2026-09-17). Unpinned, the panel reaches 2026-09-25 and a2mom's Sharpe reads 1.2498;
  - documents record `pit_panel_sha256` and `panel_end`;
  - the ranker no longer truncates the corpus to its last 200 files.
- **Re-run:** all 16 A2 trials pinned to 2026-09-04.
  - The test period reproduces to 1e-9.
  - The early-era/train drift already recorded in entry 72 (PIT panel rebuilt) recurs in three documents, flipping no gate.
  - A successor candidate-scoped PIT protocol changes only the evidence paths (a2mom `RESEARCH_CLEAN`, a2rav `PARTIAL`, as before).
- **Readings on the new basis** (A2 benchmark 0.1610, 16 trials; required 0.997222, BH k* = 2 still from two pre-#15 documents at p = 0):
  - a2mom 0.8805; its confirmation 0.8437; a2rav 0.7274; a2ens 0.4778;
  - the dollar-neutral 12-1 quintile cell reads 0.9037, the family's highest. Its short leg needs SLB this market cannot supply.
- **The prediction held:** P landed in the stated 0.80–0.90 range, the pilot status flipped, and nothing outside A2 moved.

Record: `docs/mft_readiness/evidence/mft-165-2026-09-27.md`. Entry 96 (pilot tier implemented) still stands as a rule; its a2mom `PILOT_ELIGIBLE` reading does not.

## 102 · A2h: residual momentum rejected, 6/10 (MFT-166)

*2026-09-27 · Study · A2 Momentum · status: Current*

One cell inside A2, approved by Deepak Chauhan (Head of Trading) 2026-09-27: long-only, quintile, 12-1, residuals from a 36-month regression on the own-universe equal-weighted return (Blitz, Huij & Martens), ₹5M, PIT prices pinned to 2026-09-04. The design, the prediction and the rule-A2g cost table were in the module before any data was read.

**6/10 REJECT, P = 0.5434.**
- Selection excess +4.51 %/yr, t = 1.33.
- The IC at lag 0 has t = 1.92, so there is no half-life.
- Era halves: t 0.84 and 1.13 (pooled 1.33).
- It fails `deflated_sharpe`, `signal_half_life`, `universe_benchmark` and `era_stability`.
- Name overlap with a2mom: 38%.

Three of the five predictions failed, one held and one partly held.

**Removing the universe component took away more than half the selection edge:** a2mom's edge is not the idiosyncratic part.

As the 17th A2 trial, it lowered the family benchmark (0.1610 → 0.1583), so **a2mom reads P = 0.8850**. That is still `NOT_ELIGIBLE` against the 0.90 floor, 9/10.

Record: `docs/mft_readiness/evidence/mft-166-2026-09-27.md`.

## 103 · Stale BH leaders re-scored: k* 2 → 0 (MFT-167)

*2026-09-27 · Measurement · Gates · status: Current*

MFT-150's k* = 2 rested on two documents still on the pre-#15 annualised basis at P = 1.0: `a2bhedge_12m1_quintile_unit` and `a8b_era_late_h21_graded_neutral`.
- Both families were first reproduced **exactly** (relative error 0). Every difference is explained by two dated changes: the 2026-09-06 brokerage correction (entry 44), and one NIFTY bar (2026-09-01) added by the 2026-09-26 backfill.
- They were then re-run under the current cost model: A2b with `--end-date 2026-09-01`, 12 cells; A8b-h21, 2 cells. `earnings_study` now emits a per-decision-date `deflation_series` (gate defect #16).

**Leader p:** A2b 0 → 0.0506, A8b-h21 0 → 0.1590. The smallest leader is now turn-of-month at 0.0206, above the k = 1 line of 0.00278. **k* = 0**, so the required probability is Bonferroni's 0.997222, the same number but now honestly reached.

- All 12 A2b cells stay REJECT.
- a8b_era_late_h21 moves 6/9 → MORE_RESEARCH 8/10 (P 0.841). This comes from gate and measurement changes since 2026-09-04, not from new evidence. It still fails `deflated_sharpe` and `point_in_time`.

Record: `docs/mft_readiness/evidence/mft-167-2026-09-27.md`.

## 104 · Drawdown and cost-stress gates proposed (MFT-168)

*2026-09-27 · Gate change · Gates · status: Current*

**Proposed, not adopted:** decision needed from the Head of Trading. Full text: `docs/gate_proposal.md`.

- **Drawdown gate.**
  - Relative books: worst trailing-12-month excess above −12.5% (the MFT-153 stop).
  - Absolute books: drawdown below 25% and worst session below 7% / ₹15,000 (the MFT-046 limits).
- **Cost-stress gate:** the edge must survive 10 bps a side of slippage without any verdict flipping. Documents report fill and turnover ratios, so any stress can be priced without a re-run.
- **Simulated on the corpus:** no current verdict moves and nothing can be promoted.

**The finding the decision turns on:** a2mom's whole-book drawdown (31.8%) and worst day (−11.4%) breach the 25% / 7% book limits. A registered a2mom would trip the portfolio lock in exactly the market-driven drawdown MFT-046 called freeze-and-review. The proposal judges relative books on their excess instead: −6.9% out of sample, −10.8% over 2016–26.

Recommended: option A, adopt both. Record: `docs/mft_readiness/evidence/mft-168-2026-09-27.md`.

## 105 · Pre-2015 a2mom confirmation stopped: price-file-only adjustment fails its bound (MFT-169)

*2026-09-27 · Data & infrastructure · Data lake · status: Current*

The plan was a2mom's exact cell on 2000–2015, a decade no study has touched (2008 and the 2009 momentum crash), as a confirmation in time.

**The data exists.**
- NSE legacy bhavcopy was fetched for every weekday 2000 → 2015-05, **into the isolated root `research/data/lake/reference/bhavcopy_pre2015/`**. It must never go into the default root, which `pit_panel.py` and the 20:45 refresh read.
- The files are **not corporate-action adjusted**: PREVCLOSE carries the raw close even on ex-dates, in every era. There is no ISIN before ~2011, and the actions API is thin before 2012.

**The adjustment does not validate.**
- Tool: `bhavcopy_implied_actions.py` detects splits and bonuses from the price files.
- Bound, set before measuring: top-quintile difference ≤ 2% and formation rank correlation ≥ 0.99 against `pit_panel`.
- Run 2 was calibrated on 2015–2020 and judged on held-out 2021–26. Rank correlation 0.9961 passes. The top-quintile difference is **2.75% of the quintile and fails**. As a share of the universe it would be 0.55%, but that reading was noticed only after the result and is not adopted.
- Losses: 156 of 201 lost slots are names voided by flags; 45 come from unadjusted shallow bonuses.
- Returns are near-exact where defined: 0.0085% of name-days are off by >1%.
- Run 1's precision audit found one real −40% crash (SADBHAV) treated as a split. It is now flagged.

**Stopped by its own stop rule.** No pre-2015 return was used for any strategy purpose.

**To resume**, all three are needed: window-scoped flags, a shallow-bonus rule, and a fresh reference (2012–15, ISIN-era), because the held-out half has been read. Otherwise, adjusted history from a vendor (a person's decision).

Record: `docs/mft_readiness/evidence/mft-169-2026-09-27.md`.

## 106 · Pre-2015 adjustment, run 3 on a fresh 2012–15 reference: FAILS; the price-file-only route is closed (MFT-169)

*2026-09-27 · Data & infrastructure · Data lake · status: Current*

The fix-and-re-validate run chosen by the Head of Trading.
- Calibrated on 2015–26.
- Scored once on a fresh reference (2012-01 → 2015-05, `pit_panel` run unchanged on ISIN-era bhavcopy plus API actions, 28 rebalances).
- **Rank correlation 0.9875 (bound 0.99), top-quintile difference 2.41% (bound 2%): FAIL.** The declared secondary reading, with the reference's defect names dropped, still fails at 2.10%.
- In-sample 2015–26 it clears the bound (0.9914 / 1.81%), which is exactly why that could not be the verdict.

**Shallow bonuses cannot be told from real −13% to −20% days by price and volume** (best precision 0.39), and a false adjustment lifts losers into a winners book.

**Side finding, checked for production:** the corporate-actions parser misses 14 old subject formats in 2011–15. For 2015–26 only 13 of 849 share-count actions are unparsed, all bonus preference shares or debentures or one small-cap capital reduction. `pit_panel` and the A2 studies are unaffected.

**Routes left, each a decision:**
- extend `pit_panel` back to 2012 after teaching the parser the old formats (faithful, ~3.4 more years);
- vendor-adjusted 2000–2011 history;
- park.

a2mom has not been run on any pre-2015 data. Record: `docs/mft_readiness/evidence/mft-169-2026-09-27.md` (run 3 section).

## 107 · Drawdown and cost-stress gates approved (MFT-168, option A); portfolio-of-candidates gate approved as a framework (MFT-151)

*2026-09-27 · Decision · Gates · status: Current*

Deepak Chauhan (Head of Trading), in session chat, 2026-09-27.

- **MFT-168, option A: both gates**, as written in `docs/gate_proposal.md`.
  - Drawdown: relative books need their worst trailing-12-month selection excess above −12.5% (the MFT-153 stop); absolute books need drawdown below 25% and worst session below 7% (delivery) or ₹15,000 (intraday).
  - Cost stress: the net edge must clear its hurdle at 10 bps a side, with no verdict flip.
  - New documents fail if silent; the absolute-book drawdown applies retroactively.
  - Simulated effect: no current verdict moves; nothing can be promoted.
- **MFT-151: approved as a framework.**
  - Components must pass the honesty gates alone; the combined series carries the statistical gates, pooled over the union of the component families.
  - A pass can come only from forward data. No portfolio is declared.
- **Neither is implemented.** Implementation is MFT-170 (MFT-168) and MFT-171 (MFT-151), each for a separate session, per the proposals.
- After MFT-170 lands, the A2 cells are re-run so the relative-book half is scored on recorded fields.

## 108 · The production pit_panel carries false −50% to −90% days: combined bonus+split and span-blind ISIN matching (MFT-172, MFT-173)

*2026-09-28 · Data & infrastructure · Data lake · status: Current*

Found while extending `pit_panel` back to 2011-07 (MFT-172, route chosen by the Head of Trading).

**The extension itself.**
- The parser now reads the old share-count formats. The 2015–26 parse output is proven identical (27,298 rows, empty diff), and it is committed.
- The extended panel, built in `runtime/mft172/`, **fails its post-2015 identity proof** on JBMA and KANANIIND. It is not promoted.

**Two defects already in production, independently verified:**
1. A subject carrying both a bonus and a split gets only the bonus factor. **BAJFINANCE shows −79.6% on 2016-09-08**; there are 9 such cases in 2015–26.
2. Actions are matched to an ISIN without checking the entity's trading span, so a live successor misses its adjustment: **SSWL −79.5% on 2022-11-10, CUPID −77.2% on 2026-03-09**, DRCSYSTEMS, GEEKAYWIRE, PGIL, SBC.

`validate_against_lake` could not see either class, because it skips re-ISINed names.

**a2mom reads this panel.** The effect on its evidence is unmeasured: a false −80% day both books a loss and removes a winner from the 12-1 ranking for a year. **The fix changes a2mom's inputs and holdout hashes, so it needs Head of Trading approval** (MFT-173).

Record: `docs/mft_readiness/evidence/mft-172-2026-09-28.md`.

## 109 · H1 overnight long straddle and H2 expiry-day iron fly: one-lot index-option cells (both REJECT)

*2026-09-28 · Study · A11 Straddles · status: Current*

**2026-09-28 — two cells inside the A11 straddle hypothesis, sized at one lot (`day_night_straddle_study.py`). Both were declared, and their predictions committed (`258edbfea`), before any return was examined. Requested by the Head of Trading (Deepak Chauhan) in session chat. A measurement: no candidate document was emitted. A11, A11b and A12 never emitted one, so an "A11" document would be a 19th hypothesis family, which needs approval under MFT-016 first.**

Both come from A12's mechanism: the short-straddle premium builds up at ~1 bps an intraday hour, and A11b's five-session +4.61 bps implies about 18 bps given back overnight. Muravyev & Ni (2020) report the same day/night sign flip in US options.

**H1 `h1_long_atm_straddle_overnight`: buy one lot of the ATM straddle at 15:20, sell it at 09:30 the next session, not hedged. REJECT; the prediction was wrong on the sign.**

| 335 nights, 2024-09 → 2026-08 | mean bps | sd | t |
|---|---|---|---|
| gross | **−0.87** | 18.40 | −0.86 |
| static index hedge (mechanism diagnostic) | −0.86 | 18.77 | −0.84 |
| cost (102.7 bps of premium a side, 4 leg orders) | 3.20 | | |
| **net** | **−4.07** | 18.08 | **−4.12** |

- The prediction said gross +1 to +5 bps, with the hedged diagnostic higher. **There is no overnight premium for the buyer, hedged or not.** The residual inferred from A11b and A12 does not sit between 15:20 and 09:30. It is either in the 09:30–11:00 morning, which A12 never measured, or the two studies are not like-for-like. It is an open question, not a lead.
- Net is negative in both halves (−5.57, t −5.40; then −2.57, t −1.53) and on weekday and weekend nights alike. It is still negative at the tick-floor spread (−1.88, t −1.87).
- Per lot: a mean of −₹648 a night, −3.7% of premium paid.

**H2 `h2_short_iron_fly_expiry_day`: on the expiry session, sell the ATM straddle with wings at ±150 points, 09:30 → 15:15. REJECT; the prediction held.**

First run, on the original lake: only 21 of 100 expiry sessions could be built. That lake keeps 11 strikes around the spot five sessions before expiry, and by expiry day ATM had left the band 49 times and a wing 29 times. Net −0.61 bps (t −0.13) on a low-volatility selection; nothing could be read from it.

**Re-run the same day on an expiry-day lake**: `options_backfill.py --interval 1minute --entry-offset 1 --width 8 --rps 1.0 --out-dir research/data/lake/normalized/options/1minute_expiryday`. 102 expiries, 3,467 contracts, 17 strikes centred on the PREVIOUS session's close, so strike availability cannot select on the outcome. The four expiries after the index minute lake's end (2026-08-28) were deleted: their bands were centred on a stale close, and there is no spot to enter on. The declared cell was not changed. Command: `day_night_straddle_study.py --cell h2 --lake research/data/lake/normalized/options/1minute_expiryday`.

| 95 expiry sessions, 2024-10 → 2026-08 | mean bps | sd | t |
|---|---|---|---|
| gross | +2.65 | 20.35 | 1.27 |
| cost (8 leg orders) | 2.40 | | |
| **net** | **+0.25** | 20.96 | **0.11** |

- Inside every predicted range: gross +2 to +6, t < 2, net within ±2. The expiry-day decay exists (credit 0.35% of spot, net +2.35% of it), but the day's direction swamps it, and costs take nearly all of it.
- Both halves are flat (−0.22, then +0.70). The cell is positive at the tick-floor spread (+1.40, t 0.67) and negative beyond 160 bps of premium a side.
- Per lot: mean +₹127, worst −₹6,844 against a mean capped loss of ₹4,390. The worst sessions sit in the lot-75 era, where the cap is larger.
- 4 sessions were skipped: ATM outside the band twice, a wing twice.

**Neither cell could reach PAPER_TRADE at one lot** (`position_granularity` needs 10 units a leg), which was stated before the run.

## 110 · M1: variance premium in the 09:30–11:00 morning (REJECT; the prediction held, and the A11b/A12 residual is read as noise)

*2026-09-28 · Study · A11 Straddles · status: Superseded*

> **Superseded 2026-10-05 by log 139.** The delta hedge had the wrong sign (it doubled the exposure), and three smaller defects; the corrected figures and verdict are there. The text below is kept as run.

**2026-09-28 — one cell inside the A11 straddle hypothesis (`morning_straddle_study.py`), declared and committed with its prediction (`a5d50996e`) before any 09:30–11:00 return was examined. Requested by the Head of Trading (Deepak Chauhan) in session chat. A measurement: no candidate document, for the same reason as log 109.**

**Disclosed motivation.** This cell was proposed after H1's null (log 109). A11b's five-session hold earned ~18 bps less than A12's intraday rate implies, and H1 showed the gap is not overnight. The one part of the session no study had measured was 09:30–11:00. **The residual was never significant: 18.1 ± 11.0 bps, t = 1.65**, so the prior for finding it in any one window was weak.

**The cell `m1_short_atm_straddle_0930_1100_hedged`:** A12's construction exactly, with only the window changed. `build_session_trades` now takes the window as a parameter; its defaults are A12's, and A12 reproduces exactly (gross +4.625, net −0.964). ₹5M, delta-hedged every 15 minutes in the index, 102.7 bps of premium a side.

| 473 sessions, 2024-09 → 2026-08 | mean bps | sd | t |
|---|---|---|---|
| straddle leg alone (unhedged diagnostic) | −0.23 | 16.75 | −0.29 |
| hedge leg | −0.68 | 8.55 | −1.74 |
| **gross** | **−0.91** | 22.88 | −0.87 |
| cost (median 7 rehedges) | 4.38 | | |
| **net** | **−5.29** | 23.64 | **−4.86** |

- **The prediction held on every count:** gross in −2 to +3 with |t| < 2, net in −2 to −6, and the unhedged leg has the same sign.
- **The morning does not hold the missing ~4 bps a session.** A short loses −0.61 bps an hour here against A12's +1.03 afterwards, but that difference is inside the noise (t −0.87), so it is not a finding.
- **The long side has no edge either.** Its gross is +0.91 (the short's mirror), against ~4.4 bps of cost.
- Net is negative in both halves (−4.97, then −5.60) and at every spread in the sweep, down to −2.99 at the tick floor.
- **The residual that motivated H1 and M1 is now read as noise between two differently built studies**, not as a premium sitting in one window. No further window slices of the session should be run to chase it.

## 111 · pit_panel fixes promoted; a2mom P 0.8850 → 0.8981; ranking fails closed until re-validation (MFT-173, MFT-179)

*2026-09-28 · Data & infrastructure · Data lake · status: Current*

**2026-09-28 — MFT-173 step 3, approved by the Head of Trading (Deepak Chauhan) in session chat.** Record: `docs/mft_readiness/evidence/mft-173-2026-09-28.md`. The previous panel is backed up in `runtime/mft173_panel_backup_20260928/`.

**The production panel now carries both fixes** from log 108: a combined bonus + split applies both factors, and actions apply only to entities trading across the ex-date.
- NSE's GATECH "Bonus 1:4" ex 2017-01-10 (on STAMPEDE's ISIN) has no footprint in the raw bhavcopy, so it is excluded by name (`pit_panel.EXCLUDED_ACTIONS`).
- Against the old panel, **13 name-days in 12 entities change return**, among them BAJFINANCE −79.6 → +2.1% and CUPID −77.2 → +13.9%. 56 entities change level only; no NaN changes.
- New panel hash `094b1cbc…`.

**Forward holdout.** The frozen-source hashes were re-recorded in a dated amendment; 0 decisions had been logged.
- `pit_panel.py` changed by approval.
- `momentum_study.py` had been changed by MFT-165 on 2026-09-27 without a re-hash, which would have failed tonight's 20:45 refresh. That change does not alter anything the observer calls.

**The 17 A2 documents were re-run for real** (`--end-date 2026-09-04`). They match the step-2 scratch run exactly. **No verdict moves**, scored with the candidate-scoped data-quality gate bypassed:

| Document | P before | P now |
|---|---|---|
| **a2mom_12m1_quintile_longonly** | 0.8850 | **0.8981**: `MORE_RESEARCH` 9/10, pilot `NOT_ELIGIBLE` (floor 0.90) |
| a2conf_a2mom_12m1_quintile_longonly | 0.8485 | 0.8451 |
| a2rav_12m1_quintile_longonly | 0.7343 | 0.7616 |
| a2res_12m1_quintile_longonly | 0.5434 | 0.5337 (REJECT 6/10) |

**The published ranking is `BLOCKED_DATA_QUALITY` (0 candidates), by decision.**
- a2mom's candidate-scoped clearance is a four-step chain built on the pre-fix panel: net validation, reconciliation, exit replay, residual audit.
- Five corrected name-days fall inside its replay window: SSWL, SBC ×2, GEEKAYWIRE, CUPID. Re-pointing the gate, as MFT-165 did when nothing had changed, would claim a clearance the chain never measured.
- The Head of Trading chose to fail closed. **MFT-179** re-runs the chain on the fixed panel.
- The ranking this replaces held a single row, a2mom at P 0.885.

## 112 · MFT-179 stage 1 on the fixed panel; a third pit_panel defect found (MFT-180)

*2026-09-28 · Data & infrastructure · Data lake · status: Current*

Record: `docs/mft_readiness/evidence/mft-179-2026-09-28.md`. Notebook: `research/notebooks/mft179_pit_validation.ipynb` (the first validation notebook with saved outputs: panel diff plots, remaining-extreme-move scan, before/after equity and holdings).

- **Stage 1 re-run** (`momentum_net_validation --end-date 2026-09-04`, new `--pit-root`). On the pre-fix backup it reproduces the 2026-09-17 original in every field to 1e-9.
  - On the fixed panel, held missing-price days and blocked sales are unchanged.
  - The raw book's excess is 9.89 → 10.09 pp/yr (next close, 4 bps).
- **The fix changes a2mom's holdings:** 12 of 135 decisions, 5 inside the validation window (SBC, CUPID). The execution replay must be re-derived, not re-pointed.
- **Stages 2–4 cannot be re-run as they are:** their reproduction inputs and both verification files have no generator in the repo.
- **MFT-180, a third production defect:** a bonus 1:1 and a 2-for-1 split filed as two rows on one ex-date both carry factor 0.5, and `adjustment_factors` de-duplicates on (date, factor), so one is dropped. That gives 7 false −50% days: GPIL, 360ONE, MAANALU, CGCL, LINC, NAZARA, BHARATRAS. Three of these names sat in a2mom's universe for most of the following year. The fix needs Head of Trading approval; MFT-179 waits for it.

## 113 · MFT-180: same-day bonus + split rows both apply; a2mom P 0.8981 → 0.8971, no verdict moves

*2026-09-29 · Data & infrastructure · Data lake · status: Current*

**2026-09-29 — approved by the Head of Trading (Deepak Chauhan) in session chat.** Record: `docs/mft_readiness/evidence/mft-180-2026-09-29.md`. The previous panel is backed up in `runtime/mft180_panel_backup_20260929/`.

- **Fix:** `pit_panel.adjustment_factors` de-duplicates on (ex-date, kind, factor), not on (ex-date, factor). A bonus and a split filed as two rows on one day both apply; a re-worded repeat still collapses.
- **6 name-days in 6 entities change return**, and each now matches the Upstox lake to 0.01 pp: GPIL −45.0 → +10.0%, 360ONE −50.3 → −0.5%, CGCL −40.0 → +20.0%, LINC −50.3 → −0.6%, NAZARA −49.8 → +0.4%, BHARATRAS −46.3 → +7.4%. Nothing else in the panel moves.
- **MAANALU, listed in the issue, never had a false day:** its split re-ISINed it inside a four-month trading gap, so neither entity trades across the ex-date.
- **The 17 A2 documents were re-run** (`--end-date 2026-09-04`). No verdict moves. a2mom **0.8981 → 0.8971**, `MORE_RESEARCH` 9/10, pilot `NOT_ELIGIBLE`. Its selection-excess Sharpe is flat (0.3087 → 0.3085), its skew falls slightly, and the pool benchmark rises by 0.0002 as its siblings improve (dollar-neutral 12-1 0.9127 → 0.9176).
- **Holdout:** `pit_panel.py` re-hashed in a dated amendment; 0 decisions recorded. The 20:45 cron has never fired, because the machine was off at that hour on both scheduled days.
- **MFT-179 is unblocked:** a2mom's candidate-scoped chain can now be re-derived once, on a panel carrying all three fixes.

## 114 · MFT-179: a2mom's candidate-scoped PIT chain re-derived on the fixed panel; RESEARCH_CLEAN under a proposed protocol

*2026-09-29 · Data & infrastructure · Data lake · status: Current*

Record: `docs/mft_readiness/evidence/mft-179-2026-09-29.md`. The design was approved by the Head of Trading (Deepak Chauhan) in session chat on 2026-09-29. Code `8b0b03c53`; the chain was run in a clean worktree at that commit.

- **Generators built:** `--archive-end` (the raw-archive fingerprint moved with each nightly refresh); stages 2–3 parameterised by directory, panel and end date, with `--write` for fresh ledgers; `momentum_chain_verify` writes both verification files.
- **The old chain reproduces:** archive fingerprint `ad98234516e8` matches, and all 45 ledgers match (baseline, valuation, successor, BE) using the 2026-09-21 panel code. The only `results.json` difference is MEGH's one missing-price day, now a successor blackout under the protocol as edited on 2026-09-19.
- **Finding:** the 20260917 execution `verification.json` predates the regeneration of its own results and ledgers that same evening, so earlier clearances rested on a stale stored boolean. The gate should recompute ledger hashes (follow-up, not done).
- **New chain** (MFT-180 panel, pinned 2026-09-04): valuation ledgers reproduce on a second run, verification PASS, 47 tests.
  - a2mom execution replay: **+9.81 %/yr net excess** (95% 4.11 to 15.43), 0 held missing days.
  - Residual audit: a2mom complete, a2rav unresolved on Tata Motors DVR as before.
  - SBC and CUPID produced no uncovered residual.
- **Gate preview:** a2mom `RESEARCH_CLEAN` (15/15 checks), a2rav `PARTIAL`. The successor protocol `candidate_pit_quality_20260929` is `PROPOSED`, awaiting the Head of Trading.

## 115 · MFT-181 approved: promotion on a pre-registered forward holdout; slow books keep the pilot tier

*2026-09-30 · Gate rule · All families · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-09-30.** Record: `docs/mft_readiness/evidence/mft-181-2026-09-30.md`. Text: `docs/gate_proposal.md` § MFT-181. **Not implemented;** MFT-182 (a separate session) implements it.

- **The rule:** each strategy has its own pipeline and one frozen, approved rule.
  - The backtest is only a screen: the honesty gates are required, and deflated Sharpe becomes advisory.
  - Promotion is decided on a shadow forward ledger, judged once at ≥ 30 decisions and ≥ 6 months: one-sided t ≥ 2.0, plus BH at q = 0.05 across strategies judged in the preceding 12 months.
  - A pass gives `PAPER_TRADE` eligibility only; MFT-022 is unchanged.
- **Why not drop the correction:** 38 zero-edge strategies at 5% give at least one pass 86% of the time. Evidence from data that did not exist when the rule was chosen owes nothing to the backtest trials.
- **Slow books** (monthly or slower) keep the MFT-153 pilot tier as their deployment route.
- **Effect today: none.** a2mom's holdout has 0 complete decisions; A17 fails position_granularity, a screen gate. The earliest possible promotion is 2027-03-30.
- **Queued behind it:** A14 expiry-cycle, bulk/block-deal drift, momentum following. VWAP/TWAP is deferred (flat ₹20 delivery brokerage).

## 116 · Family #19 approved: A18 NIFTY expiry-cycle on NIFTYBEES (MFT-184)

*2026-09-30 · Governance · A18 Expiry-cycle · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-09-30.** Record: `docs/mft_readiness/evidence/mft-184-2026-09-30.md`. No document has been emitted, and none can be until MFT-183 (the ETF cost class) lands.

- **Two cells:** C1 is the monthly expiry week (5 sessions, 2015-09 →); C2 is the weekly expiry day (1 session, 2019-02 →). Both are long NIFTYBEES, measured as excess over same-cycle control windows.
- **Why NIFTYBEES:** ~3 NIFTY lots at ₹5M fails position_granularity, as it did for A17.
- **Label A18:** the old catalogue's "A14" collides with betting-against-beta.
- **Cost basis:** fixed before the run by verified ETF rates (MFT-183), not the 22.7 bps equity-delivery stack.
- **Prediction:** C1 −10 to +15 bps, C2 −5 to +8 bps, both t < 2.
- **Forward:** both cells get ledgers if they pass the MFT-181 screen; C1's deployment route is the pilot tier.

## 117 · A18 NIFTY expiry-cycle: both cells REJECT; C1 significantly negative (MFT-184)

*2026-09-30 · Study · A18 Expiry-cycle · status: Current*

Record: `docs/mft_readiness/evidence/mft-184-2026-09-30.md`. Module `research/data/research/expiry_cycle_study.py`; prediction committed at `92c1d326c`, before the run.

- **Setup:** long NIFTYBEES (₹5M, one leg, ETF delivery costs 6.44 bps a round trip including slippage), scored as excess over same-cycle control windows.
- **Calendar:** the rule matches the NSE F&O bhavcopy (84 months) and the options lake (100 weeks).
- **C1, monthly expiry week (5 sessions):** test excess **−61.9 bps per window, t −2.09**; net edge −27.2 bps against a 13 bps hurdle. REJECT 4/10.
  - **The prediction (−10 to +15, t < 2) was wrong on the sign.**
  - The Tuesday era alone reads −122.8 bps (n 12).
- **C2, weekly expiry day (1 session):** −6.9 bps, t −1.44; net edge −7.5 bps against a 10 bps hurdle. REJECT 4/10. Inside the predicted t, slightly below the predicted range.
- **Under MFT-181,** both fail the net_edge_bps screen, so neither gets a forward ledger. **A18 is closed.** The negative C1 reading is not a short candidate: it would be undeclared, and the ETF cannot be held short overnight.
- **Family count 18 → 19:** the required probability moves 0.99722 → 0.997368; a2mom unchanged at P 0.8971.

## 118 · MFT-185: strategies are independent, one pipeline each; the cross-strategy correction and family freeze are removed

*2026-09-30 · Governance · All strategies · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-09-30**, in answer to "remove the families concept, each strategy has its own pipeline". Record: `docs/mft_readiness/evidence/mft-185-2026-09-30.md`. Built on branch `strategy-pipelines`, not yet merged.

- **Removed:** `family_adjusted_threshold` (Bonferroni), `fdr_required_probability` (MFT-150 Benjamini–Hochberg), `FROZEN_HYPOTHESIS_FAMILY_COUNT` and its test. Required P is 0.95 for every document (it read 0.997222).
- **Kept:** the trial pool. A strategy is still deflated for every cell it tried itself, and a confirmation is still pooled with its parent. Pools are unchanged, so no deflated probability moved (checked on all 118 documents).
- **Added:** `research/strategies/<slug>/strategy.json` for 13 strategies covering all 18 pools; `python -m strategies list|rank <slug>`; `alpha_candidate_ranker.py --strategy <slug>`. A per-strategy ranking gives the same rows as the full one (`tests/unit/test_strategies.py`). `study.strategy` is read first; `hypothesis_family` and `study` remain readable, so no existing document was rewritten.
- **Study modules were not moved.** The a2mom forward holdout hashes them by path, and 73 files import them.
- **Effect** (118 documents scored with the data-quality gate bypassed in a scratch script): two recommendations move. A17 `tom_m1p3_long_niftyfut` passes `deflated_sharpe` (P 0.9794) but stays REJECT on three gates. `a8b_era_late_h5_graded_neutral` REJECT → MORE_RESEARCH (P 0.9675; fails capacity, point_in_time). **a2mom is unchanged**: P 0.8971 is under 0.95, so it still fails `deflated_sharpe` alone and is not pilot-eligible. Nothing reaches `PAPER_TRADE`.
- **Tension with entry 115, stated plainly:** 115 declined to drop the correction because 38 zero-edge strategies at 5% give a pass 86% of the time. MFT-185 drops it at the backtest stage anyway, on the Head of Trading's instruction. What limits the damage is that a backtest pass promotes nothing: MFT-022 still needs an approved pack, and MFT-181's forward holdout (t ≥ 2.0, BH across strategies) is where multiplicity is meant to be controlled. **That forward rule is MFT-182 and is not implemented**, so until it is, multiplicity across strategies is controlled only by the human approval steps.
- **Follow-ups:** MFT-182 should use `research/strategies/` as the register of approved forward strategies. The guards in `fii_positioning_study.py` and `turn_of_month_study.py` still look for a "family #N" approval line and are left as they are.

- **Amended the same day (Head of Trading, in session chat, 2026-09-30).** The questions were asked because the first build differed from the decisions.
  - **The unit is the cell** (one `alpha_name`), not the 13-folder grouping. Folders stay as trial pools only. Every cell is listed and rankable alone, and `rank <alpha_name>` equals its row in the full ranking.
  - **Each cell with a manifest is judged on its own data-quality route.** The platform-wide verdict neither blocks nor admits it. `historical_data_quality_gate.py --cell-out` audits one cell's names and dates, borrowing the market calendar from the latest full audit, because one name cannot see its own missing day. a2mom's manifest keeps the candidate-scoped PIT route with an explicit MFT-179 hold.
  - **BH across strategies is kept at the MFT-181 forward stage.** He first approved dropping it there too, then chose to keep it when asked again.
  - **A per-strategy engine budget** is designed (ADR 0004, one engine with a budget per strategy in RiskGate recommended), and built only when a second strategy is registered (MFT-187, CORE-AUTH).
  - **Renumbered 117 → 118**, because master had already used 117 for A18.
  - **Effect today: none.** a2mom's data quality was failing closed and still is; no verdict moves.

## 119 · Flattrade rates in the cost model; DP charge added (MFT-186, MFT-189)

*2026-09-30 · Gate change · Costs · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-09-30.** Record: `docs/mft_readiness/evidence/mft-189-2026-09-30.md`.
- **Broker decision:** MFT-186 is a go on Flattrade. The cost header and its Python mirror now charge **nil brokerage** in every class.
- **New cost:** a **DP charge of ₹20 + GST per delivery sell**, which no model charged before.
- **Round trip at ₹10L:** delivery 22.7 → 22.48 bps; intraday 4.02 → 3.55; ETF delivery 2.82 → 2.58. At a ₹37k delivery leg: 28.63 bps.
- **Documents keep the rates they were judged under** until re-run. Paper delivery sells pay DP; paper brokerage stays ₹20 until the Flattrade gateway (MFT-190) is live.
- **Measured for a2mom** (scratch, pinned to 2026-09-04): ~+29 bps/yr net of DP, deflated P 0.8971 → **0.9329**. That is above the 0.90 pilot floor and below 0.95. It is not a document: the committed a2mom document is still judged at Upstox rates until re-run.

## 120 · Gate power: the deflated-Sharpe gate cannot see a real monthly edge at this sample length (MFT-193)

*2026-09-30 · Study · Gates · status: Current*

On the Head of Trading's instruction in session chat, 2026-09-30: why nothing reaches `PAPER_TRADE`. Scored with the committed ranker, the data-quality block bypassed in scratch only. The finding is about the gates, not about any candidate; no threshold or verdict changes.

- **The binding constraint:** all 120 documents fail `deflated_sharpe`. a2mom (70 OOS months, per-observation SR 0.3085, i.e. IR ≈ 1.09; pool SR0 0.160) reads P 0.8971 against **0.99737** (19 families). With **no** within-family deflation (SR0 = 0) it reads 0.9956, which still fails. At one family (0.95) it still fails.
- **Power (analytic, `alpha_statistics.deflated_gate_power`, confirmed within ~1 point by a 20,000-draw simulation of the real walk-forward estimator):** at n 70, 12.4/yr, SR0 0.16 a true IR of 0.5 / 1.0 / **1.1** / 1.5 / 2.0 passes 0.1% / 2.9% / **4.8%** / 23% / 65% at 0.99737, and 7% / 39% / **48%** / 81% / 97% at the 0.90 pilot floor. Clearing 0.99737 at its expected value needs IR ≈ 1.74, or ~330 OOS months at IR 1.1. For a monthly book, "nothing passes" is what the gate reports whether the research is good or bad.
- **Checked and not a defect, the walk-forward ratio (test ≥ 70% of train):** alone it fails 29% of real IR-1.1 books, but conditional on the deflated gate it removes 0.0% at 0.99737 and 0.9% at 0.90, and where it bites it mostly removes books that genuinely decayed (9.5% of a 2.0 → 0.8 decay). Unchanged.
- **Checked and invalid, dropping cost-floor-dead families from the cross-family count or up-weighting momentum's prior:** net edge is not independent of the test statistic under the null, so this is not valid independent filtering; a weight chosen after the leader is known is post hoc. Neither could pass a2mom anyway (0.8971 < 0.95 at one family). Not built.
- **Global data quality:** the daily lake is PARTIAL on `day_coverage` 0.963 < 0.99, led by ETF/MF units and thin names with gaps (not verified whether those are no-trade days or missing data). The ranker's first data-quality path is a 1-minute-lake audit (2026-09-08) and it governs daily studies; both read PARTIAL, so no verdict changes today.
- **Rule (CLAUDE.md, research gates):** a new family's approval records its power at the threshold it would be judged under; below 20% it is not approved.
- **The route that exists for a2mom** is the pilot tier (0.90), which needs MFT-179 (PIT re-validation) and a re-run at Flattrade rates (MFT-188; scratch reading 0.9329, log 119).
- **After merging MFT-185 (same day):** the cross-strategy correction is gone and every cell is held to 0.95. At a2mom's shape a true IR of 1.1 then passes 34% (48% at the 0.90 pilot floor); a2mom's own P (0.8971) still fails. The CLI takes `--required` (default 0.95) in place of `--families`, and the power rule applies to strategy registration.

## 121 · MFT-179 protocol approved: a2mom RESEARCH_CLEAN, ranking OK, PILOT_ELIGIBLE at P 0.9334

*2026-09-30 · Decision · A2 Momentum · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-09-30.** Record: `docs/mft_readiness/evidence/mft-179-2026-09-30.md`.
- **Approved:** the successor candidate-scoped PIT protocol `intelligence/agents/reports/candidate_pit_quality_20260930/protocol.json` (MFT-173/180 fixed panel; evidence re-pointed to the 17 A2 re-runs at Flattrade rates + DP, `--end-date 2026-09-04`). It certifies data lineage only. Added to `candidate_pit_quality_gate.APPROVALS`; a2mom's `data_quality_hold` removed from its cell manifest.
- **Gate:** a2mom `RESEARCH_CLEAN` (`alpha_allowed` true); a2rav blocked (Tata Motors DVR residual, unchanged).
- **Ranking** (`alpha_candidate_ranker.py --run-once --test`, no Telegram): status `OK`, one eligible cell. a2mom P **0.9334** (SR0 0.1445, n 70), `MORE_RESEARCH` 9/10 (fails only `deflated_sharpe` at 0.95), pilot **`PILOT_ELIGIBLE`**. Nothing `PAPER_TRADE`.
- **Stated before approval:** ended 2026-09-16 the same study reads P 0.7950, so the 0.033 margin over the 0.90 floor is inside the end-date sensitivity (log 120: at n 70 one reading cannot separate 0.93 from 0.80). MFT-170's drawdown gate is not built; whole-book drawdown 31.8%. These bear on the MFT-153 pilot sign-off.
- **Registers nothing:** MFT-022 (evidence pack approved by the Head of Trading) and MFT-102 (five replay sessions) still stand.

## 122 · MFT-170: drawdown and cost-stress gates implemented; A2 re-run; one verdict moves (accepted)

*2026-09-30 · Gate change · Gates · status: Current*

Implements MFT-168 option A (approved 2026-09-27, log 107). Record: `docs/mft_readiness/evidence/mft-170-2026-09-30.md`. **The one verdict move was accepted by the Head of Trading (Deepak Chauhan) in session chat, 2026-09-30.**
- **Gates 12–13** (`intelligence/agents/research/risk_cost_gates.py`): `drawdown` on the deflated series S, daily and additive (relative books: worst trailing-252-session change > −12.5%; absolute: drawdown < 25%, worst session < 7% / ₹15,000), and `cost_stress` at 10 bps a side (edge beats the hurdle; a passing `deflated_sharpe` must not flip; the pilot floor is read at the stress).
- **Adoption:** a document carrying `risk`/`cost_sensitivity`, or dated from 2026-10-01; silence then fails. The draft's 2026-09-28 predated every emitter and would have failed a2mom's MFT-179 document on silence. Absolute-book drawdown applies retroactively (29 failures, all already REJECT).
- **Emitters:** `bar_backtester.build_evidence_document` writes `risk` and `cost_sensitivity` (F, T); `momentum_study.daily_selection_excess` gives the long-only S day by day, each period summing exactly to its deflated value.
- **A2 re-run** (17 documents, `--end-date 2026-09-04`): every existing number bit-identical; `universe_fingerprint` on the momentum grid changed (`bca65c975448` → `55e8b81c50cf`) with identical results, a follow-up.
- **a2mom:** worst 12-month excess −7.98% (pass); cost stress edge 830 > 179 bps, P 0.9334 → **0.9108** (pass). MORE_RESEARCH 11/12, **still `PILOT_ELIGIBLE`**, margin 0.011 at the stress.
- **Moved: `a2mom_6m1_quintile_neutral` MORE_RESEARCH → REJECT** (cost stress: edge 90 < 134 bps, a third failure). MFT-168's simulation estimated F at 2 and predicted no move.
- **New failures without a verdict move:** relative drawdown for `a2mom_3m1_quintile_longonly` (−15.0%), `a2mom_3m1_zscore_longonly` (−15.7%), `a2conf_a2rav` (−12.7%, which demotes a2rav through `confirmation`); cost-stress no-flip for `a2mom_12m1_quintile_neutral` (P 0.9573 → 0.9398 against 0.95).
- **Amended the same day (Head of Trading, in session chat, 2026-09-30): forward-holdout hash.** MFT-170 changed `momentum_study.py`, which the frozen a2mom holdout pins by sha256; the next refresh (2026-10-01 20:45) would have failed closed and withdrawn a2mom's pilot eligibility. The change adds a function and alters nothing the observer calls, so the protocol gains a hash-only amendment (as MFT-165's, 2026-09-28), 0 decisions recorded. New `tests/unit/test_frozen_holdout_sources.py` fails on any pinned file that no longer matches, so this is caught at commit.

## 123 · MFT-194 data scoping: delivery % is the best new sleeve; board meetings revive the earnings dates; shareholding too short

*2026-09-30 · Measurement · Data lake · status: Current*

Data only, on the Head of Trading's instruction in session chat: no study, no document, no registration, no backfill. Record: `docs/mft_readiness/evidence/mft-194-2026-09-30.md`.
- **Why:** a2mom alone passes 0.95 34% of the time at its shape; two uncorrelated long-only sleeves at IR 0.5 would make a combined book 52%. Sleeves must be slow, long-only, liquid-500 cash equity.
- **Delivery %:** NSE's security-wise delivery file is free and daily from **2010-01-04 to 2026-09-29** (probed five dates), point-in-time from T+1. Not in the bhavcopy archive. Untested here. **Best new source.**
- **Results dates:** the financial-results feed A8 used is dead (2 rows for late July 2026; history ends at the Dec-2024 quarter). The board-meetings API serves results meetings back to **2012** with an intimation timestamp. A8's surprise is the announcement-session return, so dates suffice; the reaction session must become the one after the meeting date (a new cell, not A8's).
- **Shareholding:** point-in-time only from ~2022 (earlier windows return late re-filings). **Pledges, bulk deals:** history not found / HTTP 503. **MF holdings, PIT fundamentals:** not verified / paid.
- **Power, one declared cell:** delivery sleeve at n 70 passes 0.95 at 31.6% / 58.8% / 87.2% for IR 0.5 / 0.8 / 1.2; shareholding at n 8 at most 41%. Declare one cell per sleeve.
- **Recommended:** (1) a delivery-% sleeve, one pre-declared cell, needing a registration approval; (2) a long-only earnings sleeve on board-meeting dates, modest prior (the A8 long-only cell fails three gates).

## 124 · A19 delivery accumulation registered (MFT-195): one declared cell and its prediction, before any delivery data is read

*2026-09-30 · Decision · Research tooling · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-09-30** ("yes, approve the sleeve"), after MFT-194 (log 123). Strategy folder `research/strategies/a19_delivery_accumulation/`; study `research/data/research/delivery_study.py`; backfill `research/data/research/delivery_backfill.py`.
- **Power (MFT-193 line):** one declared cell (pool benchmark 0), n 70 monthly at 12.4/yr: P(pass 0.95) 31.6% / 58.8% / 75.3% at true IR 0.5 / 0.8 / 1.0; at the 0.90 floor 45.7% / 72.3% / 85.3%. Above the 20% floor.
- **The cell, `a19del_21v252_quintile_longonly`, and nothing else:**
  - universe: the liquid-500 point-in-time universe a2mom uses (`select_universe`, target 500), on a2mom's month-end rebalance calendar;
  - score at rebalance t, from delivery files through **t−1** only (each file is published after its own close): delivery share Σdelivered/Σtraded over the 21 sessions ending t−1, minus the same share over the 252 sessions ending t−22; at least 15 of 21 and 180 of 252 sessions present;
  - direction declared: **higher abnormal delivery share → higher forward selection excess** (accumulation by holders who take delivery);
  - book: top quintile, equal weight, long only (`longonly_weights`, `drop_dust`), ₹5M, delivery costs at Flattrade rates + DP, 2 bps slippage, same walk-forward, embargo and `--end-date 2026-09-04` as A2; scored on net out-of-sample selection excess over the equal-weighted universe (gate defect #17), with the MFT-170 daily path.
- **Prediction, on record before the run:** selection excess −2 to +5 %/yr (central +1.5); `universe_benchmark` t < 2.0 (70% confident); OOS selection-excess Sharpe/obs −0.05 to +0.20, deflated P 0.3 to 0.85, **`deflated_sharpe` fails (≥ 75% confident)**; correlation of its per-rebalance excess with a2mom's 0.0 to 0.3. Most likely verdict REJECT or MORE_RESEARCH. A pass would still need the MFT-181 forward screen and a separate approval.

## 125 · A19 delivery accumulation: REJECT 9/12, as predicted; strongly negatively correlated with a2mom (not a candidate)

*2026-10-01 · Study · Research tooling · status: Current*

Record: `docs/mft_readiness/evidence/mft-195-2026-10-01.md`. The one cell registered in log 124, run once with `--end-date 2026-09-04`.
- **Data:** NSE delivery files for all 2,799 bhavcopy trading days 2015-06-01 → 2026-09-30, 0 missing; 99.5% of liquid-500 member-days covered.
- **Result:** selection excess +1.88 %/yr, t = 1.32 (predicted −2 to +5, t < 2); OOS net excess Sharpe/obs **−0.078** (predicted −0.05 to +0.20); deflated P **0.2653** (predicted fail); era t 0.89 / 1.08. **REJECT 9/12** (`deflated_sharpe`, `universe_benchmark`, `era_stability`).
- **Unpredicted:** correlation of its per-rebalance excess with a2mom's **−0.46** (predicted 0.0 to 0.3); name overlap 11.5%. Recorded as an observation only. A combination would be a post-hoc slice unless declared as a portfolio first and judged forward (MFT-171).
- **The delivery-% sleeve does not exist in this form.** a2mom unaffected (own pool).

## 126 · MFT-182 forward assessment engine implemented; no cell is paper-ready

*2026-10-01 · Research tooling · MFT-181 forward promotion · status: Current*

The shared MFT-181 assessment engine, ranker integration, and per-cell timer template are implemented. The timer is staged but not installed or enabled. Legacy a2mom monitoring remains advisory until an approved capture producer and protocol amendment provide the frozen accounting, publication/calendar receipts, and named approval required by MFT-181. No strategy was registered or promoted by this work.

- **a2mom:** `MORE_RESEARCH` (11/12 current gates), MFT-153 `PILOT_ELIGIBLE` on the existing backtest evidence, but forward status is `ACCUMULATING`: zero qualifying decisions and zero completed returns; `paper_eligible: false`. MFT-141 still requires five qualifying basket-replay sessions before final pack signature; no qualifying manifests exist, and the broker-ack threshold remains unset.
- **Implementation:** `research/data/research/forward_ledger.py` captures immutable decisions/marks and evaluates a one-time horizon with the approved t/BH rule. The ranker no longer treats a backtest-only pass as `PAPER_TRADE`. The old momentum observer now requires actual capture timestamps and verified source hashes; it remains a legacy observer, not a registered MFT-181 producer.
- **Verification:** 167 focused tests passed. The full Python run had 1,142 passes, one unrelated dashboard footer failure, and five sandbox loopback failures; the affected HTTP-client tests passed when rerun outside the sandbox. See `docs/mft_readiness/evidence/mft-182-2026-09-30.md` for detailed scope and limits.
- **Next:** validate and approve a real producer/protocol per cell, collect forward observations, complete the five basket replays, resolve the broker-ack gate, and obtain the named MFT-022 pack approval. No configuration or execution control was changed.

## 127 · a2mom fragility (MFT-197): the end-date swing is mostly fold placement; the approved relative stop would have ended the pilot in 2021

*2026-10-01 · Study · A2 Momentum · status: Current*

Pre-registered (`a8d3f9144`) before any run, on the Head of Trading's instruction in session chat after an external review of the research process. Record: `docs/mft_readiness/evidence/mft-197-2026-10-01.md`; outputs `intelligence/agents/reports/a2mom_fragility_20261001/`. Sensitivity only: no ranking, gate or rule changed.
- **End dates (10, pre-declared):** walk-forward P ranges **0.69 – 0.96** (≥ 0.90 at 5 of 10); the pinned 2026-09-04 reading (0.9334, reproduced) is in the upper half.
- **Why it swings:** moving the end date moves the walk-forward fold edges, which cut months into stub observations. The 09-04 → 09-16 drop (0.93 → 0.77) is mostly four re-cut periods and two vanished stubs; the 12 new sessions moved the final period by −72 bps. **Post-hoc (not pre-registered):** scored without folds, P rises smoothly 0.87 → 0.97 and 09-04 → 09-16 reads 0.968 → 0.971. Proposed as gate defect #18 only (it would raise a2mom's P, so it needs someone else's approval and applies prospectively).
- **Executable path:** the engine's freeze-and-acknowledge costs nothing (4 locks out of sample, 8 on the full history, with the peak re-based at acknowledgement; the pack's "7" overstates). Exiting on a lock instead gives up 5.5 %/yr of excess out of sample.
- **The approved −12.5% relative stop would have terminated the pilot on 2021-02-23** (live book from the first signal: worst −15.9% on 2021-03-18, 21 sessions below the stop), just before the stretch that produced the out-of-sample result. Gate 12 passed because it sees only the OOS window (from 2021-01-18). A recalibration would be a new rule with fresh evidence, not a tune.

## 128 · Research debate (MFT-198): a2mom's P is set by two offsetting measurement defects; power, not costs, is the wall

*2026-10-01 · Study · Gates / A2 Momentum · status: Current*

On the Head of Trading's instruction in session chat: four agents (data integrity, signal design, execution, research process) ran two rounds of read-only checks. Record: `docs/mft_readiness/evidence/mft-198-2026-10-01.md`; scripts: `intelligence/agents/reports/research_debate_20261001/`. **Post hoc: no ranking, gate, panel or document changed**, and a2mom still reads P 0.9334 / stressed 0.9108 / `PILOT_ELIGIBLE`.
- **Warmup defect, biases P down.** 12-1 warmup is formation + 5 sessions and fold edges ignore month-ends, so the book sits in cash after some fold starts while the benchmark is charged. Fixed with a whole-grid re-score: a2mom 0.9373 → 0.9527. It drives most of MFT-197's end-date swing (09-16: 0.7656 as scored, 0.9712 continuous). The same slack is in the beta-hedged, residual and delivery studies.
- **`EQ`-only panel, biases P up.** Names moved to `BE` book 0%. 73 held name-periods are affected; the excess is overstated by about 0.45%/yr; P about −0.02. The exits were executable.
- **Both fixed:** P ≈ 0.934, stressed ≈ 0.911 at 09-04, reproduced by three agents. Band 0.90–0.94, and 0.87–0.92 stressed, at Flattrade rates; about 0.018 lower at Upstox rates. Nothing finer than ±0.03 can be claimed.
- **Also found:** ETF unit splits unadjusted (69 false crashes); demergers and rights issues unadjusted (net about 0 on a2mom); ETF/MF units in the "equity" liquid-500 (14.8% of the 2026 book; −1 bp a period if excluded); `universe_fingerprint` hashes columns, not membership; A8 long-only benchmark 32.5%/yr against 14.0% on the PIT panel.
- **Not the problem:** slippage. The replay L5 median is 2.34 bps per leg, and P crosses 0.90 only at about 13–22 bps/side.
- **Power:** IR 1.1 passes 0.95 at 34–38%, and today's forward rule at 41% (30 decisions). A group-sequential design gives 67% at a 2.6% false-pass rate (proposal MFT-203).
- **New cells:** R1 ETF momentum, E1 results reaction, 52-week high and the NIFTY iron condor are all cousins of existing pools, under 20% power once honestly pooled. None recommended.
- **Kill criterion, stated before any fix:** after one approved whole-pool re-score with every fix (MFT-202), a stressed P below 0.90 at the executing broker's rates, or below 0.87 at most end dates, ends the a2mom pilot route.
- **Decision (Head of Trading, session chat):** keep ETF/MF units in a2mom's universe and declare the metals exposure as one position (MFT-210). Follow-ups: MFT-199–210.

## 129 · MFT-199–204 approved: one measurement package, a group-sequential forward rule, pool membership in code

*2026-10-01 · Decision · Gates · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-10-01.** Record: `docs/mft_readiness/evidence/mft-199-204-approval-2026-10-01.md`; proposal text in `docs/gate_proposal.md` (the three sections dated 2026-10-01).
- **Measurement package (MFT-199–202), applied together and once:** all tradable series in the PIT panel; demerger, rights and ETF-split factors; warmup ≥ formation + skip + one rebalance with folds starting on rebalance dates; a walk-forward = continuous invariant test; one whole-pool re-score at the 10 MFT-197 end dates; a frozen-holdout amendment.
- **Kill criterion, fixed before the re-score:** a2mom stressed P < 0.90 at the executing broker's rates at the pinned end date, or < 0.87 at most end dates, ends the pilot route. No re-scoring afterwards.
- **MFT-203:** futility at 12/24/36 decisions (t < −1.0/0/0.5); efficacy at 36 (t ≥ 2.7) or 60 (t ≥ 2.0), for slow books.
- **MFT-204:** a new cell shares a pool at signal rank correlation ≥ 0.5, or with the same input and transform; the trial count becomes an effective count. A2b and A2h join A2.
- No risk limit, DQ threshold or registration changes. MFT-022 and MFT-102 stand.

## 130 · MFT-199: the PIT panel can load BE/BZ; the default panel is unchanged; BE exposes 14 hidden demerger crashes

*2026-10-01 · Data & infrastructure · Data lake · status: Current*

Record: `docs/mft_readiness/evidence/mft-199-2026-10-01.md`. Code only; the live panel is unchanged. A default rebuild is byte-identical, so the holdout gets a hash-only amendment (0 decisions).
- `pit_panel --series EQ,BE,BZ` (prefers EQ on a double print) prices 66 of a2mom's 73 previously unpriced held periods. Lake validation is unchanged. 50 entities now chain their pre-split ISIN through a BE period.
- Inside the liquid-500 it adds 14 extreme days. **Every one is a demerger or scheme-of-arrangement ex-date** on which NSE moved the parent to BE (RAYMOND 2025-05-14, QUESS, NIITLTD, THOMASCOOK…). The EQ-only panel hid them behind a gap. So the all-series panel is promoted only with MFT-200's demerger factors, inside the MFT-202 package's single re-score.

## 131 · MFT-200: demerger, arrangement and rights factors (gated); 14 abbreviated splits never adjusted (MFT-211)

*2026-10-01 · Data & infrastructure · Data lake · status: Current*

Record: `docs/mft_readiness/evidence/mft-200-2026-10-01.md`. Code only, all off by default. A default build is byte-identical; holdout hash-only amendment.
- **`--implied-actions`:** the factor is the ex-date close over the last close before it. Demergers and arrangements are adjusted at or below 0.90 (the 0.1% tail of liquid overnight gaps). Rights are clipped to their theoretical ex-rights range. The ex-date open was rejected: NSE's special pre-open misprices it (demerger median |close/open| 4.9% against 1.2% on ordinary days).
- **Effect:** liquid-500 extreme days 21 → 12 with MFT-199 + 200, and → 8 with MFT-211. The remainder is 6 ETF splits (MFT-201) plus real events. Upstox does not adjust demergers or rights, so lake validation reports the adjusted ex-dates (4 → 7 names).
- **MFT-211 (new defect):** 14 "Fv Splt Frm Rs 10 To Rs 2" splits from 2016–19 are unparsed, so the live panel carries false −50% to −90% days, including JSWSTEEL 2017-01-04 (−90%) and three other liquid-500 names. The fix is gated (`--abbreviated-splits`) and needs Head of Trading approval to join the MFT-202 rebuild.

## 132 · MFT-201: 33 ETF unit splits read from price and volume (gated); the package panel leaves 3 real liquid-500 extremes

*2026-10-01 · Data & infrastructure · Data lake · status: Current*

Record: `docs/mft_readiness/evidence/mft-201-2026-10-01.md`. Code only, off by default (`--etf-splits`); a default build is byte-identical; holdout hash-only amendment.
- **Detection:** an INF ISIN whose close falls to ≤ 0.6 of the last close while units at least double. **Factor:** the close ratio (AMC ratios are not always round).
- **Result:** 33 of 34 raw INF jumps are splits. EBANK 2020-03-27 (−41%, 0.27× volume) is a real crash and is left alone. The floor is 0.005 for 1:100 gold-ETF splits.
- **The full package build** (MFT-199 + 200 + 201 + 211) cuts liquid-500 extreme days from 21 to 3, all real: Infibeam 2018, YESBANK 2020, and AURUM's special dividend.
- **MFT-202 must also change the nightly refresh to pass the package flags**, or it will rebuild the old panel.

## 133 · MFT-211 approved: the 14 abbreviated face-value splits join the MFT-202 package rebuild

*2026-10-01 · Decision · Data lake · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-10-01.** Record: addendum to `docs/mft_readiness/evidence/mft-199-204-approval-2026-10-01.md`. `pit_panel --abbreviated-splits` (log 131) is applied in the single MFT-202 rebuild and re-score with MFT-199–201, under the same kill criterion. The package panel build is `pit_panel --series EQ,BE,BZ --implied-actions --abbreviated-splits --etf-splits`.

## 134 · MFT-204: pools key on the strategy folder; signal families declared and unique; effective trial count; A2b → A2, A3b → A3

*2026-10-01 · Gate change · Gates · status: Current*

Approved within MFT-199–204 (log 129). Record: `docs/mft_readiness/evidence/mft-204-2026-10-01.md`.
- **Pools key on the folder.** Each folder declares a `signal` input and transform, and a test fails on duplicates. A2b joins A2 (approved). A3b joins A3: it is the same gap-fade signal.
- **Registration:** signal rank correlation ≥ 0.5 means a shared pool.
- **The benchmark counts effective trials**, N / (1 + (N − 1)ρ̄), from the trials' own series. Studies now emit `periods`; until a pool's trials all carry them, the raw N stands.
- **Effect:** 0 of 121 verdicts or failed gates move. 55 P values move in the merged pools; a2mom goes 0.9334 → 0.9351 (A2 pool 17 → 29 trials).

## 135 · MFT-202 re-score: a2mom P 0.8723 (stressed at Upstox 0.8194); the kill criterion fires and the pilot route ends; effective trials suspended

*2026-10-01 · Study · A2 Momentum · status: Current*

Record: `docs/mft_readiness/evidence/mft-202-2026-10-01.md`; protocol fixed before any run, `mft-202-rescore-protocol-2026-10-01.md`.
- **What the re-score includes:** the package panel (MFT-199/200/201/211), aligned folds and longer warmups, and the A2 pool keyed on its folder (A2b joins: 29 trials). 29 documents at 2026-09-04.
- **a2mom:** Sharpe per observation 0.3296 (n 68). SR0 rises 0.1445 → 0.1925, from A2b's dispersion. **P 0.8723**, stressed 0.8415 at Flattrade rates, **0.8194 at Upstox rates**. MORE_RESEARCH 11/12, pilot NOT_ELIGIBLE.
- **Ten end dates:** stressed P at Upstox runs 0.577–0.833, so **10 of 10 are below 0.87**. The MFT-197 swing is gone (09-04 0.872, 09-16 0.883).
- **Kill criterion (fixed in advance): fires on both conditions. The a2mom pilot route (MFT-153) ends.** No further re-scoring. The forward holdout continues (MFT-181).
- **Effective trials (MFT-204), suspended by the Head of Trading, in session chat 2026-10-01.**
  - 18 of 29 documents lacked dated series (an implementation gap found after the result), so raw N applied.
  - The approved formula would have given N_eff ≈ 1.6 and P ≈ 0.99, nearly removing the deflation.
  - Re-review: MFT-213.

## 136 · MFT-213: the effective-trial count is retired; the raw count stays (simulation)

*2026-10-01 · Gate change · Gates · status: Current*

Record: `docs/mft_readiness/evidence/mft-213-2026-10-01.md`; simulation `intelligence/agents/reports/mft213_effective_trials_20261001/`. **Approved by the Head of Trading (Deepak Chauhan), in session chat 2026-10-01.**
- **The test:** null pools (true Sharpe 0, n 70, 12 or 29 trials, ρ 0–0.9, equicorrelated or A2-shaped clusters), scored with the ranker's own arithmetic.
- **Kish N/(1+(N−1)ρ̄) is anti-conservative:** it passes the 0.95 gate up to **24%** of the time.
- **Raw N never exceeds 5%:** the benchmark already scales with the trials' Sharpe dispersion, which shrinks when trials correlate.
- **Retired:** `effective_trials` and its ranker path. Dated `periods` stay; the default rebalance series is now dated too.
- No published reading changes.
- Side finding: with independent trials the gate is far stricter than nominal (0.05–0.2%), consistent with MFT-193's power result.

## 137 · MFT-203: group-sequential forward looks for slow books, implemented after a block-bootstrap check

*2026-10-01 · Gate change · Gates · status: Current*

Record: `docs/mft_readiness/evidence/mft-203-2026-10-01.md`; bootstrap `intelligence/agents/reports/mft203_sequential_20261001/`. **Approved by the Head of Trading (Deepak Chauhan), in session chat 2026-10-01** (MFT-199–204, item 3).
- **Adoption check:** a block bootstrap of a2mom's own per-rebalance excess (blocks 1, 6, 12). False pass at IR 0 is 1.9–2.3% (single test 2.0–2.6%); pass at IR 1.1 is 67–68% (single test ~40%).
- **Rule:** monthly-or-slower books are judged at 12/24/36/60 decisions: futility below t −1.0/0/0.5; efficacy t ≥ 2.7 at 36 or ≥ 2.0 at 60; 60 without efficacy fails. BH across forward strategies is unchanged. No efficacy before 6 months.
- Faster books keep MFT-181's single test. No cell is registered, so no judgement moves.

## 138 · MFT-208: the universe fingerprint hashes names priced in the window, not every panel column

*2026-10-04 · Approval · Research infrastructure · status: Current*

Record: `docs/mft_readiness/evidence/mft-208-2026-10-04.md`. **Hash-only holdout amendment approved by the Head of Trading (Deepak Chauhan), in session chat 2026-10-04.**
- **Defect:** `universe_fingerprint(closes.columns)` counted names with no price before the end date. On today's panel it reads `88ec86c870f3` at both 2026-09-04 (30 unpriced columns) and 2026-09-16 (21), so it could not tell two windows apart.
- **Fix:** `overnight_study.priced_universe_fingerprint` hashes only the names priced in the window (`5d8fdce4daf1` and `2bcaed06fb09` respectively). Eight study modules record it as `universe_fingerprint` and keep the old value as `panel_columns_fingerprint`. `candidate_paper_scope` uses the same helper.
- **Holdout:** `momentum_study.py` re-pinned (`db3a77c4…` → `28b3f1e7…`) at 0 decisions. The observer never reads the fingerprint, and no signal, selection, cost or gate code changed.
- **Compare rule:** results are comparable only when both documents carry `panel_columns_fingerprint` and their `universe_fingerprint` values match. Older documents are on the old basis.
- No published reading changes.

## 139 · P1: A12 and M1 re-run after the hedge-sign fix (both still REJECT; log 43's mechanism superseded)

*2026-10-05 · Study · A11 Straddles · status: Current*

**Approved by the Head of Trading (Deepak Chauhan), in session chat 2026-10-05** (proposal P1 from a four-agent audit of the derivative studies). A measurement: no candidate document, for the reason in log 109.

**Four defects in `intraday_straddle_study.py`, which M1 shares:**
- **The delta hedge had the wrong sign.** It held `-straddle_delta`, and `straddle_delta` is the LONG straddle's delta (`black_scholes.py`), so it doubled the short straddle's exposure instead of cancelling it. Corr(leg, hedge) was +0.62, and the "hedged" gross sd (41.3) exceeded the unhedged leg's (29.3). Corrected, the correlation is −0.63 and the gross sd is 15.2 against 19.1.
- Expiry was midnight, so expiry-day sessions were never hedged. It is now 15:30, as in `day_night_straddle_study.py`.
- There was no ATM distance cap; a third of sessions sold strikes 25 to ~1,100 points from spot. The cap is now 25 points (H1's `MAX_ATM_DISTANCE`). **This drops 157 of 472 sessions** for the reason recorded in log 109: the lake's strike band is centred five sessions before expiry.
- Futures sell orders were costed with no STT. Each order now carries its own side.

**Corrected results** (costs at the current Flattrade rates, 102.7 bps of premium a side; before = the original code run today):

| | A12 before | A12 after | M1 before | M1 after |
|---|---|---|---|---|
| sessions | 472 | 315 | 473 | 319 |
| gross bps (t) | +4.63 (2.43) | **+3.20 (3.74)** | −0.91 (−0.87) | **+0.50 (0.94)** |
| cost | 4.84 | 6.30 | 4.00 | 4.59 |
| **net (t)** | −0.21 (−0.11) | **−3.10 (−3.46)** | −4.91 (−4.52) | **−4.09 (−7.00)** |
| net at the tick floor (3.5 bps) | +2.01 | **−1.23** | −2.62 | **−2.08** |

- **Both cells REJECT, now more decisively.** A12 is net negative at every spread in the sweep, including the tick floor. The cost rises because hedging expiry days and charging sell STT cost more than nil brokerage saves.
- **The short-straddle premium is real inside the session** (A12 gross t 3.74), but it is not stable. Halves +4.88 (t 4.19) and +1.54 (t 1.23). The worst session is −88.2 bps, and 12 sessions are below −30 bps (₹15k on ₹5M).
- **Superseded:** log 43's "~1 bps an hour intraday, ~18 bps given back overnight" came from the broken hedge. A12 and A11b reading the same +4.6 was a coincidence. H1 and M1 were motivated by that residual; their measurements stand, but the motivation does not.
- A11b (`straddle_study.py`) and H1/H2 (`day_night_straddle_study.py`) hold the hedge sign correctly and are unaffected.
- Not done: the window sensitivity table in log 43 was not re-run (a post-hoc slice); P2 (a hedge-variance test), P3 (lot-quantised hedges) and P4 (option-book hurdle policy) are proposals awaiting approval.


## 140 · MFT-221: P2 hedge-variance test, P3 lot-quantised hedges, P4 margined-book gate rules (approved)

*2026-10-05 · Gate change · Gates · status: Current*

Record: `docs/mft_readiness/evidence/mft-221-2026-10-05.md`. **Approved by the Head of Trading (Deepak Chauhan), in session chat 2026-10-05.** P4's choices were his, from written options.
- **P2:** `tests/unit/test_straddle_hedges.py`. On synthetic GBM paths a correct hedge must cut variance by half, for A12/M1 and A11b. Both tests fail with the sign reversed.
- **P3:** whole lots inside the declared book, hedged in whole lots (`black_scholes.whole_lots`, `lot_quantised_delta`).
  - **A12** (₹5M, ~2 lots): median rehedges 18 → 1. Net −3.10 → **−1.86** (t −1.89), and 0.00 at the tick floor. Still REJECT.
  - **M1:** net −4.09 → −3.17. Still REJECT.
  - **A11b** at its declared ₹50M: every cell within 0.2 bps of before, all net negative.
- **P4 (risk posture):** applies to short-option and futures books that declare a `margined_book` block.
  - (a) The hurdle is `max(10 bps, 6.5%/yr × hold × margin/notional)`, used by gate 1 and the cost stress.
  - (b) position_granularity counts lots against margin, but only if the drawdown is declared on margin capital at that leverage and the sample spans the 2020 crash. Otherwise the notional rule stands.
  - No committed document carries the block, so no verdict moves.

## 141 · MFT-222: monthly hedged NIFTY straddle not registered; the 22 prior straddle cells put power below the floor

*2026-10-05 · Decision · A11 Straddles · status: Current*

Record: `docs/mft_readiness/evidence/mft-222-2026-10-05.md`. **The Head of Trading (Deepak Chauhan) approved registration in session chat, and left the pool question to the session.**
- **Pool question (MFT-204):** a new folder would read SR0 = 0, but 22 short-straddle cells were already measured without documents: A11 ×9, A11b ×9, A12, M1, H1 and H2.
- **Measured** (`intelligence/agents/reports/mft222_straddle_family_sr0_20261005/`):
  - SR0 is **0.1645** with all 22 counted, and **0.1202** with A11/A11b only.
  - Power at n 48 and IR 0.65 is **6.2% / 11.0%**, against 35.2% with nothing counted.
  - At IR 1.0 it is 19.9% / 29.7%.
- **Not registered (MFT-193):** with the family counted, it passes the 20% floor only if its true IR is about 1.0 or higher, against about 0.65 in the screen. No folder, approval line or document was created.

## 142 · MFT-223: option order-book recorder built (raw frames + ClickHouse); live verification waits on a token refresh

*2026-10-05 · Data & infrastructure · Options · status: Current*

Record: `docs/mft_readiness/evidence/mft-223-2026-10-05.md`. **The Head of Trading (Deepak Chauhan) approved the design point by point in session chat.**
- **Why:** every option result on this desk used an assumed spread (102.7 bps of premium a side). This measures it.
- **What:**
  - `quote_recorder.py` streams Upstox V3 for about 400 keys: NIFTY weekly and monthly, BANKNIFTY monthly, the top-30 stocks' options and the underlyings. 50 keys get 30 levels (`full_d30`), the rest 5.
  - Raw zstd frames are the permanent truth; ClickHouse 25.8 LTS (`void_md`, loopback) can be rebuilt from them.
  - Corrections are an overlay table.
- **Runs:** weekdays 09:14 by `void-quote-recorder.timer`. It needs that morning's token.
- **Verified:** offline demo, tests, a live `plan`, and ClickHouse SQL on synthetic books.
- **Not yet verified:** real frames. The live smoke test was blocked by an expired token (401) after a Cloudflare 1010 fix.
- Not evidence for any study until a day has recorded and been checked.

## 143 · MFT-223: recorder verified live; first spread glimpse (90 seconds, not evidence)

*2026-10-05 · Measurement · Options · status: Current*

Record: `docs/mft_readiness/evidence/mft-223-2026-10-05.md` § Live verification.
- **The 90-second live run, into scratch storage, passed every check:**
  - 400/400 keys ticked;
  - the 50 `full_d30` keys carried 30 levels (Upstox Plus confirmed);
  - median latency 48 ms;
  - 0 reconnects;
  - the database rebuilt from raw frames is identical to the live ingest.
- **Storage is about 2.7 GB a session**, so `/data` is needed within about 6–8 sessions.
- **First glimpse** of the median ATM half-spread, bps of premium:
  - NIFTY weekly 12.9, NIFTY monthly 14.6, BANKNIFTY monthly 16.0, stocks 43.6;
  - every option study so far assumed 102.7.
- **Not evidence:** 90 seconds at midday on one day. No study is re-costed until whole sessions over weeks are measured and checked.

## 144 · MFT-223: moneyness is computed live per tick; the 30-level depth follows ATM

*2026-10-05 · Data & infrastructure · Options · status: Current*

Record: `docs/mft_readiness/evidence/mft-223-2026-10-05.md` § Live moneyness. **Head of Trading's choices, in session chat.**
- **Fixed:**
  - ATM was a label stamped at subscription;
  - `spreads` pooled calls and puts at one strike (a 0.80-delta call with a −0.16-delta put).
- **Now:**
  - the view `book_moneyness` matches each tick to its underlying's price at that moment and derives signed strike steps and an Upstox-delta bucket;
  - `spreads` reports delta-first, with calls and puts separate;
  - each index chain's 30-level window moves to the live ATM (more than 2 strikes, at most once per 15 min), within the 50-key Plus budget.
- **Verified:** a test where spot moves through the strike, plus 60 seconds live.

## 145 · MFT-226: a2mom holdout re-pins `pit_panel.py` (hash-only); MFT-211's 14 splits were inert in the pinned code

*2026-10-05 · Approval · A2 Momentum · status: Current*

Record: `docs/mft_readiness/evidence/mft-226-2026-10-05.md`. **Hash-only holdout amendment approved by the Head of Trading (Deepak Chauhan), in session chat 2026-10-05.**
- **Broken:** commit `6e01d3fb7` (2026-10-04) changed `pit_panel.py` without an amendment, so the 20:45 refresh would have failed closed.
- **The change:** `abbreviated_splits()` now also re-reads `split` rows that have no factor.
  - The pinned code matched **0** of 25,986 action rows; the new code matches **exactly the 14** MFT-211 approved (log 133).
  - So MFT-211 was a no-op in the pinned code until this change.
- **Measured** (both versions rebuilt in full):
  - the production panel the holdout reads equals the **new** code to the cell (0 of 2,799 × 3,630 differ);
  - it differs from the pinned code in exactly the 14 entities (4,637 cells);
  - panel sha256 `a773190c…` is unchanged, and 0 decisions are recorded.
- **Not reverted:** a revert would have dropped approved adjustments from the next nightly rebuild.
- **Verified:** `test_frozen_holdout_sources` passes, and an observer dry-run into a scratch folder passed its source checks on the same panel.

## 146 · MFT-227: NSE closing auction live since 2026-08-03; the historical DQ gate reports it, CLAUDE.md corrected

*2026-10-05 · Measurement · Data lake · status: Current*

Record: `docs/mft_readiness/evidence/mft-227-2026-10-05.md`.
- **What changed at NSE.** From 2026-08-03, cash stocks with derivatives close by auction (SEBI HO/47/11/11(3)2025-MRD-POD2/I/2765/2026):
  - continuous trading stops at 15:15;
  - orders are taken 15:20–15:30, within ±3% of the 15:00–15:15 VWAP;
  - matching runs 15:30–15:35.
  Other stocks keep the 30-minute VWAP close.
- **In the lake.** Names with zero volume across 15:15–15:27 went from 4 to 212 of 879 on 2026-08-03. Those bars are forward-filled, not tradable prices.
- **What the DQ gate does now.** It reports the flat window as `metrics.closing_auction`. It does not fail on it, so no classification or threshold moved.
- **Docs.** "Cash still ends 15:29" was wrong for these names and is corrected in CLAUDE.md and the runbook.
- **Engine.** The 15:20 flatten and 15:25 square-off fall inside the auction phases. This is latent and tracked as MFT-228 (CORE-AUTH).

## 147 · MFT-229 data scoping: ETF discount-to-NAV is obtainable point-in-time from 2015 and registrable on power; no effect size seen

*2026-10-05 · Measurement · Data lake · status: Current*

Data only; no study, document or registration. Record: `docs/mft_readiness/evidence/mft-229-2026-10-05.md`; probe `intelligence/agents/reports/mft229_etf_nav_20261005/etf_join.py`.
- **NAV history.** AMFI publishes daily NAV history free, with the ISIN in force on each date, so it is point-in-time.
- **Join to prices.** It joins to the raw NSE bhavcopy by ISIN: 344 of 350 listed units on 2026-09-30, and 23 of 40 on 2015-06-01. The bhavcopy has no ISIN before 2015.
- **Rules a study must follow:**
  - trade one session after the NAV date (NAV is published after the close);
  - separate gold, silver and international ETFs, whose NAVs are struck on non-synchronous prices.
- **Power** (one-trial pool, 5-year out-of-sample span): 29% / 54% / 83% at IR 0.5 / 0.8 / 1.2, above the 20% floor.
  - Power depends on the length of the span, not the number of observations. This corrects a same-day claim in session that it would.
- **Next.** One declared cell needs a Head of Trading registration approval before any bulk NAV backfill.

## 148 · A20 ETF discount to NAV registered (MFT-230): one declared cell and its prediction, before any NAV history is backfilled

*2026-10-05 · Decision · Research tooling · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-10-05** ("Approved, register the ETF discount cell"), after MFT-229 (log 147). Strategy folder `research/strategies/a20_etf_discount/`. Study `research/data/research/etf_discount_study.py`. Backfill `research/data/research/amfi_nav_backfill.py`.

**Power (MFT-193).** One declared cell, so the pool benchmark is 0. Shape: n 1,750 daily at 250 per year, about 7 out-of-sample years.

| True IR | P(pass) at 0.95 | P(pass) at the 0.90 floor |
|---|---|---|
| 0.5 | 37.3% | 51.6% |
| 0.8 | 68.1% | 79.8% |
| 1.2 | 93.7% | 97.1% |

This is above the 20% floor.

**The cell, `a20etf_navdisc_quintile_daily_longonly`, and nothing else:**
- **Universe on day t−1:** NSE-listed domestic equity ETF units.
  - The AMFI category or name says ETF, BeES or Exchange Traded.
  - Category and name match none of the declared `EXCLUDE` pattern (gold, silver, foreign, debt, liquid).
  - NAV and raw bhavcopy close are both present.
  - |close/NAV − 1| ≤ 10%; a larger gap is a unit mismatch, not a price.
  - Median traded value over 21 sessions ≥ ₹1 crore.
- **Score at t:** NAV(t−1) / close(t−1) − 1. It is lagged a day because AMFI publishes NAV(t) the evening of t.
- **Direction declared:** a deeper discount gives a higher next-session return than the equal-weighted ETF universe.
- **Book:**
  - top quintile, equal weight, long only, rebuilt every session; flat when fewer than 10 units are eligible;
  - ₹5M, ETF delivery costs (MFT-183) at Flattrade rates + DP, 2 bps slippage;
  - purged walk-forward with 5 folds and embargo 5;
  - scored on net out-of-sample selection excess over the equal-weighted universe (gate defect #17), with the MFT-170 daily path.

**Prediction, on record before the run:**
1. Eligible units grow from about 10–20 in 2016 to 80–150 by 2026. The book is flat for part of 2015–17.
2. Gross selection excess is positive, with `universe_benchmark` t ≥ 2.0 (55%).
3. Daily churn is the risk. Net selection excess is −4 to +6 %/yr (central +1), deflated P 0.2 to 0.9, and **`deflated_sharpe` fails (60%)**.
4. REJECT or MORE_RESEARCH is most likely. A pass would still need the MFT-181 forward screen and a separate approval.

## 149 · Research-gate audit (2026-10-06); the forward-ledger route built (MFT-232, 233, 235); delivery shadow books sized on equity

*2026-10-06 · Decision · Research tooling · status: Current*

**Audit.** A multi-agent read-only audit of every gate, the cost model and the ranker plumbing, requested by the Head of Trading, with a skeptic pass over each claim.
- **Correct:** the deflated-Sharpe maths (Bailey & López de Prado 2012/2014) and the statutory rates against NSE/Flattrade primary sources.
- **Confirmed measurement defects, filed for approval as MFT-234:**
  - a2mom's book is constant-notional while its benchmark is buy-and-hold. This understates out-of-sample excess by about 6.9 bps a period; corrected P is 0.892 and stressed 0.858, so **the MFT-202 kill stands**;
  - hedged and futures books are judged by the intraday worst-session limit;
  - signal half-life passes by construction for A8/A15;
  - plus the debatable rules (walk-forward ratio, era-split confirmations, mixed-basis pools).
- Nothing in MFT-234 is applied.

**MFT-232 (commit 98550c2ed), reporting only:**
- the blocked report and alert name each manifest cell's own data-quality reason;
- holdout freshness fails closed;
- a test pins the newest-document choice;
- the C++ backtester's cost overrides default to canonical rates.

**MFT-233, the MFT-181 route end to end.** No cell could reach `PAPER_TRADE`: no protocol, no producer, no installed timer.
- `forward_producer.py` captures the marks and the month-end decision from the frozen rule. Its 2026-09-30 a2mom decision equals the legacy observer's exactly (106 names, zero weight difference).
- The calendar is NSE's announced holidays, independent of the price data.
- Prices are split-continuous (PIT-adjusted close over its first forward close), so a split moves nothing. A corrected history stops the name.
- `sign_forward_protocol.py` is run by the Head of Trading only.
- The unit runs the producer, then the assessment, after the panel refresh.

**Decision, Head of Trading (Deepak Chauhan), in session chat 2026-10-06:**
1. **Delivery shadow books may be sized on equity** (`equity_target_weights`, frozen `cash_reserve_fraction`). Under fixed-capital targets, any loss larger than the cash reserve made the next rebalance fail on "negative cash" and blocked the ledger before the 25% drawdown stop could act. Per-decision returns are measured on the equity at entry. Fixed-capital sizing remains available.
2. **a2mom is drafted as a forward-only cell**: `promotion_evidence_pack/evidence/a2mom_mft181_protocol_draft_20261006.json`, screen document 2026-10-01, registration power 38% at the 0.90 floor. It is unsigned: no forward_start, no capture, no timer.

**MFT-235 (urgent): the bhavcopy backfill treated any archive 404 as a permanent holiday.**
- `20260929.none` was written at 13:03 during that session, and `20261001.none` at 00:44 before it opened. Both sessions are missing from the PIT panel.
- A 404 now marks a holiday only when NSE announced one, or when the day is at least 7 days old and outside the announced horizon.
- The two markers were moved to `runtime/mft235_premature_holiday_markers/`; the nightly refresh refetches the sessions.

Records: `docs/mft_readiness/evidence/mft-232-2026-10-06.md`, `mft-233-2026-10-06.md`, `mft-235-2026-10-06.md`.

## 150 · MFT-234 item 2: the drawdown gate takes delivery from the cost class, before A20 runs

*2026-10-06 · Gate change · Gates · status: Current*

**Approved by the Head of Trading (Deepak Chauhan) in session chat, 2026-10-06** ("Gate reads cost class"), before any A20 document exists.

**The defect.** The emitter labelled an ETF delivery book `intraday`, so its drawdown gate allowed a worst session of only −0.3% (₹15,000 on ₹5M) instead of −7%.

**The change.** `risk_cost_gates.py` now judges a book as delivery when its cost classes are all equity or ETF delivery. Books with derivative legs keep their label.

**Effect.** Re-scoring all 121 cells changes nothing; the change binds from A20's run.

`bar_backtester.py` is untouched, because the a2mom forward protocol pins it. Record: `docs/mft_readiness/evidence/mft-234-item2-2026-10-06.md`.

## 151 · A20 ETF discount to NAV: REJECT 6/12; the discount closes gross (t 2.82) but daily churn and ₹28k capacity per leg kill it

*2026-10-06 · Study · Research tooling · status: Current*

Record: `docs/mft_readiness/evidence/mft-230-2026-10-06.md`. The one cell registered in log 148, run once with the default `--end-date 2026-09-16`.

- **Data:** AMFI NAV for 2,796 of 2,800 days. The 4 missing dates are probably Muhurat sessions, for which AMFI publishes no NAV. At least 10 units are eligible only from 2020-03-24; 115 units are ever eligible.
- **Result:**

  | Measure | Reading |
  |---|---|
  | Gross selection excess | +9.33 %/yr, t 2.82 |
  | Eras | t 2.19 / 2.06 |
  | OOS **net** excess per observation | **−0.0155** (n 1,292) |
  | Deflated P | **0.2884** |
  | Net edge | 8.98 bps |
  | Capacity | **₹27,679 per leg** (3 legs) |
  | Worst 12-month excess | −14.6% |
  | Edge at 10 bps per side | −7.06 bps |

- **Verdict: REJECT 6/12.** Failed gates: net_edge, deflated_sharpe, signal_half_life, capacity, drawdown, cost_stress.
  - The gates were read in a scratch run that bypassed only data-quality eligibility, because platform data quality is `PARTIAL`.
- **Against the prediction:** items 2–4 held (gross t ≥ 2, deflated_sharpe fails, REJECT). Item 1 missed: the universe is too thin before 2020, not 2015–17.
- **Reading:** the inefficiency is real gross, but it lives in thin units, the same wall as A2c/A8b/A15b. No variant is to be run. A20 is closed.

## 152 · NSE/BSE closing-auction gap: real ex post, not tradable on what Upstox shows; cash-and-carry re-costed and still closed (exploratory)

*2026-10-06 · Measurement · Cross-exchange (A15 idea) / A10 · status: Current*

Exploratory scoping, no strategy registered, no document emitted. Data and scripts: `research/data/lake/reference/bse_minutes/` (NSE + BSE 1-minute candles, 211 stock-futures names, 2026-08-03 → 2026-10-05, deliberately outside the default lake root) and `research/data/lake/reference/cas_auction_feed/` (code, the live auction recording, `summary_2026-10-06.csv`).

- **Cost correction.** A same-day buy on one exchange and sell on the other nets under clearing interoperability and pays **intraday rates: 3.55 bps** round trip at ₹10L (Flattrade), not the delivery stack. Millisecond NSE/BSE arbitrage stays out (research_status #23): gaps are under 1 bps, and colocated desks take them.
- **A10 cash-and-carry re-costed at Flattrade rates.** Round trip 28.1 bps (unwinding both legs) or 27.7 bps (physical settlement). At 5 / 6.5 / 7.5 %/yr implied carry it nets 1.6–4.2 %/yr, below gate 1's 6.5 %/yr hurdle. It stays closed: it's a financing trade.
- **Closing-auction gap, ex post (43 sessions, 2026-08-03 → 10-01).** The prediction was written before the pull (sha256 `1be10127…`) and **failed on every item**:

  | Measure | Predicted | Actual |
  |---|---|---|
  | Median \|BSE − NSE\| auction gap | ≤ 1 tick | **16.2 bps** (tick 0.45 bps) |
  | Name-days > 5 bps | < 10% | **80.6%** |
  | Tradable value (BSE auction) | < ₹1L | ₹2.9L median |
  | Ex-post ceiling | < ₹5k/session | ₹3.3L median at 100% of the BSE auction |

  Mechanism: corr(gap, −NSE auction move) is 0.64. NSE's auction moves a median 23 bps from the 15:14 price, and the thin, separate BSE auction doesn't follow. The top 3 sessions carry 43% of the ceiling.
  - Continuous-session minute gaps lasting into the next minute: 4.3% of name-minutes (3.8% with a 2-tick floor, a post-hoc check), netting a median 3.6 bps. These are last-trade prints, so it reads as spread and stale prints. Closed.
- **Live recording, 2026-10-06** (15:00 → 15:23:19; power was lost before the freeze):
  - Upstox streams **no indicative auction price**: the last-traded price stays frozen during order entry.
  - Total buy/sell quantities move, and the 5-level book is the crossed auction book (orders at the band edges, plus market orders).
  - (BSE − NSE) buy/sell imbalance at 15:23 vs the final gap (199 names): corr −0.06, right direction 58% of the time, mean −2.3 bps net. No signal.
- **Verdict:** the gap is real ex post, but on Upstox data it can't be predicted beforehand, and trading it carries short-delivery risk (no BSE auction trade on 5.2% of name-days). Parked. **The 43 sessions are now seen:** any future cell on this effect must be judged on forward data only.

## 153 · MFT-236: SLB borrow constraints; the A2 dollar-neutral short leg is 5% implementable and loses money even in theory

*2026-10-06 · Measurement · A2 Momentum · status: Current*

Record: `docs/mft_readiness/evidence/mft-236-2026-10-06.md`. Module `research/data/research/slb_borrow.py` (commit `6020b95ac`; pinned backtester untouched). Data: NSE SLB bhavcopy, 2,801 of 2,803 sessions 2015-06 → 2026-10. Report: `intelligence/agents/reports/slb_borrow_20261006/`.

- **Rule:** a short decided on day d opens only if, on the previous session's data:
  - the stock is SLB-eligible;
  - borrow was executed in a series covering 31 days;
  - the quantity covers the position;
  - the fee is at most 12%/yr;
  - the short is at most 10% of ADV.

  Otherwise it is rejected and logged. Expiry forces a rollover or an exit. There are no naked shorts. Realistic mode is the official result; theoretical, conservative and optimistic are reported alongside.
- **A2 dollar-neutral 12-1 quintile, ₹5M, 11.3 years** (net %/yr of capital):

  | Leg | Net %/yr |
  |---|---|
  | Long leg | **+10.36** |
  | Short leg, theoretical | **−2.61** |
  | Short leg, realistic | −0.29 |
  | Short leg, conservative | −0.08 |

  Realistic: 93.4% of 9,334 borrow attempts rejected or UNKNOWN; 5.0% of short exposure implemented; average fee 3.77%/yr; 398 forced exits.
- **Reading:** the neutral cell's short leg cannot be held at this desk, and it lost money even unconstrained. All capturable alpha is in the long leg, which supports a2mom's long-only shape. The neutral cell's P 0.9176 is not a deployable figure.
- **Not applied:** making borrow feasibility binding in the ranker would move the A2 pool benchmark (and a2mom's P). It needs that effect computed first and a named approval.

## 154 · MFT-237: a2mom forward holdout's 2026-09-30 decision was made on a panel missing two sessions; amended, and the observer now refuses gappy panels

*2026-10-08 · Approval · A2 Momentum · status: Current*

Record: `docs/mft_readiness/evidence/mft-237-2026-10-08.md`. Approved by Head of Trading (Deepak Chauhan), in session chat: "Approved option A, amend the holdout and add the guard".

- **Defect:** the 2026-09-30 decision (106 names) was recorded on 2026-10-05 from a PIT panel lacking 2026-09-29 and 2026-10-01 (MFT-235's premature holiday markers). Once MFT-235 restored them, the decision recomputes to 107 names (−TATAGOLD, +DIVISLAB, +NYKAA), and the observer failed closed from 2026-10-06 20:49. MFT-235's "holdout unaffected" was wrong.
- **Reproduced:** removing the two sessions from the corrected panel gives back the recorded 106 exactly. Truncating at 2026-09-30 gives the 107, so there is no lookahead. The mechanism is 3 names of trailing-turnover universe membership at 2026-09-30.
- **Amendment 11** (the first with a recorded decision) replaces the record: original payload `218c9a8e…` kept in `runtime/mft237_holdout_amendment_20261008/`; replacement `901992cb…`. No return had completed.
- **Guard:** `momentum_forward_holdout.missing_sessions()`. The observer records nothing while the panel lacks a weekday after the cutoff that NSE has not confirmed closed (the MFT-235 `confirmed_closed` rule). Not a pinned file; no signal code changed.

## 155 · Why no strategy is found: multi-agent diagnosis; eleven proposals filed (MFT-238–248)

*2026-10-08 · Study · Gates · status: Current*

On the Head of Trading's instruction in session chat ("find why we are not able to find a strategy"): four read-only agents (gates/statistics, search space, process/data, devil's advocate). Scratch only; **no ranking, gate, panel or document changed.**
- **Tally:** the committed ranker with both data-quality blocks bypassed (scratch) scores 122 cells: 108 REJECT, 14 MORE_RESEARCH, 0 PAPER_TRADE; median deflated P 0.001. `net_edge_bps` fails 90 cells and none of them passes `deflated_sharpe`. Only the A2 family and two A8 cells clear the economic gates and then fail on statistics alone.
- **Verdict:** for ~95% of the programme the null is correct (no net edge). For a2mom the gate is underpowered: at n 68, 12.4/yr, SR0 0.1925 a true IR of 1.1 passes 0.95 at 23.8% (37% at 0.90). The devil's-advocate read is a real but smaller edge (IR ~0.5–0.7, in line with published momentum), which no gate can separate from noise in 5.5 years. Loosening gates is rejected (log 136).
- **Contributing causes:** ~50 cells on horizons the cost table had already ruled out; ideas chosen by literature prior, not power; the unshortable wall re-hit after it was known; no cross-family combination (A19 −0.46 with a2mom); measurement churn the size of the gap to the threshold; pool membership redefined after results (MFT-204: P 0.93 → 0.86); 26% of log entries are studies, 93 of 155 mention A2; history too short and feeds dead; the live ranker returns no rows (a2mom's scoped assessment points at a superseded document).
- **Filed for approval, nothing applied:** MFT-238 forward holdout decides slow books (correction, same day: a2mom's protocol was already signed 2026-10-06, `fdb41896d`, forward_start 2026-10-07; the diagnosis read the draft); MFT-239 gross-edge pre-screen ≥ 2× cost floor; MFT-240 idea queue by power × prior × data longevity; MFT-241 data-scope flow-driven events (index reconstitution, ex-dividend, ASM/GSM and F&O ban exits, IPO lock-in, low-vol); MFT-242 shortability check at registration; MFT-243 a2mom + A19 portfolio cell; MFT-244 quarterly frozen measurement release; MFT-245 pool membership frozen at registration; MFT-246 throughput target; MFT-247 pre-2015 a2mom confirmation; MFT-248 re-point a2mom's scoped data-quality assessment.
- **Addendum 2026-10-09 (options follow-up):** real margins read from Upstox `/v2/charges/margin` (read-only; NIFTY 22,231.8, lot 65): future ₹1,64,258 a lot (11.3% of ₹14.48L), short ATM straddle ₹1.56–1.73L, short iron fly ±150 ≈ ₹59.8k, so ≥ 10 lots a leg fits ₹5M by margin, but MFT-221 P4(b) still needs a sample spanning 2020. The NSE F&O bhavcopy zips 2019–2026 already on disk carry every option row; `fo_bhavcopy_backfill.py` parses only index futures. Filed: MFT-249 options history from the bhavcopy, MFT-250 margin snapshots, MFT-251 options beyond NIFTY, MFT-252 directional signals through options (only after a positive gross signal).

## 156 · MFT-250: A17 and A16 re-run as margined futures books; granularity passes on margin, leverage moves A17's failure to drawdown

*2026-10-09 · Measurement · Gates · status: Current*

Record: `docs/mft_readiness/evidence/mft-250-2026-10-09.md`. Head of Trading (Deepak Chauhan), in session chat: 10 lots on the ₹5M book (2.9× exposure).
- **Defect:** both studies sized futures as unlevered cash (lot × price, ₹17.09L at the 2025-12-31 panel close), so ₹5M "bought" 2.9 lots. A future costs its margin (₹1,64,258 a lot, Upstox, 2026-10-09), not its ~₹14.5L contract value; MFT-221 P4(b) never applied because no study declared a `margined_book`. Lot × price stays the exposure that P&L, charges and risk move on.
- **A17** `tom_m1p3_long_niftyfut`: REJECT 8/12. Granularity PASS on margin (30.4 lots a leg, 10 held); deflated P 0.976, universe benchmark +629.5 bps/yr t 2.04, net edge 46.35 bps pass. Fails era_stability (early t 0.61), signal_half_life, **drawdown on margin 69.2%, worst session −17.2% (2024-06-04)**, cost_stress (stressed P 0.9045).
- **A16** `fiipos_x5_sign_niftyfut`: REJECT 3/12; edge −23.2 bps, unchanged.
- **Rule added to CLAUDE.md:** a futures or short-option position costs its margin; never size it as unlevered cash.
- **Addendum (same day):** daily read-only margin snapshot `margin_snapshot.py` (weekday 14:30 timer `void-margin-snapshot`), output `research/data/analytics/margin_snapshots/`. First reading: future ₹1,64,600 a lot at 22,538.1 (contract ₹14.65L); `margined_futures` now reads the newest snapshot. MFT-250 done.

## 157 · MFT-249: scoped NSE option bhavcopy history back to 2008; longer history does not clear straddle-family power

*2026-10-09 · Data scope · Options · status: Current*

Record: `docs/mft_readiness/evidence/mft-249-2026-10-09.md`; manifest: `research/data/analytics/research/fo_option_bhavcopy_scope.json`.

- Parsed `OPTIDX`/`OPTSTK` and UDiFF `IDO`/`STO` into yearly normalized CSVs: 4,626 F&O source sessions, 168,181,480 option contract-day rows, 2008-01-01–2026-10-08. Source covers all locally known cash sessions from 2015-06-01 onward except 2021-03-30; 2008-11-28 is quarantined for expired contracts with reported trading. Earlier calendar completeness is unverified. Status `PARTIAL_SOURCE`, promotion blocked.
- 2020 is present (250 sessions, 8,980,589 rows), but daily marks cannot establish executable straddle fills. Older strikes are especially illiquid: 2008 all-option zero-volume share 96.47%. No returns or strategies generated.
- MFT-193 screen at family SR0 0.1645 and 0.95 gate: hypothetical weekly n 350 yields 0.126% power at true IR 0.65; n 900 yields 0.0063%. Weekly/daily frequency and independence assumptions are not validated. More history alone does not clear the family benchmark; no registration.

## 158 · MFT-251: options beyond NIFTY scope; capital fits, source and power gates do not

*2026-10-10 · Data scope · Options · status: Current*

Record: `docs/mft_readiness/evidence/mft-251-2026-10-10.md`; per-underlying inventory: `research/data/analytics/research/mft251_scope_20261010.json`. **No returns, P&L, candidate or registration request.**

- Scoped BANKNIFTY, FINNIFTY, SENSEX, BANKEX and 30 stock options. NSE bhavcopy has 2020 option rows for 22 of 32 sampled names; FINNIFTY begins 2021. Local expired-option lake remains NIFTY-only; BSE has current instruments and broker expiry lists but no local historical option/quote series. NSE source remains `PARTIAL_SOURCE` (MFT-249).
- Current broker one-lot ATM short straddle plus long future required margin, multiplied by ten, fits the ₹5M capital screen in all 34 names (largest NYKAA ₹48.70L, only ₹1.30L headroom). Lot × price remains the risk exposure. NSE option charge is 23.59068 bps of premium round trip and one futures hedge round trip 5.63188 bps of notional; BSE-specific charge model unresolved. One incomplete MFT-223 book session covers BANKNIFTY and 30 stocks, not FINNIFTY or BSE; it is diagnostic only.
- Weekly BANKNIFTY/FINNIFTY ended in November 2024; SENSEX weekly and BANKEX monthly are the current BSE structure. Reused the 22-cell NIFTY straddle-family SR0 0.1645 lower bound. Optimistic n=84 monthly BANKNIFTY power at the 0.95 gate is 7.07% / 14.12% / 29.05% if true IR is 0.65 / 0.8 / 1.0. No measured IR supports the 1.0 scenario; BSE broker-list counts are not executable observations. **No MFT-193 registration request.**

## 159 · A1 overnight stock selection and the morning-auction gap reversal (strategy 2): two sealed holdouts, both pass the screen; strategy 2 leads

*2026-10-10 · Study (exploration) · A1 Overnight / A3 gap idea in the pre-open auction · status: Current*

Exploration, not ranker evidence: no `backtest_*.json` emitted, no pool changed, no MFT number (Linear not connected in session). Code and the full record: `research/notebooks/a1_overnight_explore/` (`FREEZE_DRAFT.md`). Approvals, Head of Trading (Deepak Chauhan), in session chat: the overnight cell's prediction (2026-10-09); reopening the A3 gap idea executed in the NSE pre-open call auction, as exploration only (2026-10-10); "test strategy 2 on unseen data" (2026-10-10).
- **Universe:** point-in-time liquid-500 (INE only) minus names with a missing, zero-volume or locked day in the trailing 126 sessions (~536/night). Explore 2016-2023 (build 2016-20, check 2021-23); 2024-01 → 2026-08 sealed until each rule was frozen.
- **What moves the overnight gap** (795 stocks): market 34%, sector 4%, own news ~62%, mostly arriving after the close. Known at the close and predictive: trailing 12-month gap, this morning's gap, volume, price/liquidity, the market's day, the night before a results board meeting (+16 / +11 bps). Not predictive: lagged macro (FRED), insider buys, delivery %, filings by category (press release +5.5 only), results nights (direction none, risk 2.5×). Ex-dividend: price falls ~62% of the dividend, ≈ the after-tax value.
- **Strategy 1, overnight cell** `a1sel_score_cost_k10_overnight` (buy top 10 at the close, sell in the pre-open auction; delivery costs): holdout +10.9 bps/night (t 3.43), passes the +10 screen by 0.9; 2024 +18.9, 2025 +8.4, 2026 +2.7. DP at Zerodha (Rs 15.34) +11.8, Shoonya (Rs 10.62) +12.2. Fading; recommend shelving with the record kept.
- **Strategy 2, morning gap reversal** (score led by this morning's gap; long top 10 / short bottom 10 in the pre-open auction, flat the same day; Flattrade intraday, 2 bps impact a side): holdout **+24.4 bps per leg-day (t 8.0), Rs 6.15L/yr on Rs 10L**, DD 7.9%; 2024 +26.7, 2025 +28.3, 2026 +15.0. Minute data: 55% of the open→close reversal happens in the first minute after the auction; exiting at 14:54 costs ~3 bps.
- **Stress tests:** survivorship-free bhavcopy panels +23.3 (passes; a first run that let ETFs in read +31.0 and is void); upper-circuit-like shorts 0.6% of short-days (settlement-auction cost not modelled, est. 3-6 bps); impact proxy: a Rs 50k leg exceeds 10% of the 09:15-minute traded value on 1% of picks. Realistic net ≈ +15-18 bps (Rs 3.9-4.7L/yr). Post-hoc variants: shorting only point-in-time F&O names (no circuit) halves it to +14.0 (2026 +5.8); the short side's edge lives in non-F&O mid-caps.
- **Data added to the platform lake:** NSE corporate announcements 2015-09 → 2026-10 (1.33M rows) and board meetings 2015-09 → 2026-10, under `normalized/corporate/` via backfill.py's own write path (catalog + backfill state); FRED Brent / USD-INR / US10y / S&P 500 in `reference/fred/`. Platform readers using `load_latest_lake_records()` see only the newest window.
- **New recorder:** `research/data/research/preopen_recorder.py`, timer `void-preopen-recorder` (weekdays 08:58 → 09:14:00, liquid-500 EQ in `full` mode, raw frames in `research/data/lake/preopen_feed/`); first run 2026-10-12. Runbook § Pre-open Auction Recorder.
- **Next:** measure real auction impact from the recordings (2-4 weeks); broker answers on pre-open MIS shorts, the 15:00 square-off and circuit handling; then registration and ≥ 6 months of paper trading (MFT-181) before any capital. Every effect measured here (overnight drift, opening reversal) is weaker in 2026.

## 160 · MFT-241: flow-driven events source scope; dividend ex-dates abundant but announcement and cost gates unproven

*2026-10-10 · Data scope · Flow events · status: Current*

Record: `docs/mft_readiness/evidence/mft-241-2026-10-10.md`; dividend counts: `research/data/analytics/research/mft241_dividend_scope_20261010.json`. **No returns, P&L, candidate, order or registration request in this scope.**

- Index reconstitution: NIFTY 50/Next 50/Midcap 150/Smallcap 250 share two semiannual cycle dates a year. The 2015–2025 cycle ceiling is 22, below the ranker's 30-observation minimum; extra constituent names do not create independent cycles. Official announcements exist, but no complete local versioned membership-change registry.
- Dividends: 2016–2025 NSE corporate-action ex-date files contain 4,693 events in a prior-60-session PIT liquid-500 proxy across 1,453 distinct ex-dates. All corresponding ex-date rows lack `caBroadcastDate`. A separate timestamped announcement archive exists, but the preliminary symbol+ISIN/120-day match is not a validated same-payout PIT signal. No source-backed ≥49.22 bps gross prior covers the present cash round-trip cost screen; event-date power is an optimistic ceiling only.
- ASM/GSM/F&O-ban exits and IPO lock-in releases have no local dated, versioned event ledger for annual liquid-name counts or power. Low-vol monthly has 120 calendar slots over 2016–2025, but an A14 low-beta pool relationship and turnover/cost prior are unresolved. Zero registration recommendations; the cleanest next read-only work is to validate dividend announcement-to-ex-date identity and timing.

## 161 · MFT-241: dividend announcement-to-ex-date identity and public-time audit

*2026-10-11 · Read-only PIT source audit · status: Current*

Record: `docs/mft_readiness/evidence/mft-241-dividend-pit-2026-10-11.md`; event ledger: `research/data/analytics/research/mft241_dividend_pit_audit_20261011.json`; reproducible read-only script: `docs/mft_readiness/evidence/mft-241-dividend-pit-2026-10-11/audit.py`.

- Exact symbol+ISIN, explicit per-share amount/type, source timestamps, preceding 60-session liquid-500 proxy, and conservative revision exclusions leave 700 stock events on 314 distinct announcement dates and 363 ex-dates in complete timestamp-coverage years 2021–2025. Earlier 2016–2019 dividend filings lack exchange dissemination timestamps; 2020 is mostly missing them. The 314 dates are still an independence ceiling, not validated trades.
- MFT-193 with n=314, 62.8 dates/year and required P=.95 gives 29.75% / 55.46% power at true net IR .5 / .8 under optimistic SR0=0. Illustrative SR0=.05 gives 7.78% / 22.66%, and SR0=.1 gives 1.04% / 5.06%. Family SR0 is not frozen for this idea.
- No source-backed gross announcement-to-ex-date edge clears the current 24.60812 bps cash round trip or MFT-239's proposed 49.21624 bps 2× prior before spread/impact. Historical exchange timestamp metadata is not proof of contemporaneous system retrieval. No returns, P&L, candidate, registration, or order; the no-registration decision stands.

## 162 · MFT-054: independent economic daily P&L attribution prepared for paper EOD

*2026-10-11 · Python ops integration · status: Preparation only*

Record: `docs/mft_readiness/evidence/mft-054-2026-10-11.md`. The paper P&L reconciler now computes prior-close-to-EOD book-value change from archived marks, journal fills and canonical fees; it compares that with the change in archived engine total P&L at a one-paisa tolerance. Full-stack paper EOD records the result and a breach/incomplete condition in its report and local alert log. Direct arithmetic and syntax self-checks passed. No current EOD snapshot pair exists, so there is no real-session acceptance evidence; COD-58 remains In Progress. No trading control or session was run.

## 163 · MFT-253: cross-asset ETF trend proposed and recommended for decline; international ETFs trade at large NAV premiums

*2026-10-11 · Study · A21 ETF Trend (proposed) · status: Current*

Record: `docs/mft_readiness/evidence/mft-253-etf-trend-proposal-2026-10-11.md`. Asked for by the Head of Trading (Deepak Chauhan), in session chat, after a review of `github.com/paperswithbacktest/awesome-systematic-trading`. **Nothing is registered, run or emitted; no ETF return was looked at.**
- **Source review:** the repo is a link list in front of a paid service. Its strategy table is the top 61 of 1,687 replications by t-stat, gross of costs, so it is not evidence. Of its 61 coded strategies, about a dozen are already closed here, three were judged A2 variants in log 128, about ten need fundamentals, and the rest do not apply. Asset-class trend following (Faber 2007) is the one new, buildable idea.
- **Cell declared:** `a21etf_trend10m_ew4_longonly`. NIFTYBEES, JUNIORBEES, GOLDBEES and LTGILTBEES get 25% each when the close is above the 10-month-end mean, otherwise LIQUIDBEES; monthly; 2017-04 → 2026-09; benchmark is the equal-weighted hold of the four.
- **Power:** at n 100, 12/yr, a realistic excess IR of 0.1–0.3 passes 0.95 at 8.6–21.4%, at or below the MFT-193 20% bar. **Recommendation: decline**; Head of Trading to decide.
- **Data fact:** close ÷ AMFI NAV − 1, 2026 medians: MON100 +17.5% (max +27.7%, 2026-06-05), HNGSNGBEES +13.3%. Domestic ETFs stay within ±0.5% at the 95th percentile. a2mom's universe keeps ETF/MF units (MFT-210); its exposure to these two was not checked.
