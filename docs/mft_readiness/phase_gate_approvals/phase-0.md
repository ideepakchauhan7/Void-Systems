# Phase 0 exit approval — Governance and freeze

## Exit criterion (verbatim from MASTER_PLAN.md § 3)

> *"Entry: plan accepted. Exit: authorization and freeze records exist; owners named."*

## Evidence reviewed

All five items `MASTER_PLAN.md § 3` lists under Phase 0 show `Done` in
`BACKLOG.csv`, each with its own named-approval evidence:

| Item | Status | Evidence |
|---|---|---|
| MFT-092 ★ (unblocks every `[CORE-AUTH]` item) | Done | `docs/mft_readiness/evidence/mft-092-2026-09-09.md` — the core-edit authorization mechanism itself (template, process doc, CI enforcement via `ops/scripts/check_core_edit_authorization.py`) |
| MFT-016 ★ | Done | `docs/mft_readiness/evidence/mft-016-2026-09-09.md` — hypothesis-family freeze at 14, **named approver Deepak Chauhan, Head of Trading, confirmed directly via AskUserQuestion before any file was touched** |
| MFT-022 ★ | Done | `docs/mft_readiness/evidence/mft-022-2026-09-10.md` — strategy-registration-blocked-until-promotable governance control, mechanically enforced by `test_factory_constructs_only_observe_only_and_paper_smoke` |
| MFT-046 | Done | `docs/mft_readiness/evidence/mft-046-2026-09-10.md` — risk-limit change-control policy (`docs/mft_readiness/risk_limit_change_control_policy.md`), named-approval-required for any loosening |
| MFT-099 (this item) | — | This record and the `docs/mft_readiness/phase_gate_approvals/` mechanism it establishes |

**"Authorization and freeze records exist"** — literally true: the
core-edit authorization directory (MFT-092), the hypothesis-family freeze
in `CLAUDE.md` (MFT-016), the strategy-registration freeze (MFT-022), and
the risk-limit change-control policy (MFT-046) are all in place and in
force. **"Owners named"** — every one of the four names a real owner role
(Compliance Lead for MFT-092/046, Head of Trading for MFT-016/022), and
MFT-016 specifically carries a real individual's name (Deepak Chauhan)
against a real, dated decision, not just a role label.

## Approved by

Deepak Chauhan, Head of Trading — confirmed directly via AskUserQuestion,
matching this backlog's own established pattern for this class of
decision (MFT-016's identical confirmation flow).

## When

2026-09-14

## Scope note

This record covers Phase 0 exactly as `MASTER_PLAN.md § 3` defines it —
the five items listed there. It does not assert anything about Phase 1's
own readiness. Separately worth noting, discovered while compiling this
record: every item `MASTER_PLAN.md § 3` lists as Phase 2's entry criterion
(MFT-002, 004, 037, 045, 047, 056, 084, 103) is also `Done`, which is the
practical substance of Phase 1's own work — see
`docs/mft_readiness/evidence/mft-099-2026-09-14.md` for that finding. A
`phase-1.md` record was deliberately not drafted here; Phase 1's exit
criterion in `MASTER_PLAN.md` is narrative rather than an itemized list
the way Phase 0's is, and this item's own scope is Phase 0's five named
criteria. Whether to formalize a Phase 1 exit record the same way is a
decision for whoever owns that call, not assumed here.
