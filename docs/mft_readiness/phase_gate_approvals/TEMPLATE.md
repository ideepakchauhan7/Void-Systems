<!--
MFT-099 phase-gate approval record template. Copy this file to
phase-<N>.md (the phase number from MASTER_PLAN.md § 3) in this same
directory. A session may fill in everything except "Approved by" and
"When" -- see README.md for why, and who may fill those two in.

Delete this comment block in the copy; keep the section headers below.
-->

# Phase <N> exit approval — <phase name, from MASTER_PLAN.md>

## Exit criterion (verbatim from MASTER_PLAN.md § 3)

> <quote the phase's stated Exit line>

## Evidence reviewed

For each backlog item MASTER_PLAN.md lists under this phase: its
`BACKLOG.csv` status, and a link to its own evidence record.

| Item | Status | Evidence |
|---|---|---|
| MFT-<NNN> | Done | `docs/mft_readiness/evidence/mft-<NNN>-<date>.md` |

## Approved by

Name and role of the person accepting that this phase has exited — not an
agent identity, not "Claude Code," not this session. If this field cannot
be filled in with a real name because approval has not actually happened
yet, this record is not ready and the phase has not exited.

## When

Date the approval was given (not the date this record file was created,
if those differ).

## Scope note (optional)

Anything the exit criterion does not cover, or a caveat worth recording
alongside the approval (e.g. "criteria met, but see X for a related open
item not itself part of this phase's checklist").
