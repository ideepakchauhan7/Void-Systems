# `mft` CLI: Phases 2–8

Run `./mft` from the repository root, or invoke the launcher by absolute path. It uses `.venv/bin/python` and resolves the repository root itself. `mft --help` and each command's `--help` show the available flags.

The Python import package is `mft_cli`. New audit runs use `runtime/mft/runs/`.

## Implemented commands

```text
mft system status | doctor [--online]
mft config show | validate
mft data sources list | show NAME | validate | test NAME
mft data ingest plan | run --source upstox-intraday --from DATE --to DATE --symbols LIST [bounded options]
mft data ingest status
mft data quality show
mft data quality check --dataset ticks --date DATE [--tick-root PATH]
mft data quality check --dataset candles --from DATE --to DATE --instrument-key KEY [bounded options]
mft data features list | show [--path FILE] | build [--asof DATE]
mft universe list | show --name NAME | validate --name NAME | build [--instruments FILE]
mft strategy list | show --name NAME | validate --name NAME | register --name NAME
mft research run --strategy REGISTERED_POOL [--execute-study --end-date DATE --pit-root DIR] | compare RUN_ID... | report RUN_ID
mft backtest run --strategy DIAGNOSTIC --replay FILE | --csv FILE
mft backtest compare RUN_ID...
mft paper status | live status
mft risk check | limits | breaches
mft execution routes list | status
mft orders list | status --id CLIENT_ORDER_ID
mft positions list | exposure
mft promotions review | request --strategy NAME
mft workflow list | show | plan | run --name NAME --strategy NAME | status | logs
mft agent list | show --agent NAME | run --agent NAME --test | status | logs | debate
mft agents registry validate
mft pipeline list | show --name NAME | run --name NAME [--max-per-bucket N] [--stage STAGE] [bounded stage options] | status | logs
mft runs list [--limit N] | show RUN_ID | artifacts RUN_ID | logs RUN_ID [--tail N]
mft ops services list | status [--service engine|prometheus|grafana]
mft ops metrics | alerts | logs --service agents|engine [--tail N]
mft ops jobs list | status --job JOB_ID
mft dashboard status [--view research|paper|live|risk|agents] | open [--view research|paper|live|risk|agents]
```

The Phase 4 lifecycle commands read config and local engine GET snapshots only. `orders` reports open orders, omits exchange IDs, tags, prices and full payloads; `positions` reports the current internal book. Risk checks show observed locks and counters. Route status reports configuration and engine health, since the engine has no per-route health endpoint. Promotion review reads the canonical Upstox paper manifest, calls the existing local `trading_firm` manifest validator when that file exists, verifies basket replay reports and their criteria, checks per-session evidence-pack hashes and reconciliation summaries, and reports the standalone sandbox probe separately from session acknowledgements. For A2 it also reads the existing MFT-181 frozen forward-holdout status; this does not refresh data or run research, and the backtest-pilot route remains separate. Missing evidence stays blocked; the review never grants approval. `request` saves a review-only JSON under its run directory. `paper deploy/stop/redeploy`, `live deploy/stop/flatten`, `orders cancel`, and `promotions approve/reject` have discoverable help but return `UNAVAILABLE` without taking action. Their control adapters require separate action-bound authorization and evidence verification.

`data sources` exposes the existing **dataset requirements**, not a working connector registry. Its `test` action reports unavailable until a source has a uniform offline or read-only test adapter. `strategy register` reports unavailable because registration requires named approval and a C++ factory change.

`data ingest run` wraps only the existing Upstox intraday backfill. It requires explicit dates and unique symbols, caps a run at 100 instruments, 120 windows per instrument and 600 requests, and refuses a live-mode config. `plan` and global `--dry-run` invoke the backfill's own offline resolver and make no network calls. A real run reads broker credentials through the existing adapter, writes to the research lake and saves its summary under the `mft` run directory; it does not alter trading config. A zero-result run is blocked. No network ingestion was run during Phase 3 implementation.

Quality checks call the existing tick or candle auditors in memory and write only to `runtime/mft/runs/<run_id>/data_quality.json`. They never promote a governing signal. Feature builds reuse `feature_store.py` and write a run-local snapshot only when governing tick **and** historical quality are clean. Universe builds reuse `UniverseManager` with all output roots redirected into the run directory; generated scopes require review before activation.

`research run` ranks the existing evidence corpus for a registered strategy pool using the current ranker, with its report in the run directory and agent logging disabled. With `--execute-study`, it can run the registered `a2_momentum` PIT study into that run directory, then rank its new evidence alongside the historical trial pool. Both paths require clean governing quality. Other pools have different input contracts and no common study adapter. `backtest run` wraps the C++ runner only for constructible observe-only or paper diagnostic names, labels output `DIAGNOSTIC_NO_ALPHA`, and saves replay/config hashes. Unsupported strategy names fail before the runner starts. The alpha scorecard separately rejects all current factory names as alpha evidence.

Every invocation gets a redacted audit record in `runtime/mft/runs/<run_id>/` with git commit, dirty flag, config hash, status, and artifacts. Global flags work before or after the command: `--config`, `--env dev|paper|live`, `--dry-run`, `--output json|yaml|table`, `--verbose`, `--quiet`, `--no-color`, `--run-id`. `--env` asserts the configured mode; it does not change engine mode. Exit codes are 0 PASS/WARN, 3 BLOCKED, 4 UNAVAILABLE, 1 FAILED, 2 invalid or duplicate run ID.

Phase 5 adds fixed workflow plans, curated agent metadata/log views, bounded test-only agent invocations, local-model debate transcripts, and an allowlisted pipeline catalog. `workflow run` performs preflight/review work only; `research_to_paper` stops at blocked or missing adapters and `paper_to_live` only assembles promotion evidence. `agent run` requires `--test`; add `--allow-shared-artifacts` before a non-dry run because the existing agent test entry points can write their documented agent-owned reports/signals. It never passes `--force-real-run`, `--apply-config`, or control flags. Agent log views intentionally omit free-form messages/payloads. `agent debate` uses configured local Ollama routes only, writes a review-only transcript to the run directory, and never turns recommendations into actions. A debate dry-run validates the request without contacting a model.

`pipeline run --dry-run` previews an allowlisted pipeline. Phase 7 adds an in-process, run-local adapter for `candidate_research`: it reads the latest feature store, requires both governing signals and the date-matched data-quality report to permit alpha generation, then writes all outputs under that MFT run. Dirty or missing quality produces only a blocked report. Generated experiment plans are never executed; strategies unsupported by the engine factory are marked unavailable and their command lines are removed. MFT CLI Phase 8 isolates five `research_data` stages: `universe`, `instrument_snapshot`, and `option_static_chains` use local inputs only; `historical_ohlc` and `alternative_research` make bounded read-only requests only when explicitly selected. Every stage writes under the MFT run. The legacy broad pipeline remains unavailable. This CLI phase numbering is separate from `docs/mft_readiness/MASTER_PLAN.md`, where Phase 9 is gated live activation. The layer10 orchestrator documented in older agent instructions is absent from this checkout; MFT uses the curated registry instead. Agent tests, workflow reviews, and debates create a run-local audit artifact, and test agents may also update the shared paths listed by `mft agent show`.

Phase 6 adds run history and read-only ops inspection. Run artifacts are reported only when they resolve inside that run directory. `ops services status` uses fixed local GET endpoints; metrics output includes names/counts without labels or values; alerts show sanitized active-alert fields or mark local thresholds as thresholds rather than active alerts. Ops logs are bounded and redacted, with agent payloads omitted. `ops jobs` reads allowlisted PID files and MFT run manifests; it never kills a process. `dashboard status` lists terminal-console views, and `dashboard open` launches the existing read-only console in the current terminal without starting a service. The `live` view's mode argument is a display expectation only.

The current governing signals are `OPS_ONLY` and `PARTIAL`; alpha ranking and feature builds remain blocked. A synthetic observe-only replay passing is a CLI fixture check, not an alpha result or paper/live readiness claim. See [research_pipeline.md](research_pipeline.md) for provenance and remaining adapters.

Focused checks: `PYTHONPATH=research .venv/bin/python -m unittest tests.unit.test_mft_cli tests.unit.test_mft_phase3 tests.unit.test_mft_phase4 tests.unit.test_mft_phase5 tests.unit.test_mft_phase6 tests.unit.test_mft_phase7 tests.unit.test_mft_phase8 -q` and `.venv/bin/python -m pytest tests/unit/test_strategy_capability.py -q`.

Phase 5 details and boundaries are in [agent_workflow.md](agent_workflow.md).

Phase 6 details and boundaries are in [run_history_ops.md](run_history_ops.md).

Phase 7 candidate pipeline isolation is in [candidate_pipeline.md](candidate_pipeline.md). MFT CLI Phase 8's isolated research-data stages are documented in [research_data_stage.md](research_data_stage.md).
