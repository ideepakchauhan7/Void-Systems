# VOID SYSTEMS Project Map

This map describes the repository as it exists today. The primary runtime is a
modular C++ application; Python research and operations tools support it but are
not all part of the trading process.

## Main runtime flow

```text
CLI + config.yaml + environment
              |
              v
       apps/trading-core/engine/main.cpp
              |
              v
          TradingSystem
              |
   Mock / replay / Upstox feed
              |
              v
     normalized market messages
              |
              v
       L2 order book + P&L mark
              |
              v
     strategy -> order intents
              |
              v
 reconcile -> RiskGate -> gateway
                         |       |
                       paper   Upstox
                         \       /
                          OMS/reports
                              |
                       positions + P&L
                              |
                  journal, logs, metrics, API
```

The paper path is the safe default. Live execution has startup and configuration
gates. The engine starts in standby; a strategy intent is a proposal until
reconciliation and pre-trade risk accept it. Fills and execution reports update
the OMS and P&L. Monitoring and operator tools observe or control the engine
through its internal API and operational files.

## Repository areas

| Area | Responsibility | Start here |
| --- | --- | --- |
| `apps/trading-core/` | Runtime wiring, engine entry point, startup checks, order book, OMS, and P&L | `engine/main.cpp`, `engine/trading_system.h` |
| `markets/` | Market connectivity, execution gateways, risk gates, and strategy interfaces/components | `connectivity/`, `risk/`, `strategies/` |
| `core/` | Shared configuration, logging, metrics, networking, and scheduling primitives | `config/`, `logging/`, `metrics/` |
| `research/backtesting/` | Replay, mock market data, backtesting, optimization, and paper validation | `backtester/`, `market_simulator/`, `optimizer/` |
| `research/data/` | Reference/market data code, analytics, universe files, and research scripts | `reference_data/`, `market_data/`, `research/`, `universe/` |
| `research/strategies/`, `research/macro_shock/` | Research strategy projects and a separate macro-shock research area | Start with the relevant subproject |
| `intelligence/agents/` | Python agent support, shared agent components, research, governance, signals, proposals, and outputs | `README.md`, then `shared/` or `research/` |
| `infrastructure/ops/` | Monitoring, operational scripts, broker/compliance support, deployment, and services | `monitoring/`, `scripts/`, `docker/`, `systemd/` |
| `tests/` | C++ and Python unit/performance tests | `unit/`, `perf/` |
| `benchmarks/` | Reproducible benchmark runners and recorded benchmark evidence | `README.md`, `run.py` |
| `config.yaml`, `config/` | Runtime configuration and generated universe configuration | `config.yaml` |

## Build and validation entry points

- `CMakeLists.txt` defines the C++ applications, reusable quantitative
  components, test binaries, and benchmark binaries.
- `README.md` documents the C++ build and basic runtime modes.
- `benchmarks/README.md` documents the longer reproducible benchmark workflow.
- `intelligence/agents/README.md` documents the current Python dependency
  setup, safe one-shot agent command, and CI-aligned agent test command.

## Data and generated evidence

- `intelligence/agents/reports/` and `benchmarks/results/` contain tracked
  historical outputs and evidence. They are not disposable build directories;
  check provenance and references before removing or moving files.
- `research/data/lake/` is local, Git-ignored data used by research workflows.
  Its presence in `.gitignore` does not mean its contents are safe to delete.
- `graphify-out/`, Python bytecode caches, and the CMake `build/` directory are
  generated/local artifacts. Removing them may discard cached or built output,
  but they are generally reproducible.
- `.env` and local tool settings are machine-local state. Keep them private and
  do not treat them as project source or cleanup targets without checking them.

## Suggested reading order

1. `README.md` for the project purpose and build instructions.
2. `CMakeLists.txt` to see which C++ files form the runtime and test targets.
3. `apps/trading-core/engine/main.cpp` for startup, configuration, and mode
   selection.
4. `apps/trading-core/engine/trading_system.h` for runtime orchestration.
5. `markets/strategies/base/strategy.h`, `markets/risk/pretrade/risk_gate.h`,
   and `markets/connectivity/gateway/` for the intent-to-execution boundary.
6. `infrastructure/ops/` and `intelligence/agents/` for monitoring and
   supporting tools.
7. Research/data and historical reports only when tracing a specific study or
   artifact.
