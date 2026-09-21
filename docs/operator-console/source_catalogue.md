# Operator Console v1 Source Catalogue

The Phase 1 console is read-only. The C++ trading core remains authoritative;
the gateway renames fields, attaches units, and records freshness but does not
recompute trading state.

## Envelope

| Field | Source | Meaning |
|---|---|---|
| `schema_version` | Gateway | Contract version, currently `v1` |
| `source` | Gateway | Adapter and upstream identity |
| `as_of` | `/internal/health.last_tick_timestamp` | UTC time of the latest engine market-data tick |
| `received_at` | Gateway clock | UTC time at which the poll completed |
| `stale_after_ms` | `/internal/health.feed_staleness_timeout_ms` | Engine-configured staleness threshold |
| `stale` | `/internal/health.feed_stale` | Authoritative feed-stale state; also true when health is unavailable |

## Session and market

| Console field | Engine source | Unit / limitation |
|---|---|---|
| `session.mode` | `/internal/health.mode` | Upper-cased display value |
| `session.engine_state` | Health availability, `risk_locked`, `paused` | Derived status label only |
| `session.promotion_state` | `/internal/health.promotion_state` | Unchanged string |
| `session.feed_state` | `/internal/health.feed_stale` | `HEALTHY`, `STALE`, or `UNAVAILABLE` |
| `session.last_tick_ns` | `/internal/health.last_tick_timestamp` | Unix wall-clock nanoseconds |
| `session.tick_count_per_minute` | `/internal/health.tick_count_per_minute` | Rolling engine count |
| `market[].bid_price_rupees` | `/internal/health.instruments.*.bid` | Rupees |
| `market[].ask_price_rupees` | `/internal/health.instruments.*.ask` | Rupees |
| `market[].mid_price_rupees` | `/internal/health.instruments.*.mid` | Rupees |
| `market[].last_price_rupees` | `/internal/health.instruments.*.last_price` | Rupees |
| `market[].sequence` | `/internal/health.instruments.*.seq` | Instrument sequence |
| `market[].volume` | Not exposed | Always `null`; the GUI must show unavailable |

The v1 API is L1 only. It does not expose depth, order-book deltas, OHLC, VWAP,
time-and-sales, micro-price, trade direction, or per-instrument timestamps.

## Positions and P&L

| Console field | Engine source | Unit / limitation |
|---|---|---|
| `positions[].quantity` | `/internal/positions.positions.*.qty` | Signed units |
| `positions[].mark_price_rupees` | `/internal/positions.positions.*.mark_price` | Rupees |
| `positions[].market_value_paise` | `/internal/positions.positions.*.value_paise` | Absolute value in paise |
| `positions[].unrealized_pnl_paise` | Not exposed per symbol | Always `null` |
| `pnl.realized_pnl_paise` | `/internal/pnl.realized_pnl_paise` | Paise |
| `pnl.unrealized_pnl_paise` | `/internal/pnl.unrealized_pnl_paise` | Paise |
| `pnl.total_pnl_paise` | `/internal/pnl.total_pnl_paise` | Paise |
| `pnl.max_drawdown_paise` | `/internal/pnl.max_drawdown_paise` | Paise |
| `pnl.gross_exposure_paise` | `/internal/pnl.gross_exposure_paise` | Paise |

## Risk and orders

| Console field | Engine source | Unit / limitation |
|---|---|---|
| `risk.state` | Risk lock and feed-stale state | Display classification only |
| `risk.kill_reason` | `/internal/risk_metrics.kill_reason` | Authoritative reason string |
| `risk.daily_loss_limit_paise` | `/internal/risk_metrics.daily_loss_limit_paise` | Paise |
| Fill/reject/cancel ratios | `/internal/risk_metrics` | Engine-computed ratios |
| `orders[]` | `/internal/orders.orders` | Open orders only |
| Order price | `/internal/orders.orders[].price_paise` | Paise |
| Average fill and reject reason | Not exposed | Always `null` |

Completed orders, execution history, acknowledgement timestamps, strategy IDs,
fees, slippage, and exchange latency are unsupported in v1.

## Latency

`/internal/latency` supplies the engine's stage histograms. Values named
`*_us` are microseconds. The gateway and browser add their own receive/cache
timestamps but never reinterpret exchange timestamps as monotonic latency.

## Safety boundary

The browser connects only to the gateway on `127.0.0.1:18082`. The gateway
polls the engine on `127.0.0.1:18081`, serves cached GET responses, and rejects
all mutation methods. `INTERNAL_API_SECRET` remains server-side and is never
included in a frontend bundle or response.
