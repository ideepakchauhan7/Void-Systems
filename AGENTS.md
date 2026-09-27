# VOID SYSTEMS Codex Instructions

VOID SYSTEMS is an AI-assisted proprietary trading research and paper/live trading platform for Indian equity and F&O markets. Treat this repository as a safety-critical trading system, even when running in paper mode.

## Working Directory

Use the repository root as the default working directory:

```bash
/home/deepak/void-systems
```

If you are inside a nested workspace such as `void-systems/intelligence/openclaw/workspace`, return to the repo root before running project commands.

**This checkout has no nesting: `/home/deepak/void-systems` IS the repo root, full stop — no `void-systems/` subdirectory inside it, no symlink.** A batch of ~70 Python modules across `research/data/research/`, `intelligence/agents/research/`, and elsewhere hardcoded path literals with a redundant leading `void-systems/`, wrongly assuming the checkout sat one level below cwd. **Fixed 2026-09-16** in the verified, actively-used layer (`research/data/research/*.py`, `intelligence/agents/research/*.py` excluding the stat-arb files below) by stripping the erroneous prefix directly from the literals — no symlink, no environment workaround. A same-day earlier attempt used a self-symlink (`ln -s . void-systems`) as a stopgap; it has been removed and must not be recreated — the underlying code is now correct without it.

**Left deliberately unfixed and still broken, for a DIFFERENT, unrelated reason: `stat_arb_capture_quality_gate.py`, `stat_arb_capture_profile.py`, `stat_arb_validation_report.py`, `stat_arb_paper_eod.py`, and `infrastructure/ops/scripts/{openclaw_bridge,stat_arb_paper_supervisor,pre_market_readiness}.py`.** Each computes `REPO_ROOT`/does `sys.path.append` via a single `Path(__file__).resolve().parents[4]` and then imports both `agents.shared.*` (needs `intelligence/` on `sys.path`) and `data.research.*` (needs `research/` on `sys.path`) — one `sys.path` entry cannot satisfy both, and `parents[4]` lands one level *above* the actual repo root regardless. Verified by direct import attempt: `data.research.*` fails to resolve even with the correct `intelligence/` entry added manually. This is independent of the `void-systems/` prefix bug above and predates this fix. All of this tooling sits behind `stat_arb.activation_allowed=false` (see CLAUDE.md's Promotion Gates), so nothing currently depends on it working — but do not assume it works, and do not "fix" it by re-adding a symlink; it needs a second `sys.path` entry per file, not a workaround.

Separately, the `infrastructure/ops/*.sh` and `infrastructure/ops/monitoring/alerts/*.sh` wrapper scripts compute their own `REPO_ROOT`/`ROOT_DIR` via `dirname`/`..`-counting, independently of any of the above, and their arithmetic does not agree file-to-file either — also a pre-existing, unrelated issue, not touched here.

## Safety Rules

- Default to paper-mode and read-only operations unless the operator explicitly asks for an apply/start/stop action.
- Never print, persist, or copy access tokens, API secrets, OAuth codes, Telegram tokens, SMTP credentials, or `.env` contents.
- Never place, modify, cancel, or suggest real orders from Codex.
- Never trigger live execution, pause/resume, kill switch, or config reload unless the operator explicitly asks for that exact control action.
- Do not edit `void-systems/apps/trading-core/` or `void-systems/markets/connectivity/` unless the operator explicitly asks for C++ trading-core work. Prefer Python agents, ops scripts, monitoring, research, or config artifacts for workflow changes.
- Do not optimize away risk checks, kill-switch behavior, reconciliation, or compliance gates.
- Generated Hermes/OpenClaw skills and reviews are review-only. Do not import, execute, or auto-enable generated skills.
- `config.yaml` may be modified only for explicit paper/session setup or when the operator asks for it. Backups are created under `runtime/config_backups/` by `ConfigManager`.
- Live activation requires clean validation evidence. If data quality is `PARTIAL`, keep alpha generation and live activation blocked.

## Current Operating Model

- C++ engine is the trading hot path.
- Python agents are advisory, monitoring, research, risk, governance, and operations layers.
- Paper sessions use Upstox live market data but internal paper execution.
- Approved paper strategy scope is generated from:
  - `void-systems/research/data/universe/approved_trading_universe_latest.json`
  - `void-systems/intelligence/agents/signals/paper_strategy_scope.json`
  - `config/instrument_universe.generated.json`
- Alpha research is gated by data-quality reports in `void-systems/research/data/analytics/research/data_quality_*.json`.

## Important Paths

- `config.yaml` - runtime config, JSON-compatible YAML.
- `void-systems/intelligence/agents/` - Python AI/ops/research/risk/governance agents.
- `void-systems/intelligence/agents/logs/` - JSONL agent logs.
- `void-systems/intelligence/agents/signals/` - advisory signals and paper strategy scope.
- `void-systems/intelligence/agents/reports/` - generated reports.
- `void-systems/intelligence/agents/proposals/` - review-only proposals.
- `void-systems/intelligence/agents/shared/` - common APIs, model routing, memory, Telegram, config manager.
- `void-systems/research/data/market_data/` - live/replay market data recordings.
- `void-systems/research/data/analytics/` - research, tests, EOD, and feature outputs.
- `void-systems/research/data/universe/` - all-market and approved trading universe artifacts.
- `void-systems/intelligence/openclaw/reviews/` - OpenClaw review artifacts.
- `void-systems/infrastructure/ops/scripts/` - startup, EOD, readiness, recorder, and tuning scripts.
- `void-systems/infrastructure/ops/monitoring/` - live dashboard, Prometheus exporter, Telegram monitor, Grafana assets.
- `runtime/` - PID files, session manifests, generated patches, transient state.

## Build And Test Commands

Use these commands from the repo root.

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF
cmake --build build -j2
```

Core validation:

```bash
./build/prod_core_tests
./build/latency_regression
```

Orchestrator smoke test:

```bash
AGENT_TEST_MODE=true .venv/bin/python void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py --mode=paper --test
```

Pre-market readiness, without sandbox order placement:

```bash
.venv/bin/python void-systems/infrastructure/ops/scripts/pre_market_readiness.py --test --skip-latency
```

Paper universe generation:

```bash
.venv/bin/python void-systems/intelligence/agents/research/instrument_universe_agent.py --run-once
.venv/bin/python void-systems/intelligence/agents/research/paper_universe_tuner.py --source approved --top-n 32 --apply-config
```

If `pytest` is unavailable, use `.venv/bin/python -m py_compile` plus direct import/assertion smoke checks for changed Python files.

Use `.venv/bin/python` for every Python command in this file — never the bare
`python3`. `void-systems/intelligence/agents/requirements.txt` pins exact dependency versions to the
venv's own installed set; a second interpreter resolving a different version
of the same package silently is a defect class this repo has hit more than
once (see `CLAUDE.md`'s single-interpreter policy note, MFT-073).

## Session Commands

Start/confirm the C++ paper engine through existing scripts, not ad hoc commands:

```bash
void-systems/infrastructure/ops/scripts/morning_start.sh
void-systems/infrastructure/ops/scripts/full_stack_paper_session.sh
void-systems/infrastructure/ops/scripts/multisymbol_paper_session.sh
```

Start/confirm the Python agent layer:

```bash
VOID_SYSTEMS_MODE=paper \
INTERNAL_API_URL=http://127.0.0.1:18081 \
void-systems/infrastructure/ops/scripts/start_agent_orchestrator.sh
```

Check full-stack status:

```bash
void-systems/infrastructure/ops/scripts/full_stack_paper_status.sh
curl -s http://127.0.0.1:18081/internal/health
```

Run EOD:

```bash
void-systems/infrastructure/ops/scripts/full_stack_paper_eod.sh
```

## Monitoring

The live terminal dashboard is read-only by default:

```bash
python3 void-systems/infrastructure/ops/monitoring/live_dashboard.py --mode paper
```

Dashboard agent health is based on `void-systems/intelligence/agents/logs/*.jsonl` freshness:

- `OK` means the latest log is fresh.
- `WARN` usually means stale scheduled-agent logs or a last `WARN` level.
- `FAIL` means the last log level is `ERROR` or `CRITICAL`.

Do not assume a dashboard WARN means the trading core is broken. Check the relevant PID, log, and `/internal/health`.

## Research And Alpha Gates

- Dirty or interrupted market data may be used for diagnostics, recorder tuning, and liquidity ranking only.
- Do not generate production alpha candidates from sessions marked `PARTIAL`.
- The alpha candidate pipeline must remain blocked unless data quality is `RESEARCH_CLEAN`.
- Approved trading universe and paper scope may be generated from structural policy, but activation should remain review-gated when data quality is not clean.
- Statistical arbitrage code lives under `void-systems/markets/strategies/stat_arb/`, `void-systems/markets/risk/stat_arb/`, and `void-systems/research/backtesting/stat_arb_backtester/`.
- Stat-arb strategy configs are validation-gated. Keep `stat_arb.activation_allowed=false` until unit tests, latency benchmarks, walk-forward backtests, data quality, sandbox/order-ack, and five clean paper sessions pass with current evidence.
- Python stat-arb agents are advisory only:
  - `void-systems/intelligence/agents/layer6_strategy/basis_arb_monitor_agent.py`
  - `void-systems/intelligence/agents/layer6_strategy/pairs_research_agent.py`
  - `void-systems/intelligence/agents/layer6_strategy/intraday_mr_agent.py`
- Regime filters, per-strategy DLLs, position limits, half-Kelly sizing, z-stops, and leg-risk exits are mandatory for stat arb. Do not bypass them for speed.

Useful commands:

```bash
PYTHONPATH=research .venv/bin/python -m data.research.data_quality_gate --date YYYYMMDD [--tick-root <run_dir>/ticks] [--promote-signal]
.venv/bin/python void-systems/intelligence/agents/research/tick_feature_builder.py --date YYYYMMDD
.venv/bin/python void-systems/intelligence/agents/research/alpha_candidate_ranker.py --run-once
.venv/bin/python void-systems/intelligence/agents/research/stat_arb_capture_profile.py --date YYYYMMDD --run-once
.venv/bin/python void-systems/intelligence/agents/research/stat_arb_capture_quality_gate.py --date YYYYMMDD
./build/test_kalman_filter
./build/test_ou_process
./build/test_fair_value_calc
./build/test_regime_filter
./build/test_slippage_model
./build/stat_arb_latency_bench
.venv/bin/python void-systems/intelligence/agents/layer6_strategy/pairs_research_agent.py --test
```

## Hermes And OpenClaw

- Hermes learns and proposes review-only skills using existing model routes.
- OpenClaw writes review-only artifacts under `void-systems/intelligence/openclaw/reviews/`.
- Neither Hermes nor OpenClaw may mutate live execution, place orders, or auto-enable strategy changes.
- Use OpenClaw bridge for review artifacts:

```bash
.venv/bin/python void-systems/infrastructure/ops/scripts/openclaw_bridge.py review --title "..." --body "..." --source "codex" --decision OBSERVATION --tags "review"
```

## Coding Conventions

- Prefer small, targeted changes.
- Preserve existing module boundaries.
- Use existing helpers from `void-systems/intelligence/agents/shared/` before introducing new utilities.
- Use `ConfigManager` for config writes and `write_report` or `void-systems/intelligence/agents/shared/utils.py` helpers for JSON artifacts.
- Keep generated artifacts in established output folders:
  - `void-systems/intelligence/agents/signals/`
  - `void-systems/intelligence/agents/reports/`
  - `void-systems/intelligence/agents/proposals/`
  - `void-systems/research/data/analytics/`
  - `void-systems/research/data/universe/`
  - `runtime/`
- New Python agents should support `--test` and `--run-once` when practical.
- Do not add new third-party dependencies unless the operator explicitly approves.

## When Reporting Back

Give concise operational status:

- What changed.
- What was generated.
- What was verified.
- What remains blocked or risky.
- Exact artifact paths when relevant.

Never claim the project is live-ready unless paper validation, data quality, sandbox order-ack, reconciliation, monitoring, and risk gates all pass with current-date evidence.
