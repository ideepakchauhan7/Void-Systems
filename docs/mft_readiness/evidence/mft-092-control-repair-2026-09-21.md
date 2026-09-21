# MFT-092 control repair — 2026-09-21

**Requested by:** Deepak Chauhan, Founder, in-session, 2026-09-21 ("fix the MFT-092 control").
**Nature of change:** a fix to a governance control. **Every change makes the control stricter; none loosens it.** The protected set is unchanged.
**Not a core edit:** nothing under `apps/trading-core/` or `markets/connectivity/` was touched, so no MFT-092 authorization record is required for this change itself.

## What was wrong — the control had been passing every core edit, and had never run

Found while repairing dead paths in `infrastructure/` (the first blanket rewrite altered its protected prefixes and broke 6 of its own tests; that edit was reverted, and the underlying question investigated properly).

| # | Defect | Effect |
|---|---|---|
| 1 | **Layout.** Protected prefixes were hardcoded `void-systems/apps/trading-core/` and `void-systems/markets/connectivity/`, the layout when the repository root was the parent directory. In the current flat layout `git diff --name-only` emits `apps/trading-core/...`. | Matched nothing. **Every core edit passed.** |
| 2 | **Renames.** `--name-only` lists only a rename's *destination*. | Moving a file **out of** a protected directory showed nothing touched. |
| 3 | **Deleted records.** A deleted authorization record appears in the name list. | Editing core while **deleting** an old record counted as "a record is present". |
| 4 | **Not wired to anything.** The README and `mft-092-2026-09-09.md` describe a step in `.github/workflows/build-and-test.yml`. `origin/master` has 9 commits and **no `.github` directory at all**. | Even a correct script never ran. |

Defects 2 and 3 were confirmed against real git in a scratch repository before any change was made.

## What changed

- `infrastructure/ops/scripts/check_core_edit_authorization.py`: paths are canonicalised by stripping **every** leading `void-systems/` (so both layouts are protected, and a doubled prefix fails closed — a first draft stripped only one and let it escape; a test caught that); `git diff --name-status --no-renames`; a deleted record no longer counts; `evaluate()` gained an optional `deleted` argument (existing callers unchanged).
- `.github/workflows/core-edit-authorization.yml`: new standalone workflow on `pull_request`, `fetch-depth: 0`, diffing `origin/<base>` against `HEAD`. Recreated because the original `build-and-test.yml` never came across the layout flattening; its C++ build and secret-scan steps are **not** reconstructed here.
- `tests/unit/test_check_core_edit_authorization.py`: 10 → 23 tests, including 4 that run **real git** in a throwaway repository (the original docstring said the plumbing was "rehearsed, not unit-tested", which is how defect 2 survived).

## Verification

- All 10 original tests pass **unchanged**.
- The 13 new tests: **10 fail against the original script**, all 23 pass against the fix.
- **On this repository's real tree** (scratch clone, real `apps/trading-core/engine/main.cpp`, exact workflow command): the original script **exit 0** (edit passed); the fixed script **exit 1**; adding a record to the diff → **exit 0**.
- Workflow YAML parses. **It has NOT been run on GitHub** — there is no runner here — so whether it triggers and resolves `origin/<base>` there is unverified.

## What this does NOT do — decisions left open

1. **The control only bites on pull requests.** A direct push to the default branch has no base to diff and is not checked. Making it binding needs **branch protection requiring PRs and this status check**, a GitHub repository setting. `origin/master` currently holds this session's commits, so pushes to it are already happening.
2. **The protected set is only two directories, and covers neither the risk gate nor the strategy factory.** `markets/risk/pretrade/risk_gate.h` (`RiskGate`), `markets/strategies/base/strategy_factory.h`, `core/` and `research/backtesting/` are unprotected by this control. Those are governed separately (MFT-046 for risk limits, MFT-022 for registration) by procedure, not by this check. Widening the set is a policy change and was **not** made.
3. The content half — that the approver is a real named person — remains a human review.
