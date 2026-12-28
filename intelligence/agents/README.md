# Python Agent and Research Tools

This directory contains Python support code and standalone agent and research
programs. It is not the C++ trading runtime, and this checkout does not contain
the layered orchestrator paths referenced by older instructions (such as
`agents/layer10_orchestrator/orchestrator.py`).

Agents use shared modules for configuration, the internal API client, logging,
memory, and model routing. Operational monitoring and scripts are maintained
separately under `infrastructure/ops/`.

## Install

Run these commands from the repository root with Python 3.12:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r intelligence/agents/requirements.txt
```

Use `.venv/bin/python` for research and Python tests. The pinned requirements
keep research and tests on the same dependency versions; see the comments in
`requirements.txt` for the single-interpreter policy.

## Run a safe one-shot agent

The governance briefing agent supports a one-shot test mode:

```bash
.venv/bin/python intelligence/agents/governance/firm_state_agent.py --test
```

`--test` enables `AGENT_TEST_MODE` before the agent initializes, disabling
control-plane actions and outbound notifications. The run still writes its
briefing to `intelligence/agents/governance/morning_briefing.json` and may
append local agent logs under `intelligence/agents/logs/`.

Other standalone entry points are under `research/` and `governance/`. Read an
entry point's `--help` and source before running it: some research tools write
artifacts, and flags such as `--apply-config` intentionally change configuration.

## Run agent tests

Install the requirements above, then run the same agent test group used by CI:

```bash
AGENT_TEST_MODE=true .venv/bin/python -m pytest -q \
  $(.venv/bin/python infrastructure/ops/scripts/ci_test_groups.py agents)
```

The test-group script assigns unit-test files based on their imports. Other
groups are `ops` and `research`; the CI workflow runs them separately.

## Safety and responsibilities

- The C++ trading loop remains in the `trading_engine` application.
- Python agents may read engine state through the internal API and may write
  their own reports, signals, proposals, and logs.
- `AGENT_TEST_MODE=true` makes supported control-plane actions no-ops; it does
  not mean every command is read-only. Check each command's documented outputs.
- Review proposals are advisory artifacts; do not treat them as executable
  strategy or live-trading instructions.

## Directory guide

- `governance/`: governance and firm-state reporting.
- `research/`: research agents, ranking, universe generation, and validation.
- `shared/`: agent base class, API clients, configuration, logging, models,
  memory, and reusable utilities.
- `signals/`: advisory signals and generated state consumed by tools.
- `proposals/`: reviewable proposals, including proposed Hermes skills.
- `reports/`: dated research and operational evidence. Treat these as retained
  artifacts, not disposable build output.
- `requirements.txt`: pinned Python dependencies for agents and related Python
  research/tests.
- `agents.db`: local SQLite state used by agent components.
