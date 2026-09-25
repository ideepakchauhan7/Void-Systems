# Phase-gate approval records

`docs/mft_readiness/MASTER_PLAN.md` defines this backlog's ten phases
(0–9), each with a stated entry and exit criterion. This directory is
MFT-099's deliverable: the mechanism by which a phase's exit becomes a
dated decision with a named approver, rather than something inferred
later from a CSV column all happening to read `Done`.

## The rule

**A phase is not "exited" merely because every backlog item MASTER_PLAN.md
lists under it shows `Done` in Linear** (the backlog's home since
2026-09-25; `BACKLOG.csv` before that). That is a necessary
precondition, not the decision itself — per this backlog's own standing
rule (see `docs/mft_readiness/core_edit_authorizations/README.md`'s
identical discipline for core edits), **a Claude Code session may compile
the evidence that a phase's criteria are met and draft the record, but it
may not fill in "Approved by."** That field must be a real, named person
with the authority to accept what advancing to the next phase implies —
for Phase 0 specifically, Head of Trading, matching MFT-016 and MFT-022's
own designated `owner_role`.

## Process

1. **When a phase's exit criterion (per `MASTER_PLAN.md § 3`) appears
   satisfied**, create `phase-<N>.md` in this directory from
   [`TEMPLATE.md`](TEMPLATE.md).
2. **Compile the evidence**: for each backlog item `MASTER_PLAN.md` lists
   under that phase, confirm its status and link its own evidence record.
   This part a session may do — it is verification against records that
   already exist, not a judgment call.
3. **Get the approval before marking the record complete.** A record
   naming an approver who was never actually asked is not an approval, it
   is a fabrication, and defeats the control's purpose — the same
   principle `core_edit_authorizations/README.md` states for core edits.
4. **The approved record is the exit.** Downstream phases whose entry
   criterion depends on the prior phase's exit should reference this file,
   not just the prior phase's item statuses.

## What this does not do

A phase's exit record does not retroactively authorize starting the next
phase's own gated items (e.g. `[CORE-AUTH]` work) — each of those still
needs its own authorization under its own control (see
`core_edit_authorizations/` for the core-edit case). It records that the
phase *transition itself* was a decision, not drift.
