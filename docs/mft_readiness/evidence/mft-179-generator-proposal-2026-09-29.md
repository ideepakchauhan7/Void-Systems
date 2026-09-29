# MFT-179 proposal: re-derive a2mom's candidate-scoped PIT chain on the fixed panel

**Status: PROPOSED, needs the Head of Trading's approval of the design before anything is built.** Written 2026-09-29 by a Claude Code session. Nothing below changes a gate threshold or what the gate checks. It makes the existing checks runnable on a new panel.

## Where it stands
- **Stage 1 (net validation) is re-run on the MFT-180 panel:** `intelligence/agents/reports/momentum_validation_20260929/`, pinned to 2026-09-04, under a byte-identical copy of the 20260917 protocol.
  - Raw book excess is 10.09 → **10.04** %/yr (next close, 4 bps). Risk-adjusted is 8.50 → 8.55.
  - Held missing-price name-days are unchanged (8,750 raw).
  - The raw-price audit is clean: 0 adjusted-without-raw, 0 conflicting cells.
- **The published ranking stays `BLOCKED_DATA_QUALITY`.** The candidate-scoped gate (`candidate_pit_quality_gate.py`) reads six artifacts, and four of them cannot be regenerated today:

| Gate input | Built by | Can it run on the new panel? |
|---|---|---|
| `validation.json` (stage 1) | `momentum_net_validation` | **Yes, done 2026-09-29** |
| validation `verification.json` (status PASS: source/input/protocol hashes, legacy Sharpes, test count, per-ledger accounting checks) | **nothing in the repo** | No |
| valuation and successor ledgers, `successor_reconciliation.json` (stage 2) | `momentum_reconciliation` | No. Its paths are hard-wired to the 20260917 directory, it asserts valuation ledgers that no code writes, and it reads the panel unpinned, which reaches into the holdout |
| execution `results.json` (stage 3, BE exits) | `momentum_be_exit_study` via `--be-exits` | No. Its paths are hard-wired, and it asserts saved BE ledgers |
| execution `verification.json` (input hashes match, ledgers reproduced, order counts, ledger hashes) | **nothing in the repo** | No |
| `residual_audit.json` (stage 4) | `candidate_pit_residual_audit` | Paths are hard-wired to 20260919. Its rules are name-specific and hand-reviewed |

The raw-archive fingerprint also covers **every** stored bhavcopy day: 2,783 archives on 2026-09-17 and 2,798 today. The nightly 20:45 refresh adds one. The gate requires stage 1 and stage 3 to carry the same fingerprint, so a refresh landing between two stages would fail the chain.

## Proposed design (option A: parameterise and verify; no new measurement)
1. **Parameterise the three stage scripts.** Add `--validation-dir`, `--pit-root`, `--end-date` and `--archive-end` to `momentum_reconciliation`, `momentum_be_exit_study` and `candidate_pit_residual_audit`, and add `--archive-end` to `momentum_net_validation`'s raw audit.
   - **Every default stays what it is today**, so the old chain's commands are unchanged.
   - `--archive-end` limits the archive fingerprint to days up to that date. The new chain uses 2026-09-04, so a nightly refresh cannot break the lineage between stages.
2. **Write mode for ledgers that do not exist yet.** On a fresh directory, `--write` writes the valuation and BE ledgers. The default mode keeps asserting them, as today. The new chain runs twice, write and then assert, so determinism is proven, not assumed.
3. **One new module, `momentum_chain_verify.py`.** It writes both `verification.json` files from exactly the checks the existing files record:
   - hashes, protocol hash and legacy-Sharpe match;
   - per ledger: finite values, non-negative cash, the P&L/equity identity, cost/turnover, terminal mark plus unsettled cash, and completed successor grants;
   - per ledger: order counts and ledger hashes.

   It invents no new check.
4. **Hand-reviewed inputs are copied, not regenerated.** These are the successor protocol (7 issuer-evidenced transitions, 3 documented exclusions) and the residual protocol (MEGH blackout, JPASSOCIAT, post-window exits).
   - If the new replay produces a residual these rules do not cover (the fix added SBC and CUPID to five in-window decisions), **the chain stops and reports it.**
   - A rule for a new name needs its own evidence and your approval. It is never generated.
5. **A new candidate-PIT protocol** (`candidate_pit_quality_<date>/protocol.json`) points at the new chain and at the 2026-09-29 A2 documents. Its approval is added to `APPROVALS` in `candidate_pit_quality_gate.py` with a dated record. **That is a second decision for you, taken after you have seen the results.**

**Rejected, option B:** re-point the gate at the new stage 1 and drop stages 2–4. That removes checks from a data-quality gate, which is a loosening and prohibited.

## Acceptance
- **The old chain still reproduces with the new code.** Using the pre-MFT-173 panel (`runtime/mft173_panel_backup_20260928`) and `--archive-end` set to the original 2,783-archive date:
  - every 20260917 ledger hash, `results.json` metric and `verification.json` field matches;
  - the new verifier, pointed at the old chain, reproduces the existing `verification.json` files.

  This is what shows the parameterisation changed nothing.
- **The new chain** runs end to end, pinned to 2026-09-04, twice, with byte-identical ledgers.
- The gate's verdict for a2mom and a2rav is **whatever it comes out as**: `RESEARCH_CLEAN`, `PARTIAL`, or stopped on an uncovered residual.
- Tests: one small test that the verifier fails on a ledger that breaks the equity identity. The existing `test_candidate_pit_quality_gate.py`, `test_momentum_net_validation.py` and `test_momentum_signal.py` must keep passing.

## Size and risk
About one session. It is research-only: no engine, config or risk-limit change, no orders. The risk is that the old chain does not reproduce, for example because the 2,783-archive set cannot be recovered exactly. If so, the work stops and reports before building on it.

## Decision needed
Approve option A as designed, or say what to change. A second approval, of the new protocol, comes after the results.
