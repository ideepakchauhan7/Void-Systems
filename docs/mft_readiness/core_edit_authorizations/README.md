# Core-edit authorizations

`core/` and `connectivity/` are the C++ trading-core directories CLAUDE.md's
Working Rules protect. This directory is MFT-092's deliverable: the
mechanism by which a change to either directory gets a written, named
authorization before it is made — not after, and not by the session making
the change.

## The rule

**No PR may change a file under `core/` or `connectivity/` unless this same
PR also adds or updates a matching file in this directory.** CI enforces the
mechanical half of that (`infrastructure/ops/scripts/check_core_edit_authorization.py`,
run by `.github/workflows/core-edit-authorization.yml` on pull requests; repaired
2026-09-21 — see `docs/mft_readiness/evidence/mft-092-control-repair-2026-09-21.md`,
which also states what it does not cover): a diff touching either
protected directory without a corresponding record change here fails the
build. CI cannot verify the record's *content* — that the approver is a real
named person, that "why" is a genuine reason and not filler — that half is a
human review responsibility, same as it always was for anything else in this
repo's review process.

## Process

1. **Before editing `core/` or `connectivity/`**, create
   `mft-<NNN>.md` in this directory from [`TEMPLATE.md`](TEMPLATE.md), where
   `<NNN>` is the backlog item's own ID (e.g. `mft-110.md` for MFT-110). One
   record per authorized backlog item, not per commit — a single item may
   touch these directories across more than one PR as it's built out; they
   all point at the same record.
2. **Fill in every field**: what specific change is being authorized, why it
   is necessary, who approved it (a real name and role — never "Claude
   Code," "this session," or an agent identity; the entire point of this
   control is a check external to whoever writes the code), and when.
3. **Get the approval before writing code**, not after. A record written
   after the fact to justify a change already made is not an authorization,
   it is a rationalization, and defeats the control's purpose.
4. **Reference the record from the PR** that makes the change — the PR
   description should link `docs/mft_readiness/core_edit_authorizations/mft-<NNN>.md`
   explicitly, and the record should name the PR once it exists (a record
   can be created before the PR does, since approval has to precede the
   edit; update it with the PR link once opened).
5. **A Claude Code session must not approve its own core edit.** This
   session (or any future one working this backlog) may draft a record's
   what/why for the operator's review, but the "who approved" field must be
   filled in by an actual human with the authority to accept the risk, not
   generated automatically. If a session finds itself about to fill in that
   field with anything other than a name the operator gave it in this
   conversation, it should stop and ask instead.

## Why per-item, not per-commit or blanket

A blanket authorization ("core edits are fine for the rest of this backlog")
would make the control meaningless — MFT-092 exists specifically because
`core/` and `connectivity/` are the two directories a bug in can misprice
risk or misroute an order, and the backlog's own protected-directory rule
(then in `SESSION_PROMPT.md`, now in the repo-root `CLAUDE.md`) already required a specific,
named authorization before any such edit. This directory is where that
specific naming actually lives, rather than a promise in a session's own
conversational memory that the next session has no way to verify.

## What this does not do

Completing MFT-092 does **not** retroactively authorize any of the 19
backlog items that directly depend on it (MFT-003, 006, 007, 008, 011, 024,
026, 027, 030, 031, 038, 047, 049, 068, 074, 084, 106, 110, 117 as of
2026-09-09), nor the further items gated on those transitively. It makes
those items *dependency-eligible* — their one blocking dependency now shows
`Done` in the backlog (Linear since 2026-09-25) — but each one still needs its own record created
here, with its own named approval, before any editing starts. Do not read a
`Done` MFT-092 as a green light to start touching `core/` or `connectivity/`
directly.
