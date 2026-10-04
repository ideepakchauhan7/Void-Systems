# PPO and forward-campaign preflight — 2026-10-03

## Decision

**BLOCKED — no economic PPO run and no new MFT-181 campaign started.** The repository has no two qualified, frozen sleeves for a budget-controller comparison. The only documented A2 forward route is still a draft, and its frozen inputs no longer match the working tree.

This preflight is read-only evidence. It does not approve a strategy, register a campaign, start a paper session, or authorize orders. `orders_emitted: 0`.

## Findings

- The current research status records the A2 MFT-153 pilot route as ended by the predeclared MFT-202 kill criterion. MFT-181 forward evidence remains a possible research path, but it is a separate, not-yet-registered campaign.
- The legacy A2 observer reports zero complete post-cutoff decisions and zero completed returns. It is not a producer for the MFT-182 shared ledger and cannot be counted as new MFT-181 evidence.
- No `promotion_protocol.json` or `forward_assessment.json` exists under `research/strategies/`; no second eligible sleeve was found.
- The existing A2 MFT-181 draft is `DRAFT_NOT_APPROVED`. Its approval fields, `forward_start`, and `calendar_root` are null. It still lists the approved data producer, official calendar snapshots, cash headroom, and structural-event handling as unresolved.
- Four frozen source hashes in that draft have drifted in the current working tree: `research/data/research/bar_backtester.py`, `research/data/research/forward_ledger.py`, `research/data/research/momentum_study.py`, and `research/data/research/pit_panel.py`. The pinned backtest document and the other listed source hashes match. The changed files were left untouched.
- The candidate's recorded MFT-202 result is `MORE_RESEARCH`; its pilot-route kill criterion fired. It is not a qualified PPO sleeve.

## Source-drift audit

The three files without local edits have moved through committed changes after the draft was created:

- `bar_backtester.py` is at MFT-213 (2026-10-01), which changes the dated rebalance series used in deflated-Sharpe trial handling.
- `forward_ledger.py` is at MFT-203 (2026-10-01), which adds group-sequential looks for monthly-or-slower books. This changes the forward assessment rule implementation.
- `momentum_study.py` is at MFT-202 (2026-10-01), which aligns walk-forward test starts to rebalance dates and adds a rebalance interval to momentum warmups. This changes the candidate's backtest evidence.
- `pit_panel.py` is at MFT-202 in HEAD; its only local diff changes `abbreviated_splits` to repair rows already classified as `split` when their factor is missing. A read-only pass over the current action lake found 15 such rows; the edit repairs 14 abbreviated face-value splits, including 2016–2017 names in the historical panel. This can change A2's PIT prices and returns. The existing tests cover an abbreviated row classified as `other`, not this new `split`/missing-factor branch.

The focused suite passed: `.venv/bin/python -m pytest tests/unit/test_pit_panel.py tests/unit/test_corporate_actions.py -q` → **67 passed**. That confirms existing coverage only; it does not validate the local branch's effect on the regenerated panel or candidate result. The local edit and all other working-tree changes remain untouched. These four drifts therefore cannot be handled by refreshing hashes alone; the panel, screen evidence, and frozen protocol would need a deliberate, reviewed re-derivation.

## Follow-up validation

- Added `test_an_abbreviated_face_value_split_with_split_kind_and_missing_factor_is_repaired` to `tests/unit/test_pit_panel.py`. It verifies the 10→2 factor becomes 0.2 and unrelated unparseable split rows remain unchanged.
- Reran the focused suite: `.venv/bin/python -m pytest tests/unit/test_pit_panel.py tests/unit/test_corporate_actions.py -q` → **68 passed**.
- Rebuilt with the current local source to `/tmp/void-pit-panel-20261003`. Result: 2,799 sessions × 3,630 entities, 878 entities with adjustments. Upstox return validation reported median max absolute difference 0.0, with seven names having at least one return beyond tolerance. The rebuilt `adjusted_close.npz`, `turnover.npz`, and `entities.jsonl` are each byte-identical to the current `research/data/lake/reference/pit_panel/` files.
- Reran the a2mom candidate screen with the output redirected to `/tmp/a2mom_candidate_screen_20261003.json`; no normal proposal or agent log was overwritten. The ranker returned zero rows and `BLOCKED_DATA_QUALITY`: platform quality is `PARTIAL`, `alpha_allowed=false`, and the current candidate-scoped report admits zero candidates while the global platform gate remains binding. Therefore there is no fresh candidate score to compare or use for PPO.

## Global data-quality diagnosis

The ranker's selected canonical signal, `intelligence/agents/signals/research_historical_data_quality.json`, is a **2026-09-08 all-minute** audit (`PARTIAL`). The newer daily-unit report from 2026-09-18 is also `PARTIAL`; its note is `day_coverage=0.9628 below 0.99`.

A fresh full daily-unit audit was run read-only on 2026-10-03 with the existing thresholds. It confirms a real broad-lake failure, not just stale status: **2,461 instruments, 4,307,357 daily bars, day completeness 1.0000, coverage 0.9518247 (required ≥0.99), duplicate timestamp rate 0.0000123045 (required 0.0)**. This is 53 duplicate timestamp observations by the gate's count. `alpha_allowed` remains false. The gate only returns the first 50 per-instrument rows, so this run did not identify which instruments contain those duplicates.

The candidate-scoped A2 PIT report says A2 itself is `RESEARCH_CLEAN`, but its approved protocol explicitly keeps global platform quality binding. The existing gate therefore correctly blocks ranking while the global daily lake fails. The duplicate source has now been corrected: 53 extra rows across 12 Nifty 50 timestamps were exact copies in seven monthly snapshot files partitioned by retrieval date. The seven originals were backed up to `/tmp/void_nifty50_daily_exact_duplicate_backup_20261003`; the compacted source retains all 22 unique observations. A repository-wide Parquet scan then found zero duplicate instrument/timestamp keys.

A fresh canonical audit after compaction reports **2,461 instruments, 4,307,304 daily bars, day completeness 1.0000, day coverage 0.9518 (required ≥0.99), and no duplicate-rate failure**. The daily report and unit-scoped signal were refreshed at `research/data/analytics/research/historical_data_quality_days_1_latest.json` and `intelligence/agents/signals/research_historical_data_quality_days_1.json`; the repo-wide canonical signal was not promoted. `alpha_allowed` remains false solely because of coverage. The coverage rule excuses leading absence before an instrument's first observation but expects every full-session date after that through the latest lake date. Local PIT entity `last_date` values are observed-data bounds, not authoritative delisting or suspension dates. NSE publishes a current delisted-company workbook, but it has not been archived or matched against this lake's instrument keys, and it does not by itself establish every active/suspended interval. No missing bars were fabricated and no threshold or scope binding was changed.

The backfill writer now skips exact candles already present in monthly snapshots while retaining changed observations at an existing timestamp for quality review. This prevents identical overlapping responses from adding more duplicate rows. Focused backfill and quality-gate tests pass: `.venv/bin/python -m pytest tests/unit/test_intraday_backfill.py tests/unit/test_historical_data_quality_gate.py -q` → **58 passed**.

After refreshing the daily report, the a2mom candidate screen was rerun with output redirected to `/tmp/a2mom_candidate_screen_20261003_post_dqfix.json`; the ranker returned zero rows and `BLOCKED_DATA_QUALITY`. The current candidate-scoped report still admits zero candidates while global platform quality remains binding. Further progress requires authoritative historical active-date evidence or an explicitly reviewed change to the platform's coverage scope; the current evidence does not justify either an implicit delisting inference or alpha activation.

## Required before reconsidering

1. Reconcile the four source changes and rerun the candidate screen against the exact proposed rule; do not silently refresh protocol hashes.
2. Implement and validate a prospective MFT-182 input producer that records actual arrival times, point-in-time weights, daily marks, structural-event reconciliation, and immutable published calendar snapshots.
3. Resolve delivery-cost cash headroom in the frozen sizing rule and its backtest evidence.
4. Obtain a named, dated Head-of-Trading approval record for the exact protocol before setting its future start time or capturing observations.
5. Establish at least two independently eligible, frozen sleeves with aligned features and net forward-return series on one asset/horizon. Until then, compare deterministic controls only when an eligible research dataset exists; do not fit PPO to rejected candidates, backtests presented as forward evidence, or synthetic returns.

## Verification basis

Checks used the current `CLAUDE.md` research status, MFT-181/MFT-182/MFT-202 evidence, the A2 protocol draft, the legacy observer status, and SHA-256 comparisons of the draft's pinned source and backtest paths against the working tree. The candidate screen wrote only to `/tmp`; no normal proposal or agent log was overwritten. The daily quality audit ran with `--no-write`. No capture, judgement, timer, model training, or execution command was run.

## MFT-219 exit decision — 2026-10-03

The gated-experiment preflight exit condition is satisfied: the experiment remains **BLOCKED**, with no training, seed selection, strategy budget proposal, orders, or paper session. MFT-218's environment accounting is implemented, but this does not cure the missing eligible sleeves, global `PARTIAL` data quality, unresolved forward-ledger prerequisites, or absent power-qualified aligned returns. The pre-registered PPO grid (5 seeds × 2 learning rates) and performance comparisons therefore were not run; running them on rejected or synthetic sleeves would violate the issue's screening rule. A later experiment must use new, current preflight evidence after all prerequisites pass. No trading eligibility is inferred from this preflight completion.
