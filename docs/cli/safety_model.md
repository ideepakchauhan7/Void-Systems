# `mft` safety model (Phases 1–4 and later control policy)

The repository is a safety-critical trading system. The CLI adds no execution bypass. Existing engine checks, human promotion gates and `AGENTS.md` controls remain authoritative. Phase 4 adds GET-only local engine views and review-only promotion artifacts; its control verbs return `UNAVAILABLE` without executing scripts or POST requests. Tests use fixtures.

## Command effects and default policy

| Effect | Examples | Proposed default |
| --- | --- | --- |
| Read-only | status, doctor local checks, GET telemetry, list/show, log tail | Allowed; report mode, source and freshness. Network probes require explicit `--online`. |
| Research artifact write | bounded backfill, quality report, feature/universe snapshot, diagnostic backtest, run manifest | Explicit `run`/`build`/`check` action; `--dry-run` previews. Backfill data goes to the existing lake; other Phase 3 artifacts stay under the run ID. |
| Config write | universe `--apply-config`, risk/config change | Not in first release. Later: explicit command, diff, backup, named approval where policy requires. |
| Session control | start/stop paper, service restart, job kill | Not in first release. Later: exact target, `--confirm`, approved action, observed outcome. |
| External sandbox | sandbox shadow, broker ack probe | Treat as externally mutating, even under paper config; explicit operator action and audit. |
| Live/order control | deploy, stop, cancel, flatten, pause/resume, reload, promote, kill | No initial adapter. Design separately with action-bound approval and existing engine gates. Agents cannot call these through `mft`. |

Future trading or config control commands should default to `--dry-run` where feasible. The current research `run` and `build` verbs are explicit artifact actions; `--dry-run` previews them. A plan is not authorization. Live, order and destructive controls require a separate action-bound approval design. Avoid `--approval-token <secret>` in argv, shell history, logs and run manifests. The CLI rejects a selected `--env` that disagrees with config; future controls must also check the observed engine mode before and after action.

## Evidence gates

1. **Data and research:** exact dataset/date/instrument scope, source hashes and governing DQ signal. `PARTIAL`, `OPS_ONLY` or `REJECTED` is diagnostics-only; alpha generation/promotion stays blocked. A clean report from another scope does not clear the gate.
2. **Strategy:** research pool/cell manifest and executable factory support are distinct checks. An unsupported strategy name must fail before `backtest_runner`, because the current factory otherwise falls back to observe-only. Do not count diagnostic strategies as alpha evidence.
3. **Backtest and forward proof:** pin code/config/data/features/universe/costs/slippage; require net-cost metrics, robustness and strategy-specific forward-holdout rules in ADR 0003. Candidate/ranker output is an advisory recommendation.
4. **Paper:** named promotion evidence pack, approved paper scope, five qualifying sessions, measured reconnect/latency/sandbox acknowledgement, paper PnL reconciliation and monitoring. A paper start is not a paper validation pass. Paper mode does not model broker RMS/margin.
5. **Live:** current-date broker-backed reconciliation, startup validator, risk limits, holdings/positions, execution report path, regulatory/approval records and all paper gates. No `mft` status line may claim live-ready from one passing check. Existing engine locks (`enable_live_execution`, `execution_reports_enabled`, StartupValidator) remain mandatory.

At inventory time the governing tick signal is `OPS_ONLY` and the historical one-day signal is `PARTIAL`, both alpha-disallowing. The C++ factory has no alpha. Accordingly, real `research_to_paper` must return `BLOCKED_REVIEW` and `NOT_DEPLOYED`; `paper_to_live` can at most assemble a review package. A fixture/diagnostic end-to-end test is labelled `TEST_ONLY`.

## Control API and agents

The internal server binds to loopback and rejects every POST without a nonempty `X-Internal-Api-Secret`. This transport gate is not human approval. The API offers GET health/positions/PnL/risk/orders/latency and POST kill, pause/resume, config reload, order cancel, portfolio flatten/acknowledge, overnight acknowledge and promote. POST returns `202 queued` for several operations; a future CLI must wait for and record the resulting state before reporting completion. `/internal/order/dry-run` currently reports a static accepted response and is not a risk validation oracle.

`AgentBase --test` and its shared `--run-once` path use `AGENT_TEST_MODE`; bespoke agents may use `--run-once` for a real run. A registry must record this per agent and default to safe test execution. The existing `TOUCHES_CONTROL_PLANE` flag and `--force-real-run` guard do not authorize a general `mft agent run` pass-through. Hermes/OpenClaw generated skills remain review-only and are never imported or auto-enabled. Debate participants produce proposals, critiques, rebuttals and recommendations, never deployments or approval records.

## Output, logs, and failure behavior

- Redact tokens, passwords, OAuth codes, account numbers, authorization headers, token-vault contents and full order payloads from table/JSON/YAML, errors, subprocess tails, manifests and logs. Credential checks report presence/expiry class only. Do not read `.env` contents into ordinary CLI output.
- Keep paper, sandbox and live labels in every status and run record. Display `UNAVAILABLE` for absent services, `BLOCKED` for failed policy/evidence and `FAILED` for attempted operation errors; never turn missing evidence into a successful empty result.
- Current commands use a fixed backfill source and known C++ runner, with bounded arguments and timeouts. `KeyboardInterrupt` records a failed terminal event; resumable CLI orchestration remains future work.
- Run IDs cannot overwrite completed manifests. The current manifest records code/config provenance and selected input/output hashes; complete artifact indexing and approval references are future work.
- A control action requires explicit operator authorization for that exact action. The CLI must not turn a general request for status, analysis, research or workflow planning into a start, stop, reload, kill, cancel or live activation.

See [architecture.md](architecture.md) for the implementation boundary and [system_inventory.md](system_inventory.md) for source evidence.
