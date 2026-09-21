# VOID SYSTEMS AI Agent Control Plane

This package contains 44 additive Python agents for VOID SYSTEMS operations, risk, research, and reporting.

The C++ trading loop remains deterministic. Agents communicate with the trading system through the internal localhost REST API, shared read-only logs, shared `config.yaml`, and agent-owned files under `agents/`.

## Install

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r agents/requirements.txt
```

Use `.venv/bin/python` for every command below, and for all research and test
invocations — never the bare `python3`/`python`. `agents/requirements.txt`
pins exact versions rather than lower bounds; a second interpreter (e.g. the
system `python3`) resolving a different version of the same package silently
is exactly how this repo has produced incorrect research results before (see
`CLAUDE.md`'s single-interpreter policy note).

## Run

Paper mode:

```bash
.venv/bin/python agents/layer10_orchestrator/orchestrator.py --mode=paper
```

Live mode:

```bash
.venv/bin/python agents/layer10_orchestrator/orchestrator.py --mode=live
```

Single-agent smoke test:

```bash
.venv/bin/python agents/layer1_infrastructure/system_health_agent.py --test
```

`--test` sets `AGENT_TEST_MODE=true`, bypasses market-hour gating, disables outbound Telegram/Ollama/broker calls, and turns internal pause/kill/reload/config-write operations into safe no-ops.

Orchestrator registry test:

```bash
.venv/bin/python agents/layer10_orchestrator/orchestrator.py --test
```

## Safety Model

- Agents never write C++ logs.
- Agents never place live alpha orders.
- Agents may call internal pause/resume/kill-switch endpoints.
- Agents may write agent-owned signal, proposal, report, and JSONL files.
- Config changes are guarded by `ConfigManager`, file locking, and pre-write backups.
- Failures are logged to `agents/logs/{agent}.jsonl` and `agents/logs/agents.jsonl`.

## Telegram Commands

Registered by the orchestrator:

```text
/status
/positions
/pnl
/pause
/resume
/killswitch
/health
/risk
/agents
/report
/hermes
/hermes_memory
/hermes_skills
/hermes_review
/hermes_report
/help
```

## Hermes-Style Learning

The orchestrator includes a Hermes-style self-evolution layer that uses the existing local model router. It learns from redacted agent logs, reports, proposals, episodic memory, and read-only system snapshots. Generated skills are review-only proposals under `agents/proposals/hermes_skills/`; they are never imported, executed, or auto-enabled.

`/hermes_report` writes a Markdown and JSON dashboard under `agents/reports/hermes/`, combining Hermes memory, proposed skills, OpenClaw review outcomes, and recurring agent patterns.

## Files

- Logs: `agents/logs/`
- Reports: `agents/reports/`
- Proposals: `agents/proposals/`
- Advisory signals: `agents/signals/`
- SQLite store: `agents/agents.db`
