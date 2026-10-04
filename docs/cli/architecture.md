# `mft` architecture (Phases 2–8)

The CLI implements a Python operator shell for system/config inspection, bounded data/research adapters, read-only lifecycle views, review orchestration, run-history/ops/dashboard/job inspection, and run-local candidate and research-data stage adapters. Paper/live controls remain unavailable. The `candidate_research` MFT adapter calls existing builder functions in-process and redirects every output into its MFT run directory; the legacy script is not invoked. It requires clean governing and date-matched data quality and never runs generated experiment plans. The `research_data` stages snapshot bounded local inputs and redirect all outputs into the MFT run. Three stages are local-only; `historical_ohlc` and `alternative_research` contact only their bounded, explicitly selected sources. The broad legacy pipeline remains unavailable. Agent tests are curated and require explicit shared-artifact acknowledgement; debates use configured local Ollama routes and produce review-only transcripts. Run-history paths are constrained to MFT run directories, ops probes use fixed localhost GET endpoints, and process status uses allowlisted PID files. The trading engine, RiskGate, OMS and broker gateway remain the only execution path. The root of this checkout is `/home/deepak/void-systems`; the launcher resolves it from its own location and uses `.venv/bin/python`.

## Boundaries

```text
operator / automation
       |
       v
mft parser + typed arguments + help
       |
       v
command policy (mode, effects, approval, dry-run)
       |
       v
application adapters -------- run manifest / output formatter
       |                         |
       +-- existing Python funcs |-- runtime/mft/runs/<run_id>/
       +-- fixed script allowlist |-- structured event log
       +-- localhost GET API     |-- redacted JSON/YAML/table
       +-- C++ binaries          |
       |
       v
existing domain gates: DQ, strategy register/factory, RiskGate,
StartupValidator, reconciliation, paper validation, human approvals
```

No CLI code enters the C++ trading hot path. The registry currently accepts only `read` and `artifact` effects; control effects are design proposals. There is no arbitrary shell/script pass-through. Read-only status uses the existing internal API GET. A future queued control response would require follow-up state verification.

## Module layout

```text
mft                     # repository-local launcher
mft_cli/
  __main__.py           # .venv/bin/python -m mft_cli
  cli.py                # parsing and command registration
  registry.py           # typed read/artifact command registration
  context.py            # repository paths and validated options
  output.py             # JSON, YAML, table and redaction
  runs.py               # no-overwrite run manifests and JSONL events
  services.py           # strict config read, status and doctor probes
  research.py           # bounded Phase 3 data/research adapters
  lifecycle.py          # Phase 4 read-only engine and promotion views
  orchestration.py      # Phase 5 workflows, Phase 7–8 bounded pipeline adapters
  operations.py         # Phase 6 run history and read-only ops inspection
tests/unit/test_mft_cli.py
tests/unit/test_mft_phase3.py
tests/unit/test_mft_phase4.py
tests/unit/test_mft_phase5.py
tests/unit/test_mft_phase6.py
tests/unit/test_mft_phase7.py

Remaining: isolate the broad registry/coverage/status outputs from the legacy research-data script; individual collectors are selectable now.
```

The repository-local `mft` launcher is executable as `./mft` or through `PATH`. No Rust crate is needed: there is no Rust in the current platform. The project venv lacks Click and does not have pip, so the CLI uses `argparse` and a typed explicit command registry without adding a dependency. Avoid a generic provider plugin loader until a second tested provider exists. JSON is standard library; YAML uses the existing pinned PyYAML, and table output uses plain text.

## Command contract

- Canonical pattern: `mft <domain> <resource> <action> [options]`; domain-level verbs such as `system status` and `research run` are concise aliases with their own `--help`.
- Global options: `--config`, `--env dev|paper|live`, `--dry-run`, `--output json|yaml|table`, `--verbose`, `--quiet`, `--no-color`, `--run-id`. `--env` must agree with the selected config and observed engine mode; it never overrides an engine into live mode.
- Default output envelope: `schema_version`, `command`, `mode`, `status` (`PASS`, `WARN`, `BLOCKED`, `UNAVAILABLE`, `FAILED`, `QUEUED`), `run_id`, `checks`, `artifacts`, `warnings`, `timestamp_ist`. Never flatten unavailable into pass. JSON/YAML are stable machine interfaces; progress and diagnostics go to stderr.
- `system doctor` has local checks (config parse/semantics, credential *presence*, disk, artifacts, lake/catalog availability, installed binaries, registry and gate consistency) and optional `--online` read-only probes (localhost health, broker/data-source session checks through safe existing read methods). No order dry-run endpoint is treated as a risk check; it currently returns a static accepted result.
- `system status` is a brief snapshot from local files and localhost GETs with separate paper/live mode labels and evidence timestamps. It never infers live readiness from a healthy process.
- `config show` redacts secret/account fields recursively; `config validate` is a strict JSON syntax and safety-field check, not a C++ startup certificate. `config set/reload` are separate future actions, never an implicit side effect of validation.
- Every action gets a run ID and JSONL start/finish events. Backtest and backfill adapters have bounded timeouts. Rich progress logs and interrupt/resume handling remain future work. Exit code 0 means completed checks, 2 means invalid invocation, 3 means blocked by policy/evidence, 4 means unavailable dependency, and 1 means execution failure.

## Reproducibility and workflow state

`runtime/mft/runs/<run_id>/manifest.json` is created with no overwrite. It currently records command, status, git SHA and dirty marker, config SHA256, result and artifact paths. The Phase 3 adapters add source/input hashes where available, dates and strategy names. Secrets and full order payloads are redacted. Phase 6 adds `runs list/show/artifacts/logs`; artifacts outside the selected run directory are omitted, and logs expose only MFT event fields. Full per-input versions, feature definitions, cost assumptions, output hashes for every stage, and resume locks remain future work; do not treat the current manifest as a complete reproducibility certificate.

The workflow engine records an inspectable fixed stage plan and current preflight results. `research_to_paper` does not run the missing end-to-end research/backtest adapter; it stops at data-quality, factory and adapter gates. `paper_to_live` assembles a promotion review and does not call engine startup or internal POST controls. Agent test adapters run only allowlisted scripts with `--test`, a bounded timeout and explicit acknowledgement that agent-owned shared artifacts may change. Local debate rounds use configured Ollama routes with memory disabled for the request; transcripts are advisory and saved under the MFT run. The `candidate_research` adapter is run-local and DQ-gated; `research_data` exposes three local and two bounded network-backed stages under the MFT run. The broad pipeline remains unavailable.

## Domain adapters and dependency seams

| Adapter | Reuse | Initial scope | Required pre-exposure check |
| --- | --- | --- | --- |
| Research/data | `data.research.*`, `DataLakeWriter`, study modules, `strategies` register | List/inspect/validate, fixture runs, DQ and candidate reports | Exact input hash and governing DQ signal; no dirty-data promotion. |
| Backtest | `build/backtest_runner`, `bar_backtester.py` | Run/compare on approved replay | Explicit factory support check; reject observe-only fallback for alpha claims. |
| Paper | Status scripts, manifests, `/internal/*` GET | Status/evidence only | Label diagnostic vs alpha; validate mode and timestamp. Start/deploy awaits script repair and separate authorization. |
| Live/execution | StartupValidator, RiskGate, broker gateway | Read-only status and review package | No direct order/deploy/stop/flatten adapter in first release. A later control design needs a separate security review and exact operator action. |
| Agents | Curated research/governance CLIs, `AgentBase` safe test behavior, `ModelRouter` local Ollama | List/show/status/logs, explicit test adapters, review-only debate | Keep registry allowlisted; force `--test`, bound time, omit free-form logs, and never auto-enable generated skills. |
| Ops/dashboard | Existing terminal console, exporter, local dashboard URLs | Status/open/read-only logs/metrics/jobs | Dashboard open launches only the foreground read-only console; job inspection reads allowlisted PID files and MFT manifests. No service controls are exposed. |

## Implementation order and migration

1. Land a read-only CLI foundation with parser/help, output contract, run store, `system status/doctor`, `config show/validate`, and tests that use fixtures.
2. Add data source/strategy/agent registries as **descriptions of real adapters** and research commands in small groups. Compare each command's outputs with its existing direct entry point. Correct factory-support preflight before exposing C++ backtests as alpha evidence.
3. Phase 5 provides test-only individual agents, review-only workflows/debates and pipeline inventory. Phase 6 adds run-history navigation, read-only local ops status, metrics, alert, log and job inspection, plus terminal dashboard navigation. Phase 7 adds a run-local DQ-gated adapter for `candidate_research`. Phase 8 isolates three local and two bounded network `research_data` stages; the broad script's registry, coverage and status outputs remain unavailable.
4. Repair the stale paper launcher and absent agent orchestrator separately, then design explicit paper controls and tests. Retain old scripts while operators rely on them.
5. Design live and destructive controls only after current evidence, approval record format, control audit, end-to-end tests and security review are agreed. Do not infer authorization from a CLI flag alone.

See [command_map.md](command_map.md) for the implemented and proposed surface, [research_pipeline.md](research_pipeline.md) for Phase 3 boundaries, [run_history_ops.md](run_history_ops.md) for Phase 6 behavior, [candidate_pipeline.md](candidate_pipeline.md) for Phase 7 behavior, [research_data_stage.md](research_data_stage.md) for Phase 8 behavior, and [safety_model.md](safety_model.md) for control policy. The design debate is in [decisions/2026-10-03-cli-boundaries.md](decisions/2026-10-03-cli-boundaries.md).
