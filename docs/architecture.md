# Architecture

VOID SYSTEMS is organized as a production-paper trading system with live execution locked until exchange execution reports are available. The canonical runtime is `core/engine/main.cpp` (physically `void-systems/apps/trading-core/engine/main.cpp` as of the 2026-09-15 VOID SYSTEMS rebrand, `docs/adr/0001-void-systems-rebrand.md`) plus the focused module tree below. `core/`, `connectivity/`, `risk/`, `strategies/`, and `infrastructure/` at the repo root are compatibility symlinks into their new `void-systems/` locations, kept so that every existing `#include` and hardcoded path reference continues to resolve unchanged; new work should reference the real `void-systems/...` paths.

## Module Responsibilities

```text
core/orderbook        Fixed-depth L2 book and per-symbol book store           (void-systems/apps/trading-core/orderbook)
core/oms              Order state machine and immutable audit events         (void-systems/apps/trading-core/oms)
core/pnl              FIFO realized PnL, marks, rollups, drawdown            (void-systems/apps/trading-core/pnl)
core/engine           CLI entrypoint and event-driven trading loop           (void-systems/apps/trading-core/engine)

connectivity/feeds    Market data source interfaces, replay/live adapters    (void-systems/markets/connectivity/feeds)
connectivity/gateway  Execution gateway interface, paper gateway, live lock  (void-systems/markets/connectivity/gateway)
connectivity/session  Reconnect/backoff policy                              (void-systems/markets/connectivity/session)
connectivity/upstox   OAuth, encrypted token vault, and libcurl REST client  (void-systems/markets/connectivity/upstox)

strategies/base       Strategy interface and fail-safe factory
strategies/costs      Single source of truth for Indian round-trip trading costs
strategies/diagnostics Paper-only order-path smoke test and recovery drill
strategies/signals    Incremental O(1) signal components
strategies/stat_arb   Cost/sizing/regime/fair-value/flow primitives (quant_components);
                      not strategies themselves (see CLAUDE.md mid-frequency rebase)
                      -- all under void-systems/markets/strategies/

risk/pretrade         Pre-trade risk gate, including the kill-switch flag and check
risk/realtime         Reserved, currently empty (no exposure-monitoring module exists yet)
risk/killswitch       Reserved, currently empty (kill-switch logic lives in risk/pretrade
                      and core/engine/trading_system.h, not here)
                      -- all under void-systems/markets/risk/

infrastructure/config Single-source config loader and safe reloader
infrastructure/logging
infrastructure/metrics
infrastructure/scheduler
                      -- all now physically under void-systems/core/ (the VOID SYSTEMS
                      shared-library layer); `infrastructure/` at the repo root is the
                      compatibility symlink to it

simulation/paper_trading
simulation/backtester
simulation/market_simulator
                      -- physically under void-systems/research/backtesting/

data/reference_data   Upstox instrument master cache and validation lookup
                      -- physically under void-systems/research/data/reference_data/
```

## Runtime Data Flow

```text
IMarketDataSource
  -> NormalizedMessage
  -> SPSC market-data queue
  -> FixedL2BookStore
  -> IStrategy::on_book
  -> OrderIntent
  -> IExecutionGateway::submit
  -> RiskGate::check
  -> OrderManager state transition
  -> ExecutionReport
  -> PositionPnL
  -> AsyncJsonLogger / Metrics / Prometheus
```

The paper and live paths share this shape. Paper execution is the only enabled order route in this build. Live REST acceptance is not treated as a fill.

## Upstox Boundary

```text
Upstox OAuth
  -> encrypted token vault
  -> market-data authorize URL
  -> WebSocket v3 protobuf stream
  -> Tick queue and L2 snapshots

IExecutionGateway
  -> funds/margin check
  -> /v3/order/place or sandbox order endpoint
  -> OMS PendingAck/Live
  -> /v2/order/details polling or execution-report stream
  -> fills only from order status/report data
```

## Safety Boundaries

- Strategies emit intents only; they cannot directly mutate OMS or positions.
- The execution gateway owns pre-trade risk enforcement.
- The OMS owns order identity, leaves, status transitions, and audit events.
- PnL changes only through execution fills and mark updates.
- Market data must pass book sequencing and crossed-book checks before strategy code runs.
- Live mode refuses to start without credentials, live execution enablement, and execution reports.

## Hot Path

The event loop uses fixed-point price and quantity types, normalized market-data events, and an SPSC queue between feed ingestion and strategy processing. Logging submission is non-blocking from the trading loop; logger threads perform JSON formatting, rotation, compression, and file writes.

## Observability Flow

```text
Trading loop
  -> Metrics counters and histograms
  -> logs/metrics.csv
  -> PrometheusMetricsServer
  -> /healthz /readyz /metrics

Trading loop
  -> AsyncJsonLogger::log_fast
  -> per-stream logger threads
  -> logs/system.log, trades.log, risk.log, errors.log, latency.log
```

## Configuration Flow

```text
config.yaml
  -> load_config
  -> apply_environment_overrides
  -> TradingSystem
  -> ConfigReloader
  -> apply_hot_reload_safe_fields
  -> RiskGate / strategy parameters
```

Only strategy and risk parameters that are safe to reload are applied while running. Mode, secrets, live locks, feed source, log paths, metrics path, and connectivity state are fixed at process start.

## Python Agent Storage

Two SQLite databases under `agents/` serve different, non-overlapping purposes:

- `agents/agents.db` (`agents/shared/storage.py`'s `SQLiteStore`): a generic `metrics`/`kv` store used by several agents (e.g. `agents/shared/hermes/review_report.py`, `ops/scripts/openclaw_bridge.py`) for lightweight operational counters and key-value state.
- `agents/shared/memory/store/agent_memory.sqlite` (`agents/shared/memory/long_term.py`): the structured long-term memory subsystem (episodic/semantic/procedural categories, importance/access tracking) that `ModelRouter`-backed agents use for persistent context across runs.
