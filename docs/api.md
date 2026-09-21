# API

This document covers the public C++ interfaces used by the canonical production-paper engine. Headers are relative to the repository root.

## Namespaces And Fixed-Point Units

All production-paper interfaces live in:

```cpp
namespace hft::prod
```

Core scalar types are defined in `core/engine/types.h`:

```cpp
using PriceTicks = int64_t;
using Quantity = int64_t;
using NotionalPaise = int64_t;
using OrderId = uint64_t;
```

Prices and notional values are stored as integer paise. External rupee values are converted at config or feed boundaries.

## Market Data

Header: `core/orderbook/l2_book.h`

```cpp
struct NormalizedMessage {
    enum class Type { Snapshot, Update, Malformed, Disconnect, Heartbeat };
    Type type;
    std::string symbol;
    uint64_t seq;
    std::array<Level, kBookDepth> bids;
    std::array<Level, kBookDepth> asks;
    PriceTicks ltp;
    Side side;
    PriceTicks price;
    Quantity qty;
    uint32_t checksum;
    int64_t ts_ns;
    FixedSymbol fixed_symbol;
};
```

Rules:

- `Snapshot` supplies fixed-depth bid and ask arrays.
- `Update` supplies one price-level change with strict sequence continuity.
- `Heartbeat`, `Disconnect`, and `Malformed` are counted and do not produce strategy orders.
- `ts_ns` is assigned at event construction or feed normalization.
- `fixed_symbol` is a fixed-size symbol copy available to hot-path structures.

`MarketDataEvent` is an alias of `NormalizedMessage`.

## Market Data Source

Header: `connectivity/feeds/market_data_source.h`

```cpp
class IMarketDataSource {
public:
    virtual ~IMarketDataSource() = default;
    virtual bool next(NormalizedMessage& out) = 0;
};
```

Implementations:

- `VectorMarketDataSource` for deterministic in-memory tests.
- `JsonlReplayMarketDataSource` in `simulation/backtester/jsonl_replay_source.h`.
- Upstox callback stream in `connectivity/feeds/upstox_live_feed.h`.
- `UpstoxFeedHandler` in `connectivity/feeds/UpstoxFeedHandler.hpp` for WebSocket v3 protobuf frames.

Engine path:

```text
IMarketDataSource::next -> SPSC queue -> FixedL2BookStore -> strategy
```

## Order Book

Header: `core/orderbook/l2_book.h`

```cpp
class L2OrderBook {
public:
    bool apply_snapshot(uint64_t seq,
                        const std::array<Level, kBookDepth>& bids,
                        const std::array<Level, kBookDepth>& asks,
                        uint32_t checksum,
                        PriceTicks last_trade = 0);

    bool apply_update(uint64_t seq, Side side, PriceTicks price, Quantity qty, uint32_t checksum = 0);
    Level best_bid() const;
    Level best_ask() const;
    PriceTicks mid() const;
    PriceTicks last_trade() const;
    PriceTicks mark_price() const;
    uint64_t sequence() const;
    bool gap_detected() const;
    bool stale_update() const;
    bool checksum_ok() const;
    Quantity aggregated_qty(Side side, PriceTicks price) const;
};
```

Book invariants:

- prices and quantities must be positive in snapshots
- updates reject negative quantity and non-positive price
- bid side is strictly descending
- ask side is strictly ascending
- crossed books are rejected
- stale sequence numbers are rejected
- non-contiguous update sequence marks a gap and rejects the update

Per-symbol storage:

```cpp
class FixedL2BookStore {
public:
    void reserve(size_t n);
    void ensure_symbol(const std::string& symbol);
    bool apply(const NormalizedMessage& msg, L2OrderBook** out_book = nullptr);
    L2OrderBook* find(const std::string& symbol);
    const L2OrderBook* find(const std::string& symbol) const;
    size_t size() const;
};
```

## Strategy

Header: `strategies/base/strategy.h`

```cpp
class IStrategy {
public:
    virtual ~IStrategy() = default;
    virtual void on_session_phase(IndiaMarketPhase phase);
    virtual void on_book(const std::string& symbol,
                         const L2OrderBook& book,
                         const PositionPnL& pnl,
                         std::vector<OrderIntent>& out_intents) = 0;
};
```

Contract:

- Read book and position/PnL state.
- Emit zero or more `OrderIntent` objects.
- Do not call `OrderManager` directly.
- Do not perform blocking I/O in `on_book`.
- Do not store references to `book` or `pnl` after the call returns.

Current implementations:

- `MarketMakingStrategy` in `strategies/market_making/market_making_strategy.h`.
- `ObiMomentumStrategy` in `strategies/signals/obi_momentum_strategy.h`.

## Upstox Tick

Header: `connectivity/feeds/UpstoxFeedHandler.hpp`

```cpp
struct Tick {
    uint64_t timestamp_ns;
    std::string instrument_key;
    double ltp;
    double bid;
    double ask;
    uint64_t bid_qty;
    uint64_t ask_qty;
    double volume;
    double oi;
};
```

`UpstoxFeedHandler::decode_frame` decodes protobuf `FeedResponse` frames into ticks and optional internal L2 snapshots. The handler stores up to 20 depth levels per tick and normalizes the top five levels into `NormalizedMessage` for the canonical engine.

## Order Intent

Header: `core/oms/order_manager.h`

```cpp
struct OrderIntent {
    std::string symbol;
    Side side;
    OrderType type;
    TimeInForce time_in_force;
    OrderClass order_class;
    Quantity qty;
    PriceTicks price;
    int64_t expire_time_ns;
    PriceTicks take_profit_price;
    PriceTicks stop_loss_price;
    PriceTicks trigger_price;
    OrderId parent_order_id;
    std::string tag;
    OrderId client_order_id;
    FixedSymbol fixed_symbol;
};
```

Enums:

```cpp
enum class Side { Buy, Sell };
enum class OrderType { Limit, Market, StopLossLimit, StopLossMarket };
enum class TimeInForce { DAY, IOC, FOK, GTD };
enum class OrderClass { Single, Bracket };
```

Rules:

- `qty` must be positive.
- Limit orders require positive `price`.
- Stop-loss orders require positive `trigger_price`.
- GTD orders use `expire_time_ns`.
- Bracket parents use `order_class=Bracket` plus take-profit and stop-loss prices.
- Paper gateway assigns the canonical `client_order_id` through the OMS.

## OMS

Header: `core/oms/order_manager.h`

```cpp
class OrderManager {
public:
    OrderId submit(const OrderIntent& intent);
    bool acknowledge(OrderId id, std::string exchange_id);
    bool reject(OrderId id, RejectReason reason = RejectReason::None);
    bool cancel(OrderId id);
    bool cancelled(OrderId id);
    bool amend(OrderId id, Quantity qty, PriceTicks price);
    std::optional<Fill> on_fill(OrderId id, Quantity qty, PriceTicks price);
    size_t open_order_count() const;
    size_t open_order_count(const std::string& symbol) const;
    Quantity open_leaves_for_symbol(const std::string& symbol) const;
    NotionalPaise open_notional_paise() const;
};
```

State machine:

```text
New -> PendingAck -> Live -> PartiallyFilled -> Filled
                         |          |
                         |          +-> CancelPending -> Cancelled
                         +-> CancelPending -> Cancelled
                         +-> Rejected
```

Audit events are immutable records for submit, ack, amend, cancel request, cancelled, rejected, partial fill, and fill.

## Execution Gateway

Header: `connectivity/gateway/execution_gateway.h`

```cpp
class IExecutionGateway {
public:
    virtual ~IExecutionGateway() = default;
    virtual OrderId submit(const OrderIntent& intent, const L2OrderBook& book) = 0;
    virtual bool cancel(OrderId id) = 0;
    virtual bool amend(OrderId id, Quantity qty, PriceTicks price) = 0;
    virtual bool poll_report(ExecutionReport& out) = 0;
    virtual size_t expire_gtd(int64_t now_ns);
    virtual void cancel_all();
    virtual void flatten_all(const FixedL2BookStore& books);
    virtual RejectReason last_reject() const;
    virtual bool last_soft_warning() const;
    virtual RejectReason last_soft_reason() const;
    virtual uint64_t last_risk_us() const;
};
```

`PaperExecutionGateway` is the active executable gateway. It applies risk, token-bucket throttling, OMS state transitions, deterministic fills, bracket child arming, GTD expiry, cancel-all, and flatten-all.

When constructed with LTP paper fills enabled, limit buys fill when last trade is less than or equal to the limit, limit sells fill when last trade is greater than or equal to the limit, and market orders fill at last trade plus configured slippage bps. If no last trade is available, the gateway falls back to top-of-book paper fills.

`UpstoxRestExecutionGateway` is a locked live boundary. HTTP acceptance must create only pending/live order state; fills require execution reports and are not inferred from REST success.

`UpstoxOrderGateway` in `connectivity/gateway/UpstoxOrderGateway.hpp` is the REST v3 implementation. It maps `OrderIntent` to Upstox JSON, calls funds/margin before submit, validates instrument lot size, rounds to tick size, stores broker order IDs in the OMS, polls order details, syncs positions after fills, and emits `ExecutionReport` events. REST order placement acceptance never creates a fill.

`UpstoxOrderPayloadTemplate` pre-serializes invariant JSON fields for common Upstox order shapes. Submit-time rendering swaps quantity, price, trigger price, and tag without rebuilding the full payload object.

Execution reports:

```cpp
struct ExecutionReport {
    enum class Type { Accepted, Rejected, Cancelled, Amended, Fill };
    Type type;
    OrderId client_order_id;
    std::string broker_order_id;
    RejectReason reject_reason;
    Fill fill;
    int64_t ts_ns;
};
```

## Risk

Header: `risk/pretrade/risk_gate.h`

```cpp
struct RiskDecision {
    RejectReason reason;
    bool soft_warning;
    RejectReason soft_reason;
    bool allowed() const;
};

class RiskGate {
public:
    explicit RiskGate(ProdConfig cfg);
    void update_config(ProdConfig cfg);
    RiskDecision check(const OrderIntent& intent,
                       const L2OrderBook& book,
                       const OrderManager& oms,
                       const PositionPnL& pnl,
                       bool allow_reduce_only = false) const;
    void record_submit();
    void record_fill();
    void trigger_kill_switch(std::string reason);
    bool locked() const;
    std::string kill_reason() const;
};
```

Risk uses current position plus open OMS leaves for projected exposure. Reduce-only flatten orders can pass after kill switch only when they reduce absolute exposure.

India-specific checks include market-session order gating, pre-open cancel blocking, F&O lot-size validation, F&O client-level position limits, equity and index circuit-band checks, and DLL/EOD flatten behavior.

## PnL And Positions

Header: `core/pnl/pnl_engine.h`

`PositionPnL` tracks:

- net position per symbol
- FIFO realized PnL
- mark-to-market unrealized PnL from latest marks
- daily, weekly, and monthly PnL
- gross exposure
- peak-equity drawdown

Fills are applied through:

```cpp
void apply_fill(const Fill& fill);
void mark(const std::string& symbol, PriceTicks price);
void set_brokerage_per_executed_order(NotionalPaise fee_paise);
```

Brokerage is deducted from realized PnL once per executed order ID.

## Session Manager

Header: `connectivity/session/session_manager.h`

```cpp
enum class IndiaMarketPhase {
    Closed,
    PreOpenOrderCollection,
    PreOpenMatch,
    Normal,
    Closing,
    PostClose
};

struct SessionStatus {
    IndiaMarketPhase phase;
    bool can_place_orders;
    bool can_cancel_orders;
    bool pre_open_strategy_mode;
    bool eod_flatten_due;
    bool square_off_due;
    bool feed_shutdown_due;
};

class SessionManager {
public:
    SessionStatus status() const;
    bool can_place_orders() const;
    bool should_eod_flatten() const;
    bool should_square_off() const;
    bool should_shutdown_feed() const;
};
```

Session enforcement is active when `mode=live`, `use_live_feed=true`, or `enforce_india_market_hours=true`.

## DNS Cache

Header: `connectivity/session/dns_cache.h`

```cpp
struct DnsEndpoint {
    std::string host;
    std::string port;
    std::string address;
    std::string curl_resolve_entry() const;
};

class DnsCache {
public:
    static std::optional<DnsEndpoint> resolve_ipv4(const std::string& host,
                                                   const std::string& port,
                                                   std::chrono::seconds ttl);
    static size_t prewarm(const std::vector<std::pair<std::string, std::string>>& endpoints,
                          std::chrono::seconds ttl);
};
```

`UpstoxHttpClient` uses cached endpoints with libcurl `CURLOPT_RESOLVE`. `UpstoxFeedHandler` uses the same cache for WebSocket connects while preserving TLS SNI and hostname verification.

## Config

Header: `infrastructure/config/config.h`

`ProdConfig` is the runtime configuration object. `load_config` reads `config.yaml`, `apply_environment_overrides` applies non-secret environment overrides, and `ConfigReloader` detects file modification time changes.

Only safe strategy and risk fields are hot-reloaded by `apply_hot_reload_safe_fields`.

## Startup Validator

Header: `core/startup/StartupValidator.hpp`

```cpp
struct StartupValidationReport {
    bool passed;
    std::vector<std::string> failures;
};

class StartupValidator {
public:
    explicit StartupValidator(ProdConfig cfg);
    StartupValidationReport validate(const StartupValidationOptions& options = {}) const;
};
```

Live mode calls this validator before constructing `TradingSystem`. It checks Upstox token validity, REST reachability, WebSocket tick delivery, instrument-master freshness, risk limits, kill-switch dry run, margin, broker positions, PnL reconciliation evidence, log writability, disk space, NTP synchronization, and CPU pinning.

## Upstox Auth

Header: `connectivity/upstox/UpstoxAuth.hpp`

```cpp
UpstoxCredentials credentials_from_environment();
std::string authorization_url(const std::string& state) const;
UpstoxToken exchange_auth_code(const std::string& code);
bool ensure_valid_token(UpstoxToken& out, std::string& error);
```

Credentials come from environment or local `.env`: `UPSTOX_API_KEY`, `UPSTOX_SECRET_KEY`, and `UPSTOX_REDIRECT_URI`. Tokens are encrypted locally with AES-256-GCM using a key derived from the API secret.

## Upstox Instrument Master

Header: `data/reference_data/UpstoxInstrumentMaster.hpp`

```cpp
bool load_or_download(const std::filesystem::path& directory);
const UpstoxInstrumentInfo* find(const std::string& instrument_key) const;
bool validate_quantity(const std::string& instrument_key, Quantity qty) const;
PriceTicks round_price_to_tick(const std::string& instrument_key, PriceTicks price) const;
```

The master downloads NSE, BSE, and NFO CSVs from Upstox assets, caches them locally, and provides tick-size and lot-size rules to the gateway.

## Logging

Header: `infrastructure/logging/async_json_logger.h`

`AsyncJsonLogger` exposes hot-path log submission:

```cpp
bool log_fast(std::string component,
              std::string level,
              std::string message,
              std::string metadata_json);
```

The logger drains preallocated SPSC events on background threads and writes structured JSON streams for system, trades, risk, errors, latency, and PnL. Rotation compresses large files with gzip.

## Metrics

Header: `infrastructure/metrics/metrics.h`

```cpp
struct Metrics {
    uint64_t feed_to_signal_us;
    uint64_t risk_us;
    uint64_t oms_us;
    uint64_t paper_fill_us;
    uint64_t end_to_end_us;
    uint64_t messages;
    uint64_t orders;
    uint64_t fills;
    uint64_t cancels;
    uint64_t amends;
    uint64_t dropped_messages;
    uint64_t reconnects;
    uint64_t book_gaps;
    uint64_t stale_feed_events;
    uint64_t malformed_messages;
    uint64_t heartbeats;
    uint64_t kill_switches;
    uint64_t soft_limit_warnings;
    std::array<uint64_t, 32> rejects_by_reason;
};
```

`Metrics::write_csv(path)` writes the CSV snapshot.

## Prometheus And Health

Header: `infrastructure/metrics/prometheus_server.h`

Enabled by `--health-port <port>` or `VOID_SYSTEMS_HEALTH_PORT`.

Endpoints:

- `GET /healthz`: liveness.
- `GET /readyz`: readiness.
- `GET /metrics`: Prometheus text exposition.

Exported metrics include:

- `void_systems_messages_total`
- `void_systems_orders_total`
- `void_systems_fills_total`
- `void_systems_cancels_total`
- `void_systems_amends_total`
- `void_systems_rejects_total{reason=...}`
- `void_systems_position_qty{symbol=...}`
- `void_systems_realized_pnl_paise`
- `void_systems_unrealized_pnl_paise`
- `void_systems_daily_pnl_paise`
- `void_systems_weekly_pnl_paise`
- `void_systems_monthly_pnl_paise`
- `void_systems_max_drawdown_paise`
- `void_systems_gross_exposure_paise`
- `void_systems_risk_locked`
- `void_systems_latency_us_bucket{stage=...}`

## Engine

Header: `core/engine/trading_system.h`

Public runtime entrypoints:

```cpp
Metrics run_mock_session();
Metrics run_messages(const std::vector<NormalizedMessage>& messages);
Metrics run_stream(IMarketDataSource& source);
Metrics run_callback_stream(const std::function<size_t(const MarketDataSink&)>& runner);
```

All four paths use the same event loop, book store, strategy, risk gate, gateway, OMS, PnL, logging, and metrics publication path.

## Upstox Paper Validation

Header: `simulation/paper_trading/upstox_paper_validation.h`

```cpp
struct UpstoxPaperSessionResult {
    std::string session_id;
    uint64_t duration_seconds;
    bool crashed;
    bool reconnect_test_passed;
    bool token_refresh_test_passed;
    bool risk_tests_passed;
    bool pnl_reconciled;
    uint64_t kill_switch_us;
    Metrics metrics;
};

UpstoxPaperValidationReport validate_upstox_paper_sessions(
    const std::vector<UpstoxPaperSessionResult>& sessions,
    const UpstoxPaperValidationConfig& cfg);
```

The CLI gate `--validate-upstox-paper-manifest <path>` loads JSONL session evidence and exits non-zero if the five-session Upstox paper criteria are not satisfied.
