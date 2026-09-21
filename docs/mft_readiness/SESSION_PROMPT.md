# MFT Readiness — Reusable Session Prompt

Paste the block below at the start of any future Claude Code session working this plan.

---

## The Prompt

```
Read docs/mft_readiness/MASTER_PLAN.md, docs/mft_readiness/BACKLOG.csv, and
docs/mft_readiness/PROGRESS.md.

Select ONLY the current task named in PROGRESS.md, or — if it is already Done —
the next eligible unblocked task from the "Next 5 Eligible Tasks" list. Verify
its dependencies are all Done in BACKLOG.csv before starting. Inspect the
relevant code and artifacts before editing anything.

Implement it safely in paper mode. Run proportionate validation. Then update
BACKLOG.csv and PROGRESS.md with exact evidence — commands run, test output,
artifact paths, commit SHA — and stop and report results.

Never start work on dependent tasks early. Never enable live trading. Never
weaken risk, compliance, or reconciliation controls.
```

---

## Operating Rules (binding on every session)

### Task selection
- **One task per session.** Finishing early is not a reason to start the next one — dependency order is the safety property.
- A task is eligible only when **every** dependency in `BACKLOG.csv` has status `Done`.
- Never work a task whose status is `Blocked` (MFT-017, MFT-035, MFT-100). Their unblock conditions are in `PROGRESS.md`.
- If the current task turns out to be larger than expected, **split it** — add a new ID from the next unused number onward (check `BACKLOG.csv`'s highest existing ID first). Do not silently reduce scope.

### Before editing
- Read the files named in the item's `evidence_paths` column first. The audit's line references may have drifted; verify before trusting them.
- If reality contradicts the backlog item, **record the discrepancy in `notes` and report it** rather than working around it. The backlog can be wrong; silently adapting hides that.

### Protected directories
- Items marked `[CORE-AUTH]` touch `core/` or `connectivity/`. **Do not edit those directories without a named authorization record.** MFT-092 (`Done`) built the mechanism: before editing either directory, create `docs/mft_readiness/core_edit_authorizations/mft-<NNN>.md` from that directory's `TEMPLATE.md`, get a real named approval (never fill in "Approved by" with an agent identity), and reference the record from the PR. CI fails any diff touching `core/` or `connectivity/` without a matching record present in the same diff (`ops/scripts/check_core_edit_authorization.py`) — but MFT-092 being `Done` does **not** itself authorize any specific `[CORE-AUTH]` item; each one still needs its own record before editing starts.
- `infrastructure/`, `risk/`, `strategies/`, `agents/`, `ops/`, `data/`, `docs/`, `tests/` are not protected by that rule, but still require the item's stated justification.

### Hard prohibitions
- Do not enable live trading, place a real or sandbox order, or set `enable_live_execution`.
- Do not modify `config.yaml: observe_only`, `active_strategy`, or any risk limit outside an item that explicitly calls for it — and then only as a **tightening**.
- Do not lower any research gate threshold, DQ threshold, or promotion criterion to unblock work.
- Do not print, log, or persist tokens, secrets, OAuth codes, or `.env` contents.
- Do not add a name to `strategies/base/strategy_factory.h` (MFT-022 governance).
- Do not mark MFT-100 anything but `Blocked`.

### Validation, proportionate to the change
| Change touches | Run |
|---|---|
| C++ engine | `cmake --build build -j4 && ./build/prod_core_tests` (+ the specific `test_*` binary) |
| Cost model | `./build/test_india_transaction_costs` and `pytest tests/unit/test_india_costs.py` |
| Python agents / ops | `AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q` (or the specific test file) |
| CI config | confirm a green run |
| Docs / policy only | no tests; cite the artifact path |

Note: the repo has two interpreters that have disagreed before. Research and tests run under `.venv/bin/python`; confirm which one an item needs.

### Recording completion
Append to `PROGRESS.md` → *Completed Tasks*:

```
- YYYY-MM-DD · MFT-0NN · <title>
  Evidence: <exact command or artifact path>
  Result:   <what it showed, e.g. "703 passed, 0 failed">
  Commit:   <sha>
  Verified: <role>
```

Then in `BACKLOG.csv`: set `status` to `Done`, and put the evidence pointer in `notes` (append, do not overwrite the existing note).

Finally, update in `PROGRESS.md`: **Current Phase**, **Current Task**, **Next 5 Eligible**, **Blocked Tasks**, **Last updated**.

### Reporting back
End the session with:
1. Task ID and title worked.
2. What changed (files, with paths).
3. Validation commands run and their **actual** output — including failures.
4. Artifacts produced.
5. The next eligible task ID.
6. Anything that contradicted the plan.

Report outcomes faithfully. If a test failed, say so with the output. If a step was skipped, say that. A task is not Done because the code looks right.

---

## Quick Reference

- **Backlog:** 106 items as of 2026-09-08 (grows as discovery items are found) — check `BACKLOG.csv` for the current total and status counts, this file is not updated per-task.
- **Never renumber an ID.** New items append from the next unused number.
- **38 hard live gates**, 27 `[CORE-AUTH]` items (every one gated on MFT-092, directly or transitively).
- **Milestones:** M1 = MFT-101 (first honest paper session). M2 = MFT-102 (five-session campaign). M3 = a *decision package*, not activation.
- **Phase 9 (live) opens only if** every hard gate is evidenced **and** a promotable candidate exists. Today: 107 research candidates, **0 promotable**.
