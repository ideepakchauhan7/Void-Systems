# MFT agents and workflows (Phase 5)

Phase 5 adds a small, audited orchestration surface to `mft`. It does not start a background agent service or replace the trading engine's execution path. Every invocation is bounded and recorded under `runtime/mft/runs/<run_id>/`.

## Agents

`mft agent list`, `show`, `status`, and `logs` expose four specifically reviewed entry points. `mft agents registry validate` checks that each source exists and declares an explicit `--test` option. The registry is deliberately static; generated Hermes/OpenClaw skills are never loaded or run.

| Agent | Test-mode purpose | Shared output that may change |
| --- | --- | --- |
| `alpha_candidate_ranker` | Rank the existing candidate evidence pool | `intelligence/agents/proposals/ranked_candidates.json` |
| `firm_state_agent` | Build an advisory firm-state briefing from local snapshots | `intelligence/agents/governance/morning_briefing.json` |
| `instrument_universe_agent` | Smoke-test structural universe generation | `research/data/universe/approved_trading_universe_latest.json`, `intelligence/agents/proposals/` |
| `paper_universe_tuner` | Build review-only paper strategy scope | `intelligence/agents/signals/paper_strategy_scope.json` |

The only execution form is `mft agent run --agent NAME --test`. Add `--allow-shared-artifacts` to acknowledge the listed output paths before a non-dry run. MFT invokes only the registered Python file with `--test`, sets `AGENT_TEST_MODE=true`, suppresses subprocess output, and applies a 1–300 second timeout. It does not pass `--apply-config`, `--force-real-run`, or any trading control. A global `--dry-run` reports the invocation plan without starting the agent.

Agent status and logs read the known per-agent JSONL log. The CLI returns timestamp, level, and agent name, omitting free-form messages and payloads to avoid leaking secrets or internal content.

## Advisory debate

`mft agent debate --topic TEXT --agents ROLE,...` runs a fixed proposal, critique, rebuttal, and synthesis sequence. It accepts two to five unique roles:

| Debate role | Existing model route |
| --- | --- |
| `data-engineer` | `alternative_data_agent` |
| `quant-researcher` | `alpha_research_agent` |
| `strategy-reviewer` | `alpha_candidate_ranker` |
| `risk-manager` | `market_risk_agent` |
| `execution-engineer` | `order_gateway_monitor_agent` |
| `market-microstructure-analyst` | `fill_analysis_agent` |
| `devils-advocate` | `anomaly_detection_agent` |

Debate requires configured local Ollama model routes, including the `orchestrator` synthesis route. MFT disables agent memory for the duration of the debate and restores the route settings afterward. The total run is capped at 300 seconds; each response and the final transcript are bounded. Credential-looking topics are rejected. The full redacted transcript is `debate.json` in the MFT run directory. The result is advisory; it cannot call paper/live controls, alter strategy configuration, or emit orders. Debate `--dry-run` validates roles and displays routes without contacting a model.

## Workflows

`mft workflow list/show/plan` exposes two fixed flows:

* `research_to_paper` checks config, governing data quality, strategy-factory constructibility, and whether the multi-stage research adapters exist. Missing adapters or failed evidence gates stop the preflight. It never deploys paper.
* `paper_to_live` invokes the existing promotion review to assemble evidence and always marks live control as blocked. Approval and live startup remain separate operator controls.

`workflow run` requires `--strategy` and writes `workflow.json` with stage statuses, `actions_taken: []`, and `orders_emitted: 0`. It does not infer readiness from a single passing check. `workflow status --target-run-id RUN_ID` reads that run's workflow record; `workflow logs` reads only safe MFT event fields.

## Pipelines

`mft pipeline list/show` catalogs `research_data` and `candidate_research`. Phase 7 provides an in-process, run-local adapter for `candidate_research`; it does not execute the legacy wrapper. `research_data` exposes three local stages plus bounded `historical_ohlc` and `alternative_research` collector stages; a normal run without a selected stage returns `UNAVAILABLE`, and the legacy wrapper is never invoked. Status and logs inspect MFT run IDs. See [candidate_pipeline.md](candidate_pipeline.md) and [research_data_stage.md](research_data_stage.md) for adapter boundaries.

## Verification and limits

Phase 5 validation uses fixtures and CLI help/catalog smoke checks. Implementation does not run agent tests, debates, workflows, or legacy pipeline scripts against the operator's current shared data. Current data-quality signals remain governing; this CLI surface does not promote them or claim paper/live readiness.
