# ADR 0001: VOID SYSTEMS Repository Rebrand and Restructure

**Status:** Accepted (scope), IN PROGRESS (execution) — 2026-09-15
**Deciders:** Deepak Chauhan (Head of Trading / Founder)

## Context

An externally authored architecture/migration report (`Executive Summary.pdf`,
ChatGPT-generated) proposed transforming this repository into a "VOID SYSTEMS"
division-aligned codebase: a literal `void-systems/` root with
`apps/`, `core/`, `markets/`, `intelligence/`, `research/`, `infrastructure/`
subtrees, plus containerization, CI, observability, and Upstox compliance
hardening.

A repository audit performed before any change (three parallel read-only
explorations of the C++ trading core, the Python agent/research tree, and the
governance/ops/CI tooling) found that the source report was written without
inspecting this codebase: most of what it described as missing already exists,
generally more rigorously than proposed (CI, Docker Compose, structured
logging, Prometheus/Grafana, an encrypted token vault, a working order
throttle, a real kill-switch, and — not anticipated by the report at all — an
existing 106-item change-control backlog under `docs/mft_readiness/` with 89
dated evidence records and 36 named-human-approved core-edit-authorization
records).

Two things the report correctly identified as real gaps: no `X-Algo-Name`
order header anywhere in the codebase, and no static-IP/egress-proxy
configuration. Both are already tracked as `MFT-094`, gated on Upstox's
written response to a compliance/vendor outreach rather than on code effort.

The full audit and file-level migration plan are recorded at
`/home/deepak/.claude/plans/adaptive-orbiting-firefly.md` (session-local; not
part of the repo).

## Decision

Execute the rebrand as a literal `void-systems/` root, per explicit operator
confirmation, in the following phases:

- **M0** — documentation corrections and this ADR (no code moves; done in this
  change).
- **M1** — reparent all non-trading-critical trees (Python `agents/`,
  `research/`, `data/`, `ops/`, `docs/`, Python `tests/unit/`) into the new
  layout. No CI gate applies to these paths.
- **M2** — reparent `core/`, `connectivity/`, `risk/`, `strategies/`, and the
  C++ `infrastructure/` tree. **Gated**: this repository's own CI
  (`ops/scripts/check_core_edit_authorization.py`, per MFT-092) mechanically
  refuses any diff touching `core/` or `connectivity/` without a matching,
  pre-written `docs/mft_readiness/core_edit_authorizations/mft-<N>.md` record
  naming a real human approver. `risk/` and `strategies/` are held to the same
  standard even though the script does not literally name them, because they
  are equally trading-critical (the pre-trade risk gate and the strategy
  factory/cost model). This phase is a pure path refactor — file moves and
  mechanical path-string updates only, zero logic changes — and does not start
  until that authorization exists.
- **M3** — implement the `X-Algo-Name` header and egress-proxy config
  mechanisms (additive, default-off, does not itself close `MFT-094`, which
  stays gated on Upstox's response). Same authorization family as M2 since it
  touches `connectivity/`.
- **M4** — optional, deferred: genuinely new infrastructure-as-code
  (Terraform/Kubernetes) if still wanted once M0–M3 land. Not assumed
  necessary — this desk's own documented economics (small capital, no DMA/
  FPGA, mid-frequency) do not call for distributed infrastructure, per
  `CLAUDE.md`.

## Consequences

- `CLAUDE.md`'s dated research-log entries are **not** rewritten path-by-path;
  they describe what was true when written and the file's own content
  repeatedly treats retroactive rewriting of history as a defect class. A
  single redirect note is added instead, pointing to a path map once M2 lands.
- `docs/mft_readiness/` is reparented as a whole subtree, never restructured
  internally, to avoid invalidating its 89 evidence-file cross-references and
  the `BACKLOG.csv` evidence-path column.
- Every phase is verified against the existing baseline (full C++ build and
  test suite, `latency_regression`, `pytest tests/unit`, and the core-edit-
  authorization checker) before being considered complete, so a regression is
  caught at the phase that introduced it rather than at the end of the whole
  migration.
