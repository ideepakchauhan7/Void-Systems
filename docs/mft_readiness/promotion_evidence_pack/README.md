# Candidate-to-factory promotion evidence pack

This directory is MFT-021's deliverable: the fixed specification of what a
research alpha candidate must hand engineering before its name may be added to
`strategies/base/strategy_factory.h`.

Today nothing specifies this. The research plane produces
`data/analytics/backtest_*.json` documents and `agents/research/alpha_candidate_ranker.py`
scores them against nine gates; the engineering plane registers strategies in the
factory. There is no defined artifact that crosses the boundary. This pack is
that artifact.

## When a pack is required

Before **any** change that adds a strategy name to
`strategies/base/strategy_factory.h`, `is_supported_strategy()`, or
`config.yaml: strategy_registry`. One filled pack per candidate, named
`<candidate-alpha-name>.md` in this directory (e.g. `a8pead_h5_graded_neutral.md`).

The pack does not itself authorise the factory edit — it is the evidence the
approver reviews. MFT-022 (recorded 2026-09-10 in `CLAUDE.md` Working Rules) is
the governance control that makes an approved pack a hard precondition; this
directory is where the evidence lives. Its mechanical half is
`tests/unit/prod_core_tests.cpp::test_factory_constructs_only_observe_only_and_paper_smoke`,
which fails the moment `strategy_factory.h` can construct any strategy type
beyond `ObserveOnlyStrategy` and the paper-only `paper_smoke` diagnostic — so a
factory branch for a new name and its approved pack land in the same change or
not at all.

## The pilot route (MFT-153, approved 2026-09-26)

A pack may also be approved against the ranker's **`PILOT_ELIGIBLE`** status, not only against `PAPER_TRADE`. The ranker computes it beside the recommendation, never in place of it (`pilot_assessment` in `alpha_candidate_ranker.py`).

**Eligibility, all measured:**
- every gate except `deflated_sharpe` passes;
- deflated P ≥ 0.90 on the per-observation basis;
- `study.leg == longonly`, the bounded failure mode;
- a frozen forward holdout is declared for the name, and its status is fresh and hash-verified.

**A pilot pack must also:**
- **write the stops in:** 25% drawdown freeze, 7% day-loss freeze, and the −12.5% relative stop. The relative stop **freezes the book and recommends exit**, and liquidation is always the explicit `POST /internal/portfolio/flatten`;
- **fix the book at the tested size** (₹5M for a2mom);
- **cite the ranker run** that showed `PILOT_ELIGIBLE`.

**Scaling beyond the pilot size:** the ranker marks `stage_eligible` (`stage2`: P ≥ 0.98, ≥ 24 forward months, positive forward excess; `full`: the standing bar). The book changes only after the Head of Trading signs off by name, with an MFT-046 record.

**Demotion:** `FROZEN_RECOMMEND_EXIT` (a relative-stop breach) or `NOT_ELIGIBLE` withdraws the basis of the approval, and the pack must be re-reviewed.

Everything else below applies unchanged: the MFT-102 sessions, the approver, and what an approved pack does not grant.

## Relationship to the other controls

| Control | What it does | This pack |
|---|---|---|
| `alpha_candidate_ranker.py` (9 gates) | Scores a backtest document; `PAPER_TRADE` requires all 9 | Section 1 records the passing run and the corpus it ran against |
| MFT-022 (governance, recorded 2026-09-10) | "No name in `strategy_factory.h` without an approved evidence pack" + `test_factory_constructs_only_observe_only_and_paper_smoke` asserting the factory constructs only `observe_only` / `paper_smoke` | This pack is the thing MFT-022 requires be approved |
| Promotion Gates chain (`CLAUDE.md`) | Data quality → universe → 5 paper sessions → pre-live | Section 7 records which links are evidenced, on current-date evidence |
| MFT-035 (sandbox order-ack, `Blocked`) | A dry run against the broker sandbox | Section 7 names it as a required-before-live step |
| `core_edit_authorizations/` (MFT-092) | Named authorization for any `core/`/`connectivity/` edit | Separate. The factory is in `strategies/`, not protected by that rule — but the strategy's own `on_book` implementation and any `RiskGate` change it needs (e.g. MFT-038) are, and need their own records. |

## Who approves

**Head of Trading** — the `owner_role` on MFT-021 and MFT-022, and the role that
already holds the hypothesis-family freeze (MFT-016) and the phase-gate approvals
(MFT-099). Named and dated in the pack's approval block, before the factory edit.

**A Claude Code session must not approve a pack.** A session working this backlog
may assemble a pack's sections and draft its findings for review, but the
"Approved by" field must be filled in by an actual person with the authority to
put a strategy in front of the market — never "Claude Code", "this session", or
an agent identity. Same rule, same reason, as `core_edit_authorizations/`.

## What an approved pack does NOT grant

- **Not live activation.** A pack clears a candidate to be *registered* and
  *paper-traded under its own name*. Live is Phase 9, gated separately on every
  hard gate plus SEBI algo registration (MFT-100, `Blocked` by design).
- **Not a bypass of the mandatory stat-arb controls.** Regime filters, half-Kelly
  sizing, z-stops, and leg-risk exits stay mandatory (`CLAUDE.md`); a pack cannot
  waive them.
- **Not permanent.** A pack is evidence as of a date and a corpus. If the family
  count changes (the union bound moves — `CLAUDE.md` A13), the cost model
  changes, or the DQ signal regresses, the Section 1 run must be repeated.

## Current state

**0 candidates are promotable** (`agents/reports/alpha_corpus_snapshot_20260908.json`:
107 candidates, 14 families, 104 `REJECT`, 3 `MORE_RESEARCH`, 0 `PAPER_TRADE`).
No pack has been filled. This template exists so that if a candidate ever reaches
9/9, the bar it must clear to reach the factory is already written down rather
than argued after the fact.
