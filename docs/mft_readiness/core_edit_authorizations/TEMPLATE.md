<!--
MFT-092 core-edit authorization record template. Copy this file to
mft-<NNN>.md (the backlog item ID being authorized, e.g. mft-110.md) in
this same directory and fill in every field below BEFORE any editing of
core/ or connectivity/ begins for that item. See README.md for the process
this record is part of, including who may fill in "Approved by."

Delete this comment block in the copy; keep the section headers below.
-->

# Core-edit authorization — MFT-<NNN>

## What

The specific file(s) and change being authorized. Name exact paths under
`core/` or `connectivity/`, not a general area — "add a Prometheus counter
read in `core/engine/trading_system.h::render_prometheus_metrics()`," not
"metrics improvements." If the backlog item's own `evidence_paths` already
names the files precisely, it is fine to reference that rather than
retype it, but say so explicitly.

## Why

The justification, in terms of the actual risk or correctness gap this
closes — not "the backlog asked for it." Reference the backlog item's own
`definition_of_done` and `notes` fields, and any prior evidence file that
established the gap (e.g. a DISCOVERY item's own finding).

## Approved by

Name and role of the person accepting responsibility for this change
reaching the trading core — not an agent identity, not "Claude Code," not
this session. If this field cannot be filled in with a real name because
approval has not actually happened yet, this record is not ready and no
edit may start.

## When

Date the approval was given (not the date the record file was created, if
those differ — approval should precede the record, not the reverse).

## PR

Link to the pull request that makes this specific change, once it exists.
Leave as "pending" if this record was created before the PR was opened —
approval has to precede the edit, so the record can exist first; update
this field once the PR is up.

## Scope note (optional)

Anything the approval does *not* cover, if the authorized change is
narrower than the backlog item's full DoD — matching this project's
existing discipline of recording honest partial scope rather than letting
a narrow authorization be read as broader than it is.
