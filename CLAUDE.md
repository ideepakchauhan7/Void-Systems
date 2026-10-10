# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

VOID SYSTEMS is a safety-critical trading system for Indian equity/F&O markets (Upstox broker). Treat it as such even in paper mode. `AGENTS.md` holds the operator safety contract and session commands; `README.md` holds the full config-key table and risk-check list; `void-systems/docs/runbook.md` holds operational procedures. This file covers what those don't: the cross-cutting structure you can only get by reading several files at once.

**The research log moved out of this file on 2026-09-25.** Every study, gate change and approval (70 entries, 2026-08-30 → 2026-09-24) is in:
- Notion: **VOID SYSTEMS Research → Research Log** (https://app.notion.com/p/cea68211e71b45c88ce409def07d10f3), one row per entry, filterable by Family, Kind, Status and Verdict;
- `docs/research_log.md`: a verbatim copy, greppable offline. **This copy is authoritative if the two ever disagree.**

Read the relevant entries before starting research on any family, and before changing a gate. New entries go in both places (see "Research log" below).

## Where things live

| What | Where |
|---|---|
| Backlog (MFT-NNN items) | Linear, project [MFT Readiness](https://linear.app/coderedcorp/project/mft-readiness-0f25b612d139); how to work it is in "MFT readiness backlog" below |
| Phases, milestones, standing rules | `docs/mft_readiness/MASTER_PLAN.md` |
| Research log | Notion [Research Log](https://app.notion.com/p/cea68211e71b45c88ce409def07d10f3) under the page [VOID SYSTEMS Research](https://app.notion.com/p/3e63c0edd02181fc9bd2ddc371acf9f6); offline copy `docs/research_log.md` |
| Gate-change write-ups | `docs/gate_proposal.md` |
| Strategy catalogue (untested ideas, data sources and prices) | `docs/research_status.md`; its status column is frozen at 2026-09-07, so current status is the table below |
| Approvals and evidence | `docs/mft_readiness/{evidence,core_edit_authorizations,phase_gate_approvals,promotion_evidence_pack}/` |
| CI | GitHub Actions: `.github/workflows/build-and-test.yml` (diagram `docs/ci_pipeline.md`), `core-edit-authorization.yml` (PRs only) |
| Research pipeline (Jenkins) | `Jenkinsfile.research`, `infrastructure/ops/scripts/jenkins_research.py`, `docs/jenkins_research.md`. Review-only: reruns the frozen corpus and A2 diagnostic, never creates families, promotes or trades |
| Operations | `docs/runbook.md`, `AGENTS.md`; SEBI registration `docs/sebi_algo_registration.md` |
| Browsing the lake (SQL, charts) | DuckDB warehouse built by `research/data/research/lake_warehouse.py` into `research/data/lake/warehouse/lake.duckdb`; Metabase on `127.0.0.1:3000` reads it, started with `runtime/metabase/start.sh`. Both are for humans only, and neither is in git (`runtime/` and `lake/` are ignored) |
| Option order-book recording | `research/data/research/quote_recorder.py` (MFT-223): Upstox WebSocket V3, about 400 keys (50 at 30 levels), raw frames under `research/data/lake/option_feed/` plus ClickHouse `void_md` on 127.0.0.1:8123 (`void-clickhouse.service`, `void-quote-recorder.timer` weekdays 09:14). Read-only market data; the engine never reads it. The desk terminal shows it in views 8 CHAIN and 9 LIQUIDITY (MFT-225, `market_data.py`/`md_views.py`, ClickHouse user `terminal`). Runbook § Option Order-Book Recorder |
| NSE pre-open auction recording | `research/data/research/preopen_recorder.py`: liquid-500 EQ in `full` mode, weekdays 08:58 → 09:14:00 (`void-preopen-recorder.timer`, stops before the option recorder connects), raw frames under `research/data/lake/preopen_feed/`; `decode --date D` → parquet. Read-only market data, for the A1 morning-auction study (research log 159). Runbook § Pre-open Auction Recorder |
| NSE corporate announcements and board meetings (history) | `research/data/lake/normalized/corporate/{announcements_raw,board_meetings,earnings_dates,…}/`, 2015-09 → 2026-10, written through `backfill.py`'s path (catalog + backfill state). `load_latest_lake_records()` reads only the newest window; read every window to get history (e.g. `research/notebooks/a1_overnight_explore/a1_events.py::read_platform`) |
| Mutual fund NAVs and returns (any Indian scheme) | `research/data/research/mf_data.py`: `search "<name>"` for scheme codes, `stats <code...>` for 1/3/5/10-year CAGR, max drawdown with dates, volatility, calendar years. History from api.mfapi.in (AMFI mirror), latest NAV cross-checked against AMFI `NAVAll.txt`; cache in the gitignored lake. **Quote fund returns from this, never from memory or articles.** Not used by any study |
| Code navigation | graphify (see the last section) |

## This is a mid-frequency desk, not an HFT desk

The repo has HFT ancestry — SPSC rings, `rdtsc`, cache-line alignment, `mlockall`, `SO_BUSY_POLL` — but the firm does not have DMA or exchange membership, so FPGA and colocation are off the table. Order flow goes through the Upstox retail API. **Do not propose, request, or implement latency work as a route to profitability.** The binding constraints are economic, not computational:

| Constraint | Value | Consequence |
|---|---|---|
| Broker order round trip | ~45 ms | ~150,000× slower than an FPGA desk; nanosecond tuning is invisible here |
| Order rate cap | 10/sec (50/sec if SEBI-registered) — but **500/min and 2,000/30min for both** | Continuous quoting is impossible; this is a shared global budget. Sustained throughput is ~1.1 orders/sec either way. See `docs/sebi_algo_registration.md` |
| Round-trip cost floor | 3.5 bps equity intraday, 5.6 futures, 22.5 delivery, 2.6 equity ETF delivery, 23.6 options **on premium**; 0.1 currency futures, 1.7 commodity futures (Flattrade rates since MFT-186/189) | At ₹10L a leg; add spread and impact on top. Delivery at ~₹37k legs is 28.6 (the ₹20 + GST DP charge per sell) |
| **Minimum viable edge** | **>10 bps per round trip** | A floor for SHORT holds in NSE equity. The gate scales it with holding period (see gates below); in MCX metals or currency the equivalent is ~1–3 bps |

**What the evidence says about holding period.** "Mid-frequency" was the design intent. Every per-session and minutes-to-hours strategy tested (A1, A3, A3b, A12, A13, the order-flow scalps: 30+ cells) died on the cost floor or had no gross edge. Everything that survived costs holds for days to months. Reason from the studies, not the label.

**Costs.** `strategies/costs/india_transaction_costs.h` is the **single source of truth**; the backtester (`BacktestCostModel`), research (`SlippageModel::transaction_cost`) and the Python mirror `data/research/india_costs.py` all follow it, and `tests/unit/test_india_costs.py` fails if the mirror drifts. Change a rate in the header first. Never hardcode a rate elsewhere. Things that are easy to get wrong:
- **Options cost is on premium, not notional.** Per unit of underlying a straddle round trip is ~0.5 bps of notional, the cheapest thing on the desk. What costs money is delta-hedging (4–8 bps) and the spread.
- **Broker is Flattrade (MFT-186, decided 2026-09-30): brokerage is nil in every segment**, and **a DP charge of ₹20 + GST is paid per scrip sold from demat** (delivery and ETF delivery; MFT-189, charged per sell order). Under Upstox brokerage was flat ₹20 delivery/options, min(₹20, 0.10%) intraday, min(₹20, 0.05%) futures. **Documents keep the rates they were judged under**: every committed document was costed at Upstox brokerage without DP until re-run. The paper engine's own `brokerage_per_executed_order` (config) still models the executing broker, Upstox, until the Flattrade gateway (MFT-190) is live.
- 2026-04-01 Budget rates are baked in (futures STT 0.05%, options 0.15%). Older F&O figures are stale.
- `DEFAULT_SLIPPAGE_BPS` = 2.0 is an assumption, not a measurement. Candles carry no bid/ask.

`max_orders_per_second` and `burst_orders` are pinned to `10` to match the broker cap; raising them produces rejections, not throughput.

Where effort pays here: research validity, cost modelling, execution scheduling, portfolio construction. Not the hot path.

## Research programme: where it stands (2026-09-27)

120 cells (one `alpha_name` each, every cell its own pipeline) in 19 trial pools, registered in 14 folders under `research/strategies/`, from the documents in `void-systems/research/data/analytics/`. Detail and numbers for every row are in the research log.

| Strategy | Best result | Status |
|---|---|---|
| **A2 momentum (long-only, 12-1 quintile, raw and risk-adjusted)** | Selection excess +7.5 to +10.1%/yr over an equal-weighted hold of its own universe, on 5 readings and 3 universes; point-in-time; capacity 89× at ₹5M | **`MORE_RESEARCH` 9/10**: fails only `deflated_sharpe`, **P = 0.9334** vs 0.95 since MFT-185 (0.99737 before, at 19 families), re-run at Flattrade rates + DP on the MFT-180 fixed panel, `--end-date 2026-09-04` (2026-09-30, MFT-179/189, log 121; 0.8971 at Upstox rates, 0.8850 before MFT-173), scored since gate defects #16/#17 (2026-09-27, log 101) on its net out-of-sample selection excess per rebalance (A2 pool 17 trials). It was 0.941 on total return with per-trade moments. **The published ranking is `OK` again since MFT-179 (2026-09-30)**: the successor candidate-PIT protocol (`candidate_pit_quality_20260930`) is approved and a2mom is `RESEARCH_CLEAN` on its own route (a2rav stays `PARTIAL`, Tata Motors DVR). **a2mom is `PILOT_ELIGIBLE`** (MFT-153 floor 0.90), 11/12 with the MFT-170 gates: worst trailing-12-month excess −7.98% (limit −12.5%), and P 0.9108 at the 10 bps/side cost stress, which is what the pilot floor reads. Nothing is `PAPER_TRADE`. **Fragile:** the margin over the floor is 0.011 at the stress, and the same study ended 2026-09-16 reads P 0.7950 (log 121, 122). **Re-scored 2026-10-01 (MFT-202, log 135): P 0.8723, stressed 0.8194 at Upstox rates. The pre-declared kill criterion fired and the pilot route (MFT-153) has ended**; the figures before this sentence are history. The package panel, aligned folds and the folder-keyed pool (A2b joins, 29 trials, SR0 0.1925) applied; the effective trial count is retired (MFT-213). Eligibility registers nothing (MFT-022, MFT-102 still stand). A2h residual momentum (MFT-166, log 102) was REJECT 6/10: the edge is not the idiosyncratic part. Its whole-book drawdown (31.8%) breaches the 25% book lock; see the MFT-168 proposal (log 104). The family's highest P is now the dollar-neutral 12-1 cell (0.9176), whose short leg cannot be borrowed. Frozen forward holdout since 2026-09-17, refreshed weekdays 20:45 by `infrastructure/ops/scripts/momentum_forward_refresh.sh` under the systemd user timer `void-momentum-forward-refresh.timer` (MFT-154; catches up at boot, since the machine is often off at 20:45 and the old cron entry never fired). Pilot-deployment route proposed as MFT-153. Before #15: 4 documents passed after gate defect #14 (2026-09-17); the candidate-scoped PIT gate leaves 1 promotable, `a2mom_12m1_quintile_longonly` (log, 2026-09-21). Nothing registered: MFT-022 needs a Head-of-Trading-approved evidence pack, then 5 clean paper sessions |
| A8 PEAD (h5, graded, neutral) | +35.5 bps pit, survives a matched control almost untouched | 8/9, fails deflated Sharpe; no confirmation data exists (NSE results feed stopped 2025). Not shortable where it works. Shelved |
| A15 insider disclosures | Matched-control spread +110 to +350 bps per 60 sessions at 500 names | REJECT as declared; the real effect cannot be shorted in names 200–500. Feed stopped 2026-04-30 |
| A4 pairs (NIFTY 50, same sector) | +55 bps own universe | Inverted on confirmation (−57.6 bps). REJECT |
| A1 overnight, A3 gap fade, A3b, A12 intraday straddle, A13 intraday reversal, order-flow scalps | Gross edge ≤ ~1 bps per session, or all of it in the opening print | Closed by measurement |
| A17 NIFTY turn-of-month (MFT-147) | +59 bps gross a window in 2021–26, matched-control excess t = 2.01; nothing in 2015–20 | REJECT 8/12 as a margined book (MFT-250, 2026-10-09, log 156): granularity now passes on margin (10 lots, ₹1.64L margin a lot, 2.9× exposure), deflated P 0.976 and the universe benchmark pass; fails era_stability, signal_half_life, drawdown on margin (69%, worst session −17.2% on 2024-06-04) and cost_stress. Forward data only: shadow ledger `tom_shadow_ledger.py` (weekday 16:30 systemd user timer `void-tom-shadow-ledger`, no orders) from 2026-09-26 |
| A18 NIFTY expiry-cycle on NIFTYBEES (MFT-184) | Monthly expiry week: test excess −61.9 bps per window, t −2.09 (wrong sign); weekly expiry day −6.9 bps, t −1.44 | REJECT 4/10, both cells; fail the MFT-181 net-edge screen, so no forward ledger. Closed (log 117) |
| A19 delivery accumulation (MFT-195) | One declared cell: top quintile of the liquid 500 by abnormal delivery share, long only | REJECT 9/12 as predicted (log 125): excess +1.88 %/yr t 1.32, OOS −0.078/obs, deflated P 0.27. Correlation with a2mom's excess −0.46 (observation only). Data: NSE delivery files 2015-06 → 2026-09 in the lake |
| A20 ETF discount to NAV (MFT-230) | One declared cell: top quintile of liquid domestic equity ETFs by NAV(t−1)/close(t−1) − 1, daily, long only | REJECT 6/12 (log 151): gross excess +9.33 %/yr t 2.82, but OOS net −0.0155/obs, deflated P 0.29, capacity ₹27,679 per leg (the discount lives in thin units). Closed; no variants. AMFI NAV history 2015-06 → in the lake (`amfi_nav_backfill.py`) |
| A16 delayed FII index-futures positioning (MFT-146) | Test-period slope on x t = +0.06; book −23.3 bps per round trip | REJECT 2/10; the preregistered forecast is absent, so the stop rule closes it. Not point-in-time (report vintages unverified). Re-run as a margined book (MFT-250): 3/12, still REJECT |
| A11/A11b straddles, Move 1 MCX/currency, A14 betting-against-beta, bank pairs | Premium real but hedge costs more; one year of MCX data; BAB IC t = 0.26 | Closed |

**The recurring wall:** four families (A2c, A8b, A15b, A8d/e) found real cross-sectional alpha that lives in names ranked ~200–500 by liquidity. India has 46 SLB-eligible stocks and 210 single-stock futures, and the cheapest SSF lot is ₹303k against ~₹37k per leg at this desk's ₹5M book. **Before approving any new cross-sectional equity family, check the effect inside the 210 SSF names (`fno_eligibility.ssf_member_mask`) and at the number of legs the book can hold.** Long-only cash equity escapes this, which is why momentum is the survivor.

## Research gates (`agents/research/alpha_candidate_ranker.py`)

Eleven core independently mandatory gates, no weighted score; a missing field fails its gate. Evidence that carries a `risk` or `cost_sensitivity` block, or is dated from 2026-10-01, also needs the MFT-168 drawdown and 10 bps/side cost-stress gates (12–13, MFT-170); older absolute books are checked against recorded drawdown, while older relative books retain their original rules. `PAPER_TRADE` needs every applicable gate; survivors rank by deflated-Sharpe probability, never raw Sharpe. Thresholds live at the top of the module and **changing one is a change to the firm's risk posture**, needing named approval recorded in the research log first.

1. `net_edge_bps` — hurdle `max(10 bps, 6.5%/yr × holding period)`: 10 bps at one session, 54 at 21, 155 at 60.
2. `deflated_sharpe` — trials pooled per strategy (`study.strategy`, or the legacy `hypothesis_family`/`study` label), required P = 0.95 for every document. **Since MFT-185 (2026-09-30) there is no cross-strategy correction**: the Bonferroni/Benjamini–Hochberg rule (MFT-150) is gone, so a strategy is deflated only for the cells it tried itself and adding one never moves another's score. Before it the required P read 0.99737 (19 families, k* = 0; 0.99722 at 18). **Scored per observation since gate defect #15 (2026-09-26)**: the annualised Sharpe and its trial pool are divided by √(observations per year) (`per_observation_scale`) before the Mertens/Lo statistic, which counts n in observations. Documents without `test_span_years` keep the old basis until re-run, and the gate detail says which basis applied. **Since gate defects #16/#17 (MFT-165, 2026-09-27)**, a document's `deflation_series` block (per-observation Sharpe, n, skewness and kurtosis, all on one series) is what gets scored, for the candidate and for each trial in its pool. Rebalance books default to the net return per rebalance period. Long-only books declare their out-of-sample selection excess over their own universe (`momentum_study.oos_selection_excess`). Before this, the moments came from pooled per-name trips and the Sharpe from total return. A document with `confirms: <parent>` is pooled with its parent (a one-trial pool has benchmark 0). Newest document per `alpha_name` supersedes. `independent_observations` defaults to decision dates, not pooled trips.
3. `purged_walk_forward` — test Sharpe retains ≥ 70% of train; embargo ≥ 1 bar; a non-positive train Sharpe fails.
4. `sample_size` — ≥ 30 observations over ≥ 3.0 test years, or ≥ 1.0 year with ≥ 120 distinct decision dates.
5. `signal_half_life` — IC decay (not signal autocorrelation) with IC t ≥ 2.0, matched to the hold.
6. `capacity` — capacity per leg ≥ book / instruments held (else ≥ 2% of book); trimmed 10% for books of ≥ 30 legs, strict minimum for pairs.
7. `position_granularity` — ≥ 10 units (shares or lots) per leg; scored only when `min_position_inr` is reported. Futures studies must pass `lot_size × price`.
8. `point_in_time` — caller attests survivorship-free prices and universe (`pit_panel`); silence fails.
9. `universe_benchmark` — beats an equal-weighted hold of its own universe at t ≥ 2.0 (while exposed, for event books), or declares it inapplicable with a reason; silence fails.
10. `era_stability` — both halves positive, pooled t ≥ 2.0, and the halves do not differ (Welch |t| < 2.0). Documents without per-era `mean_bps`/`n_periods` keep the old rule (weaker half t ≥ 2.0).
11. `confirmation` — a confirmation that fails a gate its parent passed demotes the parent. Silence does not fail. Every document is scored, so an ineligible confirmation still counts.
12. `drawdown` (MFT-168/170, `risk_cost_gates.py`) — on the deflated series S, daily, additive on tested capital. Relative books (selection excess): worst trailing-252-session change > −12.5% (the MFT-153 relative stop). Absolute books: drawdown < 25% and worst session < 7% (delivery) / ₹15,000 (intraday). Long-only studies pass S day by day (`momentum_study.daily_selection_excess`).
13. `cost_stress` (MFT-168/170) — at 10 bps slippage a side, `net_edge_bps − (10 − s₀)·F` beats gate 1's hurdle, and a passing `deflated_sharpe` must not flip (Sharpe shifted by (10 − s₀)·T/σ). The pilot floor is read at the stress. F and T are in the document's `cost_sensitivity`.

**Documents keep the rule they were judged under**; a study must be re-run to be re-scored, except where the change needs nothing new measured (defects #3, #11, #14).

**Strategies are independent, each with its own pipeline (MFT-185).** The unit is the **cell**: one frozen rule, one `alpha_name` (Head of Trading, 2026-09-30). `research/strategies/<slug>/strategy.json` names a pool's `study.strategy` labels and study modules; the pool is only the cell's deflation benchmark. `python -m strategies list` lists every cell; `python -m strategies rank <slug|alpha_name>` (or `alpha_candidate_ranker.py --strategy <slug>`) ranks one pool or one cell and gives the same rows as the full ranking. A cell that passes the screen and is approved for forward testing gets `research/strategies/<slug>/cells/<alpha_name>.json` (universe, data-quality route, cost class, forward ledger, engine budget). **With a manifest, the cell's data quality is its own route only** (`candidate_scoped_pit`, or `historical_lake`: a scoped audit, `historical_data_quality_gate.py --cell-out ... --instruments-file ...`), never the platform-wide verdict, and a `data_quality_hold` fails it closed (a2mom carries MFT-179's). **Benjamini–Hochberg across strategies stays at the MFT-181 forward stage**; only the backtest-stage correction is gone. Per-strategy engine budgets are designed in ADR 0004, not built. Gates, costs, lake loaders and `pit_panel` are shared and imported, never copied. Study modules stay in `research/data/research/` because the a2mom forward holdout hashes them by path. A new strategy is registered by adding its folder and a named, dated Head of Trading approval line to "Approvals" below *before* any document is emitted (MFT-181 registration); `tests/unit/test_strategies.py` fails on a document no strategy claims. Registering one no longer raises the bar for any other. This replaces MFT-016's frozen family count, and is the register MFT-181 calls for. **Since MFT-193 (2026-09-30) a registration also records the strategy's gate power**: `python -m agents.research.alpha_statistics --power <plausible net IRs> --n <OOS observations> --per-year <obs/yr> [--sr0 <pool benchmark>]` (run from `intelligence/`; `--required` defaults to 0.95). Below 20% at the threshold it would be judged under (0.95, or the 0.90 pilot floor for a long-only slow book), the strategy is not registered: it cannot pass even if its edge is real. At a2mom's shape (n 70, 12.4/yr, SR0 0.16) a true IR of 1.1 passes 34% at 0.95 and 48% at 0.90 (4.8% at the old 0.99737; log 120).

## Research rules that were each learned the hard way

Names in brackets are research-log entries; search `docs/research_log.md` or the Notion database for the detail.

- **Declare every cell before looking, emit a document for each, and write the prediction into the module before the run.** A trimmed trial list is the one way to make the deflated Sharpe lie (A4).
- **A large edge on a small sample is the signature of noise.** Rank by deflated probability, not edge.
- **A study that is not committed is not evidence.** A4's uncommitted result did not reproduce.
- **A confirmation must tune nothing**: `declared_cell()` raises on configurations the parent never ran; disjointness is a hard check in code. Record: 2 replications, 1 inversion.
- **Never read a post-hoc slice as a candidate.** Sensitivities (cost sweeps, universe sweeps) go to a scratch directory, never `data/analytics/`.
- **A position decided on bar t earns bar t+1.** A 15-minute bucket's close is its last print, up to 14 minutes after its label (A13 exit bug).
- **Score long-only books against an equal-weighted hold of their own universe**, not an index. The breadth premium is ~860 bps/yr (A2c).
- **Use a matched control in event studies** (same session, universe, trailing-return quintile). It reversed A15's reading and validated A8 (A15b, A8d).
- **Upstox candles are back-adjusted, bhavcopy prices are raw.** Never mix them. Anything keyed to absolute price level has lookahead. Filter Diwali Muhurat before computing ADV.
- **ISINs change on splits; symbols change on renames.** Neither alone measures delisting. `pit_panel` links both.
- **The lake has corrupt prints the DQ gate passes** (209 bars in 4.3M wrecked two-thirds of A8's grid). Use `drop_impossible_names` for long-hold cross-sectional books.
- **Pin the universe** with `--universe-file`; studies resolve it from the lake at runtime, and widening the lake silently redefined A1. Compare results only when `universe_fingerprint` matches and both documents carry `panel_columns_fingerprint` (MFT-208, 2026-10-04: names priced in the window; older documents hashed every panel column, which moved with new listings and could not tell windows apart).
- **Count round trips per instrument for continuously held books**; feed decision dates, not pooled trips, as observations.
- **Futures: never compute a return across a roll** (`continuous_series`, `continuous_minute_series`). Rolled levels are synthetic, so capacity needs the `scale.json` sidecar.
- **Unbounded rolling betas produce nonsense**: need 100 of 126 sessions and discard |beta| > 3 (A2b).
- **Corwin-Schultz and Abdi-Ranaldo fail at the open, on daily bars, and on options.** The tick floor is the only reliable spread bound here.
- **On 1-minute bars check open-to-close autocorrelation** before reading a negative IC as reversal; close-to-close is bid-ask bounce.
- **Check every gate a measurement could move before scoping it** (A3 quote recording would have bought one gate of six).
- **Before adding a trial to a pool with a passing candidate, compute its effect on the incumbent's benchmark** (A2g).
- **A gate change is done only when the documents reach it.** Check every cross-document gate after adding an eligibility filter (#11 and #13 both shipped inert).
- **Never change a measurement rule in the session whose own candidate it would decide.** Propose it; someone else approves.
- **A frozen forward holdout pins its source files by sha256** (`momentum_study.py`, `momentum_signal.py`, `liquid_universe.py`, `pit_panel.py` for a2mom) and its observer fails closed on a mismatch. Editing one needs a Head-of-Trading-approved amendment to the protocol in the same change; `tests/unit/test_frozen_holdout_sources.py` fails otherwise. MFT-165 and MFT-170 each broke it unnoticed.
- **Before pointing a gate at a new instrument class, ask which equity assumptions stop being free** (granularity, expiry, roll, margin).
- **A futures or short-option position costs its margin, not its contract value** (MFT-250). One NIFTY lot is ~₹14.5L of exposure (lot × price: P&L, statutory charges, hedge ratios and risk all move on it) but needs ~₹1.64L of margin (Upstox, 2026-10-09). Never call the contract value the cost of a lot, and never size a futures book as unlevered cash: declare a `margined_book` (`data/research/margined_futures.py`, MFT-221 P4) with real margin (the newest daily `margin_snapshot.py` reading, weekday 14:30 timer `void-margin-snapshot`), the lots held, and drawdown on margin capital at that leverage over a sample spanning the 2020 crash.
- **NFO/BFO sessions run to 15:39 since 2026-08-03; cash ends 15:29, except that cash stocks with derivatives close by auction since the same date** (Closing Auction Session, SEBI HO/47/11/11(3)2025-MRD-POD2/I/2765/2026; MFT-227): continuous trading stops at 15:15, orders 15:20–15:30 within ±3% of the 15:00–15:15 VWAP, matching 15:30–15:35. In the minute lake those ~210 names show flat zero-volume bars 15:15–15:27 and the auction print at 15:28/15:29; **never read those bars as tradable prices.** The historical DQ gate reports them (`metrics.closing_auction`) and does not fail on them. The engine still assumes continuous trading to 15:30 (MFT-228, CORE-AUTH). A delta hedge cannot be struck after 15:15 in a CAS name.
- **Short/expired history**: expired F&O from 2024-10 only (token needed, expires daily); MCX/currency ~1 year max, no expired API; most Upstox market-info endpoints keep weeks, not years; fundamentals are not point-in-time.

## Data

- Daily lake: 2,442 NSE equities 2015-09 → 2026-08; minute lake: 875 names 2022-01 →; F&O 1-minute options and rolled futures under `lake/normalized/{options,futures}/`, deliberately outside `market_data/`. `data/lake/` is gitignored.
- Backfill: `data/research/intraday_backfill.py` (1-minute, one month per request) and `backfill.py` (daily). `--segment` alone does **not** widen the universe; pass `--instrument-keys`. Public candles need no token; the shared quota is 2,000 requests / 30 min (1.11 rps), so two backfills cannot run together.
- **Pre-2015 raw bhavcopy (2000 → 2015-05) lives in `research/data/lake/reference/bhavcopy_pre2015/`, deliberately apart from the default root.** `pit_panel.py` and the 20:45 forward refresh read the default root, so moving these files there would put unadjusted prices (PREVCLOSE is never adjusted; there is no ISIN before ~2011) into every study and the holdout hash. The price-file-only adjuster (`bhavcopy_implied_actions.py`) FAILED its bound (MFT-169, log 105), so none of it is evidence yet.
- **`pit_panel` defects fixed 2026-09-28 (MFT-173):** a subject carrying both bonus and split now gets both factors (BAJFINANCE had −79.6% on 2016-09-08), actions apply only to entities trading across the ex-date (SSWL, CUPID and others had false −50% to −80% days), and `validate_against_lake` matches every ISIN an entity held. 13 name-days in 12 entities changed; panel hash `094b1cbc…`. NSE rows with no footprint in the raw bhavcopy are excluded by name in `pit_panel.EXCLUDED_ACTIONS` (one so far: GATECH 2017-01-10). The previous panel is in `runtime/mft173_panel_backup_20260928/`. **Fixed 2026-09-29 (MFT-180):** a bonus and a split filed as two rows on one ex-date both apply (de-duplicated on date, kind and factor); 6 false −40% to −50% days removed (GPIL, 360ONE, CGCL, LINC, NAZARA, BHARATRAS), each now matching the Upstox lake. Previous panel in `runtime/mft180_panel_backup_20260929/`. Demergers and rights issues are not adjusted at all (documented limitation). `research/notebooks/mft179_pit_validation.ipynb` §B lists every remaining single-day move of −45% or worse.
- Survivorship-free prices and universe: `pit_panel.py` (from the NSE bhavcopy archive, `bhavcopy_backfill.py`); studies use `--price-source pit`.
- Loading wide intraday panels: `bar_backtester.load_resampled_panels`, not `load_bars` (memory).
- **The DuckDB warehouse is a disposable, read-only copy for browsing. Studies never read it**; they read the lake through `load_bars`. Rebuild it with `.venv/bin/python -m data.research.lake_warehouse` (`--force` rebuilds everything, `--demo` runs a self-check). It keeps IST wall-clock timestamps and resolves duplicates the way `load_bars` does, and it is capped at 4 threads and 3 GB so it can run beside a paper session. Rolled futures and MCX/NCD levels in it are synthetic (base 100); only their returns are real.
- **Upcoming corporate actions (MFT-176) live in `research/data/lake/reference/corporate_actions_upcoming/`, never in `corporate_actions/`**: `pit_panel` applies every action in its root, so a future ex-date there would rescale the panel and the holdout hash before it happens. `basket_replay.py prepare` refuses a session when a held delivery name has passed a bonus/split/rights/demerger ex-date (the engine cannot adjust one, MFT-053).
- Historical DQ gate artifacts are per unit. **`--promote-signal` overwrites the one signal the ranker reads for the whole repo**: only the research-pipeline owner, only after `--no-write` confirms a complete backfill. `PARTIAL` sets `alpha_allowed=false` for every candidate.

## Research log

A new study, gate change or approval gets a dated entry in `docs/research_log.md` **and** a row in the Notion Research Log (Name, No, Date, Kind, Family, Status, Verdict). When a later result supersedes an earlier one, set the old row's Status to `Superseded` and say so in its text; never delete an entry.

## Approvals

Named approvals that code depends on. Full text in the research log.

- 2026-09-09 — MFT-016: hypothesis families frozen at 14. Head of Trading (Deepak Chauhan).
- 2026-09-16 — MFT-100: family #15, A14 betting-against-beta. Head of Trading (Deepak Chauhan).
- 2026-09-16 — MFT-101: family #16, A15 insider-disclosure drift. Head of Trading (Deepak Chauhan).
- 2026-09-16 — gate defect #12 `position_granularity`. Founder (Deepak Chauhan).
- 2026-09-17 — gate defect #14, two-sample `era_stability`. Head of Trading (Deepak Chauhan).
- 2026-09-19 — candidate-scoped PIT data-quality gate. Founder (Deepak Chauhan).
- 2026-09-24 — historical gate session window per exchange and date. Head of Trading (Deepak Chauhan).
- 2026-09-25 — MFT-140: MFT-102 paper validation gates on the sandbox broker ack, not in-process signal-to-order time (option C); `paper_validation_broker_ack_us` still to be set. Head of Trading (Deepak Chauhan). Record: `docs/mft_readiness/evidence/mft-140-2026-09-25.md`.
- 2026-09-25 — MFT-134: the five MFT-102 paper sessions each replay an a2mom rebalance basket through RiskGate → OMS; only replay sessions count. Registration still needs the MFT-022 pack. Head of Trading (Deepak Chauhan). Record: `docs/mft_readiness/evidence/mft-134-2026-09-25.md`.
- 2026-09-26 — MFT-146: family #17, A16 delayed FII index-futures positioning. Head of Trading (Deepak Chauhan).
- 2026-09-26 — MFT-147: family #18, A17 NIFTY turn-of-month. Head of Trading (Deepak Chauhan).
- 2026-09-26 — MFT-148: gate defect #15, deflated_sharpe on a per-observation basis. Head of Trading (Deepak Chauhan). Record: `docs/mft_readiness/evidence/mft-148-2026-09-26.md`.
- 2026-09-26 — MFT-150: Benjamini–Hochberg at q = 0.05 replaces Bonferroni as the cross-family rule (not yet implemented). Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-150-153-decision-brief-2026-09-26.md`.
- 2026-09-26 — MFT-153: the pilot tier, option A (tested ₹5M, approved stops). The relative stop freezes and recommends exit; each scaling stage needs his sign-off (not yet implemented). Head of Trading (Deepak Chauhan), in session chat. Record: as above.
- 2026-09-26 — MFT-046 portfolio limits (₹5M, 25%, 7%), MFT-158 delivery share caps, MFT-141/142 replay route and basket, and MFT-067 measured token validity. Head of Trading (Deepak Chauhan). Records under `docs/mft_readiness/evidence/`.
- 2026-09-27 — MFT-165: gate defects #16 (moments on the Sharpe's own series) and #17 (long-only books deflated on selection excess); A2 studies pinned by `--end-date` (default 2026-09-16, before the holdout); successor candidate-scoped PIT protocol (evidence paths only). And MFT-166: A2h residual momentum, one cell inside A2; MFT-167: re-score the stale BH leaders. Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-165-2026-09-27.md`.
- 2026-09-27 — MFT-168 option A: the drawdown gate (relative books: worst trailing-12-month excess > −12.5%; absolute books: drawdown < 25%, worst session < 7% / ₹15,000) and the cost-stress gate (10 bps a side, no verdict flip). MFT-151: the portfolio-of-candidates gate as a framework (no portfolio declared). Both approved; implemented 2026-09-30 (MFT-170 gates 12–13, log 122; MFT-171 portfolio gate, framework only). Head of Trading (Deepak Chauhan), in session chat. Text: `docs/gate_proposal.md`; log 107.
- 2026-09-28 — MFT-173: promote the `pit_panel` fixes (panel, holdout frozen-source hashes, the 17 A2 documents), exclude the NSE GATECH 2017-01-10 bonus row by name, and fail a2mom's candidate-scoped data-quality route closed until it is re-validated (MFT-179). Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-173-2026-09-28.md`.
- 2026-09-29 — MFT-180: same-day bonus + split rows both apply in `pit_panel`; panel, holdout `pit_panel.py` hash and the 17 A2 documents promoted. Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-180-2026-09-29.md`.
- 2026-09-30 — MFT-181: promotion on a pre-registered forward holdout (one frozen rule per strategy; backtest is a screen, deflated Sharpe advisory; ≥ 30 decisions and ≥ 6 months, t ≥ 2.0, BH q = 0.05 across forward strategies; slow books use MFT-203's sequential looks since 2026-10-01). Slow books (monthly or slower) keep the MFT-153 pilot tier. MFT-182 implemented the shared assessment engine and staged timer on 2026-10-01; no cell is registered, and legacy a2mom still needs an approved producer/protocol amendment. Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-181-2026-09-30.md`; implementation: `docs/mft_readiness/evidence/mft-182-2026-09-30.md`; log 115 and 126.
- 2026-09-30 — MFT-186/MFT-189: Flattrade is the execution broker (go); the cost model uses its rates now (nil brokerage) and charges DP ₹20 + GST per delivery sell. Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-189-2026-09-30.md`; log 119. Gateway build MFT-190 (CORE-AUTH).
- 2026-09-30 — MFT-185: strategies are independent. The cross-strategy deflated-Sharpe correction (Bonferroni/BH) and the frozen family count are removed; each strategy has its own folder and pipeline under `research/strategies/`. Head of Trading (Deepak Chauhan), in session chat; builds on MFT-181 (multiplicity control moves to the forward holdout, MFT-182, not yet implemented). Record: `docs/mft_readiness/evidence/mft-185-2026-09-30.md`.
- 2026-09-30 — MFT-185 amended: the unit is the cell (one `alpha_name`); each cell with a manifest is judged on its own data-quality route; BH across strategies is kept at the forward stage; per-strategy engine budgets designed now (ADR 0004), built when a second strategy is registered. Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-185-2026-09-30.md`; log 118.
- 2026-09-30 — MFT-179: the successor candidate-scoped PIT protocol `candidate_pit_quality_20260930` (MFT-173/180 panel, evidence at Flattrade rates); a2mom's `data_quality_hold` lifted. Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-179-2026-09-30.md`; log 121.
- 2026-09-30 — MFT-195: strategy A19 delivery accumulation registered (`research/strategies/a19_delivery_accumulation/`), one declared cell `a19del_21v252_quintile_longonly`; power at n 70, SR0 0: 31.6% / 58.8% at IR 0.5 / 0.8 (0.95). Head of Trading (Deepak Chauhan), in session chat. Log 124.
- 2026-10-01 — MFT-199–204: one measurement package applied once and prospectively (all tradable series, demerger/rights and ETF-split factors, warmup ≥ formation + skip + one rebalance with folds on rebalance dates, a walk-forward = continuous invariant test, one whole-pool re-score at the 10 MFT-197 end dates, holdout amendment); kill criterion fixed in advance (a2mom stressed P < 0.90 at the executing broker's rates, or < 0.87 at most end dates, ends the pilot route); group-sequential forward boundaries for slow books (MFT-203); pool membership checked in code (MFT-204). Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-199-204-approval-2026-10-01.md`; log 129.
- 2026-10-01 — MFT-211: the 14 abbreviated 'Fv Splt Frm' face-value splits (2016–19) are adjusted in the MFT-202 package rebuild (`pit_panel --abbreviated-splits`). Head of Trading (Deepak Chauhan), in session chat. Record: addendum to `docs/mft_readiness/evidence/mft-199-204-approval-2026-10-01.md`; log 133.
- 2026-10-01 — MFT-204's effective trial count is SUSPENDED (`alpha_candidate_ranker.EFFECTIVE_TRIALS_ENABLED = False`): N/(1+(N−1)ρ̄) turned a2mom's 29-trial pool into ~1.6 and nearly removed the deflation. The raw count stands until a more conservative rule is approved (MFT-213). The MFT-202 re-score stands as run; its kill criterion fired. Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-202-2026-10-01.md`; log 135.
- 2026-10-01 — MFT-213: the effective trial count is RETIRED, not just suspended. In a null-pool simulation Kish N_eff passed the 0.95 gate up to 24% of the time, while raw N never exceeded 5% because the dispersion term already shrinks for correlated trials. The benchmark counts raw trials; `test_strategies.py::test_the_benchmark_counts_raw_trials` guards it. Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-213-2026-10-01.md`; log 136.
- 2026-10-01 — MFT-203: group-sequential forward looks for monthly-or-slower books (futility t < −1.0/0/0.5 at 12/24/36 decisions; efficacy t ≥ 2.7 at 36 or ≥ 2.0 at 60; BH unchanged), in `forward_ledger.py` after a block bootstrap of a2mom's own series held false pass at 1.9–2.3%. Head of Trading (Deepak Chauhan), in session chat (MFT-199–204 item 3). Record: `docs/mft_readiness/evidence/mft-203-2026-10-01.md`; log 137.
- 2026-10-05 — MFT-230: strategy A20 ETF discount to NAV registered (`research/strategies/a20_etf_discount/`), one declared cell `a20etf_navdisc_quintile_daily_longonly` (liquid domestic equity ETFs, top quintile by NAV(t−1)/close(t−1) − 1, daily, long only); power at n 1,750 daily (≈7 OOS years), SR0 0: 37.3% / 68.1% at IR 0.5 / 0.8 (0.95). Head of Trading (Deepak Chauhan), in session chat ("Approved, register the ETF discount cell"). Log 148.
- 2026-09-30 — MFT-184: family #19, A18 NIFTY expiry-cycle (C1 monthly expiry week, C2 weekly expiry day, long NIFTYBEES; both forward-ledgered if they pass). Blocked by MFT-183 (ETF cost class, rates verified by a person). Head of Trading (Deepak Chauhan), in session chat. Record: `docs/mft_readiness/evidence/mft-184-2026-09-30.md`; log 116.

## Two-Plane Architecture

The system is two processes with a deliberately narrow boundary between them.

**Plane 1 — C++ hot path** (`void-systems/apps/trading-core/`, `void-systems/markets/connectivity/`, `void-systems/markets/strategies/`, `void-systems/markets/risk/`, `void-systems/research/backtesting/`, `void-systems/core/`). Deterministic SPSC event loop, single binary. This is the only thing that trades.

**Plane 2 — Python agent control plane** (`void-systems/intelligence/agents/`). ~44 agents in `layer1_infrastructure` … `layer10_orchestrator`, driven by `void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py`. Advisory, monitoring, research, and ops only.

The planes communicate through exactly four channels — nothing else:

1. Internal REST API on `127.0.0.1:18081` (`--health-port`). Served by `void-systems/apps/trading-core/engine/InternalAPIServer.h`, consumed by `void-systems/intelligence/agents/shared/internal_api_client.py`: `GET /internal/{positions,pnl,risk_metrics,orders,health}`, `POST /internal/{killswitch,pause,resume,config/reload,orders/<id>/cancel,order/dry-run}`. Also `/healthz`, `/readyz`, `/metrics`.
2. Shared `config.yaml` — agents write only through `void-systems/intelligence/agents/shared/config_manager.py` (file lock + backup to `runtime/config_backups/`).
3. C++ logs under `logs/`, read-only to Python.
4. Agent-owned files: `void-systems/intelligence/agents/{logs,signals,reports,proposals}/`, `void-systems/research/data/analytics/`, `void-systems/research/data/universe/`, `runtime/`.

Agents never write C++ logs and never place alpha orders. Port standard (2026-09-10, MFT-081): `18081` is the single canonical internal API port across `README.md`, `void-systems/docs/runbook.md`, `void-systems/infrastructure/ops/scripts/*`, Docker, and agent clients (resolving the legacy `8080` documentation split).

## C++ Invariants

- **The engine is intraday-only today, and every strategy that survives costs holds overnight** (found 2026-09-26). `auto_eod_flatten` (15:20), `max_position_holding_time_sec` 7200 (reduce-only after 2 h), `allow_live_start_with_open_positions=false`, the 0.30% `daily_loss_limit` (kill switch + `flatten_all`) and the engine-global `upstox_product: "I"` (broker squares off MIS) together make a multi-day book impossible. All are correct for intraday strategies. The fix is a per-strategy portfolio profile, not loosening them: `docs/adr/0002-portfolio-mode-for-held-books.md` (MFT-152, CORE-AUTH).

  **Steps 1–2 landed 2026-09-26 (`163efc88`):**
  - `Product` rides intent → OMS → fill → position;
  - `config.execution_profiles` (strategy → `intraday`|`portfolio`, restart-only) makes the engine stamp `Delivery`;
  - EOD flatten, square-off, the overnight guard and the holding cap ignore delivery positions;
  - `RejectReason::ProductMismatch` refuses mixing products in one name.

  **Step 3a landed 2026-09-26 (`3ad0467e`):**
  - journal replay keeps each open position's product and average cost;
  - restore uses them. This fixed the MFT-063 zero-cost restore that showed a restored position's whole value as profit;
  - live start admits open broker positions only if every open journal position is delivery (and MFT-064 matches exactly).

  **Step 4 landed 2026-09-26 (`06275218`):**
  - the ₹15,000 `daily_loss_limit` now judges intraday P&L only;
  - delivery positions have portfolio limits (`portfolio_capital_inr`, `portfolio_max_drawdown_pct` from a persisted peak, `portfolio_max_day_loss_pct`). A breach, or unset limits, **locks** the book: `PORTFOLIO_RISK_LIMIT`, frozen and never auto-sold, until `POST /internal/portfolio/acknowledge` (runbook § Portfolio Lock);
  - values 25% / 7% of ₹5M, calibrated in `docs/mft_readiness/evidence/mft-046-portfolio-limits-2026-09-26.md`, **approved 2026-09-26 and in `config.yaml` since `0ecbe06a`** (research log 85). Restart-only; an engine started before that commit still fails every delivery order closed.

  **Step 5 landed 2026-09-26 (`f37c84b3`):**
  - every kill path (DLL check, `DailyLoss` reject, operator flag, API kill) flattens intraday positions and **freezes** a delivery book with the kill reason;
  - liquidation is the explicit `POST /internal/portfolio/flatten`;
  - a portfolio book's delivery intents are paced by `DeliveryIntentPacer`: newest per symbol, `portfolio_orders_per_minute` (default 60), cleared on kill, lock and EOD.

  **MFT-158 landed 2026-09-26 (`a3c3b4a0`, config `d2b600db`):** `Delivery` orders use `portfolio_max_single_order_qty` / `portfolio_max_position_qty` (50,000 each, the ₹100k `max_symbol_notional` at a ₹2 price) in place of the intraday 25/500. Unset falls back to the global caps. The rupee caps still bind.

  **MFT-159 landed 2026-09-26 (`6d8ba5cc`):**
  - paper fills pay their product's cost stack (delivery: STT on both sides);
  - a delivery fee reduces the delivery book's P&L, never the intraday P&L that `daily_loss_limit` judges;
  - fees are journaled (`pnl_fee`), so a restart keeps them. A journal written since then will not replay on an older binary.

  **MFT-156 landed 2026-09-26 (`de495d1b`):** a flatten that cannot reach a position (no book yet) records it as pending, retries that symbol alone on its next valid book, and shows it on `/internal/risk_metrics` (`flatten_pending`). A kill or liquidation is complete only when that is 0.

  **Still missing before a portfolio strategy can run:**
  - broker holdings reconciliation (MFT-155). Live only; paper is unaffected;
  - the strategy itself (MFT-022 registration). The paper replay path exists (MFT-143, `5c1a2661`): `basket_replay`, driven by `infrastructure/ops/scripts/basket_replay.py prepare|report` (runbook § Basket Replay Sessions).;
  - the relative-stop monitor (MFT-153).
- **Risk cannot be bypassed.** Every order goes `strategy → OrderIntent → IExecutionGateway → RiskGate → OMS`. `IExecutionGateway` owns the `RiskGate` call. Strategy code must never touch `OrderManager` directly.
- **The strategy library is empty, and the factory is fail-safe.** `void-systems/markets/strategies/base/strategy_factory.h::make_strategy()` returns `ObserveOnlyStrategy` for *every* name, including stale HFT names left in old configs. `is_supported_strategy()` reports which names are genuinely runnable (the non-trading names, plus the three paper-only diagnostics in paper mode) so a stale config can be flagged rather than silently running observe-only forever. `trading_system.h` re-invokes the factory on hot reload. The registration point is the factory — README's "register in `void-systems/apps/trading-core/engine/trading_system.h`" is stale.
- **Adding a mid-frequency strategy** means: implement `IStrategy::on_book` under `void-systems/markets/strategies/<family>/`, add an explicit branch in `strategy_factory.h`, add its name to `is_supported_strategy()`, register it in `config.yaml: strategy_registry`, and restore order-path coverage in `prod_core_tests.cpp`. Registration is blocked by MFT-022; see Working Rules.
- **The codebase is header-dominant.** Nearly all of `void-systems/apps/trading-core/`, `void-systems/markets/strategies/`, `void-systems/markets/risk/`, `void-systems/research/backtesting/`, `void-systems/core/` is header-only. Only ~10 `.cpp` files actually compile, and `CMakeLists.txt` repeats that same source list per target. Adding a new `.cpp` means editing `trading_engine`, `trading_firm`, `prod_core_tests`, and possibly `perf_bench` — all of them.
- **`quant_components` (CMake static lib) is not strategies.** It holds `SlippageModel`, `PositionSizer`, `RegimeFilter`, `FairValueCalculator`, `VWAPEngine`, `OrderFlowAnalyzer` — the cost, sizing, regime, fair-value, and flow primitives that surviving strategies are built from. It was named `stat_arb_suite` before the mid-frequency rebase. `SlippageModel` in particular is load-bearing for the >10 bps edge rule; don't delete it as "stat-arb leftovers".
- `trading_engine` and `trading_firm` are built from identical sources; `trading_firm` is the operator-facing alias and carries the extra CLI verbs (`--upstox-auth-code`, `--pre-live-check`, `--validate-upstox-paper-manifest`).
- Mode precedence: `--mode=dev|paper|live` > `VOID_SYSTEMS_MODE` > `PAPER_TRADE` (compat fallback only).
- `config.yaml` (~146 keys) is JSON-compatible YAML parsed by `nlohmann::json`. Any edit must stay strictly JSON-parseable — no YAML-only syntax, no comments.

## Build, Test, Run

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF
cmake --build build -j2
```

C++ tests are GoogleTest (v1.15.2, fetched at configure time and pinned by hash in `CMakeLists.txt`; nothing to install) and registered with ctest, so a single test can be run on its own. Run from the repo root — the tests read repo files by relative path:

```bash
./build/prod_core_tests                                   # everything in one binary
./build/prod_core_tests --gtest_filter='ProdCore.*internal_api*'
ctest --test-dir build --output-on-failure                # every test, each in its own process
ctest --test-dir build -R india_transaction --output-on-failure
./build/latency_regression                                # benchmarks, not tests: not in ctest
./build/perf_bench
```

`prod_core_tests` keeps its ~1,070 `assert()` checks, but in that file `assert` throws, so a failure is reported against its test (`ProdCore.<name>`, file:line) and the run continues instead of aborting at the first one. New tests there can use either `assert` or GoogleTest's `EXPECT_*`/`ASSERT_*`; the four small binaries use `EXPECT_*`. `test_india_transaction_costs` still prints the `round_trip_bps @ 10L/leg` line that `test_india_costs.py` and `test_cost_parity.py` parse.

Python tests run from the repo root — there is no `conftest.py`, no packaging, and tests import `agents.*` directly, so CWD must be the repo root. **Use `.venv/bin/python`, not bare `python3`** (single-interpreter policy, Working Rules):

```bash
AGENT_TEST_MODE=true .venv/bin/python -m pytest void-systems/tests/unit -q
```

Single Python test:

```bash
AGENT_TEST_MODE=true .venv/bin/python -m pytest void-systems/tests/unit/test_memory.py::MemoryTests::test_short_term_rolls -q
```

**CI (`.github/workflows/build-and-test.yml`, restored 2026-09-23, split into one job per component 2026-09-24) runs everything, deselecting nothing**: config check → C++ build → one job per test binary, and pytest split by `infrastructure/ops/scripts/ci_test_groups.py` into agents / ops / research (each test file goes to exactly one group, by what it imports). Two security jobs run alongside (MFT-089, restored 2026-09-24): `deps-audit` (pip-audit on the pinned requirements) and `secret-scan` (gitleaks over full history; reviewed false positives go in `.gitleaksignore` by fingerprint, never by weakening a rule). Diagram in `docs/ci_pipeline.md`; the final `build-and-test` job is the single status check. Dependabot opens version-update PRs for GitHub Actions only. Python pins move only for a security fix or by a person's decision, because a library bump can change research results. `test_india_costs.py` and `test_cost_parity.py` skip when `./build/test_india_transaction_costs` is absent, so the research job gets that binary from the build as an artifact and **fails** if it is missing. Do not move those two tests out of the research group. Import paths come from `pytest.ini` (`intelligence research infrastructure`), which is why the command above works without `PYTHONPATH`. The universe tests in `test_instrument_universe_agent.py` and `test_paper_universe_tuner.py` read the tracked `research/data/reference_data/instruments.json`; refreshing that file (`instrument_universe_agent.py --run-once`) can change their results, so re-run them after a refresh.

Agent smoke tests — every agent should support `--test` (sets `AGENT_TEST_MODE=true`: bypasses market-hour gating, disables Telegram/Ollama/broker calls, no-ops pause/kill/reload/config-write) and ideally `--run-once`:

```bash
AGENT_TEST_MODE=true .venv/bin/python void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py --mode=paper --test
```

Sessions start through `void-systems/infrastructure/ops/scripts/`, never ad hoc: `morning_start.sh`, `full_stack_paper_session.sh`, `full_stack_paper_status.sh`, `full_stack_paper_eod.sh`, `start_agent_orchestrator.sh`, `pre_live_check.sh`.

`AGENTS.md` lists `./build/test_kalman_filter`, `./build/test_ou_process`, and `./build/stat_arb_latency_bench` — no such CMake targets exist. Don't chase them.

## Promotion Gates

Nothing gets promoted toward live by judgement call; each stage is gated by a dated evidence artifact. Chain, in order:

1. **Data quality — two separate gates, do not confuse them.**
   - `void-systems/research/data/research/data_quality_gate.py --date YYYYMMDD` audits **live tick capture** (disconnects, stale ticks, session span) → `void-systems/research/data/analytics/research/data_quality_*.json`. Governs live feature generation.
   - `void-systems/research/data/research/historical_data_quality_gate.py` audits the **historical candle lake** (day completeness/coverage, OHLC invariants, duplicates, out-of-session bars, zero-volume, unadjusted-corporate-action jumps) → `historical_data_quality_*.json` + `void-systems/intelligence/agents/signals/research_historical_data_quality.json`. Governs **backtests**, so it is the gate `alpha_candidate_ranker.py` consults first.

   Both emit the same `RESEARCH_CLEAN`/`PARTIAL`/`OPS_ONLY`/`REJECTED` contract but write to different paths on purpose — whichever ran last would otherwise silently redefine "data quality" for the whole pipeline. `PARTIAL` is for diagnostics and liquidity ranking only; production alpha candidates require `RESEARCH_CLEAN`.

   Two calibrations in the historical gate exist because of real data, and reverting either will produce false alarms: **indices are exempt from the zero-volume check** (an index has no traded volume, so all four `NSE_INDEX` names read as 100% zero-volume otherwise), and **special sessions are exempt from the out-of-session check** (Diwali Muhurat trades in the *evening*, ~18:00–19:00 IST, so judging it against 09:15–15:30 flags an entire legitimate session as corrupt). A third input, not a calibration: **the out-of-session window is per exchange and per date**, read from `research/data/universe/session_timings.json` (NFO/BFO end at 15:39 from 2026-08-03; NSE cash keeps 15:29 per exchange, but its F&O stocks close by auction from the same date, which a per-exchange file cannot express: see `metrics.closing_auction`, MFT-227). Without that file the gate falls back to the constant 09:15–15:29, and `metrics.session_timings` records which was used. Short sessions are detected from the data — a date whose *median* bar count across the whole universe is low is a market session, not per-instrument loss — rather than from a hardcoded holiday calendar that would itself go stale. **A cell-scoped audit (`--cell-out`, MFT-185) borrows `calendar_dates` and `short_session_dates` from the unit's latest full audit**, because a few names cannot define the calendar (one name's missing day would never be expected), and fails closed if that report predates the cell's data. It writes only its own file, never the shared signal.
2. **Universe** — `void-systems/intelligence/agents/research/instrument_universe_agent.py --run-once` → `void-systems/research/data/universe/approved_trading_universe_latest.json`, then `paper_universe_tuner.py` → `void-systems/intelligence/agents/signals/paper_strategy_scope.json` and `config/instrument_universe.generated.json`.
3. **Paper validation** — `void-systems/infrastructure/ops/scripts/upstox_paper_validation.sh` runs five full live-feed sessions, writing one manifest record each to `runtime/upstox_paper_validation_sessions.jsonl`, then validated via `trading_firm --validate-upstox-paper-manifest`. Every session needs, measured: `reconnect_test_passed` (a reconnect drill inside the session), `token_valid_through_session` (MFT-067: the token's `exp` after the close and no auth failure; refresh the token each morning), `pnl_reconciled`, the risk matrix, the kill-switch time and a sandbox broker ack under `paper_validation_broker_ack_us` (MFT-140, still unset). Basket-replay sessions also carry `basket_replay_clean` (MFT-143).
4. **Pre-live** — `void-systems/infrastructure/ops/scripts/pre_live_check.sh` and `trading_firm --mode=live --pre-live-check`. Live startup aborts on any void-systems/markets/connectivity/risk/capital/system check failure. Without credentials, `--mode=live` must refuse — that refusal is an acceptance test, not a bug.

Stat-arb has its own gate: keep `stat_arb.activation_allowed=false` until unit tests, latency benchmarks, walk-forward backtests, data quality, sandbox order-ack, and five clean paper sessions all pass on current-date evidence. Its regime filters, per-strategy DLLs, position limits, half-Kelly sizing, z-stops, and leg-risk exits are mandatory — never bypass them for latency.

## Working Rules

- **Do not edit `void-systems/apps/trading-core/` or `void-systems/markets/connectivity/` unless explicitly asked, and even then only with an authorization record (2026-09-09, MFT-092).** Prefer Python agents, ops scripts, monitoring, research, or config artifacts. no PR may change a file under `void-systems/apps/trading-core/` or `void-systems/markets/connectivity/` without also adding or updating a matching record under `void-systems/docs/mft_readiness/core_edit_authorizations/` in the same diff, naming what is being changed, why, who approved it, and when. CI enforces the mechanical half (`infrastructure/ops/scripts/check_core_edit_authorization.py`, run by `.github/workflows/core-edit-authorization.yml` on pull requests — a diff touching either directory without a matching record fails the check); the content half — that the approver is a real named person and not the session making the change — is a human review responsibility the script cannot check. **Repaired 2026-09-21: until then this control matched nothing in the flat layout, was bypassable by renaming a file out of the directory or deleting a record, and was not wired to any CI (`docs/mft_readiness/evidence/mft-092-control-repair-2026-09-21.md`). It still covers only these two directories — not `markets/risk/` or `markets/strategies/` — and only binds if PRs are required by branch protection.** See that directory's `README.md` for the full process. Items gated on it carry the `CORE-AUTH` label in Linear; each still needs its own record before editing starts.
- **Never re-enable a strategy name that the factory cannot construct.** `DEFAULT_REGISTRY` in `void-systems/intelligence/agents/trading/strategy_lifecycle_manager.py` is entirely disabled for this reason — that agent writes `enabled` back into `config.yaml` and reloads the engine, so a `True` there would make a nonexistent strategy report as live on dashboards and in board reports. The factory is fail-safe so nothing would actually trade, but the state would be a lie.
- **Strategy registration is blocked until a candidate is promotable (2026-09-10, MFT-022).** No name may be added to `void-systems/markets/strategies/base/strategy_factory.h`, `is_supported_strategy()`, or `config.yaml: strategy_registry` without an approved promotion evidence pack — one filled `<alpha-name>.md` under `void-systems/docs/mft_readiness/promotion_evidence_pack/`, approved and dated by Head of Trading (never a Claude Code session), per that directory's `README.md`. The mechanical half is `void-systems/tests/unit/prod_core_tests.cpp::test_factory_constructs_only_observe_only_and_paper_smoke`: it asserts `make_strategy()` constructs only `ObserveOnlyStrategy` and three paper-only diagnostics, `paper_smoke`, `recovery_drill` (MFT-065) and `basket_replay` (MFT-143, the recorded MFT-022 exception of MFT-141). Each is checked by `dynamic_cast` identity, and only in paper mode. A fifth type breaks the build. Until 2026-09-26 `recovery_drill` was an unnamed third type the test could not see. The control is procedural — the factory is already fail-safe (unknown names → `ObserveOnlyStrategy`), so an unapproved name would not trade, but it would show as live on dashboards and board reports. **See "Research programme" above for which candidates the ranker currently recommends.** A recommendation does not register or activate anything: no pack has been filled, and MFT-022 still requires an evidence pack approved and dated by Head of Trading, then five clean paper sessions, before any name enters the strategy factory. A `PAPER_TRADE` recommendation is the ranker's output, never a decision. This freezes the *registration act*, not research.
- **Risk limit loosenings require named approval and a dated record (2026-09-10, MFT-046).** No field in `config.yaml` that is enforced by `RiskGate` (`void-systems/markets/risk/pretrade/risk_gate.h`) may be *increased* (or its floor *decreased*) without: (1) a real named individual — not an AI session — explicitly approving the change; (2) a dated record under `void-systems/docs/mft_readiness/evidence/` naming the field, old and new values, justification, and approver; and (3) the change applied through `void-systems/intelligence/agents/shared/config_manager.py` so `runtime/config_backups/` retains a pre-change audit copy. The record must exist before the config write, not in the same commit. Tightenings (decreasing a limit or raising a floor) need no extra approval but still must go through `ConfigManager`. The baseline is the MFT-041 audit (`void-systems/docs/mft_readiness/evidence/mft-041-2026-09-10.md`). The policy in full is at `void-systems/docs/mft_readiness/risk_limit_change_control_policy.md`; the runbook section is `void-systems/docs/runbook.md § Risk Limit Change-Control`.
- Never optimize away risk checks, kill-switch behavior, reconciliation, or compliance gates.
- Never trigger live execution, pause/resume, kill switch, or config reload unless asked for that exact control action.
- Never print or persist tokens, secrets, OAuth codes, or `.env` contents.
- Agent LLM calls go through `void-systems/intelligence/agents/shared/models/model_router.py` → local Ollama (`http://localhost:11434`), routed per-agent by `model_config.py`. No external LLM API in the agent path.
- Reuse `void-systems/intelligence/agents/shared/` helpers (`utils.py`, `config_manager.py`, `internal_api_client.py`, `agent_base.py`, `telegram_bot.py`, `memory/`) before adding utilities. Do not add third-party dependencies without explicit approval.
- **Single-interpreter policy (2026-09-08, MFT-073).** Run all research, all `pytest` invocations, and all `AGENT_TEST_MODE=true` agent commands under `.venv/bin/python`, never bare `python3`. This repo has hit the same root cause three times with two interpreters silently disagreeing on package versions — the pandas-padding bug that corrupted A8's returns, disagreement over which interpreter the documented test command meant, and pandas/pyarrow disagreeing about which format the candle lake was written in (see the 2026-09-07 pyarrow entry in the research log). `void-systems/intelligence/agents/requirements.txt` now pins every dependency to an exact version rather than a lower bound, matching what `.venv/bin/python` actually has installed — a `>=` constraint does not prevent this drift, since it is satisfied by both the old and new version that disagreed. `python3` (system) stays reserved for the C++ build's own tooling and for CI, where `actions/setup-python` provisions one fresh interpreter and the two-interpreter split does not arise.
- **A new strategy is registered under `research/strategies/` with a named approval (MFT-185, MFT-181).** See "Research gates" above. Declared cells still count against their own pool.
- Hermes (`void-systems/intelligence/agents/shared/hermes/`) and OpenClaw (`void-systems/intelligence/openclaw/reviews/`) produce **review-only** artifacts. Never import, execute, or auto-enable a generated skill.
- Keep generated output in its established folder: `void-systems/intelligence/agents/{signals,reports,proposals}/`, `void-systems/research/data/analytics/`, `void-systems/research/data/universe/`, `runtime/`.
- A `WARN` in `void-systems/infrastructure/ops/monitoring/live_dashboard.py` reflects `void-systems/intelligence/agents/logs/*.jsonl` freshness, not trading-core health. Confirm against the PID, the C++ log, and `/internal/health` before concluding anything is broken.
- Never claim live-readiness unless paper validation, data quality, sandbox order-ack, reconciliation, monitoring, and risk gates all pass with current-date evidence.

## MFT readiness backlog: how every session works it (Linear, since 2026-09-25)

The backlog lives in **Linear**: project [MFT Readiness](https://linear.app/coderedcorp/project/mft-readiness-0f25b612d139), team `CodeRed Corp`. Standing rules, phases and milestones are in `docs/mft_readiness/MASTER_PLAN.md`. `BACKLOG.csv`, `PROGRESS.md` and `SESSION_PROMPT.md` were deleted on 2026-09-25 (recover with `git log -- docs/mft_readiness/<file>`); older records that cite them describe the backlog as it stood then. **If Linear is unreachable, stop and say so. Do not recreate a local tracker.**

This section applies when the user asks for backlog work ("next MFT task", "work MFT-0NN"). It replaces the old paste-in session prompt.

**Picking work**
- One issue per session. If an issue is `In Progress`, it belongs to another session unless the user says otherwise.
- Eligible = `Todo`, no `Blocked` label, and every "blocked by" issue `Done`. Order: highest priority first, then lowest MFT number.
- **Claim first:** move the issue to `In Progress` before touching code.
- Too big? Split it into a new issue linked with "blocked by", and say why in both issues. Never silently reduce scope.

**IDs**
- The MFT number always leads the issue title. Refer to items by MFT number, never by Linear's `COD-` number, and never renumber.
- New items take the next unused number: **MFT-197** as of 2026-09-30 (MFT-196 a2mom pilot pack re-assembly, MFT-195 A19 delivery sleeve, MFT-194 sleeve data scoping, MFT-193 gate power check, MFT-192 no-trade-band cell, MFT-191 execution for a2mom rebalances, MFT-190 Flattrade gateway [CORE-AUTH], MFT-189 DP charge in the cost model, MFT-188 re-evaluate every cell after MFT-185/186, MFT-187 per-strategy engine budget [CORE-AUTH], MFT-186 zero-brokerage broker evaluation, MFT-185 strategies independent, one pipeline each, MFT-184 family #19 A18 expiry-cycle, MFT-183 ETF cost class, MFT-182 implement the MFT-181 rule, MFT-181 forward-holdout promotion rule, MFT-180 same-day bonus+split rows collapsed in pit_panel, MFT-179 re-validate a2mom's PIT chain on the fixed panel, MFT-178 desk terminal sector exposure, MFT-177 journal the arrival mid [CORE-AUTH], MFT-176 paper delivery positions across a bonus/split ex-date, MFT-175 desk terminal missing engine events, MFT-174 restart drops fees from reported P&L, MFT-173 production pit_panel defects, MFT-172 extend pit_panel to 2012, MFT-171 implement the MFT-151 portfolio gate, MFT-170 implement the MFT-168 gates, MFT-169 pre-2015 a2mom confirmation (stopped at step 2), MFT-168 drawdown and cost-stress gate proposal, MFT-167 BH leaders re-scored, MFT-166 A2h residual momentum, MFT-165 gate defects #16/#17, MFT-164 retire reconcile.sh, MFT-163 desk views: clock, token, campaign, rebalance, execution quality, benchmark, MFT-162 desk terminal shows the delivery book, MFT-161 feed errors to system.log and paced release on idle, MFT-160 double brokerage after a hot reload, MFT-159 paper delivery cost class, MFT-156 flatten skips book-less positions, MFT-157 shadow relative stop, MFT-158 share-count caps for delivery books, MFT-141–144 filed by MFT-131, MFT-145 by MFT-066, MFT-146/147 families #17/#18, MFT-148 gate defect #15, MFT-149 A17 shadow ledger, MFT-150/151 FDR and portfolio-gate proposals, MFT-152 portfolio mode (ADR 0002), MFT-153 pilot tier, MFT-154 a2mom forward-holdout automation, MFT-155 holdings reconciliation) (MFT-119/120 are reserved). Check both Linear and `git grep -oh "MFT-[0-9]*" | sort -uV | tail` before assigning one. MFT-127–129 were once used without a Linear issue and had to be recovered from git, so **any work that takes an MFT number gets its Linear issue in the same session.**

**While working**
- Read the issue's **Evidence paths** first; line references may have drifted. If reality contradicts the issue, comment on the issue and report it rather than working around it.
- `[CORE-AUTH]`-labelled work follows the MFT-092 rule in Working Rules above: its own authorization record before any edit.
- Hard prohibitions (in addition to Working Rules):
  - no live trading, no real or sandbox orders, no `enable_live_execution`;
  - no loosening of risk limits, research gates, DQ thresholds or promotion criteria;
  - no new names in the strategy factory;
  - MFT-100 keeps its `Blocked` label;
  - never delete a Linear issue: a superseded one goes to `Canceled` with a comment.
- Validation proportionate to the change:

  | Change touches | Run |
  |---|---|
  | C++ engine | `cmake --build build -j2 && ./build/prod_core_tests` (+ the specific binary) |
  | Cost model | `./build/test_india_transaction_costs` and `.venv/bin/python -m pytest void-systems/tests/unit/test_india_costs.py` |
  | Python | `AGENT_TEST_MODE=true .venv/bin/python -m pytest void-systems/tests/unit -q` (or the file) |
  | Docs / policy only | none; cite the artifact path |

**Finishing or stopping**
- **Done:** comment on the issue with date, the exact command or artifact, the actual result, the commit SHA and who verified it. File `docs/mft_readiness/evidence/mft-<NNN>-<date>.md` for anything substantive and link it. Then move the issue to `Done`, and only if the definition of done is fully met.
- **Stopping early:** leave the issue `In Progress` with a comment saying exactly what is done and what remains. That comment is the handoff; work that exists only in a session transcript is lost.
- History goes in comments; don't rewrite the issue description.
- Report back: the issue worked, files changed, validation run with its **actual** output (failures included), artifacts produced, the next eligible issue, and anything that contradicted the plan.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
