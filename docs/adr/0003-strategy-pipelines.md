# ADR 0003: Strategy pipelines: how a strategy goes from data to tradeable

**Status:** ACCEPTED 2026-09-30 (MFT-185, Head of Trading, in session chat). **IMPLEMENTED:** stages 1–4 (`8930efe75`; per-cell unit and data quality amended the same day, see "Amendment"). **APPROVED, NOT IMPLEMENTED:** stage 5, the forward-holdout rule (MFT-181, built by MFT-182). Stages 6–10 are manual gates that already exist.
**Deciders:** Deepak Chauhan (Head of Trading / Founder)
**Supersedes:** MFT-016 (frozen hypothesis-family count) and MFT-150 (Benjamini–Hochberg across families) as the multiplicity rule. Log entry 118; record `docs/mft_readiness/evidence/mft-185-2026-09-30.md`.

## Context

Until 2026-09-30 every study label was a "hypothesis family". The ranker raised the required deflated-Sharpe probability for all of them as families were added (0.95 → 0.997222 at 18), and MFT-016 froze the count so a new study needed an approval. Running one more idea was therefore a cost charged to every existing candidate, and the strategies were not independent in the one place that decides promotion.

The trial pool was never the problem. A strategy is rightly deflated for the cells it tried itself. What was wrong was the cross-strategy tax and the single shared corpus.

## Decision

**A strategy is one independent pipeline.** Nothing a strategy is scored on depends on any other strategy.

**The unit is the cell** (amendment, Head of Trading, 2026-09-30): one frozen rule, one `alpha_name`. `a2mom_12m1_quintile_longonly` and the 12-1 dollar-neutral cell are two strategies. The folder under `research/strategies/` is the cells' shared trial pool, which is what each cell is deflated against, and nothing more.

| # | Stage | Owned by the strategy | Shared (imported, never copied) | Gate |
|---|---|---|---|---|
| 1 | Data | its universe, `--end-date` pin, and data-quality route in `cells/<alpha_name>.json` | lake loaders, `pit_panel`, historical DQ gate, `india_transaction_costs.h` | a cell with a manifest: its own route only (`candidate_scoped_pit`, or a cell-scoped `historical_lake` audit), fail-closed on a `data_quality_hold`. Without a manifest: `RESEARCH_CLEAN` platform-wide, or an exact candidate-scoped PIT assessment |
| 2 | Register | `research/strategies/<slug>/strategy.json` (pools, study modules) | | named, dated Head of Trading approval line before any document is emitted |
| 3 | Study | study modules; every cell declared before the run, prediction written first; one `backtest_*.json` per cell | cost model, `bar_backtester` | none (measurement) |
| 4 | Screen | `python -m strategies rank <slug>` → `ranked_<slug>.json` | `alpha_candidate_ranker.py` gates and thresholds | all gates for `PAPER_TRADE`; deflated Sharpe uses only the strategy's own cells at P ≥ 0.95 |
| 5 | Forward proof | one frozen rule (source hashes), a no-orders shadow ledger | forward-ledger module (MFT-182) | ≥ 30 decisions and ≥ 6 months, one-sided t ≥ 2.0, Benjamini–Hochberg q = 0.05 across strategies judged in the last 12 months. Slow books use the MFT-153 pilot tier. |
| 6 | Evidence pack | `promotion_evidence_pack/<alpha>.md` | template | Head of Trading, by name (MFT-022) |
| 7 | Register in engine | factory branch, `is_supported_strategy()`, `config.yaml: strategy_registry`, `execution_profiles` (`portfolio` for held books) | `IStrategy`, `RiskGate`, OMS | MFT-022 pack and an MFT-092 core-edit authorization |
| 8 | Paper validation | five basket-replay sessions (MFT-134) | `upstox_paper_validation.sh`, manifest validator | reconnect drill, valid token, P&L reconciled, kill-switch time, sandbox ack under `paper_validation_broker_ack_us` (MFT-140) |
| 9 | Pre-live | | `pre_live_check.sh`, `trading_firm --pre-live-check`, holdings reconciliation (MFT-155), relative-stop monitor (MFT-153), MFT-093..096, SEBI registration | any failed check aborts live start |
| 10 | Live | its config and limits (per-strategy engine budget: ADR 0004, designed, not built) | order path `strategy → OrderIntent → IExecutionGateway → RiskGate → OMS`; portfolio limits (ADR 0002); daily loss limit; kill switch | risk cannot be bypassed |

**Where multiplicity is controlled.** Not at stage 4. A backtest pass promotes nothing. Stage 5 is where evidence from data that did not exist when the rule was chosen is tested, and where Benjamini–Hochberg applies across strategies. This follows MFT-181's reasoning that forward evidence owes nothing to the backtest trials.

**The register.** `research/strategies/` is the register of strategies. `tests/unit/test_strategies.py` fails on a document whose pool no strategy claims, which replaces MFT-016's `test_hypothesis_family_count_is_frozen`. MFT-181 decision 3 ("the frozen count becomes the register of approved forward strategies") is met by this directory; MFT-182 should read it rather than add a second list.

## Amendment (2026-09-30, same day)

Decided by the Head of Trading in session chat after the first implementation:

1. **Unit = cell**, as above. Every cell is listed and rankable by `alpha_name` (`python -m strategies list`, `rank <alpha_name>`) with no file of its own. A cell gets `research/strategies/<slug>/cells/<alpha_name>.json` only when it passes the screen and is approved for forward testing. The first is a2mom's.
2. **Data quality is per cell.** For a cell with a manifest, the platform-wide verdict neither blocks nor admits it. `historical_data_quality_gate.py --cell-out` audits one cell's instruments and dates, borrowing the market calendar from the latest full audit, and never writes the shared signal. a2mom's route stays the candidate-scoped PIT assessment, with an explicit MFT-179 hold.
3. **BH across strategies is kept at stage 5** (forward), as above. Only the backtest-stage correction is removed.
4. **Engine budget per strategy:** designed in ADR 0004, built when a second strategy is registered (MFT-187).

## Consequences

- **Adding a strategy no longer changes any other strategy's score.** `test_ranking_one_strategy_gives_the_same_rows_as_the_full_ranking` pins that.
- **Nothing was re-measured.** No deflated probability moved on 118 documents; a2mom is unchanged (P 0.8971, MORE_RESEARCH 9/10).
- **Study modules stay in `research/data/research/`.** The a2mom forward holdout hashes them by path and 73 files import them. A folder move needs a re-frozen holdout and a decision of its own.
- **Gate thresholds stay shared.** A threshold that can differ per strategy is a way to loosen one gate for one candidate. If one is ever needed it takes a named approval like any gate change.
- **Legacy labels keep working.** `study.strategy` is read first, then `hypothesis_family`, then `study`; documents are not rewritten.

## Risks and open items

1. **Multiplicity gap until MFT-182 lands.** The backtest-stage cross-strategy correction is gone and the forward rule is not built. Until then only the human approval steps limit false promotions. Log 115 recorded why dropping the correction is dangerous (38 zero-edge strategies at 5% give a pass 86% of the time).
2. **Overnight books.** The engine is intraday-only; ADR 0002 covers held books through step 5, and holdings reconciliation (MFT-155) and the relative-stop monitor (MFT-153) are still missing.
3. **Forward evidence is slow.** The earliest possible promotion is 2027-03-30. a2mom has 0 complete forward decisions.
4. **The "family #N" approval guards** in `fii_positioning_study.py` and `turn_of_month_study.py` still look for the old approval line and are unchanged.
5. **Merge order.** MFT-170/171 (drawdown, cost-stress and portfolio gates) edit the same ranker. This ADR's branch rebases onto them once they land, and the before/after scoring is repeated on the combined code.
