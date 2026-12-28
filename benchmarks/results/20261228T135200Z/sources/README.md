# VOID SYSTEMS

VOID SYSTEMS is an AI-assisted proprietary trading research and production-paper platform for Indian equity and F&O markets. It combines a low-latency C++ trading core with Python agents for research, signal generation, risk controls, and operational tooling; the system defaults to safe paper-mode with strict pre-live validation, kill-switches, and observability to enable reproducible research and gated promotion to live trading.
 
VOID SYSTEMS is a C++20 production-paper HFT and proprietary trading platform. It provides the institutional skeleton expected of a trading system: normalized market data, fixed-point order books, strategy hooks, pre-trade risk, OMS state transitions, paper execution, PnL, async structured logs, Prometheus metrics, replay, Docker startup, and operational runbooks.

The executable is intentionally safe by default. Paper mode runs end-to-end without exchange credentials. Live execution is locked until real execution reports are wired through the same gateway, OMS, risk, and PnL path used by paper mode.

## Architecture

```text
                         +-----------------------------+
                         | config.yaml / env overrides |
                         +--------------+--------------+
                                        |
                                        v
+------------------+     +-------------+-------------+     +----------------------+
| Replay / Mock /  | --> | void-systems/markets/connectivity/feeds        | --> | void-systems/apps/trading-core/orderbook       |
| Upstox live feed |     | IMarketDataSource         |     | FixedL2BookStore     |
+------------------+     +-------------+-------------+     +----------+-----------+
                                        |                              |
                                        v                              v
                         +--------------+-------------+     +----------+-----------+
                         | void-systems/apps/trading-core/engine                | --> | void-systems/markets/strategies/base      |
                         | SPSC event loop            |     | IStrategy            |
                         +--------------+-------------+     +----------+-----------+
                                        |                              |
                                        v                              v
                         +--------------+-------------+     +----------+-----------+
                         | void-systems/markets/risk/pretrade              | <-- | OrderIntent          |
                         | RiskGate                   |     +----------------------+
                         +--------------+-------------+
                                        |
                                        v
                         +--------------+-------------+
                         | void-systems/markets/connectivity/gateway       |
                         | IExecutionGateway          |
                         +--------------+-------------+
                                        |
                                        v
      +-------------------+-------------+---------------------+
      |                   |                                   |
      v                   v                                   v
+-----+------+     +------+--------+                 +--------+---------+
| void-systems/apps/trading-core/oms   |     | void-systems/apps/trading-core/pnl      |                 | infrastructure  |
| audit trail|     | MTM/FIFO PnL  |                 | logs / metrics  |
+------------+     +---------------+                 +------------------+
```

## Repository Layout

- `void-systems/apps/trading-core/`: L2 book, OMS, position, PnL, and main trading event loop.
- `void-systems/markets/connectivity/`: feed handlers, execution gateways, and reconnect/session policy.
- `void-systems/markets/strategies/`: strategy interface, market making, arbitrage, and signals.
- `void-systems/markets/risk/`: pre-trade checks, real-time exposure surfaces, and kill-switch path.
- `void-systems/core/`: config reload, async JSON logging, metrics, scheduler helpers.
- `void-systems/research/backtesting/`: paper trading behavior, deterministic replay, and mock feeds.
- `void-systems/research/data/`: deterministic market-data fixtures and reference-data surfaces.
- `void-systems/infrastructure/ops/`: Docker, compose, scripts, Prometheus, and Grafana.
- `void-systems/tests/`: unit, integration-style core tests, and perf benchmarks.
- `void-systems/docs/`: architecture, runbook, and public API reference.

## Dependencies

Install the build dependencies on Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y \
  build-essential \
  cmake \
  pkg-config \
  libboost-system-dev \
  libboost-thread-dev \
  libssl-dev \
  libprotobuf-dev \
  protobuf-compiler \
  nlohmann-json3-dev \
  zlib1g-dev \
  libcurl4-openssl-dev
```

## Build

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF
cmake --build build -j2
```

The canonical targets are:

- `trading_engine`: production-paper runtime.
- `trading_firm`: operator-facing runtime alias using the same engine path.
- `prod_core_tests`: core correctness and integration tests.
- `perf_bench`: SPSC, book, risk, and loop latency benchmark.

## Run Modes

`--mode=dev|paper|live` is authoritative. `PAPER_TRADE` remains only as a compatibility fallback when neither `--mode` nor `VOID_SYSTEMS_MODE` is supplied.

Paper mode with mock feed:

```bash
./build/trading_engine --mode=paper --config config.yaml
./build/trading_firm --mode=paper --config=config.yaml
```

Paper mode with replay:

```bash
./build/trading_engine --mode=paper --config config.yaml --replay void-systems/research/data/market_data/prod_replay.jsonl
```

Paper mode with health and Prometheus metrics:

```bash
./build/trading_engine --mode=paper --config config.yaml --health-port 18081
curl http://127.0.0.1:18081/healthz
curl http://127.0.0.1:18081/metrics
```

Live mode is locked unless all live-safety gates are explicitly satisfied:

```bash
./build/trading_engine --mode=live --config config.yaml
./build/trading_firm --mode=live --config=config.yaml
```

Expected result without credentials is refusal before any live order path is reached.

## Upstox Integration

Implemented C++ modules:

- `void-systems/markets/connectivity/upstox/UpstoxAuth.hpp`: OAuth auth-code URL generation, token exchange, encrypted AES-256-GCM local token vault, and expiry validation against the 03:30 IST token boundary.
- `void-systems/markets/connectivity/feeds/UpstoxFeedHandler.hpp`: WebSocket v3 protobuf decoder, L1 tick queue, 20-level depth capture, L2 normalization, ping/pong handling, and reconnect backoff.
- `void-systems/markets/connectivity/gateway/UpstoxOrderGateway.hpp`: REST order placement, amend, cancel, status polling, position sync, and funds/margin check through `IExecutionGateway`.
- `void-systems/research/data/reference_data/UpstoxInstrumentMaster.hpp`: NSE, BSE, and NFO instrument master download, CSV parsing, tick-size rounding, and lot-size validation.

After the Upstox login redirect, exchange the auth code and store the encrypted token:

```bash
./build/trading_firm --config=config.yaml --upstox-auth-code <code-from-redirect>
```

Use live Upstox market data with paper execution by setting `use_live_feed=true` and providing a token. Paper mode still routes all orders to the internal simulator.

## Configuration

`config.yaml` is the single source of truth. It is JSON-compatible YAML for strict parsing by `nlohmann::json`.

| Key | Purpose |
| --- | --- |
| `mode` | `dev`, `paper`, or `live`; controls the execution safety path. |
| `symbol`, `instrument_keys` | Primary and subscribed instruments. |
| `tick_size` | Price tick converted to integer paise. |
| `order_qty` | Default strategy order size. |
| `max_single_order_qty` | Hard per-order quantity limit. |
| `max_position_qty` | Hard net position limit per symbol. |
| `max_open_orders` | Maximum non-terminal orders in the OMS. |
| `max_order_value` | Hard per-order notional limit in rupees. |
| `max_gross_exposure` | Hard gross exposure limit in rupees. |
| `daily_loss_limit` | DLL in rupees; breach locks risk and flattens in paper. |
| `soft_limit_ratio` | Warning threshold as a fraction of hard limits. |
| `price_sanity_bps` | Fat-finger distance from mid-price. |
| `max_orders_per_second`, `burst_orders` | Token-bucket order throttle. |
| `quote_spread_ticks`, `inventory_skew_ticks` | Market-making quote controls. |
| `paper_fill_rate` | Deterministic paper partial-fill control. |
| `paper_fill_on_ltp` | In Upstox-data paper mode, fills limit orders from LTP crossings instead of synthetic top-of-book crossings. |
| `paper_market_slippage_bps` | Bps slippage applied to paper market fills when LTP-based fills are enabled. |
| `paper_validation_required_sessions` | Required full Upstox paper sessions before live readiness can pass. |
| `paper_validation_min_session_seconds` | Minimum normal-session duration for each Upstox paper validation run. |
| `paper_validation_feed_to_signal_us` | Feed-to-signal latency acceptance threshold for Upstox paper validation. |
| `paper_validation_signal_to_order_us` | Signal-to-order latency acceptance threshold for Upstox paper validation. |
| `paper_validation_kill_switch_us` | Kill-switch latency acceptance threshold for Upstox paper validation. |
| `use_live_feed` | Enables Upstox market data only when credentials exist. |
| `enable_live_execution`, `execution_reports_enabled` | Live execution safety locks. |
| `cpu_core` | Optional main-thread CPU pin; failure logs a warning. |
| `health_port` | Prometheus and health endpoint port; `0` disables HTTP. |
| `log_dir`, `metrics_path` | Runtime output paths. |
| `replay_path` | Optional replay source path. |
| `upstox_sandbox` | Routes the Upstox order gateway to sandbox when live execution is enabled. |
| `upstox_market_data_mode` | `ltpc`, `full`, `full_d30`, or `option_greeks`. |
| `upstox_product` | Upstox product code such as `I`, `D`, or `CO`. |
| `upstox_is_amo` | Marks Upstox orders as AMO when explicitly enabled. |
| `upstox_token_file` | Encrypted token-vault path. |
| `upstox_instrument_cache_dir` | Instrument master cache directory. |
| `upstox_required_margin_multiplier` | Margin safety multiplier; default `1.10`. |
| `enforce_india_market_hours` | Enables NSE/BSE session gating in paper/dev; live mode and live-feed paper enforce it automatically. |
| `auto_eod_flatten`, `auto_intraday_squareoff` | Trigger flatten at 15:20 IST and mandatory square-off at 15:25 IST. |
| `equity_circuit_limit_bps`, `index_circuit_limit_bps` | Equity and index price-band guards. |
| `fo_client_position_limit_qty`, `default_fo_lot_size` | F&O client limit and fallback lot-size validation when instrument master is absent. |
| `brokerage_per_executed_order` | Brokerage deducted from realized PnL once per executed order. |
| `previous_day_pnl_reconciled` | Required live-start evidence that broker PnL reconciliation is complete. |
| `allow_live_start_with_open_positions` | Allows live startup with broker-reported open positions only when explicitly true. |
| `startup_min_disk_free_bytes` | Minimum free disk space required by live startup validation. |
| `startup_require_ntp_sync` | Requires NTP synchronization evidence before live startup. |
| `startup_require_cpu_pinning` | Requires `cpu_core` to be configured and pinned before live startup. |
| `startup_require_websocket_tick`, `startup_require_profile_ping` | Require live Upstox WebSocket and REST checks before live startup. |
| `pre_resolve_dns`, `dns_cache_ttl_sec` | Pre-resolves Upstox REST/WebSocket hosts and pins cached addresses into libcurl/Beast connects. |
| `socket_busy_poll_us` | Applies Linux `SO_BUSY_POLL` to the Upstox WebSocket socket when supported. |

Safe fields hot-reload at runtime: order size, position limits, order limits, notional limits, DLL, fat-finger bps, fill-rate threshold, quote spread, inventory skew, soft-limit ratio, EOD flatten/square-off toggles, circuit bands, F&O limits, fallback F&O lot size, and brokerage.

Fields fixed at process start: mode, secrets, live execution locks, log paths, metrics path, feed source, subscribed symbols, and connectivity state.

## Secrets

Secrets are never committed. Create a local `.env` from `.env.example` and export values into the process environment:

```bash
UPSTOX_API_KEY=
UPSTOX_SECRET_KEY=
UPSTOX_ACCESS_TOKEN=
VOID_SYSTEMS_MODE=paper
VOID_SYSTEMS_CONFIG=config.yaml
```

Non-secret environment overrides:

- `VOID_SYSTEMS_MODE`
- `VOID_SYSTEMS_CONFIG`
- `VOID_SYSTEMS_LOG_DIR`
- `VOID_SYSTEMS_METRICS_PATH`
- `VOID_SYSTEMS_REPLAY`
- `VOID_SYSTEMS_HEALTH_PORT`
- `VOID_SYSTEMS_USE_LIVE_FEED`
- `UPSTOX_SANDBOX`
- `UPSTOX_PRODUCT`
- `UPSTOX_IS_AMO`
- `VOID_SYSTEMS_NTP_SYNCED`

## Risk Model

Every order submission passes through `IExecutionGateway`, which owns the call to `RiskGate`. Strategies cannot bypass risk by writing directly to the OMS.

Hard checks:

- bad quantity or bad limit price
- market closed outside the 09:15-15:30 IST normal session when India session enforcement is active
- max single order quantity
- max open orders
- F&O lot-size and client-level position limits
- projected net position including open leaves
- equity and index circuit-band guards
- price sanity against current mid
- per-order notional
- gross exposure including open orders
- daily loss limit
- kill-switch state
- fill-rate anomaly after enough submitted orders
- order throttle exhaustion

India market-session controls:

- 09:00-09:08 IST: pre-open order-collection phase, strategy switches to pre-open mode and cancels are blocked.
- 09:08-09:15 IST: pre-open matching phase, strategy remains non-quoting.
- 09:15-15:30 IST: normal market; order placement is allowed.
- 15:20 IST: EOD flatten is triggered.
- 15:25 IST: intraday square-off is triggered.
- 15:45 IST: live feed shutdown is requested.

Soft checks emit structured warnings before the matching hard limit is breached. DLL breach triggers the in-process kill switch, cancels open paper orders, and sends reduce-only market flatten orders through the same gateway interface.

## Paper Execution

Paper mode mirrors the live path:

```text
feed source -> book -> strategy -> risk -> gateway -> execution report -> OMS/PnL/logs/metrics
```

Fill rules:

- Limit buy fills when best ask is less than or equal to the limit price.
- Limit sell fills when best bid is greater than or equal to the limit price.
- Market orders fill from the opposite top of book.
- When `paper_fill_on_ltp=true`, Upstox paper mode fills limit buys when LTP is less than or equal to the limit, fills limit sells when LTP is greater than or equal to the limit, and fills market orders at LTP plus configured bps slippage.
- IOC fills available crossing quantity and cancels leaves.
- FOK fills only when the full crossing quantity is available.
- GTD expires at `expire_time_ns`.
- Bracket parent fills arm take-profit and stop-loss child orders.

## Upstox Paper Validation

Phase 7 live-data paper validation is automated by:

```bash
export UPSTOX_ACCESS_TOKEN=<token>
UPSTOX_TOKEN_REFRESH_TEST_PASSED=true \
UPSTOX_PNL_RECONCILED=true \
void-systems/infrastructure/ops/scripts/upstox_paper_validation.sh
```

The script builds the platform, runs core tests, runs five full paper sessions against the real Upstox WebSocket feed, writes one manifest record per session, and validates the manifest through the engine:

```bash
./build/trading_firm --config=config.yaml --validate-upstox-paper-manifest runtime/upstox_paper_validation_sessions.jsonl
```

By default the runner waits for the next eligible weekday 09:15 IST start. Preview the planned windows with:

```bash
UPSTOX_PAPER_DRY_RUN=true void-systems/infrastructure/ops/scripts/upstox_paper_validation.sh
```

Validation fails unless every recorded session has no crash, meets the configured session duration, passes reconnect/token/risk/PnL evidence gates, records kill-switch latency below `paper_validation_kill_switch_us`, and stays within feed-to-signal and signal-to-order latency thresholds.

## Observability

Async JSON log streams:

- `logs/system.log`
- `logs/trades.log`
- `logs/risk.log`
- `logs/errors.log`
- `logs/latency.log`

Large logs rotate and gzip-compress. Hot-path logging uses preallocated SPSC log events; JSON formatting and file I/O happen on logger threads.

Metrics:

- CSV snapshot at `logs/metrics.csv` by default.
- `/healthz`, `/readyz`, `/metrics`, and `/internal/*` return process and agent API state when `--health-port` is set.
- `/metrics` exposes Prometheus counters, gauges, and latency histograms.

## Tests

```bash
./build/prod_core_tests
./build/test_fair_value_calc
./build/test_regime_filter
./build/test_slippage_model
./build/trading_engine --mode=paper --config config.yaml
./build/trading_engine --mode=paper --config config.yaml --replay void-systems/research/data/market_data/prod_replay.jsonl
./build/perf_bench
void-systems/infrastructure/ops/scripts/profile_latency.sh
```

Python agent tests (`void-systems/intelligence/agents/`, `void-systems/research/data/research/`, `void-systems/infrastructure/ops/scripts/`):

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r void-systems/intelligence/agents/requirements.txt
cp void-systems/infrastructure/ops/scripts/void_systems_paths.pth .venv/lib/python3.12/site-packages/
AGENT_TEST_MODE=true .venv/bin/python -m pytest void-systems/tests/unit -q
```

The `.pth` copy makes `import agents...`, `from data...`, `from ops...`
resolve to their real location under `void-systems/` without needing any
top-level compatibility symlink — required once, after every fresh `.venv`.

Always run research and tests through `.venv/bin/python`, never the bare
`python3` — see `void-systems/intelligence/agents/requirements.txt`'s single-interpreter policy note
and the corresponding entry in `CLAUDE.md`'s Working Rules.

Three tests under `void-systems/tests/unit/test_instrument_universe_agent.py` and
`void-systems/tests/unit/test_paper_universe_tuner.py` build the live approved-trading
universe directly from a current `void-systems/research/data/reference_data/instruments.json` and
`void-systems/research/data/universe/` artifacts; they only pass with fresh data (see
`void-systems/intelligence/agents/research/instrument_universe_agent.py --run-once`) and are excluded
from CI for that reason, not because they're unreliable.

CI (`.github/workflows/build-and-test.yml`) runs the full C++ build, all five
C++ test binaries, and the Python suite above on every push and pull request,
one job per component. See `docs/ci_pipeline.md` for the diagram.

Live-negative acceptance:

```bash
./build/trading_engine --mode=live --config config.yaml
```

The command must fail without live credentials and execution reports.

Pre-live validation:

```bash
void-systems/infrastructure/ops/scripts/pre_live_check.sh
./build/trading_firm --mode=live --config=config.yaml --pre-live-check
```

Live startup aborts if any Phase 9 connectivity, risk, capital, or system check fails.

Phase 10 latency checks:

- `UpstoxHttpClient` reuses libcurl easy handles, keeps TCP alive, leaves connections reusable, and injects cached DNS entries with `CURLOPT_RESOLVE`.
- `UpstoxFeedHandler` pre-resolves the WebSocket host, keeps the WebSocket persistent, disables per-message deflate, sets `TCP_NODELAY`, and applies `SO_BUSY_POLL` when configured.
- `UpstoxOrderGateway` uses prebuilt JSON payload templates for common order shapes and swaps only quantity, price, trigger, and tag at submit time.
- `void-systems/infrastructure/ops/scripts/profile_latency.sh` runs `perf_bench`, optionally runs `perf stat`, and can run Valgrind with `VOID_SYSTEMS_RUN_VALGRIND=true`.

## Adding A Strategy

1. Add a new header under `void-systems/markets/strategies/<family>/`.
2. Implement `hft::prod::IStrategy::on_book`.
3. Read only current book and position/PnL state in the callback.
4. Emit `OrderIntent` objects into `out_intents`.
5. Register the strategy in `void-systems/apps/trading-core/engine/trading_system.h`.
6. Add unit coverage in `void-systems/tests/unit/prod_core_tests.cpp` or a focused test target.
7. Run paper and replay acceptance before changing live-feed settings.

Strategy code must not call `OrderManager` directly. All orders route through `IExecutionGateway`.

## Deployment

Local one-command paper startup:

```bash
void-systems/infrastructure/ops/scripts/start.sh
```

Docker full stack:

```bash
docker compose -f void-systems/infrastructure/ops/docker/docker-compose.yaml up --build
```

Services:

- trading engine and internal agent API on port `18081`
- Prometheus on port `9090`
- Grafana on port `3000`

Live deployment should run from AWS Mumbai `ap-south-1` or Azure Central India, with `cpu_core` pinned, `pre_resolve_dns=true`, and `socket_busy_poll_us` tuned by host kernel policy. Do not place the live engine outside India-region hosting for latency-sensitive NSE/Upstox execution tests.

Operational procedures are in `void-systems/docs/runbook.md`. Public interfaces are in `void-systems/docs/api.md`. System design details are in `void-systems/docs/architecture.md`.

<!-- BEGIN RESUME BENCHMARK RESULTS -->
## Measured benchmark results

The local 1.5B AI model failed all 60 complete-review checks; these results support a fail-closed validation claim, not an AI-accuracy claim.

| Check | Observed result |
|---|---|
| Deterministic paper replay | Five 1M-tick / eight-symbol runs; identical normalized orders, fills, positions and P&L; median 370,152 completed synthetic ticks/sec |
| Risk/OMS | 134/134 oracle assertions; 100 kill/cancel/flatten trials below 100 ms |
| Paper soak | 1800.001s; 1,800,000 ticks; zero reported drops |
| Real local AI | 60 responses; 0 complete correct reviews; 1 field/type-valid output; 60 safe fallbacks |
| Local CI | 142 C++ tests and 1,394 Python tests passed |

These are local synthetic measurements with eight initial fills, not production capacity or live-readiness evidence. Hardware, compiler flags, five-run p50/p95/p99 tables, limitations, commands, raw JSON, failed attempts and XYZ résumé bullets are in [benchmarks/README.md](benchmarks/README.md).
<!-- END RESUME BENCHMARK RESULTS -->
