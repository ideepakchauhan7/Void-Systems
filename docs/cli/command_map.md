# `mft` command map (Phases 1–8)

**Implemented in Phase 2:** `system status`, `system doctor`, `config show`, and `config validate`. **Implemented in Phase 3:** data, universe, strategy, research, and backtest commands. **Started in Phase 4:** read-only paper/live status, risk, routes, open orders, positions and promotion review. **Implemented in Phase 5:** workflow and curated agent review commands. **Implemented in Phase 6:** run-history navigation, read-only ops inspection, dashboard navigation, and job status. **Implemented in Phase 7:** DQ-gated run-local `candidate_research` adapter. **Implemented in Phase 8:** isolated run-local `research_data` adapters for three local stages and two bounded network collector stages. Control verbs are discoverable but return `UNAVAILABLE`. `R` = read-only; `A` = bounded artifact action; `G` = gated control requiring separate review; `U` = no usable underlying integration. All commands provide `--help` and `--output json|yaml|table`.

| Proposed command | Existing owner / adapter | Phase | Current boundary |
| --- | --- | --- | --- |
| `system status`, `system doctor [--online]` | `InternalAPIClient` GET, config, reports, binaries, `pre_market_readiness.py` checks | R | Online probes are read-only; doctor distinguishes blocked, failed and unavailable. |
| `config show`, `config validate` | `ConfigManager.read`, `core/config/config.h`, paper/pre-live validators | R | Redact all secrets and account data. |
| `config set`, `config reload` | `ConfigManager`, internal POST | G | Config writes and reload require separate exact action approval and audit. |
| `data sources list/show/validate/test` | `source_registry.py` | R/U | List/show/validate are implemented. `test` reports `UNAVAILABLE`: requirements are not working connector plugins. |
| `data sources enable/disable` | No uniform connector lifecycle | U | Existing config is not a plugin registry. |
| `data ingest plan/run/status` | `intraday_backfill.py` | A | Implemented for `upstox-intraday` only; explicit dates/symbols and bounded instrument/window counts. No real ingestion was run in Phase 3 tests. |
| `data quality check/show` | `data_quality_gate.py`, `historical_data_quality_gate.py` | R/A | Implemented tick and bounded candle checks; writes run-local report only, never promotes governing signals. |
| `data features list/build/show` | `feature_store.py` | R/A | Implemented local-lake feature snapshot in run directory; build blocked without clean governing DQ. No universal feature graph. |
| `universe list/show/build/validate` | `universe_manager.py`, approved universe, paper scope | R/A | Implemented; build redirects report, SQLite, lake and signal to run directory. Apply to config remains gated. |
| `research run/compare/report` | `alpha_candidate_ranker.py`, `momentum_study.py`, strategy pool metadata | A | Implemented ranking of existing evidence for a pool and bounded A2 PIT study execution, with run-local evidence/report. Other pools need per-study adapters. |
| `backtest run/compare` | `build/backtest_runner`, `backtest_scorecard.py` | A | Implemented C++ replay for constructible diagnostics only. All results are `DIAGNOSTIC_NO_ALPHA`; scorecard preflight blocks them as alpha evidence. |
| `strategy list/show/validate` | `research/strategies`, `strategy_capability.py`, `strategy_factory.h` | R | Implemented, separating research pool/cell registration from C++ factory support. |
| `strategy register` | `research/strategies/*/strategy.json`, ADR 0003 | G | Discoverable command reports `UNAVAILABLE`; named, dated Head of Trading approval and evidence pack are required. |
| `paper status`, `paper logs`, `paper evidence` | session manifests, status script, local GET, reports | R | Status is scoped to an observed paper session, not a deployment claim. |
| `paper deploy/stop/redeploy` | Existing paper launch/EOD scripts | G | Scripts start/stop services and may mutate config or hit sandbox; current full-stack launcher has stale `market_making` preflight. |
| `live status` | Config, startup/report evidence, local GET | R | Healthy service does not imply live readiness. |
| `live deploy/stop/flatten` | Engine startup, pre-live gate, internal POST | G | No adapter until control/audit design and current evidence pass. |
| `risk check/limits/breaches` | RiskGate configuration, GET risk metrics, reports | R | Read-only inspection; paper margin is not broker RMS. |
| `risk limits set` | `ConfigManager` | G | Tightening/loosening follow existing named approval and backup policy. |
| `execution routes list/status` | Paper/Upstox/SandboxShadow gateway config and health | R | Descriptive only; no dynamic venue registry. |
| `execution routes enable/disable/test` | No uniform route lifecycle | U/G | External sandbox test has order side effects and needs exact authorization. |
| `orders list/status`, `positions list/exposure` | Internal GET, OMS/PnL snapshots | R | Redact account numbers and full payloads; mode and freshness shown. |
| `orders cancel`, `positions flatten` | Internal POST | G | Exact operator action, separate approval, observed completion; never sent by agents. |
| `promotions request/review` | Evidence pack and phase-gate records | A | Assemble/read audit evidence; no implied approval. |
| `promotions approve/reject` | Named human signoff process | G | Requires authenticated actor and immutable action-bound approval record. |
| `workflow list/show/plan/status/logs` | Fixed CLI stage plans and MFT run manifests | R | Implemented; status/logs inspect a prior run by `--target-run-id`. |
| `workflow run --name research_to_paper` | Config/data quality preflight and strategy capability | A | Implemented as a review-only preflight; stops at blocked gates or unregistered multi-stage adapters. Never deploys paper. |
| `workflow run --name paper_to_live` | Promotion evidence review | A | Implemented as a review package only; never starts live execution or internal POST controls. |
| `agent list/show/status/logs` | Curated existing agent entry points and JSONL logs | R | Implemented; logs omit free-form messages/payloads. |
| `agent run --agent NAME --test` | Curated bespoke `--test` entry points | A | Requires safe test mode and `--allow-shared-artifacts` for execution; never passes real-run/config/control flags. |
| `agent debate --topic ... --agents ...` | Configured local Ollama routes | A | Implemented as an advisory proposal/critique/rebuttal/synthesis transcript; dry-run does not contact models. |
| `agents registry validate` | Static audited file registry | R | Checks allowlisted source files and explicit `--test` switches; no generated skills are imported. |
| `pipeline list/show/run/status/logs` | Run-local candidate/universe builders, allowlisted pipeline catalog and MFT run records | R/A/U | `candidate_research` runs in-process into the MFT run directory and requires current plus date-matched clean DQ; experiment plans are not run and unsupported engine strategies are labelled. `research_data` supports three local stages and bounded `historical_ohlc` / `alternative_research` collector stages; every output stays under the MFT run and the broad legacy pipeline remains unavailable. |
| `dashboard status/open --view research|paper|live|risk|agents` | Existing read-only terminal dashboard | R | `status` lists allowlisted view mappings; `open` launches the console in the current terminal and does not start a service. `live` is only the expected display mode, never a mode switch. |
| `ops services list/status` | Engine health, Prometheus readiness, Grafana health | R | Implemented; status uses fixed localhost GET endpoints only. |
| `ops metrics` | Engine `/metrics` | R | Implemented; returns bounded metric names/counts and omits label values. |
| `ops alerts` | Prometheus alerts API, local configured thresholds | R | Implemented; active alert fields are allowlisted, and fallback thresholds are clearly labelled as configuration. |
| `ops logs --service agents|engine --tail ...` | Agent JSONL and fixed system/risk/latency log paths | R | Implemented; bounded tail, sensitive lines redacted, free-form agent payloads omitted. |
| `ops jobs list | status --job ID` | MFT run manifests and allowlisted PID files | R | `list` inventories; `status` takes an allowlisted ID. Reports known process identity or run status; stale, invalid, and missing PID files are distinguished. No arbitrary PID inspection or systemd control. |
| `ops jobs kill --job ... --confirm` | Process/session control | G | Must bind job ID to an owned process; no arbitrary PID kill. |
| `runs list/show/artifacts/logs` | `runtime/mft/runs/` | R | Implemented; bounded listing/tails, redacted manifests, and artifacts restricted to the selected run directory. |

## How the requested examples resolve today

- `mft data ingest run --source nse` will map to a specific implemented NSE collector, with a `--plan`/dry-run and explicit date range. The abstract `nse` label alone is too broad for execution.
- `mft research run --strategy statarb_v3` and `mft paper deploy --strategy statarb_v3` are **unavailable**: there is no such registered cell or executable alpha strategy. The CLI must report that, not choose observe-only.
- `mft live deploy --approval-token <token>` is a proposed future control. A token in argv can leak through process listings; the final interface should use a protected approval record or interactive secret input, subject to operator review.
- `mft agent run --agent strategy-researcher` is unavailable unless that exact agent is registered. Current `intelligence/agents` contains research/governance/shared modules, not the documented layer10 orchestrator.
- `mft dashboard open --view live` launches the read-only terminal console with the live mode as a display expectation; the engine-reported mode remains authoritative, and no mode switch occurs.

## Initial command set and test gate

Phases 2–3 deliver the foundation and research commands. Phase 4 provides read-only lifecycle views and run-local promotion requests. Phase 5 adds bounded workflow preflights, curated test-mode agents, local advisory debate, and pipeline inventory. Phase 6 adds run-history navigation, read-only ops inspection, dashboard navigation, and bounded job status. Phase 7 isolates `candidate_research`; Phase 8 isolates three local and two bounded network `research_data` stages. The broad pipeline and trading controls remain unavailable.
