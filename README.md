# VOID SYSTEMS

VOID SYSTEMS is a research and paper-trading platform for Indian equity and
F&O markets. Its trading engine is a C++ modular monolith; Python programs
support research, agents, and operations.

## How it works

Market data → order book → strategy intent → risk checks → execution gateway → OMS, positions, and P&L.

The default mode is paper trading. Mock and replay feeds support local testing;
Upstox can provide market data. Live execution is gated and should not be
considered production-ready just because the engine builds.

## Main areas

- `apps/trading-core/`, `markets/`, `core/`: engine and trading components.
- `research/`: backtesting, market data, and research strategies.
- `intelligence/agents/`: Python agent and research tools.
- `infrastructure/ops/`: monitoring, deployment, and operator scripts.
- `tests/`, `benchmarks/`: tests and benchmark evidence.
- [`docs/PROJECT_MAP.md`](docs/PROJECT_MAP.md): architecture overview and reading order.

## Build and run

Requires C++20, CMake 3.20+, and the system libraries listed in
[`Dockerfile.trading-engine`](infrastructure/ops/docker/Dockerfile.trading-engine).

From the repository root, configure and build with
`cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2`.
Run a local paper session with
`./build/trading_engine --mode=paper --config config.yaml`.

## Testing and more information

CI builds the C++ engine and runs C++ and Python test groups.
Python setup and safe test commands are in
[`intelligence/agents/README.md`](intelligence/agents/README.md).
See [`benchmarks/README.md`](benchmarks/README.md) for how to reproduce
benchmarks, and [`research/macro_shock/README.md`](research/macro_shock/README.md)
for that standalone research pipeline.
