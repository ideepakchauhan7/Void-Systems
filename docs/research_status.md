# Research programme status

> **Partly stale; current status moved on 2026-09-25.** Current per-family status is the
> "Research programme" table in `CLAUDE.md`, and every study's detail is in the research log
> (`docs/research_log.md`, mirrored in Notion). What is out of date below:
> - **A2 momentum is no longer `REJECT`.** After gate defect #14 (2026-09-17) the long-only
>   12-1 quintile cells read `PAPER_TRADE`; nothing is registered (MFT-022).
> - **IDs collide again.** The research log's A14 is betting-against-beta and A15 is
>   insider-disclosure drift, both run on 2026-09-16. This file's A14 (expiry-cycle effects)
>   and A15 (NSE/BSE dislocation) are different, never-run ideas.
> - The gate set has 11 gates and 16 families, not the 9 gates and 14 families described here.
>
> Still useful: the catalogue of untested ideas (A5, A6, A7, A9, A10, Tiers B–D), the data
> sources and prices in §5, and the standing rules in §7.

As of 2026-09-07. **Fourteen studies (hypothesis families), ~123 pre-declared
cells, 107 surviving candidate documents in the corpus, zero promotable.**
A8 (post-earnings drift) is the one surviving result: it reaches 8/9, and for
the first time in the programme `point_in_time` **passes** (via the
survivorship-free `pit_panel`) — but the honest Sharpe without survivorship's
flattery is lower, so `deflated_sharpe` now fails instead. **There is no
available route to close it further**: a disjoint-universe confirmation would
have to beat A8's own 12-trial benchmark rather than inherit a fresh
zero-trial one (gate defect #11), and an in-time confirmation is blocked by a
data fact — NSE's own earnings-filing record has a hard ceiling at the 2025
Jan–Feb season. **A8 is stuck at 8/9 indefinitely; reopening it is an
operator decision (buying a paid earnings feed), not a research task.**
**No configuration is both statistically measurable and tradable at size.**
See Move 4b, 4c, and the final status appended to Move 6.

This is the working list: where every strategy stands, what the next moves are,
and what each one needs before it can happen. `CLAUDE.md` holds the full
narrative and the reasoning behind each result; this file is the index.

---

## 1. Strategy status

### Tier A — mid-frequency, the only tier this desk can run

| ID | Strategy | Hold | Cells | Status | Verdict |
|----|----------|------|-------|--------|---------|
| A1 | Overnight / intraday decomposition | overnight | 18 | **Tested** | `REJECT` — dies on cost. Effect is real and large (+13.85 bps overnight, t = +11.47); best cell nets −4.36 bps proxy, −10.94 on real futures. Needs a multiple, not an improvement. |
| A2 | Cross-sectional momentum | 1–6 months | 24 | **Tested** | `REJECT`, best 4/7. A2c decomposed the headline: ~8.6% index + ~8.6% breadth premium + ~10.1% selection. Selection significant (t = +2.74) only at ₹7,242 capacity; t = 1.36–1.41 where tradable. |
| A3 | Short-term reversal (gap fade) | one session | 19 | **Retired 2026-09-07 (MFT-018)** | `REJECT` 3/9. Only strategy ever net-positive after full costs (+9.14 bps). A3b showed the whole effect is in 09:15→09:20. Formally retired — fails six of nine gates including a deflated Sharpe no spread measurement can touch; **do not plan a quote-recording effort against it.** |
| A4 | Cointegrated sector pairs | days–weeks | 28 | **Tested** | Best candidate reached 5/7 `MORE_RESEARCH` (+55.04 bps). **A4b out-of-sample confirmation inverted it: −57.62 bps, test Sharpe −0.39.** Do not believe the 5/7. |
| A11 | Variance risk premium | days | 18 | **Tested** | `REJECT`. Premium is real once delta-hedged (+4.61 bps, t = +2.35, variance −60.2%) and the hedge costs 6.9–10.0 bps. The hedge both reveals and consumes it. |
| A10 | Cash-and-carry basis | to expiry | 0 | **Ruled out** | Arithmetic only, no study needed: ~5%/yr implied carry less ~28.8 bps round trip ≈ **1.6%/yr unlevered, below the risk-free rate.** It is a financing trade and a retail desk funds worse than the implied repo. |
| **A5** | **Intraday VWAP reversion** | 30 min – hours | 0 | **Not tested** | Data in hand. Intraday, so faces the 4.00 bps floor that killed 31 cells. Low prior, not zero. |
| A12 | Intraday variance premium (short ATM straddle, delta-hedged within the session) | within one session | 1 | **Tested 2026-09-05** | `REJECT`. Real accrual ~1.0–1.2 bps of notional per hour (this is what explains A11b's +4.61 bps over a 5-session hold — the whole premium is earned intraday and mostly surrendered overnight). Cost is per round trip while the premium is per hour, so it misses the >10 bps net-edge hurdle by an order of magnitude across the entire measured spread range, from +1.25 bps at the tick floor to −3.26 at the stress point. |
| A6 | Time-series momentum | days–weeks | 0 | **Not tested** | Only 23 months of F&O history → a few dozen observations. Structurally short of `MIN_OBSERVATIONS`. |
| A9 | Calendar spread / roll | days | 0 | **Not tested** | 23 months. Edge is the *change* in the spread, i.e. a forecast. |
| A7 | Index rebalance events | 2–20 days | 0 | **Blocked** | Needs point-in-time index membership. ~70 events over 11 years, below `MIN_OBSERVATIONS` = 100 anyway. |
| **A8** | **Post-earnings drift** | 5 days (`h5` cell) | 14 | **Tested — 8/9, blocked indefinitely** | **The programme's one surviving result.** `h5_graded_neutral` at a ₹5M book: +48.05 bps net (hurdle ~12.5), test SR 1.90, capacity clears ~3.7×. Re-run 2026-09-07 on the survivorship-free `pit_panel`: **`point_in_time` PASSES for the first time in the programme.** The honest Sharpe without survivorship's flattery is lower, so `deflated_sharpe` fails instead (P = 0.86 against 0.996 required, benchmark 1.14 over its 12-trial family). **No route remains**: a disjoint-universe confirmation must now beat that 12-trial benchmark rather than inherit a fresh zero-trial one (gate defect #11), and an in-time confirmation is blocked by a data fact — NSE's earnings record has a hard ceiling at 2025 Jan–Feb. Reopening it needs a paid feed, an operator decision. |
| A13 | Cross-sectional intraday reversal, full 875-name universe | 11:00→15:15, intraday | 1 | **Tested 2026-09-07 — the last untested Tier-A class, now closed** | `REJECT` 3/9. Gross quintile spread ~1 bps/session against a >10 bps hurdle — fails even at zero cost, so no execution or instrument fix touches it. The −30.24 bps net figure is mostly a small-book brokerage artifact (₹5M spread over 316 concurrent legs is 4.2× below the flat-fee breakeven), not the real verdict; the gross is. |

**A note on IDs.** CLAUDE.md's later research log reused the labels `A12` and
`A13` for two new studies it actually ran (the intraday variance-premium
straddle, and the full-universe cross-sectional reversal above) without
checking what this catalogue had already assigned those IDs to. Rather than
let two different strategies share one ID silently, the never-run ideas
originally called `A12`/`A13` here are renumbered `A14`/`A15` below — the
studies CLAUDE.md calls `A12`/`A13` keep those names above, matching the
narrative file this index points to.

| A14 *(was "A12" before this 2026-09-09 refresh)* | Expiry-cycle effects | intraday | 0 | **Not tested** | Data in hand. Expiry sessions have genuinely anomalous volume and pinning, so it has a reason to differ from A1/A3. Best of the remaining untested-with-data ideas. |
| A15 *(was "A13" before this 2026-09-09 refresh)* | NSE / BSE dislocation | minutes | 0 | **Blocked** | No BSE data at all. |

### Tier D — MCX and currency (opened by Move 1, 2026-09-03)

Not in the original catalogue, because the catalogue assumed the equity cost
stack. Move 1 measured a cost-per-volatility 5–10× better than NSE equity across
every contract tested, so the per-session strategies that died on the 4.00 bps
floor are worth re-asking here. **All blocked on Move 1b (no lake).**

| ID | Strategy | Note |
|----|----------|------|
| D1 | A1 segment decomposition, re-asked on MCX | Overnight/intraday split in a market that trades to 23:30 is a different question entirely |
| D2 | A3 reversal, re-asked on MCX / currency | Died at cost/vol 0.047; silver is 0.0044 |
| D3 | Metals pairs (GOLD/SILVER, COPPER/ZINC/ALUMINIUM) | Genuine economic cointegration prior, unlike the bank pairs that failed |
| D4 | Currency carry / interest-rate parity | USDINR forward points are a structural, not predictive, edge |

### Tier B — enablers and infrastructure

| ID | Item | Status |
|----|------|--------|
| B1 | Options chain recorder | **Substantially done 2026-09-05** — the 1-minute options lake is now built (100 NIFTY weekly expiries, 2,197 contracts, ~4.96M bars, 2024-09-25 → 2026-09-01), on top of the earlier expired-instrument history (101 expiries, 282 strikes each, 23 months). One live caveat: NSE extended the equity-derivatives session by 10 minutes from 2026-08-03; cash still ends at 15:29, so every session since then joins options-to-underlying with a 10-minute gap at the close. |
| B2 | Execution scheduling | Not started. Cost recovery only; pointless without a strategy to execute |
| B3 | Full-universe intraday bar capture / true quote capture | **Split status.** The bar half is **done 2026-09-07** — the minute lake was widened from 12 to 875 instruments specifically to make A13 testable, and `bar_backtester.load_resampled_panels` makes a full 875-name intraday study tractable in ~200 MB rather than ~18 GB. The **quote (bid/ask, L1/L2) half is still not started** — A13 ran on the new bar lake but has no spread measurement of its own (its `point_in_time`=False is for a different, universe-related reason, not a spread one); see the L1/L2 row in §5. |
| B4 | Minute-scale flow imbalance | Still blocked — specifically on the quote half of B3, not the bar half. Order-flow imbalance needs bid/ask, and the 875-name widening only supplies trade bars. |
| B5 | Overnight / multi-day carry | Not tested, data in hand |

### Tier C — high-frequency (8 strategies)

**All ruled out by architecture, not by evidence.** No DMA, no colocation, ~45 ms
broker round trip, 10 orders/sec cap. Do not revisit unless the firm acquires
exchange membership. Listed in the catalogue for completeness only.

---

## 2. Next moves, in order

### ~~Move 1 — MCX / currency cost arithmetic~~ ✅ **DONE 2026-09-03 — and it reopens the fast strategies**

Four classes added to `india_transaction_costs.h` and its Python mirror, C++/Python
cross-check extended. Currency carries **neither STT nor CTT**; commodities pay CTT
at **a fifth** of the equity-futures STT rate.

Cost per unit of daily volatility — the figure that decides it, since statutory
cost was never the binding constraint:

| Contract | All-in RT | Daily vol | **Cost / vol** | vs NIFTY |
|---|---|---|---|---|
| **SILVER** | 1.81 bps | 411 bps | **0.0044** | **10.7× better** |
| GBPINR | 0.36 | 57 | 0.0063 | 7.5× |
| GOLD | 1.83 | 286 | 0.0064 | 7.3× |
| CRUDEOIL | 2.94 | 322 | 0.0091 | 5.2× |
| USDINR | 0.43 | 43 | 0.0099 | 4.7× |
| ZINC | 2.97 | 76 | 0.0392 | 1.2× |
| NIFTY intraday | 3.90 | 83 | 0.0470 | — |

**Every contract tested beats NSE equity.** The `>10 bps` minimum-viable-edge rule
is an *equity* number; on a cost-per-risk basis the equivalent in silver, gold or
currency futures is roughly **1–3 bps per round trip**.

**Follow-on now open — see Move 1b.**

### ~~Move 1b — build the MCX / currency research lake~~ ⚠️ **DONE 2026-09-03 — built, but one year deep and blocked on a token**

Ten rolled continuous series written (`commodity_backfill.py`). Only two are long
enough to research on:

| Series | Sessions | Usable after walk-forward |
|---|---|---|
| **MCX_FUT_SILVER** | 236 | ~120 — marginal vs `MIN_OBSERVATIONS` = 100 |
| **MCX_FUT_GOLD** | 212 | ~106 — marginal |
| NCD_FUT_USDINR | 183 | ~92 — **short** |
| everything else | 42–125 | **short** |

**The wall is structural.** The public endpoint serves MCX/NCD with no token but
only for *unexpired* contracts, and a contract lists ~11 months before expiry. So
one year is the ceiling regardless of how the request is framed.

The roll machinery paid for itself immediately: naive splicing would have
invented **+216.2 bps per roll in USDINR** (~2,600 bps/yr) and −25.4 in natural gas.

**Tried with a working token — deeper history does not exist.** The credential was
fine (NIFTY control returned 101 expiries, RELIANCE 23). The API does not cover
these segments:

| Attempt | Result |
|---|---|
| Every MCX key format | `Invalid Instrument key`; the docs say **"Expiries is currently not available for the MCX"** |
| `NCD_FO\|1769`, a valid live USDINR contract | **`FnO api is not supported`** |
| `NSE_COM\|1` / `\|3` (NSE's own commodity segment) | Works — but 3–4 expiries, ~3 months, *worse* than the free year |
| NSE_COM live contracts | **0 bars, 0 volume** — the segment does not trade |

**One year is the structural ceiling.** No token, vendor or request framing changes it.

### ~~Move 1c — a single pre-declared cell on silver~~ ✅ **DONE 2026-09-03 — null, as predicted**

One cell, parameter-free, prediction recorded in source before the run.

**Measurement** (no candidate document, no trial budget):

| Series | Overnight | t | 95% CI | Intraday |
|---|---|---|---|---|
| SILVER (236 sessions) | +33.04 bps | +1.31 | [-16.24, +82.33] | +1.64 |
| GOLD (212) | +12.97 bps | +0.68 | [-24.24, +50.17] | +0.35 |

Both metals put their drift overnight and nothing intraday — the same shape A1
found in equities. **Neither is significant, and +33 bps is not an edge:** silver
rose ~80% over the sample, and one instrument over one year cannot separate "the
overnight segment carries the drift" from "silver went up".

**Declared cell `REJECT`s at 2/7** — net edge -20.18 bps, test Sharpe -1.86.

**Found while running it:** `capacity_inr` is meaningless on a rolled continuous
series (synthetic levels) — reported INR 544 against a true INR 755,507, a 1,390x
error, and it *passed* the capacity gate either way. Fixed with a `scale.json`
sidecar. **A1b's index-futures cells carry the same defect.**

**Move 1 is now closed end to end.** The cost regime is real and 5-10x better per
unit of risk; the data to exploit it is one year deep and cannot be extended.

### ~~Move 2 — start the quote recorder~~ ↻ **REPLACED 2026-09-04 — the spread was estimable from bars already on disk**

Recording forward would have cost weeks of calendar time. It was unnecessary:
the effective spread is estimable from high/low/close, which is what that
literature exists for. `spread_estimator.py` implements Corwin-Schultz (2012) and
Abdi-Ranaldo (2017) plus a tick floor, validated against a simulated known spread.

| Window | Median **half**-spread |
|---|---|
| **09:15-09:19 (A3 entry)** | **3.13 bps** |
| 12:00-12:30 (validation, estimators agree within ~10%) | 1.13 bps |

Read off A3's existing sweep: **+6.89 bps net against a required >10**. The
gate-clearing boundary is ~1.6 bps per side.

**A3 fails, and not decisively.** Corwin-Schultz is biased up in volatile windows
and the open is the most volatile; the correction needed to rescue A3 is exactly
2x, which the validation window cannot bound because it measures a calm window.
Abdi-Ranaldo degenerated to zero on 3 of 8 names at the open, so that window
violates the bounce model both estimators assume.

### ~~Move 2b — a SHORT recording, now that the question is one number~~ ✗ **RETIRED 2026-09-07 (MFT-018) — narrowing the spread cannot save A3**

This was scoped to settle exactly one number (1.6 vs 3.1 bps half-spread), which
addresses only `net_edge_bps`. **A3's best cell fails SIX of nine gates**: net
edge, deflated Sharpe, half-life, point-in-time, universe benchmark and era
stability. Even a perfect spread measurement — the best case this recording
could produce — moves it from 3/9 to 4/9 at most, and its deflated Sharpe is
P = 0.0006 against its own nine cells, which no spread measurement touches.
Recording quotes to settle the one gate the desk happened to be thinking about,
without checking what else fails, would have bought nothing. See `CLAUDE.md`'s
2026-09-07 entry ("the A3 quote recording is NOT worth doing") for the full
reasoning. **Struck from the plan; do not resurrect without new information
that closes one of the other five failing gates first.**

### ~~Move 4 — scope earnings dates~~ ✅ **DONE 2026-09-04 — obtainable, free, deep. A8 is unblocked.**

NSE's `corporates-financial-results` endpoint serves results filings by date
window, back past the lake's own 2015-09 start. `earnings_calendar.py` captures
the access details and the dedup rule.

| Window | Rows | Lake names | Distinct events |
|---|---|---|---|
| 2016Q1 | 1,972 | 767 | 933 |
| 2020Q1 | 3,007 | 963 | 1,813 |
| 2024Q1 | 3,482 | 1,304 | **2,001** |

**~75,000 events over the lake's span** against `MIN_OBSERVATIONS` = 100. The
sample-size wall that killed A2 does not exist here.

- `broadCastDate` 100% populated with a **time**; 66% of 2024Q1 events landed at
  or after the 15:30 close, so they trade from the next open.
- `isin` 100% populated, joins directly to `NSE_EQ_<ISIN>`.
- Cost: free. ~44 quarterly requests, about two minutes.

**Limit:** coverage grows over time (767 lake names in 2016 to 1,304 in 2024).
Real property of the filing record, but the early sample is thinner.

### ~~Move 4b — run A8 (PEAD)~~ ✅ **DONE 2026-09-04 — the drift is real, and this is the best candidate the programme has produced**

67,564 events backfilled, 2015-06 → 2025-02. NSE's record stops dead after the
Jan–Feb 2025 season, so the panel is cut at **2025-06-06** (last dense season plus
a full drift window) even though the lake runs to 2026-08. 13,102 events survive
scoring and the point-in-time liquid universe, over 724 names.

**Drift profile** (a measurement — no documents, no trial budget). Horizon 0 is
the announcement jump, which the book never earns:

| horizon | spread bps | median | t |
|---|---|---|---|
| 0 *(jump, not earned)* | +521.1 | +353.4 | 107.9 |
| 1 | +34.9 | +16.7 | 7.8 |
| 5 | +55.1 | +35.0 | 6.1 |
| 21 | +98.4 | +86.7 | 5.7 |
| 60 | **+153.0** | +182.0 | 6.1 |

Mean and median agree at every horizon, so it is not outliers. By 60 sessions the
drift is **29% of the jump**.

| Cell | Net edge | Trips | Test SR | Gates |
|---|---|---|---|---|
| **`h21_graded_neutral`** | **+80.99 bps** | 6,975 | 1.59 | **6/8 `MORE_RESEARCH`** |
| **`h5_graded_neutral`** | **+55.11 bps** | 6,759 | 2.18 | **6/8 `MORE_RESEARCH`** |
| `h60_graded_neutral` | +110.61 | 7,099 | 1.15 | 5/8 |
| every `longonly` cell | +55 to +822 | ~3,000 | 0.9–2.0 | 3–5/8, all fail gate 8 |

**Passes the two gates that killed everything before it:** deflated Sharpe
P = 1.0000 against a required 0.99545, and sample size 6,975 against 100.
`graded` beats `signed` in every pairing, so surprise *magnitude* informs, not
only direction. Net edge rises with the hold because cost is paid once per event
while drift keeps accruing — the opposite of every per-session cell.

**Fails exactly two:** capacity (₹39,104 per leg against ₹140,056 needed; median
leg is ₹2.21M, so the thinnest name is what binds) and `point_in_time`.

**Read the deflated Sharpe carefully.** It returns P = 0.9822 at n = 100 and
1.0000 at n ≥ 700, so the pass is carried by the observation count — and those
6,975 pooled per-name trips cluster into four reporting seasons a year. Separate
decisions about separate firms, but **not independent draws**.

**Three defective runs preceded this one; all three are recorded in `CLAUDE.md`.**
Briefly: daily renormalisation of a delivery book (caught in design); cohort
budgeting, which set bet size by how many *other* companies filed that day and
produced +2,200 to +5,500 bps; and 67 names carrying prints NSE could not have
traded — one sitting at ₹0.15 for six sessions before printing ₹553.35. Those
209 bars in 4.29M moved the 21-session spread from **+8,361 bps at t = 1.0** to
**+98.4 at t = 5.7**, and the data-quality gate passes them *correctly*, because
5e-5 is far under `CLEAN_MAX_JUMP_RATE` = 0.001.

### ~~Move 4c — confirm A8~~ ✅ **DONE 2026-09-04 — the drift is real, and it is not tradable**

One cell, taken as declared, `declared_cell()` refusing anything A8 never ran. The
era split emitted documents; the rest are sensitivities and emitted none.

**The era split refuted its own recorded prediction.** The module predicted decay
(PEAD is forty years published). The opposite:

| era | edge | test SR | train SR | **h21 drift spread** |
|---|---|---|---|---|
| early 2015-09 → 2020-07 | +99.06 | +1.57 | **−0.85** | **+15.9 (t = 0.95)** |
| late 2020-07 → 2025-06 | +81.73 | +1.83 | +1.37 | **+171.0 (t = 7.04)** |

At the horizon A8 trades, **the early era's drift is indistinguishable from zero.**
The full-sample t = 5.72 is a blend of a null half and a very strong one. The
early cell still backtests at +99.06 bps with a *negative* train Sharpe — the
shape that flagged A2b's beta bug — and the ranker fails it 5/8 on walk-forward.

**Two clean eliminations.** The point-in-time corrupt-name filter moves the result
+80.99 → **+81.07 bps**, so the 67-name exclusion is hygiene, not hindsight. And
the drift replicates on **556 names never in A8's top 500** (h21 +119.6, t = 5.16),
so the signal is not specific to the names traded.

**Significance and capacity never hold together:**

| universe | edge | test SR | capacity | required | h21 drift |
|---|---|---|---|---|---|
| 500 (A8's own) | +80.99 | +1.59 | ₹39,104 | ₹140,056 ✗ | +98.4 (t = 5.72) |
| 100 | +7.91 | +0.10 | ₹2,617,985 | — | — |
| never-top-500 | +45.85 | +0.66 | **₹616** | — | +119.6 (t = 5.16) |
| **late × 200** | +48.14 | +1.01 | ₹341,978 | ₹462,963 ✗ **0.74×** | **+100.5 (t = 2.96)** |
| **late × 100** | +53.10 | +0.78 | ₹2,617,985 | ₹1,086,957 ✓ **2.4×** | **+68.5 (t = 1.49)** |

The last two rows are the verdict. Where the drift is significant, capacity fails;
where capacity clears, the drift is no longer distinguishable from zero — 589
trades, negative train Sharpe. **A2c's verdict on momentum, reached again by a
different route.**

**`late × 100` is not a candidate.** It is a slice chosen after seeing the era
result, with a flattering number on a small sample, and it emitted no document so
it cannot be mistaken for one. If it is ever to count, it must be pre-declared and
run fresh.

### ~~Bhavcopy archive~~ ✅ **DONE 2026-09-04 — built, and it corrected a claim I had made hours earlier**

2,777 daily files, 2015-06 → 2026-09, free and tokenless, 261 MB. A point-in-time
turnover panel that drops into `liquid_universe` unchanged: 3,812 names against
the lake's 2,442, and at target 500 it admits **1,413 ever-members against 1,162**.

**The correction.** "1,370 ISINs absent from the lake, 43.6% of 2015's universe"
looked like survivorship and is mostly not: **an ISIN changes when a company
splits.** BAJFINANCE, HDFCBANK, TATASTEEL, BRITANNIA and KOTAKBANK are all alive
and in the lake under new ISINs. Properly measured on the top 100 of mid-2016:
25 ISIN-missing (23%), 20 symbol-gone (19%), **~5 genuinely dead (≈0.45%/yr)** —
which is exactly what A2c assumed. **A2c's argument stands.**

**Usable now** for membership and liquidity (turnover needs no adjustment).
**Not usable** for returns: these are raw as-traded prices and show a −49.8%
"return" on RELIANCE's bonus date. Needs a corporate-action pass and an
ISIN-lineage map first; neither is built.

### ~~Gate 9 — era stability~~ ✅ **DONE 2026-09-04, and it changed which A8 cell is the candidate**

Added because A8 was one data-fix away from being promoted for the wrong reason.
It separates the horizons:

| cell | early t | late t | gates |
|---|---|---|---|
| `h5_graded_neutral` | **2.10** | 6.55 | **8/9** — fails `point_in_time` alone |
| `h21_graded_neutral` | 0.95 | 7.04 | 7/9 |
| `h60_graded_neutral` | 0.58 | 6.99 | 5/9 |

**The five-session drift is era-stable and the 21-session drift is not**, so A8's
headline cell was the weaker of the two. Caveat: `MIN_ERA_T` = 2.0 was chosen with
A8b's numbers already in view, and h5 clears by 0.10 — plausibly stable, not
demonstrably so.

### ~~A8c — confirm the cell gate 9 promoted~~ ✅ **DONE 2026-09-04 — it fails where h21 failed**

Gate 9 moved the candidate to `h5_graded_neutral` and nothing had ever been
confirmed about it: A8b tested h21 throughout.

**Prediction recorded first, and wrong on its headline.** The early-era backtest
was expected to be materially weaker; it came back **+69.09 bps against +64.03**
late — nearly era-flat, though with a **negative train Sharpe (−0.57)** that fails
walk-forward. The drift *measurement* still differs threefold (+26.0 vs +82.2 bps)
and the *backtest* does not; which of the two is misleading is unresolved.

**Capacity is the verdict, again:**

| universe | edge | test SR | capacity vs required |
|---|---|---|---|
| 500 (A8's own) | +55.11 | +2.18 | ₹449,575 vs ₹370,370 — **1.21×** |
| 100 | **+2.96** | +0.07 | ₹2.62M vs ₹2.27M ✓ |
| late era × 100 | **−3.17** | −0.08 | ✗ |

**h5's entire 8/9 rests on a 500-name book clearing capacity by 1.21×.** Narrow it
to a fillable size and the edge is +2.96 bps against a 12.90 hurdle, or negative in
the late era. Same shape as h21.

Confirmed rather than overturned: the disjoint universe replicates (+61.26 bps,
SR 1.62) at ₹616 capacity; the point-in-time filter moves +55.11 → +55.28.

**On gate 9:** it stopped a promotion that survivorship work would have triggered,
which is what it was for — but it separated the cells on era significance, and
both die on capacity. Ranking correctly on the wrong axis is still worth having,
and is not a substitute for confirmation.

> **These figures are at the module's ₹50M default book and predate the brokerage
> fix and the survivorship-free re-run.** They are kept as the historical record
> of how the candidate was found, not as A8's current numbers — see Move 6's
> "REVISED" (small-capital) and "FINAL STATUS 2026-09-07" blocks below for the
> figures and gate status that actually apply today.

### ~~Move 6 — decide what A8 is worth~~ ✅ **DECIDED 2026-09-04: stop the alpha search; keep A8 on the shelf, do not trade it**

**What A8 is.** A real, replicating post-earnings drift that requires 500-name
breadth to exist and cannot be concentrated. Every attempt to narrow it to a
comfortably fillable universe destroys it.

**What was eliminated as the cause, one by one:**

| suspect | verdict |
|---|---|
| Cost floor | Not it. +55 bps at a 5-session hold against a 12.90 hurdle |
| **Spread** | **Not it.** Tick floor is 0.40 bps median / 1.06 mean per side across the universe; the 2.00 bps assumed is *above* the hard floor for 88% of names |
| Corrupt prints | Not it. Point-in-time filter moves +55.11 → +55.28 |
| Universe selection | Not it. Replicates on 556 never-top-500 names at t = 5.16 |
| Multiple testing | Not it. Passes the deflated Sharpe on decision dates |
| **Capacity** | **This is it.** See below |

**The binding constraint, stated exactly.** Trimmed capacity is ₹449,575 per leg
across ~135 concurrent positions, so the strategy supports a book of roughly
**₹60M — about $700k**. Above that it cannot be filled. Below 500 names it stops
working: +2.96 bps at 100 names, −3.17 in the late era at 100.

**Why it is not promotable, and would not be even at 9/9:**

- `point_in_time` is unfixed, and it bites the leg that carries most of the
  effect — bad news, whose companies are exactly the ones missing.
- The era measurement and the backtest disagree threefold and nobody has explained
  it: the h5 drift spread reads +26.0 vs +82.2 bps across eras while the book that
  trades it reads +69.09 vs +64.03.
- The capacity margin is **1.21×**, and it exists only because of a rule that was
  deliberately loosened. That is not a margin to put money behind.

**REVISED 2026-09-04 — the desk's capital is small, and that removes the capacity
and cost objections entirely.** Capacity required scales with the book: at ₹5M the
h5 cell needs ₹37,037 per leg against ₹449,575 available, **12× covered rather
than 1.21×**. The small-order brokerage penalty is bounded at **+5.81 bps** and the
cell re-runs at **+50.83 bps against a 12.85 hurdle**, reaching **8/9, failing
`point_in_time` alone**.

What remains are two EVIDENCE problems rather than economics: survivorship is
unattested, and the era measurement disagrees threefold with the backtest that
trades it. **Survivorship is now the decisive open item, and it is buildable.**
Floor to respect: below ~₹2M whole-share granularity breaks the backtest.

**The decision on the alpha SEARCH stands.** A8 is the programme's single
surviving result and no new studies are warranted. Whether a
₹60M book across 500 names in the less liquid half of the market is worth
operationalising is a business question, not a research one — and the honest input
to it is: this is small, thin, and resting on one unverified assumption.

**The one thing that would change the answer** is survivorship, now buildable from
the bhavcopy archive. It is no longer urgent — capacity binds regardless — but it
is the only open item that could move A8 rather than merely re-describe it.

**FINAL STATUS 2026-09-07 — the one open item closed, and closed a route rather than
a question.** Three things happened in sequence, each superseding the last:

1. **The brokerage model was corrected 2026-09-06.** The header charged
   `min(₹20, 0.03%)` for every equity class; the real broker charges a flat
   ₹20 with no percentage alternative for delivery and options. At ₹5M this
   moves the h5 cell from **+50.83 to +48.05 bps** (test SR 2.01 → 1.90). It
   still clears the ~12.85 hurdle by **~3.7×**, so Move 6 revised's
   conclusion stands, with less margin than originally recorded.
2. **Survivorship — the "one thing that would change the answer" above — was
   built and run 2026-09-07.** `pit_panel.py`'s survivorship-free daily-bar
   panel (from the bhavcopy archive) replaced the h5 cell's price source.
   **`point_in_time` PASSES — the first time anything in this programme
   has.** Net edge on the pit panel is +35.50 bps (test SR 1.51, 8,681 trips
   including 245 event-names the Upstox lake had dropped), and the
   early-era drift significance *improves* (t = 2.10 → 4.07), resolving the
   "read the 2.10 with suspicion" caveat gate 9 carried. But the honest
   Sharpe is **lower** without survivorship's flattery, and that is enough
   to fail the multiple-testing correction: `deflated_sharpe` now fails at
   P = 0.86 against 0.996 required (benchmark 1.14 over A8's 12-trial
   family). **The failing gate moved from `point_in_time` to
   `deflated_sharpe` — an evidence gap became a statistical one.**
3. **The obvious next step — a disjoint-universe confirmation — turned out
   to be a bypass, not a route, and closing it found a new gate defect
   (#11).** A one-trial "confirmation family" has a selection benchmark of
   exactly zero, so relabelling A8's cell as its own family would have
   passed the deflated Sharpe for free. Fixed by pooling a declared
   confirmation against its parent's trials. **A confirmation of A8 must
   now genuinely beat its 12-trial benchmark, not inherit a zero one** — the
   correct, much higher bar, and not the cheap win it looked like. Separately,
   `earnings_confirmation_study.py`'s own standing argument still holds that
   a disjoint universe is the wrong test for A8 specifically (its pairs
   precedent doesn't transfer — A8 selected nothing per name the way A4's
   screen did). And a confirmation *in time* is not available at all: NSE's
   `corporates-financial-results` record was re-checked directly and stops
   dead after the 2025 Jan–Feb season — 2025 Mar–Jun sits at 4% of a season
   eighteen months later, a cliff, not a lag.

**A8 is stuck at 8/9 indefinitely.** Every route to close the last gate is
closed: more analysis of the same data cannot move a multiple-testing
penalty, the confirmation bar is now the real one instead of a bypassed
zero, and the data a forward confirmation would need does not exist and is
not merely delayed. **Reopening it needs a paid earnings-data feed — an
operator/budget decision, not a research task.** The rest of Move 6's
verdict (small book, ₹60M ceiling at 500 names, the standing shelve-not-trade
decision) is unaffected by any of this.

### Move 7 — measure the option spread off the new minute lake ✅ **DONE 2026-09-05 — cannot be pinned, and the F&O direction survives its own worst case anyway**

The desk's case for MCX/currency/options rested on a **50 bps of premium**
spread assumption that was never measured (Move 1). `option_spread_measurement.py`
measured it off the new options minute lake — 60 ATM contracts, 30 expiries,
mid-session — and the two estimators disagree **3×**, so this is a range, not
an estimate: Corwin-Schultz reads 102.7 bps median, Abdi-Ranaldo 32.3 (with
24 of 60 contracts degenerating to exactly 0.00, the same failure mode A3
found at the open), the hard tick floor 3.5.

**The decision does not need the point estimate, which is the useful
result.** Converting every figure to bps of underlying notional (both
statutory cost and spread are charged on premium, so both must scale by the
measured 0.575% premium/spot before comparing to a cash figure):

| assumption | half-spread (bps premium) | bps of notional | RT/day |
|---|---|---|---|
| tick floor | 3.5 | 0.18 | 92.8 |
| Abdi-Ranaldo median | 32.3 | 0.51 | 32.5 |
| the plan's assumption | 50.0 | 0.71 | 23.3 |
| Corwin-Schultz median | 102.7 | 1.32 | 12.6 |
| **2× Corwin-Schultz (stress)** | 205.5 | **2.50** | **6.6** |
| NIFTY cash intraday (1 tick) | — | 4.33 | 3.8 |

**At twice the upward-biased upper bound, options still cost 2.50 bps of
notional against cash's 4.33.** The plan's 50 bps assumption was optimistic
by roughly 2×, and it did not matter — the ranking across the entire
plausible range, floor to stress, is unchanged. This does not say a cheaper
cost floor is an edge (Move 1's own caveat still applies); it says the
question the desk was worried about — "does the spread invalidate the
direction" — is answered no, without needing quote data to answer it.

### Move 5 — Hold the remaining alpha search
- **A5, A14, A6, A9 stay unrun for now** (A14 is "Expiry-cycle effects" —
  renumbered from its original "A12" label; see the note on IDs in §1). Not
  because the ideas are exhausted — A14 in particular has a real reason to
  differ — but because **every additional cell raises the multiple-testing
  bar for everything found afterwards.** At 123 declared cells the marginal
  exploratory cell plausibly costs more in multiplicity than it can return.
  (A12 and A13, in CLAUDE.md's later naming, were in fact run — see §1 — and
  neither justifies running A14 next; both closed a class rather than
  opening one.)
- **Resume when** there is data the previous cells never touched: measured
  spreads (Move 2, Move 7) or a different cost regime (Move 1). Earnings
  dates are now spent — A8 used them, and NSE's own record has a hard
  ceiling; see §6.

### Execution modelling — capacity over multiple sessions ✅ **DONE 2026-09-04, changed nothing**

`capacity_inr` assumed a round trip completes in one session. It now credits
`holding // 3` sessions per side, capped at 10 — build, hold, unwind. Defaults to
1, so nothing recorded moves without a re-run.

| hold | execution days | A8 trimmed capacity |
|---|---|---|
| 5 sessions | **1** | ₹449,575 — unchanged |
| 21 | 6 | ₹2,697,449 |
| 60 | 10 | ₹4,495,749 |

**No A8 verdict moved.** The shelved h5 cell holds for five sessions and gets no
credit at all, which is the honest property: this cannot be read as a rescue.

**And the reasoning behind it was partly wrong.** "Everything dies on capacity" is
not accurate — A8 at 500 names *passes* capacity and dies because it NEEDS 500
names, which is signal breadth, not fill rate. Where the fix will bite is a
monthly book like A2 (87-session hold, tenfold credit), whose documents predate
the field.

Passive posting was deliberately **not** modelled: fill rates cannot be validated
here and spreads are not reliably measurable on daily bars.

---

## 3. What is new since the catalogue was written

- **Daily lake widened from 50 to 2,442 NSE equities** — 4,291,838 bars,
  2015-09 → 2026-08. Covers the complete `type=EQ` set from the live master.
- **11 years of daily `NSE_INDEX` bars** backfilled for the hedge leg (4 indices).
- **Expired F&O history** — 101 NIFTY expiries, 2024-10 → 2026-09, 282 strikes per
  expiry at 1-minute resolution. Unblocks per-session option strategies only.
- **Rolled continuous futures** (`futures_series.py`) — never computes a return
  across a roll. Naive splicing would have invented ~1,300 bps/yr of fabricated
  return with a systematic sign.
- **Point-in-time liquid universe** (`liquid_universe.py`) — 1,162 names were
  members at some time; **596 are not members today.**
- **`benchmarks.py`** — the equal-weighted-universe benchmark A2c showed was
  missing. Its absence was worth ~860 bps/yr of false alpha.
- **`beta_hedge.py`** — rolling beta and a two-column futures hedge whose roll is
  visible as turnover (a single column rolls for free, hiding ~73 bps/yr).
- **`pairs_study.py` / `pairs_confirmation_study.py`** — A4 previously had no
  committed study module at all; its recorded result was unreproducible.
- **`portfolio_half_life_bars`** — the half-life the portfolio path never computed.
- **Per-column instrument cost classes** in `bar_backtester.py`, so a book can mix
  cash delivery (22.70 bps) and futures (6.10 bps) legs.
- **`confirmation50_daily_universe.txt`** — a disjoint 50-name universe for
  out-of-sample confirmation, overlap enforced in code.
- **Minute lake widened from 12 to 875–879 instruments (2026-09-07)** — the
  change that made A13 (cross-sectional intraday reversal) testable at all; a
  cross-section over 8 correlated names was never a cross-section. (A13's own
  universe is 875 names; the historical data-quality audit around the same
  date counts 879 raw instruments in the lake — a raw-lake-vs-study-universe
  distinction, not a contradiction, but the two figures are not identical and
  should not be quoted interchangeably.)
- **`bar_backtester.load_resampled_panels`** — reads one instrument at a time,
  resamples, and drops it before the next, rather than materialising the
  whole 875-name minute lake in memory (~18 GB) at once. Measured at ~200 MB
  for the full universe. This is the specific fix that made A13 possible.
- **The F&O 1-minute options lake is built** — 100 NIFTY weekly expiries,
  2,197 contracts, ~4.96M bars, 2024-09-25 → 2026-09-01. `option_spread_measurement.py`
  used it for Move 7. NSE extended the equity-derivatives session by 10
  minutes from 2026-08-03; cash still ends at 15:29, so every options session
  since then has no underlying print for its last ten minutes.
- **`pit_panel.py`** — a survivorship-free daily-bar price panel built from the
  bhavcopy archive's own corporate-action record (independent of Upstox's
  back-adjustment), with an ISIN-lineage map so a stock split is not counted
  as a delisting. Corrected A2c's attrition estimate from "well under 1%" to a
  measured **2.61%/yr** (still an upper bound, mergers not yet separated from
  failures) — A2c's conclusion survives the correction, with a smaller margin
  than recorded. This is what finally let `point_in_time_data=True` be said
  for a returns-based study — A8's h5 cell, 2026-09-07.
- **The brokerage model was corrected (2026-09-06)** — the header charged
  `min(₹20, 0.03%)` for every equity class; the broker's real rate has no
  percentage alternative for delivery or options (flat ₹20 only). Invisible
  above the ₹20 cap (the canonical bps figures elsewhere in this file are
  unaffected) but material below it — A8's small-book numbers and A12 both
  moved.
- **Gate defects #10 (span test) and #11 (confirmation-family benchmark
  collapse)** — see §4.

### Lake inventory

| Dataset | Coverage | Size |
|---|---|---|
| Daily equities | 2,442 names, 2015-09 → 2026-08 | 4,291,838 bars, 747 MB |
| Minute bars | **875–879 instruments** (widened from 12, 2026-09-07 — see note in §3), 2022-01 → 2026-08 | 344,053,677 bars (post-fix audit) |
| Daily indices | 4 indices, 2015-09 → 2026-08 | 2,723 sessions each |
| Expired F&O instrument history | 101 NIFTY expiries, 23 months | 282 strikes/expiry |
| **F&O 1-minute options** | 100 NIFTY weekly expiries, 2024-09 → 2026-09 | 2,197 contracts, ~4.96M bars |
| Rolled futures | 4 indices, 23 months | continuous, returns-exact |
| Bhavcopy archive | 2015-06 → 2026-09, 2,783 sessions | 3,812 names, 261 MB, tokenless |

---

## 4. Open defects in the gate set

Found by running the studies. **Eleven found, eleven fixed** — none currently
open. All are in `agents/research/alpha_candidate_ranker.py`.

| # | Gate | Defect | Found by |
|---|------|--------|----------|
| ~~1~~ | ~~`deflated_sharpe`~~ | **FIXED 2026-09-03 (Move 3)** — pools by family, cross-family charged in the threshold | A1, A2, A3, A11, A2b, A4 |
| ~~2~~ | ~~`capacity`~~ | **FIXED 2026-09-04** — per-leg against the book (`gross/instruments_held`), 2%-of-book fallback. 43 of 90 candidates now fail it | A2b |
| ~~3~~ | ~~`net_edge_bps`~~ | **FIXED 2026-09-04** — hurdle is `max(10 bps, risk-free over the hold)`: 10 at one session, 54 at 21, 155 at 60. Retroactive, because the holding period was already recorded. Fails `a8pead_h21_signed_neutral` and `h60_graded_neutral` immediately | A2, A8 |
| ~~4~~ | ~~`sample_size`~~ | **FIXED 2026-09-04** — 100 → 30 observations **plus** a 3-year out-of-sample span. Passes a monthly book with 70 decisions over five years; fails 5,000 trades inside one month, which the old rule allowed | A2 |
| ~~6~~ | ~~`deflated_sharpe`~~ | **FIXED 2026-09-04, and it changed nothing** — now given decision dates (951 for A8) rather than pooled trips (6,975). The DSR saturates at P = 1.0000 above n ≈ 700, so counting better does not tighten it. **The saturation is the real limitation and remains open** | A8 |
| ~~9~~ | ~~*(missing)*~~ | **FIXED 2026-09-04 — new gate 9 `era_stability`.** A8 sat at 7/8 failing only `point_in_time`, so finishing survivorship would have promoted it, while A8b had shown the drift is essentially post-2020. The walk-forward cannot ask this: it reserves the first half of the sample for training and never tests it. Silence fails; the weaker era must reach t >= 2.0 | A8, A8b |
| 7 | ~~`universe_benchmark`~~ | **FIXED 2026-09-04** — compared over the sessions the book was invested, with the always-invested figure still reported. Not an amnesty: `a8pead_h21_graded_longonly` still fails at −1,277.9 bps/yr while invested, t = −1.77 | A8 |
| ~~5~~ | ~~*(missing)*~~ | **FIXED 2026-09-04** — new gate 8 `universe_benchmark`. Explicit assertion; silence fails. Requires positive excess at t >= 2.0 | A2c |
| ~~8~~ | ~~`capacity`~~ | **FIXED 2026-09-04, and it LOOSENS the gate** — the minimum over every leg described a book's worst name, not the book, and penalised breadth. Now the thinnest leg after trimming the least tradable 10%, for books of 30+ holdings only; both figures recorded. Moves A8 from 6/8 to 7/8 | A8 |
| ~~10~~ | ~~`sample_size`~~ | **FIXED 2026-09-05 — THE ONLY CHANGE TO THE GATE SET THAT LOOSENS IT.** The 3-year span test would have failed every F&O study by construction (the expired-options record is only 23 months). A short-span route now exists: span ≥ 1 year **and** ≥120 distinct decision dates, both required, silence keeps the strict rule. Moved `a8b_era_late_h5_graded_neutral` from 6/9 `REJECT` to 7/9 `MORE_RESEARCH` — the one recorded verdict this defect changed | F&O studies generally; A8b's era cells specifically |
| ~~11~~ | ~~`deflated_sharpe`~~ | **FIXED 2026-09-07 — a one-trial confirmation family has a selection benchmark of exactly zero.** Relabelling a re-run as its own family was a mechanical way past the gate; it was already in the corpus, inflating the A8b era cells' pass to P = 1.0000 on a fabricated zero benchmark. Fixed by pooling a declared `confirms` lineage against its parent's trial pool. A second bug fixed in the same commit: an un-deduplicated re-run was double-counted as an extra trial rather than superseding its earlier document. **Net effect: the corpus's A8 family recount to 12 trials, benchmark 1.14; no recorded verdict moved, because the affected documents' Sharpes cleared even the corrected, much higher bar** | A8's pit-panel re-run, preparing an A8 confirmation |

**Do not change any threshold without sign-off.** These are the firm's risk
posture, not tuning knobs.

**`docs/gate_proposal.md` covers five of these** — #3, #4, #6, #7, #8, its
own "five flaws" — with the plain-English write-up for each. The other six
(#1, #2, #5, #9, #10, #11) came from elsewhere in the research log as they
were found. Documents predating a field keep the rule they were judged
under, except #3 and #11, both of which apply retroactively because neither
needs anything new re-measured (#3 because the holding period was already
recorded; #11 because pooling by lineage can only raise a benchmark, never
promote something that previously failed).

**One open limitation, uncovered by fixing #6 and not resolved by #11:** the
deflated Sharpe saturates at P = 1.0000 above roughly 700 observations, so
for any large-sample candidate the gate reduces to "is the observed Sharpe
above the selection benchmark". Counting observations, or trials, more
honestly did not tighten this, and it is not something a better count can
fix.

---

## 5. Data requirements summary

| Need | Unblocks | Source | Cost | Status |
|---|---|---|---|---|
| **L1/L2 quotes, forward** | B3 (quote half), B4 (~~A3 verdict~~ — retired 2026-09-07, MFT-018: A3 fails 5 other gates a spread measurement cannot touch) | Upstox Plus websocket (`full_d30`, 30 levels × 50 instruments) | **Free — already subscribed** | Not started; 3–5 months to usable sample. **Also no longer needed to answer the option-spread question** — Move 7 (2026-09-05) bounded it from bars alone and the direction survives its own worst case. |
| ~~Earnings dates~~ | A8 (PEAD) | NSE corporate announcements, undocumented `nseindia.com/api/*` | Free | **Fully resolved 2026-09-04/07.** Coverage was scoped and used (Move 4/4b, ~75,000 events, 2015-06 → 2025-02). Its *ceiling* is now confirmed rather than merely unproven: re-checked directly 2026-09-07, the record stops dead after the 2025 Jan–Feb season (2025 Mar–Jun sits at 4% of a season eighteen months later — a cliff, not a lag). A8 already used the full extent; no more exists short of a paid feed. |
| ~~Historical ticks~~ | ~~A3 without waiting~~ — retired 2026-09-07, MFT-018 | TickData.com — NSE L1 with bid/ask since 2012-01 | Leased licence, quote on request, institutional | Not pursued; moot now that A3 itself is retired |
| — | — | TrueData | ₹1,440–2,796/month, but tick history is only **5–20 days** | Useless for research |
| — | — | NSE Data & Analytics direct | **~₹20 lakh/year** | Out of scope |
| Delisted equity history | `point_in_time` gate | Not available from Upstox | Vendor, unpriced | **Partially resolved 2026-09-06/07** for daily-bar returns — `pit_panel.py` builds it from the free bhavcopy archive's own corporate-action record, and it is what closed A8's `point_in_time` gate for the first time in the programme. Still fully unavailable at minute resolution (A13 stays `point_in_time`=False for this reason). A2c showed the attrition rate is **not** binding for momentum even at the corrected 2.61%/yr figure; may bite pairs harder. |
| Point-in-time index membership | A7 | Not held | — | ~70 events anyway, below `MIN_OBSERVATIONS` |
| BSE data | A15 *(was "A13" — renumbered, see §1)* | Not held | — | Not pursued |

---

## 6. What would justify resuming the alpha search

Any one of:

1. ~~**Measured opening half-spread ≤ ~1.6 bps/side** → A3 becomes a live
   candidate...~~ **RETIRED 2026-09-07 (MFT-018).** This was wrong even on its
   own terms: A3 fails six of nine gates, and a spread measurement addresses
   only one (`net_edge_bps`). Its deflated Sharpe is P = 0.0006 against its own
   nine cells — a fixed property of having run nine correlated cells, untouched
   by any spread number. **A3 does not become live at any measured spread; do
   not list it as a resumption trigger.** See `CLAUDE.md`'s 2026-09-07 entry.
2. ~~**Earnings dates at 11-year coverage** → PEAD becomes testable with
   ~100,000 events, which breaks the sample-size wall that structurally
   killed A2.~~ **CLOSED 2026-09-07 — confirmed unavailable, not merely
   pending.** NSE's own filing record was re-checked directly and has a hard
   ceiling at the 2025 Jan–Feb season; A8 already used the full extent
   (~75,000 events). This is not a source that will fill in with time — it is
   the entire free record. Extending it needs a paid earnings-data feed,
   which is an operator/budget decision, not something more research time
   closes.
3. **A materially lower cost floor in MCX or currency** → reopens the fast
   strategies that died on 4.00 bps. Still open, though narrower than it first
   looked: Move 1b found the MCX/currency data ceiling is structurally ~1 year
   (contracts list ~11 months before expiry and the API does not serve expired
   ones on these segments), so even a confirmed cost win here would face the
   same short-sample problem A8's confirmation route now faces.

**Only item 3 is genuinely open.** Item 2 is not "remaining", it is closed —
confirmed impossible rather than merely unfinished. The honest position is
that this desk has tested the standard quant-equity families and none
survives its cost structure, its data, or an out-of-sample check, and the one
family that came closest — A8 — is blocked by a data ceiling, not by
unfinished research.

---

## 7. Standing rules this programme established

Written here because each was learned by getting it wrong first.

- **Emit a document for every configuration tried, before looking at results.**
  A trimmed candidate list is the one way to make the multiple-testing correction
  lie — the same candidate went from P(skill) 0.9865 to 0.2494 purely because the
  trial count became honest.
- **A large net edge on a small sample is the signature of noise.** Rank by
  deflated probability, never by edge.
- **Score a long-only book against an equal-weighted hold of its own universe,**
  never against an index.
- **Measure a diagnostic over what the book traded, not what it declared.**
- **An absent measurement is not a failed test,** and the ranker cannot tell them
  apart. Fixing a diagnostic to see what it says is not the same as fixing it to pass.
- **A confirmation test is worthless unless nothing may be tuned, and that has to
  be enforced in code** rather than intended.
- **Write the prior down before the run.** A4b was expected to fail; recording
  that first is what made the result informative instead of a surprise to explain away.
- **If a study is not committed, its result is not evidence.** A4's headline rested
  on a run nobody could reproduce, and it did not survive being written down.
- **A confirmation is not its own hypothesis family — it inherits its parent's
  trial pool.** A one-trial family has a selection benchmark of exactly zero;
  relabelling a re-run as a fresh family passes the deflated Sharpe for free.
  Gate defect #11 closed this by pooling a declared `confirms` lineage against
  its parent's trials — found while preparing an A8 confirmation that would
  itself have exploited it.
- **Check the gross before blaming cost.** A13's headline −30.24 bps net edge
  looked like a cost verdict; the gross was ~1 bps/session against a >10 bps
  hurdle, so it failed even before brokerage — and most of the net figure was
  itself a small-book slicing artifact (₹5M over 316 legs, well below the
  flat-fee breakeven), not evidence about the strategy.
- **A live research log's own numbering is not automatically consistent with
  an earlier catalogue's.** CLAUDE.md reused this file's `A12`/`A13` labels for
  two unrelated later studies without checking what they already meant here.
  Caught only when this file was refreshed against CLAUDE.md line by line
  (MFT-113) — a reminder that an index and its source narrative can drift
  apart in ways a "last updated" date alone will not surface.

## 8. Triage of the daytrading.com HFT strategy list (2026-09-30)

Source: https://www.daytrading.com/hft-strategies (38 strategies, read 2026-09-30). An earlier review the same day, cited in `docs/mft_readiness/evidence/mft-181-2026-09-30.md`, existed only in session chat. This is the durable version.

The constraints judged against: no DMA or co-location; a ~45 ms broker round trip; 10 orders/s, and 40/min on Flattrade (MFT-186); the statutory cost floor (3.5 bps intraday at ₹10L since MFT-189). **Zero brokerage changes none of the rejections below.** Every intraday family measured here had gross edge ≤ ~1 bps.

| Verdict | # and strategy | Reason |
|---|---|---|
| **Out: illegal or unavailable in India** | 8 momentum ignition, 9 quote stuffing, 10 flash orders, 11 spoofing/layering, 13 regulatory arbitrage, 22 dark-pool detection, 25 rebate arbitrage, 31 regulatory latency arbitrage, 34 quantum, 35 intermarket sweep orders | Manipulative under SEBI PFUTP; no dark pools, flash orders or retail maker rebates in India; ISO is a US Reg NMS construct |
| **Out: needs co-location or sub-ms latency** | 1 market making, 4 triangular FX arbitrage, 5 and 29 latency arbitrage, 17 tick-data patterns, 18 microstructure noise, 19 co-location, 23 cross-exchange NSE/BSE arbitrage, 30 microsecond trading | Continuous quoting is impossible at 40 orders/min; the edges live in milliseconds |
| **Out: measured here** | 7 order-flow prediction, 15 order-book imbalance, 24 liquidity detection, 26 iceberg detection | Proxy test of 5 order-flow strategies: gross within ±0.6 bps of zero, below costs; tick data not bought (2026-09-23) |
| | 3 statistical arbitrage, 27 pairs | A4 inverted on confirmation; bank pairs closed |
| | 16 mean reversion | A3, A3b, A13 closed by measurement |
| | 38 options volatility | A11/A11b: premium real, hedge costs more; A12 closed |
| | 6 event arbitrage | A8 PEAD shelved (fails point_in_time; not shortable where it works); A15 insider REJECT (not shortable; feed stopped) |
| | 2 index arbitrage | In India the cash-futures trade earns about the repo rate (arbitrage-fund returns); the net-edge hurdle is 6.5%/yr, so it fails by construction |
| | 33 weather | MCX history is ~1 year deep (Move 1b) |
| **Methods, not strategies** | 20 signal-based, 21 ML/AI, 32 sentiment | 20 and 32 need point-in-time news/social history, which the desk does not hold |
| **Worth pursuing** | 12 VWAP, 14 TWAP, 28 volume prediction | Execution, not alpha. MFT-036 deferred slicing because ₹20 per child order cost more than it saved; at ₹0 (Flattrade) it can pay on a2mom rebalances. Started 2026-09-30 |
| | 36 ex-dividend drift | Long-only cash avoids the shortability wall; corporate actions are in the lake. Needs a new-family approval and point-in-time announcement dates |
| | 37 ETF premium/discount to iNAV | ETF delivery is the cheapest cash product (2.6 bps). Historical iNAV is not stored: a data question first |

Also on the candidate list from the earlier review: bulk/block-deal drift.
