# MFT Readiness — Working Progress

**Last updated:** 2026-09-11 (MFT-064 done — journal replay and broker position/open-order reconciliation now fail startup on mismatch; focused MFT-064 test, full build, and latency regression pass; normal suite still stops at the pre-existing InternalAPIServer startup assertion; 75 items Done)
**Source of truth:** `MASTER_PLAN.md` + `BACKLOG.csv`. This file is working state only.
**How to use this file:** see `SESSION_PROMPT.md`.

## Completed Task — MFT-064

MFT-064 is `Done` (2026-09-11) — startup state reconciliation refusing to
start on mismatch. Authorization was recorded before the protected edits in
`docs/mft_readiness/core_edit_authorizations/mft-064.md`, approved by Deepak
Chauhan, Founder.

Startup now replays the MFT-063 journal into canonical positions and open
orders, fetches checked read-only broker snapshots for positions and open
orders, and fails closed on missing/malformed evidence, identity drift, count
drift, quantity drift, or position drift. An empty journal is accepted only
when broker state is also empty; the existing open-position policy remains an
additional gate.

Validation: `VOID_SYSTEMS_TEST_ONLY=mft064 ./build/prod_core_tests` passed using
a temporary selector that was removed after the focused run; `cmake --build
build -j2` and `./build/latency_regression` passed. The normal `prod_core_tests`
binary still stops earlier at the pre-existing
`test_internal_api_server_requires_secret_on_post` assertion.
Design: `docs/mft_readiness/design/mft-064-startup-reconciliation.md`.
Evidence: `docs/mft_readiness/evidence/mft-064-2026-09-11.md`.

## Completed Task — MFT-063

MFT-063 is `Done` (2026-09-11) — order and fill write-ahead journal.
Authorization was recorded before the protected OMS/P&L and startup wiring edits
in `docs/mft_readiness/core_edit_authorizations/mft-063.md`, approved by Deepak
Chauhan, Founder.

`WriteAheadJournal` writes schema-versioned JSONL records through one shared
append-only writer and calls `fsync` before OMS or P&L state is committed. OMS
covers submit, ack, reject, amend, cancel request, cancellation, expiry, and
fill; P&L records the fill inputs before changing positions, fees, rollups, or
drawdown. Journal-open failure pauses a session fail-closed.

Validation: `VOID_SYSTEMS_TEST_ONLY=mft063 ./build/prod_core_tests` passed using
a temporary selector that was removed after the focused run; `cmake --build
build -j2` passed. The normal `prod_core_tests` binary still stops earlier at
the pre-existing `test_internal_api_server_requires_secret_on_post` assertion.
Journal format: `docs/mft_readiness/design/mft-063-order-fill-journal.md`.
Evidence: `docs/mft_readiness/evidence/mft-063-2026-09-11.md`.

## Completed Task — MFT-011

MFT-011 is `Done` (2026-09-11) — per-segment India session hours.
Authorization was recorded before the protected session-manager edit in
`docs/mft_readiness/core_edit_authorizations/mft-011.md`, approved by Deepak
Chauhan, Founder.

`SessionManager` now distinguishes Cash from Futures/Options and applies the
NSE F&O extension from 2026-08-03: `Normal` through 15:39, `Closing` at
15:40, `PostClose` at 15:50, and feed shutdown at 15:55. Flatten and
square-off windows move with that close. Cash retains the prior cutoffs.

Validation: focused MFT-011 boundary test passed; `cmake --build build -j2`
passed; `latency_regression` passed on rerun; authorization guard and diff
check passed. The normal `prod_core_tests` binary still stops earlier at the
pre-existing `test_internal_api_server_requires_secret_on_post` assertion.
Evidence: `docs/mft_readiness/evidence/mft-011-2026-09-11.md`.

## Completed Task — MFT-040

MFT-040 is `Done` (2026-09-11) — overnight position guard.
Authorization was recorded before the protected core/risk edits in
`docs/mft_readiness/core_edit_authorizations/mft-040.md`, approved by Deepak
Chauhan, Founder.

`TradingSystem` now checks for residual positions outside the enforced normal
session after square-off, latches a CRITICAL overnight-position guard, and
retries cancel/flatten handling. `RiskGate` rejects new exposure with
`OVERNIGHT_POSITION_GUARD` while preserving reduce-only flattening. Operators
must explicitly acknowledge via `POST /internal/overnight/acknowledge`;
guard state and reason are visible in health JSON, risk metrics, Prometheus,
and the event stream. The guard remains latched until acknowledgement even if
a later flatten attempt removes the position.

Validation: focused MFT-040 test passed; `cmake --build build -j2` passed;
`latency_regression` passed; authorization guard and diff check passed. The
normal `prod_core_tests` binary still stops earlier at the pre-existing
`test_internal_api_server_requires_secret_on_post` assertion.
Evidence: `docs/mft_readiness/evidence/mft-040-2026-09-11.md`.

## Completed Task — MFT-015

MFT-015 is `Done` (2026-09-11) — replay-fidelity test. The committed
`data/market_data/prod_replay.jsonl` fixture now carries explicit recorded
timestamps, and `data/market_data/prod_replay.expected.json` pins the final
book and deterministic operational counters.

`test_replay_fidelity_fixture` runs the same JSONL twice through
`JsonlReplayMarketDataSource`, compares the independent runs, and compares
both against the expected projection. It uses the public health JSON for the
book assertion; no core accessor was added or changed. Runtime latency totals
and histograms are intentionally excluded because they measure the host's
replay speed rather than replayed market-data state.

Validation: `cmake --build build --target prod_core_tests -j2` passed;
`VOID_SYSTEMS_TEST_ONLY=MFT-015 ./build/prod_core_tests` passed using a
temporary local selector that was removed after the focused run. The full
binary currently stops earlier at the existing
`test_internal_api_server_requires_secret_on_post` startup assertion.
Evidence: `docs/mft_readiness/evidence/mft-015-2026-09-11.md`.

## Completed Task — MFT-006

MFT-006 is `Done` (2026-09-11) — replace inert sequence/checksum controls.
Authorization was recorded before protected-code edits in
`docs/mft_readiness/core_edit_authorizations/mft-006.md`, approved by Deepak
Chauhan, Founder.

`UpstoxFeedHandler` now documents its handler-local delivery sequence and
local checksum fingerprint. Normalized messages preserve source timestamps
separately from local capture timestamps and mark whether `currentTs` or
`ltt` supplied them. `Metrics` and all three metric renderers expose
cumulative source-time between ticks, `currentTs` observations, and
`currentTs` regressions. `book_gaps` is explicitly documented and retained as
an internal book-state consistency counter only.

Validation: focused MFT-006 parser/quality tests passed; `cmake --build build
-j2` passed; `latency_regression` passed; the authorization guard passed. The
normal `prod_core_tests` binary still stops earlier at the pre-existing
`test_internal_api_server_requires_secret_on_post` startup assertion.
Evidence: `docs/mft_readiness/evidence/mft-006-2026-09-11.md`.

## Completed Task — MFT-007

MFT-007 is `Done` (2026-09-11) — in-engine feed staleness watchdog.
Authorization was recorded before protected-code edits in
`docs/mft_readiness/core_edit_authorizations/mft-007.md`, approved by Deepak
Chauhan, Founder.

`TradingSystem` now measures the wall-clock age of the last accepted book
tick, using a configurable `feed_staleness_timeout_ms` with a 15-second
default. Once stale, it pauses new trading, cancels outstanding orders, and
logs `feed_staleness_pause`. The pause is never cleared by a later tick; only
the explicit operator resume control may clear it. The check runs during idle
source polling and on live-feed heartbeat/disconnect messages.

Health JSON and the engine Prometheus renderer expose `feed_stale` and the
configured threshold. The focused test covers config parsing/hot reload,
stalled-feed activation, the log event, health/Prometheus state, and the
no-auto-resume property.

Validation: focused MFT-007 test passed; `cmake --build build -j2` passed;
`latency_regression` passed; authorization guard passed. The normal
`prod_core_tests` binary still stops earlier at the pre-existing
`test_internal_api_server_requires_secret_on_post` startup assertion.
Evidence: `docs/mft_readiness/evidence/mft-007-2026-09-11.md`.

## Completed Task — MFT-008

MFT-008 is `Done` (2026-09-11) — surface silently dropped non-full-depth
feeds. Authorization was recorded before protected-code edits in
`docs/mft_readiness/core_edit_authorizations/mft-008.md`, approved by Deepak
Chauhan, Founder.

`UpstoxFeedHandler` now emits an explicit `FeedDrop` control event when a
decoded tick has fewer than the required five levels. The event carries the
instrument, observed depth, and required depth, but never enters the order
book. `TradingSystem` increments `shallow_depth_drops`, logs
`feed_tick_dropped_shallow_depth` at WARN, and exposes the counter in health
JSON, CSV, the engine Prometheus renderer, and the standalone Prometheus
renderer. The market-data recorder persists the control event as `feed_drop`.

Validation: focused MFT-008 test passed; focused MFT-015 replay test passed;
`cmake --build build -j2` passed; `latency_regression` passed; authorization
guard passed. The normal `prod_core_tests` binary still stops earlier at the
pre-existing `test_internal_api_server_requires_secret_on_post` startup
assertion.
Evidence: `docs/mft_readiness/evidence/mft-008-2026-09-11.md`.

## Completed Task — MFT-009

MFT-009 is `Done` (2026-09-11) — support one-level books for index
instruments. Authorization was recorded before protected-code edits in
`docs/mft_readiness/core_edit_authorizations/mft-009.md`, approved by Deepak
Chauhan, Founder.

Index instruments are now classified only by the explicit `NSE_INDEX|` or
`BSE_INDEX|` namespace. `L2OrderBook` accepts a depth-1 snapshot only for
those symbols; all other symbols still require five valid levels. The live
Upstox protobuf normalizer carries the accepted depth, and the JSONL replay
parser permits one-level arrays only for index symbols.

The committed `data/market_data/index_replay.jsonl` fixture proves the full
index path through replay and `FixedL2BookStore`, while the test also proves a
one-level futures book is rejected.

Validation: focused MFT-009, MFT-008 regression, and MFT-015 replay tests
passed; `cmake --build build -j2` passed; `latency_regression` passed;
authorization guard passed. The normal `prod_core_tests` binary still stops
earlier at the pre-existing `test_internal_api_server_requires_secret_on_post`
startup assertion.
Evidence: `docs/mft_readiness/evidence/mft-009-2026-09-11.md`.

## Completed Task — MFT-047

MFT-047 is `Done` (2026-09-09). `PaperExecutionGateway::maybe_fill()` now
charges the canonical equity-intraday cost stack: brokerage once per order
including GST, plus STT, exchange, SEBI, stamp duty, and statutory GST per
fill. `TradingSystem` passes configured brokerage to the gateway and no
longer wires `PositionPnL` brokerage separately, preventing double charging.

Validation: the RED test failed before implementation; the GREEN test and
full C++ build passed. Verified with `prod_core_tests`, `latency_regression`,
`test_fair_value_calc`, `test_regime_filter`, `test_slippage_model`, and
`test_india_transaction_costs`. Evidence:
`docs/mft_readiness/evidence/mft-047-2026-09-09.md`. Authorization:
`docs/mft_readiness/core_edit_authorizations/mft-047.md`.

## Completed Task — MFT-056

MFT-056 is `Done` (2026-09-09). Added
`test_paper_gateway_fee_model_matches_backtest_cost_model` to
`prod_core_tests`, comparing paper P&L with `BacktestCostModel` and asserting
the canonical `3.99652` bps equity-intraday reference floor. The test caught a
real double-counted brokerage-GST defect in MFT-047; the paper path now
excludes brokerage and its GST from the per-fill statutory component.

Validation: full C++ build and `prod_core_tests`, `latency_regression`,
`test_fair_value_calc`, `test_regime_filter`, `test_slippage_model`, and
`test_india_transaction_costs` all passed. Evidence:
`docs/mft_readiness/evidence/mft-056-2026-09-09.md`.

## Current Phase

**Phase 0 — Governance and freeze** (documentation only, no code)
→ overlapping with **Phase 1 Track A** (instrument data, no `core/` edit required)

Phase 0 exit criteria: MFT-092, MFT-016, MFT-022, MFT-046, MFT-099 recorded.
**MFT-092, MFT-016, MFT-022, and MFT-046 are now `Done`** — four of the five
exit-criteria items. MFT-092 built the authorization-record mechanism
(`docs/mft_readiness/core_edit_authorizations/`, CI-enforced); MFT-016
froze new hypothesis families at 14 by named Head of Trading approval;
MFT-022 (2026-09-10) recorded the written control that no name may be
added to `strategy_factory.h` without an approved promotion evidence pack
and added `test_factory_constructs_only_observe_only_and_paper_smoke`
enforcing the two-constructible-types boundary in `prod_core_tests`.
**MFT-046 (2026-09-10) is now `Done`**: written policy document at
`docs/mft_readiness/risk_limit_change_control_policy.md`; runbook section
`§ Risk Limit Change-Control` added; CLAUDE.md Working Rules bullet added.
Only **MFT-099** (Phase-gate approval records) remains — it depends on
MFT-098 and requires a Head of Trading decision.

---

## Current Task

**MFT-075 is `Done` (2026-09-10) — Fix tick_count_per_minute semantics [CORE-AUTH]. Engineering; `core/engine/trading_system.h`, `ops/monitoring/live_dashboard.py`, `ops/monitoring/prometheus_exporter.py`, `tests/unit/prod_core_tests.cpp`.**

DoD:
> *"A real rolling one-minute rate, or renamed to what it is; dashboards updated"*

Context:
`TradingSystem::render_health_json()` previously output cumulative lifetime `m.messages` under `"tick_count_per_minute"`. This caused dashboard `TICKS/MIN` panels to show cumulative totals and prevented `live_dashboard.py` and `prometheus_exporter.py` from detecting stalled or disconnected feeds.

Changes:
1. `docs/mft_readiness/core_edit_authorizations/mft-075.md`: Core-edit authorization filed and approved by Deepak Chauhan, Founder.
2. `core/engine/trading_system.h`:
   - Added `RollingRateTracker`: zero-allocation, thread-safe circular ring-buffer of 60 1-second atomic buckets.
   - `TradingSystem::process_message`: records incoming ticks in `rolling_rate_tracker_`.
   - `TradingSystem::render_health_json`: outputs true trailing 60-second rate under `"tick_count_per_minute"`.
   - Removed duplicate fictitious `,\"tick_count_per_minute\":" << m.messages` from per-instrument entries.
3. Dashboards & Monitors:
   - `ops/monitoring/live_dashboard.py` and `ops/monitoring/prometheus_exporter.py` now accurately reflect true rolling tick rates and detect feed stalls (dropping to 0).
4. Tests:
   - `tests/unit/prod_core_tests.cpp`: Added `test_trading_system_tick_count_per_minute_rolling_rate()` validating zero-start, 60s aging roll-off, system-level health integration, and absence of per-instrument fictitious fields.

Validation: `prod_core_tests passed`, `latency_regression passed`, 930 Python unit tests passed, `git diff --check` clean.
Evidence: `docs/mft_readiness/evidence/mft-075-2026-09-10.md`.

---

## Previous Task — MFT-074

**MFT-074 is `Done` (2026-09-10) — Remove or compute the hardcoded health fields [CORE-AUTH]. Engineering; `core/engine/trading_system.h`, `agents/layer2_connectivity/feed_health_agent.py`, `agents/layer2_connectivity/order_gateway_monitor_agent.py`, `agents/layer6_strategy/basis_arb_monitor_agent.py`, `ops/monitoring/prometheus_metrics.py`, `tests/unit/prod_core_tests.cpp`, `tests/unit/test_feed_health_agent.py`.**

DoD:
> *"expected_minimum_tick_count and order_ack_delay_ms computed or removed; consumers updated; test asserts no literal placeholders remain"*

Context:
`expected_minimum_tick_count: 1` and `order_ack_delay_ms: 0` were hardcoded literal placeholders in `TradingSystem::render_health_json()`. As noted in the DoD: "Both are literals that agents and dashboards consume. A missing field is safer than a fictitious one."

Changes:
1. `docs/mft_readiness/core_edit_authorizations/mft-074.md`: Core-edit authorization filed and approved by Deepak Chauhan, Founder.
2. `core/engine/trading_system.h`:
   - Removed `"expected_minimum_tick_count": 1` and `"order_ack_delay_ms": 0` literals from `render_health_json()`.
   - Made `std::string render_health_json() const` a public method on `TradingSystem` for testability and observability.
3. Downstream consumers updated:
   - `agents/layer2_connectivity/feed_health_agent.py`: Only checks `expected_minimum_tick_count` if explicitly present or set via `EXPECTED_MINIMUM_TICK_COUNT`; falls back to tick staleness check.
   - `agents/layer2_connectivity/order_gateway_monitor_agent.py`: Uses honest gateway latency (`latency.gateway.p99_us`) instead of relying on `order_ack_delay_ms`.
   - `agents/layer6_strategy/basis_arb_monitor_agent.py`: Prefers measured gateway latency from `health.latency.gateway.avg_us`.
   - `ops/monitoring/prometheus_metrics.py`: Derives `order_ack_ms_p99` from measured `latency.gateway.p99_us` or `avg_us`.
4. Tests added:
   - `tests/unit/prod_core_tests.cpp`: `test_trading_system_health_json_has_no_fictitious_placeholders()` verifying absence of both literals and valid schema.
   - `tests/unit/test_feed_health_agent.py`: Unit tests asserting graceful handling of absent `expected_minimum_tick_count` and honoring configured env var.

Validation: `prod_core_tests passed`, `latency_regression passed`, 930 Python unit tests passed (including `test_feed_health_agent.py` and `test_check_core_edit_authorization.py`), `git diff --check` clean.
Evidence: `docs/mft_readiness/evidence/mft-074-2026-09-10.md`.

---

## Previous Task — MFT-106

**MFT-106 is `Done` (2026-09-10) — Redact raw third-party response bodies from Upstox auth error messages [CORE-AUTH]. Engineering; `connectivity/upstox/UpstoxAuth.hpp`, `connectivity/upstox/UpstoxAuth.cpp`, `connectivity/feeds/UpstoxFeedHandler.cpp`, `tests/unit/prod_core_tests.cpp`.**

DoD:
> *"The three identified call sites extract a specific, bounded error field (matching the pattern already used safely in data/research/expired_instruments.py) instead of embedding the entire raw response body into a thrown exception or log line; prod_core_tests case added"*

Context:
During MFT-088's secret-handling review, three call sites were found to embed full raw HTTP response bodies into exceptions and error strings. In failure scenarios (invalid auth code, expired token, gateway errors, or HTML error pages), raw bodies could reach logs or stderr. `extract_bounded_error_detail()` extracts structured error fields, redacts any sensitive payload fields, and bounds unparseable/HTML bodies to <= 120 characters.

Changes:
1. `docs/mft_readiness/core_edit_authorizations/mft-106.md`: Core-edit authorization filed and approved by Deepak Chauhan, Founder.
2. `connectivity/upstox/UpstoxAuth.hpp`: Added declaration `static std::string extract_bounded_error_detail(const std::string& body, size_t max_fallback_chars = 120);`.
3. `connectivity/upstox/UpstoxAuth.cpp`:
   - Implemented `extract_bounded_error_detail()`: parses JSON and extracts `errors[0].message`/`errorCode`, OAuth `error`/`error_description`, or `message`. Unparseable/HTML text is whitespace-sanitized and bounded to `max_fallback_chars`.
   - Updated `exchange_auth_code()` to format errors using `extract_bounded_error_detail`.
   - Updated `refresh_access_token()` to format errors using `extract_bounded_error_detail`.
4. `connectivity/feeds/UpstoxFeedHandler.cpp`: Updated `authorize_redirect_url()` to format errors using `UpstoxAuth::extract_bounded_error_detail`.
5. `tests/unit/prod_core_tests.cpp`: Added `test_upstox_auth_extract_bounded_error_detail()` covering 7 scenarios (Upstox error format, OAuth error format, simple message, sensitive field redaction, HTML truncation, empty response).

Validation: `prod_core_tests passed`, `latency_regression passed`, `test_check_core_edit_authorization.py passed`, `git diff --check` clean.
Evidence: `docs/mft_readiness/evidence/mft-106-2026-09-10.md`.

---

## Previous Task — MFT-118

**MFT-118 is `Done` (2026-09-10) — FastInternalAPIClient crashes on construction when h2 is missing; InternalAPIClient silently degrades the same way. Engineering; `agents/shared/fast_api_client.py`, `agents/shared/internal_api_client.py`, `ops/monitoring/live_dashboard.py`, `tests/unit/test_fast_api_client.py`, `tests/unit/test_internal_api_client.py`.**

DoD:
> *"Either pin `h2` in agents/requirements.txt so http2=True actually works, or remove http2=True from both agents/shared/fast_api_client.py and agents/shared/internal_api_client.py -- InternalAPIServer (core/engine/InternalAPIServer.h) only ever speaks plain HTTP/1.1 over a raw socket, no ALPN/TLS, so HTTP/2 negotiation buys nothing talking to it. Whichever is chosen: FastInternalAPIClient() must no longer raise on construction in an environment without h2, and InternalAPIClient must no longer silently fall back to urllib for the same reason; a test asserts construction succeeds and the intended transport is actually exercised."*

Context:
`FastInternalAPIClient`, `InternalAPIClient`, and `DashboardDataFetcher` passed `http2=True` to `httpx.AsyncClient`. Because the optional `h2` package was not installed or pinned in `agents/requirements.txt`, `FastInternalAPIClient()` crashed on construction with an uncaught `ImportError`, while `InternalAPIClient` and `DashboardDataFetcher` caught `Exception` and silently degraded to synchronous `urllib.request`. The underlying C++ `InternalAPIServer` is an unencrypted HTTP/1.1 server on loopback, making HTTP/2 negotiation non-functional in any case.

Changes:
1. `agents/shared/fast_api_client.py`: Removed `http2=True` from `httpx.AsyncClient` instantiation.
2. `agents/shared/internal_api_client.py`: Removed `http2=True` from `httpx.AsyncClient` instantiation.
3. `ops/monitoring/live_dashboard.py`: Removed `http2=True` from `DashboardDataFetcher.__init__`.
4. `tests/unit/test_fast_api_client.py`: Updated docstring and added `test_fast_internal_api_client_real_construction_succeeds` verifying un-mocked construction of real `httpx.AsyncClient` and clean `close()`.
5. `tests/unit/test_internal_api_client.py`: Removed `pytest.skip` bypass and added `assert client._client is not None` in `test_post_sends_the_secret_header_via_httpx`, exercising wire-level HTTP POST against real local capture server.

Validation: 10/10 focused tests passed; full test suite 927 passed, 1 pre-existing failure (`test_auth_token_agent.py`), 0 skipped; `git diff --check` clean.
Evidence: `docs/mft_readiness/evidence/mft-118-2026-09-10.md`.

---

## Previous Task — MFT-010

DoD:
> *"Calendar derived at runtime from bhavcopy dates; exposed to SessionManager via a config artifact; unit test over a known holiday"*

Context:
`SessionManager` (both C++ and Python) previously only enforced time-of-day cutoffs and was completely unaware of exchange holidays. A hardcoded holiday list would go stale, so the implementation derives the calendar at runtime from the `.none` holiday markers that `bhavcopy_backfill.py` already creates when NSE returns a 404 for a given weekday. 2,783 stored trading sessions from 2015-06-01 to 2026-09-04 produce 157 confirmed market holidays.

Changes:
1. `docs/mft_readiness/core_edit_authorizations/mft-010.md`: Core-edit authorization filed and approved by Deepak Chauhan, Founder.
2. `data/research/bhavcopy_backfill.py`:
   - Added `DEFAULT_CALENDAR_OUT = Path("data/universe/nse_holidays.json")`.
   - Added `holiday_markers(root)`: scans `.none` marker files from the bhavcopy archive.
   - Added `derive_holiday_calendar(root, *, start, end)`: computes holidays as weekdays with no bhavcopy in the audited range.
   - Added `save_holiday_calendar(calendar, path)`: atomic JSON write via `.json.tmp`.
   - Added `--calendar-out` and `--export-calendar` CLI options.
3. `data/universe/nse_holidays.json`: Generated artifact — 157 holidays over the 2015-06-01 → 2026-09-04 archive range.
4. `infrastructure/config/config.h`:
   - Added `session_date_override` field (empty = use real IST date; non-empty = use for testing hermetic dates).
   - Added `holiday_calendar_path` field (default `data/universe/nse_holidays.json`).
   - Parsed both in JSON deserialization.
5. `connectivity/session/session_manager.h`:
   - Added `is_holiday`, `is_weekend` to `SessionStatus`.
   - Added Sakamoto day-of-week calculation (`day_of_week`, `is_weekend_day`).
   - Added `parse_date_ymd`, `normalize_date`, `current_ist_date`.
   - Added `holiday_cache_for_path` (lazy-loaded thread-safe in-memory cache, zero disk I/O after first load).
   - Added `is_holiday(date_str, path)` static lookup.
   - Added `status_for_date_and_seconds(date, seconds, enforce, calendar_path)` — the new combined session + holiday evaluator.
   - Updated `status_for_config()` to use `session_date_override` and evaluate holiday / weekend before time-of-day.
6. `agents/trading/session_manager.py`: `_phase()` now loads `data/universe/nse_holidays.json` and returns `"CLOSED"` on recognized holidays.
7. `tests/unit/test_bhavcopy_backfill.py`: 3 new tests covering holiday detection from markers and gaps, round-trip JSON save, and empty-archive edge case.
8. `tests/unit/test_session_manager.py`: 1 new test — Republic Day (2024-01-26, Friday, 10:30 IST) is CLOSED; ordinary Thursday (2024-01-25, 10:30 IST) is MARKET.
9. `tests/unit/prod_core_tests.cpp`:
   - `test_india_market_hours_risk_gate()`: pinned `session_date_override = "2026-09-08"` for hermetic execution.
   - Added `test_india_session_manager_holiday_calendar()`: 4 known holidays (Republic Day, Independence Day, Gandhi Jayanti, Christmas) all gate closed; Saturday and Sunday gate closed; known trading day (Jan 25) gates open; relaxed mode passes on holiday.

Validation: `prod_core_tests passed`, `latency_regression passed`, 928 Python tests (925 passed, 1 pre-existing failure in `test_auth_token_agent` unrelated to MFT-010, 1 skip, 6 warnings), `git diff --check` clean.
Evidence: `docs/mft_readiness/evidence/mft-010-2026-09-10.md`.

---

## Previous Task — MFT-030

**MFT-030 is `Done` (2026-09-10) — Order-slot reuse or exhaustion warning [CORE-AUTH]. Engineering; `core/engine/types.h`, `core/oms/order_manager.h`, `risk/pretrade/risk_gate.h`, `connectivity/gateway/execution_gateway.h`, `connectivity/gateway/UpstoxOrderGateway.cpp`, `core/engine/trading_system.h`.**

DoD:
> *"Terminal slots reclaimed, or a loud WARN at 75% plus an explicit reject reason at exhaustion; test drives the boundary"*

Context:
`OrderManager` allocates orders into a fixed pre-allocated array of `kMaxOrders = 4096` slots. Monotonic
`next_id_` indexes `orders_[next_id_ - 1]` for zero-allocation $O(1)$ lookups. Previously, order 4,097
silently returned 0, which gateways ambiguously mapped to `RejectReason::QueueOverflow`.

Changes:
1. `docs/mft_readiness/core_edit_authorizations/mft-030.md`: Core-edit authorization filed and approved by Deepak Chauhan, Founder.
2. `core/engine/types.h`: Added `RejectReason::OrderSlotsExhausted` (enum value 20) and updated `to_string()`.
3. `core/oms/order_manager.h`:
   - Added `is_exhausted()`, `slot_warning_emitted()`, `available_slots()`, `used_slots()`, `last_reject_reason()`, `set_logger()`.
   - Submitting order 3,072 (75% threshold) emits a loud `WARN` log (`event: "order_slots_warning"`) and writes to `stderr`.
   - Submitting order 4,097 (exhaustion) emits a loud `CRITICAL` log (`event: "order_slots_exhausted"`), writes to `stderr`, records `last_reject_reason_ = RejectReason::OrderSlotsExhausted`, and returns 0.
4. `risk/pretrade/risk_gate.h`: Pre-trade check returns `{RejectReason::OrderSlotsExhausted}` when `oms.is_exhausted()`.
5. `connectivity/gateway/execution_gateway.h` & `connectivity/gateway/UpstoxOrderGateway.cpp`: Map `oms.submit()` failure to `RejectReason::OrderSlotsExhausted` when exhausted.
6. `core/engine/trading_system.h`: Wires `oms_.set_logger(&logger_)` at startup.
7. `agents/research/stat_arb_paper_eod.py`: Added 18, 19, 20 to `REJECT_REASON_BY_INDEX`.
8. `docs/runbook.md`: Added **§ Order Slot Capacity & Exhaustion (MFT-030)** detailing lifecycle, warning triggers, and operational restart guidance.
9. `tests/unit/prod_core_tests.cpp`: Added boundary test `test_order_manager_slot_warning_and_exhaustion()` and updated deterministic risk matrix replay (all 20 reasons exercised).

Validation: `prod_core_tests passed`, `latency_regression passed`, Python unit tests passed, core-edit authorization verified clean, `git diff --check` clean.
Evidence: `docs/mft_readiness/evidence/mft-030-2026-09-10.md`.

---

## Previous Task — MFT-032

**MFT-032 is `Done` (2026-09-10) — Margin-check parity in the paper path. Engineering; `[CORE-AUTH]`; `connectivity/gateway/execution_gateway.h`, `docs/runbook.md`.**

DoD:
> *"Either a modelled margin check in paper, or an explicit documented statement in code and runbook that paper does not model margin and what that hides"*

Context:
Live path (`UpstoxOrderGateway::margin_check()`) queries `/v3/user/get-funds-and-margin` and rejects with
`RejectReason::GrossExposure` if available funds do not cover nominal required margin. Paper path
(`PaperExecutionGateway`) does not model broker-side accounts and enforces capital sizing exclusively
via in-memory `RiskGate` checks (`max_gross_exposure_paise`, `max_order_value_paise`). Dynamically
simulating Upstox RMS margin in paper mode without live exchange VAR/SPAN arrays would cause artificial
divergence and false confidence.

Changes:
1. `docs/mft_readiness/core_edit_authorizations/mft-032.md`: Core-edit authorization filed and approved by Deepak Chauhan, Founder.
2. `connectivity/gateway/execution_gateway.h`: Added comprehensive class documentation on `PaperExecutionGateway` and an inline note in `submit_impl()` before `risk_.check()`. Detailed the four dynamics paper hides: broker cash/collateral depletion, dynamic F&O SPAN/MIS spikes, SEBI peak-margin snapshots & broker RMS liquidations, and funds-query HTTP round-trip latency (~50-150ms).
3. `docs/runbook.md`: Added section **§ Margin Parity: Paper vs Live Execution** with architectural divergence breakdown, justification for not simulating broker margin in paper, the 4 hidden risks, and the mandatory pre-live checklist (`--pre-live-check`, verifying ₹50L capital, and peak margin buffers).

Validation: `prod_core_tests passed`, `latency_regression passed`, core-edit authorization evaluated clean, `git diff --check` clean.
Evidence: `docs/mft_readiness/evidence/mft-032-2026-09-10.md`.

---

## Previous Task — MFT-087

**MFT-087 is `Done` (2026-09-10) — Test asserting a non-loopback bind fails. Security; no `[CORE-AUTH]`.**

DoD:
> *"prod_core_tests case asserting the listener is loopback-bound"*

Without a regression test, MFT-084's `INADDR_LOOPBACK` fix could silently revert — exactly how
the socket reached its pre-MFT-084 state. This task pins the fix permanently.

Changes:
1. `tests/unit/prod_core_tests.cpp`: Added `#include <cstdio>`. Added `test_internal_api_server_is_loopback_bound()` (inserted between `test_internal_api_server_requires_secret_on_post` and `test_hot_reload_safe_fields`). Registered in `main()`.

How the test works: starts `InternalAPIServer` on ephemeral port 0, then reads `/proc/net/tcp`
to verify the kernel socket table shows `0x0100007F` (127.0.0.1 little-endian) + state `0x0A`
(TCP_LISTEN) on that port. Deterministic; independent of which network interfaces exist on the
test host.

Regression-proof check: temporarily reverted `INADDR_LOOPBACK` → `INADDR_ANY` in
`core/engine/InternalAPIServer.h`, rebuilt, confirmed the assertion aborted with the expected
message, restored `INADDR_LOOPBACK`, rebuilt, confirmed `prod_core_tests passed`.

Validation: build clean (no warnings), `prod_core_tests` passed, `latency_regression` passed,
`git diff --check` clean.
Evidence: `docs/mft_readiness/evidence/mft-087-2026-09-10.md`.

---

## Previous Task — MFT-081

**MFT-081 is `Done` (2026-09-10) — Resolve port documentation inconsistency. Operations; no `[CORE-AUTH]`.**

DoD:
> *"One port chosen; README, runbook, CLAUDE.md and ops scripts all agree"*

Root cause: `8080` appeared in README, runbook, and `InternalAPIClient` default while CLAUDE.md and other
ops scripts already said `18081`. Split originated from MFT-084, which moved the canonical port to `18081`
but left some docs and the Python client default behind.

Changes:
1. `agents/shared/internal_api_client.py` (line 13): Default fallback URL `http://127.0.0.1:8080` → `http://127.0.0.1:18081`.
2. `ops/scripts/common.sh`: Added `DEFAULT_HEALTH_PORT="18081"` constant and `health_port()` helper.
3. `ops/scripts/start.sh`, `morning_start.sh`, `morning_startup.sh`, `soak.sh`, `upstox_paper_validation.sh`: `HEALTH_PORT` default `8080` → `18081`.
4. `ops/docker/Dockerfile.trading-engine`: HEALTHCHECK and CMD port → `18081`.
5. `ops/docker/docker-compose.yaml`: `VOID_SYSTEMS_HEALTH_PORT`, command, healthcheck → `18081`.
6. `ops/monitoring/prometheus.yml`: `trading_core` scrape target → `127.0.0.1:18081`.
7. `README.md`: Quickstart examples and services list → `18081`.
8. `docs/runbook.md`: Startup, Health Checks, Connectivity Loss sections → `18081`.
9. `CLAUDE.md`: Removed stale "port split" note; states `18081` is canonical per MFT-081.
10. `tests/unit/test_internal_api_client.py`: Added `test_internal_api_client_default_port_is_18081`.

Deliberately left unchanged: historical evidence docs and BACKLOG notes referring to old port, `.env`
`UPSTOX_REDIRECT_URI` (OAuth redirect, unrelated), `live_dashboard.py`/`prometheus_exporter.py`
multi-candidate probe lists (correct behavior).

Validation: `pytest tests/unit/test_internal_api_client.py` (16 passed, 1 skipped), `prod_core_tests`
passed, `latency_regression` passed, `git diff --check` clean.
Evidence: `docs/mft_readiness/evidence/mft-081-2026-09-10.md`.

---

## Previous Task — MFT-068

**MFT-068 is `Done` (2026-09-10) — Make the heartbeat path configurable. Engineering; `[CORE-AUTH]`; `core/engine/trading_system.h`, `infrastructure/config/config.h`, `config.yaml`, `agents/layer1_infrastructure/dead_mans_switch_agent.py`.**

DoD:
> *"Path comes from config with the current value as default; test asserts the override works"*

Changes:
1. `infrastructure/config/config.h`: Added `std::filesystem::path heartbeat_path = "/tmp/trading_heartbeat";` to `ProdConfig`. Parsed in `load_config()` from JSON (`j.value("heartbeat_path", ...)`), added optional environment variable override `VOID_SYSTEMS_HEARTBEAT_PATH`, and propagated on hot-reload in `apply_hot_reload_safe_fields()`.
2. `core/engine/trading_system.h`: In `TradingSystem::write_heartbeat_if_due()`, replaced hardcoded `"/tmp/trading_heartbeat"` with `cfg_.heartbeat_path`, ensuring parent directories are created if needed, and safely skipping if empty.
3. `config.yaml`: Added explicit `"heartbeat_path": "/tmp/trading_heartbeat"` (with timestamped pre-write backup in `runtime/config_backups/`).
4. `agents/layer1_infrastructure/dead_mans_switch_agent.py`: Uses `ConfigManager` to load `heartbeat_path` from `config.yaml` with default `"/tmp/trading_heartbeat"`. Supports programmatic constructor and property setter overrides while maintaining AST control-plane declaration integrity (`TOUCHES_CONTROL_PLANE = True`).
5. `tests/unit/prod_core_tests.cpp`: Added `test_configurable_heartbeat_path()` asserting default value, JSON parsing, hot-reload safe propagation, and runtime message processing heartbeat emission to custom directory.
6. `tests/unit/test_dead_mans_switch_agent.py` (NEW): 8 automated pytest tests verifying default path, constructor override, setter override, config file override, and healthy/delayed/stale/missing transitions.

Authorization: `docs/mft_readiness/core_edit_authorizations/mft-068.md` (approved by Deepak Chauhan, Founder).
Validation: all 6 C++ binaries (`prod_core_tests`, `latency_regression`, `test_fair_value_calc`, `test_regime_filter`, `test_slippage_model`, `test_india_transaction_costs`), Python pytest suite (11 passed), and agent smoke tests (`--test`) passed.
Evidence: `docs/mft_readiness/evidence/mft-068-2026-09-10.md`.

---

## Previous Task — MFT-046

**MFT-046 is `Done` (2026-09-10) — Change-control policy for risk limits and config. Compliance; no `[CORE-AUTH]`.**

DoD:
> *"Written policy: no limit raised without named approval and a dated record; ConfigManager backups referenced as the audit source; policy linked from the runbook"*

Changes:
1. `docs/mft_readiness/risk_limit_change_control_policy.md` (NEW): Full written policy covering scope (12 RiskGate fields), tightening rule (ConfigManager write, no extra approval), loosening rule (named approval + dated record in `docs/mft_readiness/evidence/` must precede the write), audit source (`runtime/config_backups/` as timestamped trail), verification commands, and MFT-041 baseline reference.
2. `docs/runbook.md`: New section **§ Risk Limit Change-Control** inserted between § Hot Reload and § Paper Soak. Summarises both rules, links the policy document, and includes audit shell commands.
3. `CLAUDE.md`: New Working Rules bullet — *Risk limit loosenings require named approval and a dated record (2026-09-10, MFT-046)* — following the MFT-022 bullet pattern.

Evidence: `docs/mft_readiness/evidence/mft-046-2026-09-10.md`.

## Previous Task — MFT-041

**MFT-041 is `Done` (2026-09-10) — Risk-limit sizing review against the small book. Operations; S; Head of Trading; `docs/mft_readiness/evidence/mft-041-2026-09-10.md`, `config.yaml`, `CLAUDE.md`.**

Key derivations established from first principles against the target ₹5,000,000 (₹50L) book across ~135 approved legs (Move 6):
- Nominal leg stake: $S_{\text{nom}} \approx ₹37,037$.
- Operational gross exposure cap: $E_{\text{gross\_max}} = ₹2,000,000$ (40% of target capital, conservative pre-live risk boundary for ~54 full stakes).
- `max_order_value`: ₹50,000 ($1.35 \times S_{\text{nom}}$, 1.0% of target book).
- `max_single_order_qty`: 25 shares (enforces 4-slice execution per 100-share leg).
- `max_position_qty`: 100 shares ($4 \times 25$ child slices).
- `max_symbol_notional`: ₹100,000 (2.0% of target book / 5.0% of gross cap; caps high-priced names like Reliance to 40 shares).
- `daily_loss_limit`: ₹15,000 (0.30% of target book, 0.75% of gross cap; hard intraday circuit breaker).
- `max_open_orders`: 16 (accommodates 4 pairs $\times$ 2 slices/quotes within Upstox 10/s rate limit).
- `min_fill_rate`: 0.05 (5% execution quality gate).
- `price_sanity_bps`: 500 bps (5% band from mid).
- `soft_limit_ratio`: 0.80 (80% early warning threshold).
- `fo_client_position_limit_qty`: 1,800 contracts.

Audit finding under DoD:
- 11 limits reviewed; **0 proposed for loosening; 0 proposed for tightening; all 11 retained unchanged**.
- Evidence filed: `docs/mft_readiness/evidence/mft-041-2026-09-10.md`.

**MFT-038 is `Done` (2026-09-10) — Per-symbol notional cap in RiskGate. Engineering; `[CORE-AUTH]`; `risk/pretrade/risk_gate.h`, `infrastructure/config/config.h`, `config.yaml`, and `tests/unit/prod_core_tests.cpp`.**

`CLAUDE.md` and `BACKLOG.csv`:
> "A quantity cap cannot express a notional book — 100 shares is ₹63,000 in a median ₹629 name and ₹250,000 in a ₹2,500 name, so the cap binds hardest exactly where it matters least. STRICTLY A TIGHTENING with no existing limit raised."

Changes:
1. `infrastructure/config/config.h`: Added `max_symbol_notional_paise` to `ProdConfig` (default ₹10 Lakhs in C++ struct, ₹1 Lakh in `config.yaml`), parsed in `load_config()`, and copied in `apply_hot_reload_safe_fields()`.
2. `config.yaml`: Added `"max_symbol_notional": 100000.0` (₹1,00,000 per symbol cap) alongside existing limits. Strictly a tightening with no existing limit raised.
3. `risk/pretrade/risk_gate.h`: In `RiskGate::check()`, calculates projected symbol notional (`safe_notional(reference, std::llabs(projected))`) and rejects with `RejectReason::PositionLimit` if exceeding `cfg.max_symbol_notional_paise && !reducing`. Added soft warning evaluation against `soft_limit_ratio * max_symbol_notional_paise`.
4. `tests/unit/prod_core_tests.cpp`: Added `test_risk_gate_per_symbol_notional_cap()` testing Buy breach, Buy within cap, Sell short breach, Sell short within cap, position accumulation, reduce-only allowances (both long and short reductions), soft warnings, and dynamic config hot-reload.

Authorization: `docs/mft_readiness/core_edit_authorizations/mft-038.md`. Validation: all 6 C++ binaries (`prod_core_tests`, `latency_regression`, `test_fair_value_calc`, `test_regime_filter`, `test_slippage_model`, `test_india_transaction_costs`), Python pytest (12/12 passed), and Python orchestrator test passed. Evidence: `docs/mft_readiness/evidence/mft-038-2026-09-10.md`.

**MFT-028 is `Done` (2026-09-10) — Move broker I/O off the message thread. Engineering; `[CORE-AUTH]`; `connectivity/gateway/AsyncOrderGateway.hpp`, `core/engine/trading_system.h:13,90-96`, and `tests/unit/prod_core_tests.cpp`.**

`UpstoxOrderGateway::submit()` and `cancel()` previously executed blocking HTTP requests (`POST /order/place`, `DELETE /order/cancel`, `GET /v3/user/get-funds-and-margin`, `GET /v2/order/details`) inline from `process_message()`, stalling the entire feed loop across all 32 instruments during network round-trips (10–80 ms each).

Created `AsyncOrderGateway` wrapper implementing `IExecutionGateway`:
- Moves all inner gateway operations (`submit`, `cancel`, `amend`) to a dedicated worker thread using lock-free `SpscQueue` structures (`submit_queue_[128]`, `cancel_queue_[128]`, `amend_queue_[128]`, `report_queue_[1024]`).
- `submit()` returns monotonic local IDs immediately (< 20 µs) and rejects with `QueueOverflow` non-blocking if the queue is full.
- `cancel()` and `amend()` push to queues non-blocking.
- `poll_report()` drains the async report queue non-blocking.
- `cancel_all()` uses a sentinel with bounded spin-wait (≤10 ms) for worker synchronization to preserve emergency stop semantics.
- Reconstructs valid 5-depth book proxy in the worker loop before delegating to inner gateway.
- `TradingSystem` wires `AsyncOrderGateway` wrapping `UpstoxOrderGateway` for live mode while keeping `PaperExecutionGateway` unwrapped.

Three new unit tests in `tests/unit/prod_core_tests.cpp`:
- `test_async_gateway_submit_does_not_block_message_thread`: 3 submits complete in < 20 ms under 50 ms mock HTTP latency; all 3 `Accepted` reports arrive via `poll_report()`.
- `test_async_gateway_queue_overflow_returns_reject`: queue fills to 128, 129th rejects with `QueueOverflow` in < 5 ms non-blocking.
- `test_async_gateway_submit_then_cancel_ordering`: submit then cancel asserts `Accepted` report strictly precedes `Cancelled` in `poll_report()`.

Authorization: `docs/mft_readiness/core_edit_authorizations/mft-028.md`. Validation: all 6 C++ binaries (`prod_core_tests`, `latency_regression`, `test_fair_value_calc`, `test_regime_filter`, `test_slippage_model`, `test_india_transaction_costs`) and Python orchestrator test passed. Evidence: `docs/mft_readiness/evidence/mft-028-2026-09-10.md`.

---

## Previous Task — MFT-034

**MFT-034 is `Done` (2026-09-10) — Cancel-path state-divergence handling. Engineering; `[CORE-AUTH]`; `connectivity/gateway/UpstoxOrderGateway.cpp` and `tests/unit/prod_core_tests.cpp` only.**

`UpstoxOrderGateway::cancel(id)` previously assumed the order remained live on both error paths:
1. **Broker-ok / local-fail**: DELETE returned 200 OK, but `oms_.cancel()` failed (order was already in a terminal state). The engine believed the order was still live, creating a phantom live order.
2. **Ambiguous DELETE failure**: DELETE returned a network error or 5xx. The engine again assumed the order remained live rather than querying the broker.

Both paths now call `poll_order_status(id)` to query broker ground truth (`/v2/order/details`) and reconcile from that rather than assuming. Added idempotency guard in `apply_order_details` (`was_already_cancelled` flag) to prevent duplicate `Cancelled` reports on re-polling.

Two new tests added to `tests/unit/prod_core_tests.cpp`:
- `test_upstox_gateway_cancel_divergence_broker_ok_local_fail()`: DELETE 200 OK + OMS in terminal state → divergence detected, `/v2/order/details` queried.
- `test_upstox_gateway_cancel_divergence_ambiguous_del_reconciles_from_broker()`: DELETE 500 → poll_order_status queried, order reconciled to `Cancelled` in OMS, `Cancelled` report emitted.

Authorization: `docs/mft_readiness/core_edit_authorizations/mft-034.md`. Validation: `prod_core_tests` + `latency_regression` + `test_fair_value_calc` + `test_regime_filter` + `test_slippage_model` + `test_india_transaction_costs` all passed. Full evidence: `docs/mft_readiness/evidence/mft-034-2026-09-10.md`.

---

## Previous Task — MFT-044

**MFT-044 is `Done` (2026-09-10) — min_fill_rate interaction with passive strategies. Engineering; not `[CORE-AUTH]`; `risk/pretrade/risk_gate.h:94-98`, `docs/runbook.md`, and `tests/unit/prod_core_tests.cpp` only.**


**MFT-045 is `Done` (2026-09-10) — Risk-matrix evidence: exercise every RejectReason. Validation; not `[CORE-AUTH]`; `tests/unit/prod_core_tests.cpp` and `ops/scripts/upstox_paper_validation.sh:145` only.**

`ops/scripts/upstox_paper_validation.sh` line 145 previously hardcoded `"risk_tests_passed":true` into the session validation manifest. Added `test_risk_matrix_deterministic_replay_exercises_every_reject_reason()` to `tests/unit/prod_core_tests.cpp` to exercise all 19 non-`None` `RejectReason` values deterministically, verify count >= 1 for each, and emit `runtime/risk_matrix_report.json` with `"all_reasons_exercised": true` and `"status": "passed"`.

Extended `test_upstox_paper_validation_report()` to assert `validate_upstox_paper_sessions()` fails when `risk_tests_passed = false`. Updated `ops/scripts/upstox_paper_validation.sh` to populate `risk_tests_passed` from `./build/prod_core_tests` pass and the generated JSON report rather than hardcoding it. Added RAII `EnvGuard` to `test_upstox_auth_encrypted_token_vault()` for developer `.env` isolation.

Validation: `./build/prod_core_tests` passed; `runtime/risk_matrix_report.json` verified with all 19 reasons exercised (count=1 each); C++ test suite passed (`test_fair_value_calc`, `test_regime_filter`, `test_slippage_model`, `test_india_transaction_costs`). Python test suite confirmed (single failure in `test_auth_token_agent.py` verified pre-existing on stashed baseline). Full evidence: `docs/mft_readiness/evidence/mft-045-2026-09-10.md`.

**MFT-101 is now unblocked and dependency-eligible (all 8 of 8 dependencies are `Done`).**

---

## Previous Task — MFT-023

**MFT-023 is `Done` (2026-09-10) — the stage-1 ↔ stage-2 cost-parity
test. Validation; not `[CORE-AUTH]`; new Python test only, no production
code changed (parity already held).**

The desk's cost chain was already asserted at two of three links:
`india_costs.py` ↔ `india_transaction_costs.h` by
`tests/unit/test_india_costs.py`, and
`PaperExecutionGateway::maybe_fill` ↔ `BacktestCostModel` by
`prod_core_tests.cpp::test_paper_gateway_fee_model_matches_backtest_cost_model`
(MFT-056, which also locks equity-intraday to **3.99652 bps**). The
missing link was the stage-1 engine itself — `test_india_costs.py`
exercises the `india_costs` primitives directly and never drives
`bar_backtester.run_backtest`, so a refactor of `_cost_of_turnover` (its
docstring warns against vectorising the rupee amounts, which would
misprice per-order brokerage) could break parity while staying green.

**New `tests/unit/test_cost_parity.py`** — four tests, each driving a real
flat → long → flat round trip through `run_backtest` on a 3-bar
constant-price synthetic panel (gross PnL zero → `net_pnl` is exactly
minus the statutory cost), `slippage_bps=0.0` to isolate the statutory
stack (the only thing the paper gateway charges on a limit fill):

1. `run_backtest` round-trip bps == `india_costs.round_trip_bps` for all
   8 instrument classes at 3 notionals (₹10L, ₹37k, ₹10k) spanning the
   flat-fee brokerage crossover;
2. per-leg side check — buy leg == `one_side(N, sell_side=False, cls)`,
   sell leg == `one_side(N, sell_side=True, cls)` for intraday and
   delivery (round-trip totals are buy/sell-symmetric, so a side flip
   would pass silently);
3. equity-intraday round trip == 3.99652 bps (the MFT-056 paper-gateway
   reference);
4. `run_backtest` round-trip bps == the C++ `round_trip_bps` from
   `build/test_india_transaction_costs`, per class, `abs=1e-3` (skipif
   binary not built).

**Real teeth:** temporarily changed `_cost_of_turnover`
`sell_side=delta < 0.0` → `sell_side=False`; all four tests failed
(`equity_intraday bar_backtester=1.79652 vs cpp=3.99652` — STT dropped,
stamp doubled). Restored (`git diff data/research/bar_backtester.py`
empty), suite back to green.

Validation: `pytest tests/unit/test_cost_parity.py -q` → 4 passed;
`pytest tests/unit -q` → **913 passed, 1 skipped** (was 909/1, +4 is
exactly the new file). No C++ change. Full evidence:
`docs/mft_readiness/evidence/mft-023-2026-09-10.md`.

---

## Previous Task — MFT-022

**MFT-022 is `Done` (2026-09-10) — the governance control that blocks
strategy registration until a candidate is promotable, and one of Phase
0's five exit criteria. Compliance/docs + one `prod_core_tests` case;
not `[CORE-AUTH]` (the factory header and `prod_core_tests.cpp` are not
under `core/`/`connectivity/`), no code-path change.**

**Written control recorded** in `CLAUDE.md`:

- A new **Working Rules** bullet — *"Strategy registration is blocked
  until a candidate is promotable (2026-09-10, MFT-022)"* — stating no
  name may be added to `strategies/base/strategy_factory.h`,
  `is_supported_strategy()`, or `config.yaml: strategy_registry` without
  an approved promotion evidence pack (one filled `<alpha-name>.md` under
  `docs/mft_readiness/promotion_evidence_pack/`, approved and dated by
  Head of Trading, never a Claude Code session). Notes the control is
  procedural — the factory is already fail-safe, so an unapproved name
  would show as live on dashboards/board reports rather than trade — and
  that 0 of 107 candidates are promotable so no pack has been filled.
- The **C++ Invariants** "Adding a mid-frequency strategy" bullet now
  names the approved pack as a precondition alongside the research gates,
  and points at the test.
- `docs/mft_readiness/promotion_evidence_pack/README.md` (the MFT-021
  process doc) tightened to record MFT-022 as in force and name the test.

`config.yaml` was **not** touched — its stale `strategy_registry` block
is harmless (factory is fail-safe) and `SESSION_PROMPT.md` forbids
editing it outside an item that calls for it.

**Test** — new `test_factory_constructs_only_observe_only_and_paper_smoke()`
in `tests/unit/prod_core_tests.cpp`, registered after
`test_strategy_factory_is_fail_safe()`. For a broad name list (non-trading
names, every stale HFT name, alpha-sounding non-existent names, `""`,
junk, near-misses `PAPER_SMOKE` / `paper_smoke ` that must not match) it
asserts: in paper mode every constructed strategy is exactly one of
`PaperSmokeStrategy` or `ObserveOnlyStrategy` by `dynamic_cast` identity
(never neither, never a third type), `PaperSmokeStrategy` only for the
literal `paper_smoke`, with a behavioural check that only `paper_smoke`
emits; in live mode every name including `paper_smoke` yields
`ObserveOnlyStrategy` and emits nothing; `is_supported_strategy()` agrees
on the same boundary. The existing `test_strategy_factory_is_fail_safe`
(unchanged) proves *no name trades*; the new test proves *the set of
constructible types is closed at two* — a registered alpha is a third
type. **Real teeth:** temporarily added a third `IStrategy` subclass
(`TeethProbeAlpha`) + a `make_strategy` branch routing an alpha name to
it, rebuilt, the new test aborted at
`assert(paper_is_smoke != paper_is_observe)` (`prod_core_tests.cpp:2603`);
restored `strategy_factory.h` (`git diff` empty), rebuilt and re-ran —
`prod_core_tests passed`.

All six C++ test binaries pass. No Python file touched (suite unchanged
from 909 passed / 1 skipped). Full evidence:
`docs/mft_readiness/evidence/mft-022-2026-09-10.md`.

---

## Previous Task — MFT-021

**MFT-021 is `Done` (2026-09-10) — the candidate-to-factory promotion
evidence pack template. Governance/docs, no code; not `[CORE-AUTH]`.**
A new directory `docs/mft_readiness/promotion_evidence_pack/` mirroring
the `core_edit_authorizations/` (MFT-092) precedent: `README.md` (when a
pack is required, who approves it — Head of Trading, never a Claude Code
session — its relationship to the nine ranker gates, MFT-022, the
Promotion Gates chain, MFT-035; what an approved pack does *not* grant)
and `TEMPLATE.md` (one filled pack per candidate, seven mandatory
sections + approval block, one per DoD clause: 9/9 gate pass with each
threshold taken from `alpha_candidate_ranker.py` source not prose;
out-of-sample confirmation with `study.confirms` lineage pooling;
capacity at the real small book; cost-model parity three ways at the
child-order notional; instrument scope; sizing rule mapped onto
`RiskGate` caps; required paper evidence before registration). README
records 0 candidates promotable. Directly unlocked MFT-022 (now `Done`,
above). Full evidence:
`docs/mft_readiness/evidence/mft-021-2026-09-10.md`.

---

## Previous Task — MFT-036

**MFT-036 is `Done` (2026-09-10) — design spike for child-order slicing
and passive posting. Design only, no code; not `[CORE-AUTH]`.** The
deliverable is
`docs/mft_readiness/design/mft-036-child-order-slicing-and-passive-posting.md`
— a written design plus a measurable paper validation plan, exactly what
the DoD asks for, with implementation explicitly gated behind MFT-022 and
a real consuming strategy.

- **Economics (from `CLAUDE.md`).** The binding constraint is the shared
  ~1.1 orders/sec order-rate budget (500/min, 2,000/30min): a 4-way slice
  of a 135-leg rebalance is 540 orders and blows the per-minute ceiling,
  so the scheduler must draw children from one global token budget, never
  a per-parent one. Slicing is free below the ₹20,000/order flat-brokerage
  cap and an ~85% brokerage-component penalty above it — and this desk's
  ~₹37k per-leg stake sits *above* the cap, so the design makes child
  count cost-aware and defaults to *few* children. Passive posting saves
  ~0.4–1 bps per side (the measured NSE half-tick floor), 8–20% of the
  >10 bps hurdle.
- **What exists, verified.** The order primitives, MFT-027's
  `reevaluate_open_orders` (the enabling change — this task exists because
  MFT-027 landed), strict `paper_limit_fill_requires_price_through`
  semantics, `OrderThrottleLimiter`, `SlippageModel`'s
  `lambda·participation^0.6` impact model, `VWAPEngine`,
  `quote_cooldown_ms`, the `paper_smoke` pattern. Flags that
  `upstox_slice_orders` is broker-side exchange-freeze-limit compliance,
  **not** temporal child scheduling, so it is not mistaken for slicing
  already existing. Nothing in the tree is a scheduler, participation
  controller, arrival-price benchmark, or passive requote controller.
- **Design.** Both mechanisms as a new `quant_components` primitive
  (`strategies/execution/child_order_scheduler` +
  `passive_quote_controller`) plus ordinary child orders — **no `core/`
  or `connectivity/` change.** TWAP / VWAP-profile / POV policies (POV is
  the impact control); shared token budget; cost-aware child sizing that
  will not split when the split loses money; deadline cleanup;
  follow-the-touch requoting with an adverse-selection guard and a
  timeout-cross.
- **Measurable paper validation plan** (the DoD's core): eight defined
  metrics (implementation shortfall vs arrival mid, realised
  participation, fill ratio, cleanup cost, spread capture, adverse
  selection at 5/30/60 s, order-budget consumption, incremental
  brokerage); a two-phase harness — Phase A deterministic synthetic
  replay as a `prod_core_tests` addition, Phase B a 5-session paper
  campaign with 4 arms (single-shot / TWAP / VWAP-profile / passive)
  reusing `upstox_paper_validation.sh`'s shape; proposed numeric pass/fail
  thresholds; and an explicit list of five things paper cannot measure
  (passive fill rates are a lower bound under strict price-through, no
  real queue position, the `min_fill_rate` / `FillRateAnomaly`
  interaction, the MFT-028 scale limit, and that
  `paper_market_slippage_bps` does not model a limit fill).
- **Plan discrepancy, recorded not worked around.** `MASTER_PLAN.md` §9
  sketches `MFT-027 → MFT-044 → MFT-036`; `BACKLOG.csv` lists MFT-036's
  dependency as MFT-027 only, and `SESSION_PROMPT.md` makes `BACKLOG.csv`
  the source of truth. Consistent: the *design* needs only MFT-027
  (`Done`), and the design itself names MFT-044 as the *validation-phase*
  prerequisite.

Per `SESSION_PROMPT.md`, a docs-only change runs no tests. No `core/`,
`connectivity/`, `strategy_factory.h`, or `config.yaml` change. Full
evidence: `docs/mft_readiness/evidence/mft-036-2026-09-10.md`.

---

## Previous Task — MFT-027

**MFT-027 is `Done` (2026-09-10) — resting-order re-evaluation in paper,
the seventh `[CORE-AUTH]` item.** In paper mode `maybe_fill()` was
reachable only from `submit_impl()`, so an order that did not cross the
book at the instant it was submitted could never fill, however far the
market later moved through its limit. CLAUDE.md's 2026-09-05 entry names
this the single biggest gap in paper-mode realism — passive posting and
the child-order/slicing execution research this desk recommends had no
paper harness at all.

New virtual `IExecutionGateway::reevaluate_open_orders(const L2OrderBook&)`
with a no-op default — matching the existing
`expire_gtd()`/`cancel_all()`/`flatten_all()` pattern of paper-only
hooks the live `UpstoxOrderGateway` inherits as no-ops (a real broker
matches its own resting orders). `PaperExecutionGateway`'s override
iterates `oms_.open_orders()` filtered to the book's symbol, rebuilds a
synthetic `OrderIntent` per `OrderRecord` (quantity is `leaves_qty()`,
so a partially-filled resting order is only re-checked for its
remainder), and calls the existing private `maybe_fill(..., false)`
directly — bypassing throttle/risk/queue-overflow deliberately, since
the order was accepted and risk-checked once at submission and
re-evaluation is a fill-matching question, not a resubmission. It reuses
the same `crosses_limit()`/`limit_fill_requires_price_through_` strict
semantics `maybe_fill()` already applies at submission — no new strict
rule, the flag's default untouched.

`core/engine/trading_system.h` (non-forking corollary, MFT-003/MFT-024
precedent): `gateway_->reevaluate_open_orders(*book)` wired into
`process_message()` right after the `expire_gtd()` block (so expired
orders are cleaned first) and before the daily-loss kill-switch check
(so a resting fill's PnL is reflected on the same tick), with a
following `drain_reports()` to push any resulting `Fill` reports through
the same pipeline every other execution event uses. Called
unconditionally — a no-op for the live gateway. The generic loop also
makes bracket-order children (`arm_bracket_children`'s TP/SL legs,
submitted via `oms_.submit()` and never previously reaching
`maybe_fill()`) fillable, with no special-casing.

New test `test_paper_gateway_reevaluates_resting_order_against_new_book`
with helpers `asks_touching()`/`bids_below()`: a BUY limit resting
between bid and ask stays `Live` with no report when a later book's ask
reaches its price exactly (no credit at the touch); `Fills` exactly once
(`filled_qty` 10, `avg_fill_price` at the new ask, one `Fill` report)
when a later uncrossed book's ask moves one tick through it; a repeat
re-evaluation does not double-fill (`Filled` is terminal, excluded from
`open_orders()`). Proved real teeth: temporarily broke
`reevaluate_open_orders` with an early `return;` before its loop,
rebuilt, confirmed the new test aborted at
`assert(rec->status == OrderStatus::Filled)`, restored — `git diff`
after restoration clean, confirmed via a full clean rebuild and re-run.

Full C++ suite (6 binaries) and Python suite (909 passed, 1 skipped,
unchanged — no Python file touched) both pass. Authorization record
created and approved (Deepak Chauhan, Founder, carried forward) before
editing began. Full evidence:
`docs/mft_readiness/evidence/mft-027-2026-09-10.md`.

---

## Previous Task — MFT-026

**MFT-026 is `Done` (2026-09-09) — corrected the reject taxonomy, the
sixth `[CORE-AUTH]` item.** Three sites in `UpstoxOrderGateway.cpp` all
misused `RejectReason::KillSwitch` for genuinely different outcomes: a
transport-level HTTP failure (`submit_impl()`'s `!response.ok()`), a
successful HTTP round trip whose body carried no usable order id
(`submit_impl()`'s `broker_id.empty()`), and the broker's own status feed
explicitly reporting a rejection (`apply_order_details()`). Two new
`RejectReason` values — `TransportFailure` and `BrokerRejection` — now
distinguish all three. Two legitimate `KillSwitch` sites (the
access-token pre-flight gate; the risk gate's real kill switch) were
checked and deliberately left untouched. `infrastructure/metrics/metrics.h`'s
`rejects_by_reason` array and `prometheus_server.h`'s
`event_street_rejects_total` counter are both already generic
(index-based over the whole enum), so the new values distinguish
themselves in metrics automatically — no metrics code touched.

**A real, previously-hidden test defect was found while proving teeth.**
MFT-025's `test_upstox_gateway_rejects_after_malformed_body_finds_no_broker_order`
claimed to test a real 200 OK with a malformed body — but never actually
reached that branch. `InternalAPIServer` (MFT-085) unconditionally
401s any POST when `INTERNAL_API_SECRET` is unset, which the unmodified
production gateway has no reason to send when talking to Upstox, so the
test was silently exercising a 401 (`!response.ok()`) instead. Both
branches storing the identical `KillSwitch` had masked this completely —
fixing the mapping made the test's own assertion fail, which is how it
was caught. Corrected rather than left broken: renamed the test to
honestly describe what it verifies (`TransportFailure` on a non-2xx
response), and added a new one-shot raw HTTP server helper — not gated
by `InternalAPIServer`'s POST-auth check — to genuinely exercise the
`broker_id.empty()`/`BrokerRejection` branch for the first time. A third
new test exercises `apply_order_details()`'s explicit-rejection branch
via `poll_order_status()`'s GET call (unaffected by the POST-only gate).

**Proved real teeth independently for all three remapped sites**: each
site's value was reverted to `KillSwitch` in isolation, rebuilt, confirmed
to fail exactly the test that should catch it, restored — matching the
MFT-104/084/085/003/024/025/016 precedent. Full C++ suite (6 binaries)
and Python suite (909 passed, 1 skipped, unchanged) both pass. Full
evidence: `docs/mft_readiness/evidence/mft-026-2026-09-09.md`.

---

## Previous Task — MFT-016

**MFT-016 is `Done` (2026-09-09) — new hypothesis families are frozen at
14, by named Head of Trading approval (Deepak Chauhan), and one of Phase
0's four exit criteria.** This is a research-policy call, not an
engineering one, so it was put to the operator directly via
AskUserQuestion before any file was touched — freeze now, at the current
count, same approver established for this project's `[CORE-AUTH]` work,
now acting in the backlog's separate "Head of Trading" capacity.

The count itself was computed, not assumed: 107 trials, 14 families,
via the ranker's own `load_evidence`/dedup logic run directly against the
real `data/analytics/` corpus — matching CLAUDE.md's last-recorded figure
exactly, but verified rather than copied from prose. That loading logic
was extracted out of `rank_candidates()` into a new
`load_deduped_evidence_corpus()` so the freeze test calls the *same* code
path the ranker itself scores, rather than a second glob/dedup
implementation that could silently drift from it — checked
behavior-preserving (107/14/2-superseded reproduces identically before
and after the refactor).

New `FROZEN_HYPOTHESIS_FAMILY_COUNT = 14` in `alpha_candidate_ranker.py`,
with the two-part exception process spelled out in comment: a fresh named
CLAUDE.md approval *and* a same-change constant bump — never the constant
alone. New `test_hypothesis_family_count_is_frozen` recomputes the real
count from the corpus every run. **Proved real teeth**: temporarily set
the constant to 13, confirmed the test failed with a clear message naming
all 14 real families, restored to 14, confirmed it passed again; `git
diff` after restoration is a clean single-line addition, no bypass
residue — same discipline as MFT-104/084/085/003/024/025.

Written freeze entry added to `CLAUDE.md` at the point the 14-family
count was last stated (right after A13's entry), plus a matching Working
Rules bullet. Explicitly scoped to **not** block confirmations, era
splits, or further cells within an already-approved family — lineage
pooling (gate defect #11) already handles those; what needs approval is
specifically a new hypothesis opening its own trial pool.

Full Python suite: 909 passed, 1 skipped (908 → 909, the one new test;
no regression). Not `[CORE-AUTH]` — no `core/`/`connectivity/` file
touched, correctly no authorization record. Full evidence:
`docs/mft_readiness/evidence/mft-016-2026-09-09.md`.

---

## Previous Task — MFT-025

**MFT-025 is `Done` (2026-09-09) — the fifth `[CORE-AUTH]` item, and the
first to exercise `UpstoxOrderGateway::submit_impl()`'s actual
HTTP-calling code in any test at all.** Checked before writing anything:
the DoD's first clause ("Persisted ID sent as the broker tag") was
already satisfied by MFT-024, so this item's real scope was the
reconciliation query and the three named test scenarios. Before either of
the two ambiguous-outcome branches (`!response.ok()` — a network
failure or real timeout; or an `ok()` response with an
unparseable/empty body) declares a local reject, a new public method
`reconcile_ambiguous_placement(id, tag)` now queries `GET
/v2/order/retrieve-all` — a real endpoint already used elsewhere in this
repo (`ops/scripts/reconcile.sh`), not invented — for an order carrying
the persisted tag. Found → the broker actually has it, so it's synced
(acknowledged, `Accepted` report, fills applied) rather than rejected.
Not found → the reject stands unchanged.

**No existing test in this repo had ever touched `submit_impl()`'s real
HTTP path** — the one prior gateway test deliberately leaves the access
token empty specifically to avoid it. These three new tests are the
first, using real local `InternalAPIServer` instances (the same class
MFT-084/085's own tests already used) as mock HTTP servers, since
`UpstoxHttpClient` wraps libcurl directly with no injectable interface.
**A real gap in the mock setup was caught by the assertions themselves,
not by inspection**: `margin_check()` — which runs on every submission
regardless of this item's own changes — hits an endpoint none of the
first-draft mock handlers answered, silently rejecting every test order
on margin before the code under test was ever reached. Fixed with a
shared ample-margin response helper before continuing.

**"Duplicate submit" (the DoD's third named test scenario) needed an
explicit interpretation, recorded in the authorization record rather than
left implicit**: read as reconciliation-path idempotency (calling
`reconcile_ambiguous_placement` twice for the same order must not push a
second `Accepted` report), not caller-side deduplication of two
structurally distinct `OrderIntent` resubmissions — the latter is out of
this item's declared scope (a single response-handling block) and would
need intent-level awareness this file does not have. The new method was
made **public**, matching this class's own established precedent
(`build_place_order_payload` is public specifically for testing), since
the duplicate-submit scenario needs direct callability to test cleanly.

**Proved the tests have real teeth**, matching the
MFT-104/084/085/003/024 precedent: temporarily made
`reconcile_ambiguous_placement` unconditionally `return false;`,
confirmed the timeout test correctly failed, restored before proceeding.
The "timeout" test itself uses a fast, deterministic connection-refused
address rather than waiting out a real curl timeout — both produce the
identical `!response.ok()` outcome the code branches on, and this is
recorded as a deliberate proxy, not a silent substitution. All three new
tests complete in well under a second.

Full C++ suite and Python suite (905 passed, 1 skipped, 3 deselected —
unchanged, no Python file touched) both pass. Authorization record
created and approved (Deepak Chauhan, Founder) before editing began, same
approver as MFT-084/085/003/024, carried forward rather than re-asked.
Full evidence: `docs/mft_readiness/evidence/mft-025-2026-09-09.md`.

---

**MFT-024 was `Done` earlier this session (2026-09-09) — the fourth `[CORE-AUTH]` item, and the
first to hit a real architectural fork requiring an operator decision
before any code was written** (matching the MFT-084 Docker Compose
precedent, not the mechanical MFT-003 header corollary). Reading
`core/oms/order_manager.h` before editing found that `next_id_` (this
item's own `evidence_paths` line) is not a plain counter — `submit()`
uses it directly as the index into a **fixed 4096-slot array**
(`kMaxOrders`) and refuses every future order once `next_id_` exceeds it,
**permanently, across the deployment's entire history**, not per
session. Naively persisting `next_id_` itself, as the DoD's literal
wording suggested, would have meant the whole system permanently locks
out of submitting orders after 4096 cumulative orders ever placed.

**Put to the operator directly, three options, before any code was
written**: two separate counters (chosen) — `next_id_`/the array
completely untouched, a new independent, unbounded persisted counter
added for the one thing that actually needed cross-restart uniqueness;
persist `next_id_` directly and recycle the array via modulo (rejected —
real risk of two still-open orders aliasing onto the same array slot);
or persist `next_id_` directly with a hard lifetime cap and a manual
reset runbook (rejected — converts a rare structural limit into a
recurring operational burden). Traced the actual consumer before
assuming what needed persisting: `UpstoxOrderGateway.cpp`'s
`sanitize_tag(intent.tag, id)` appends the local `id` to the broker-facing
tag Upstox receives — that's the value that must never repeat, not the
internal array index.

New `OrderRecord::persisted_sequence` field and opt-in
`OrderManager::enable_persisted_order_sequence(path)` allocate the second
counter write-ahead (next value persisted via temp-file + atomic rename
*before* the current one is ever handed out, so a crash right after
allocation can never cause reuse). **A real implementation bug was caught
by the crash-restart test itself, not by inspection**: the first version
allocated the persisted value unconditionally even when persistence was
never enabled, contradicting the field's own documented default of 0 —
fixed by guarding the allocation behind persistence actually being
enabled. **Proved the test has real teeth**: temporarily removed the
persist-write call inside `submit()`, confirmed the restart test
correctly caught the resulting reuse, restored before proceeding — same
discipline as MFT-104/084/085/003 (a first, over-broad `sed` attempt at
this bypass also broke an unrelated `return` statement into a syntax
error, caught immediately by the next build failing to compile, fixed
before the narrower, intended bypass).

Full C++ suite and Python suite (905 passed, 1 skipped, 3 deselected —
unchanged, no Python file touched) both pass. Authorization record
created and approved (Deepak Chauhan, Founder) before editing began, same
approver as MFT-084/085/003, carried forward rather than re-asked. Full
evidence: `docs/mft_readiness/evidence/mft-024-2026-09-09.md`.

---

**MFT-003 was `Done` earlier this session (2026-09-09) — the third
`[CORE-AUTH]` item worked under MFT-092's process.** `StartupValidator::validate_connectivity()`
already loaded the live Upstox instrument master but never checked the
*specific configured* `instrument_keys` against it — a fresh, valid
master missing every name this session actually trades passed startup
silently. New free function `instrument_expiry_status()` mirrors MFT-002's
own `ops/scripts/pre_market_readiness.py::_instrument_status()` exactly
(absent-from-master and expired-in-place are the same failure; no expiry
field, or an unparsable one, is always valid), exposed via a new public
static `StartupValidator::validate_instrument_expiry(report,
instrument_keys, master)` — public and static specifically so it is
testable without a live Upstox token, which the rest of
`validate_connectivity()` needs before it ever reaches the instrument
master at all. Authorization record created and approved (Deepak
Chauhan, Founder) before editing began, same approver as MFT-084/085,
carried forward rather than re-asked.

**One small, necessary corollary beyond the DoD's own `evidence_paths`**,
recorded plainly rather than silently: `StartupValidator.hpp` gained the
new method's declaration — the same file pair the DoD already names the
`.cpp` half of, not a design fork with real alternatives the way MFT-084's
Docker Compose conflict was, so implemented directly without pausing to
ask. The IST-vs-UTC date comparison is matched to the Python reference
exactly rather than approximated: both sides reduced to integer
days-since-epoch, reusing the same `+5:30` shift
`connectivity/session/session_manager.h`'s own
`ist_seconds_from_utc_epoch()` already uses (read that file first, rather
than inventing a fresh approach).

**Proved the new `prod_core_tests` case has real teeth**, matching the
MFT-104/084/085 precedent: temporarily replaced the check's early-return
condition with `if (true) return;`, rebuilt, confirmed the test correctly
aborted on the "one absent, one expired must fail" scenario, restored and
rebuilt again before proceeding. Full C++ suite (5 binaries) and Python
suite (905 passed, 1 skipped, 3 deselected — unchanged, no Python file
touched) both pass. No manual/live-mode run: MFT-003's DoD asks for a
`prod_core_tests` case (unlike MFT-084's explicit "manual verification"
wording), and the public static method exists precisely so a live Upstox
token isn't needed to verify this. Full evidence:
`docs/mft_readiness/evidence/mft-003-2026-09-09.md`.

---

**MFT-085 was `Done` earlier this session (2026-09-09) — the second
`[CORE-AUTH]` item worked under MFT-092's process.** POST verbs on the internal API
(killswitch/pause/resume/config-reload/order-cancel) now require a shared
secret (`INTERNAL_API_SECRET`), constant-time compared, checked entirely
inside `core/engine/InternalAPIServer.h` (no `trading_system.h` change
needed — matches the DoD's own `evidence_paths` exactly) before any route
is even looked at, so a future POST route can never accidentally ship
unauthenticated. Unset secret fails **closed** (every POST refused), not
open. Authorization record created and approved (Deepak Chauhan, Founder)
before editing began, same approver as MFT-084, carried forward rather
than re-asked.

**Found two more real callers of these routes while reading code before
editing, and weighed them differently once checked carefully rather than
assumed equally urgent:** `ops/scripts/eod_shutdown.sh`'s raw `curl -X
POST` is genuinely live (wired into `full_stack_paper_eod.sh`, documented
in the runbook) — fixed, a real regression avoided, matching the MFT-084
Docker Compose precedent. `agents/shared/fast_api_client.py`
(`FastInternalAPIClient`) was **initially misdescribed** in an early
draft of this task's own authorization record as "used by
`process_optimizer.py`" — rechecked properly (grepped every real
caller of the class, not just a file-path string match) and corrected
before finalizing: it has no caller anywhere in this repo today. Fixed
anyway, for the accurate reason (closes a latent gap for if it's ever
revived), not the overstated one — worth recording as a reminder that
"found while auditing" claims need the same verification rigor as
anything else going into an authorization record.

**Proved the new C++ test has real teeth**, matching the MFT-104/MFT-084
precedent: temporarily bypassed the auth check, confirmed the test
correctly caught it, restored before proceeding. End-to-end verified
against the real `trading_firm` binary too (all four scenarios match unit
results exactly). Full suite: 905 passed, 1 skipped (an unrelated
environment gap, see below), 3 deselected — up from 898.

**New discovery filed: MFT-118** (Low priority) — `FastInternalAPIClient`
crashes uncaught on construction wherever the `h2` package is missing
(confirmed on the *unmodified* tree, not introduced by this task);
`InternalAPIClient` has the same underlying `http2=True` call but
degrades silently to the slower urllib path instead of crashing, meaning
the *actively used* client has never realized httpx's real async/pooling
benefit in this environment. Not fixed here — a small but real dependency
decision (pin `h2` vs. drop `http2=True`) needing the same approval
MFT-105's `cryptography` addition got. Full evidence:
`docs/mft_readiness/evidence/mft-085-2026-09-09.md`.

---

**MFT-091 was `Done` earlier this session (2026-09-09) — the operator ran the branch-protection
command handed off earlier, and this session verified it independently
rather than trusting an ambiguous terminal capture.** `gh api
repos/ideepakchauhan7/Event-Street-desk/branches/master --jq '.protected'`
went `false` → `true`; the protection record matches the intended settings
exactly (`required_status_checks.contexts: [build-and-test]`, `strict:
true`, `enforce_admins.enabled: true`, force-push and delete both
disabled). Required review on core/connectivity/risk remains explicitly
out of scope, per the operator's own stated reason (quoted in the
evidence file) — revisit only if a second collaborator ever joins. Full
evidence: `docs/mft_readiness/evidence/mft-091-2026-09-09.md`.

**MFT-084 was `Done` earlier this session (2026-09-09) — the first
`[CORE-AUTH]` item worked under MFT-092's new process, end to end.** `core/engine/InternalAPIServer.h`
bound `INADDR_ANY` (every interface) while serving killswitch, pause,
resume, config-reload, and order-cancel with no authentication; now binds
`INADDR_LOOPBACK`. Before any editing: created
`docs/mft_readiness/core_edit_authorizations/mft-084.md`, put the
required-approver question to the operator (this session cannot fill in
"Approved by" itself), and got it — **Deepak Chauhan, Founder** — recorded
before the code changed.

**Reading the surrounding deployment code before editing surfaced a real
conflict outside this item's declared `evidence_paths`**: a literal
loopback-only bind would have silently broken the Docker Compose
monitoring stack — `ops/monitoring/prometheus.yml` scraped
`trading-engine:8080` over the docker bridge network, and
`ops/docker/docker-compose.yaml` published `8080:8080` to the host;
neither reaches a loopback-only bind inside a bridge-networked container.
Put to the operator as a genuine design decision before writing any code
(four options, matching the MFT-105 precedent for this kind of
ambiguity); **operator chose to fix `docker-compose.yaml` too**, moving
`trading-engine`/`prometheus` to `network_mode: host` (matching the
pattern `prometheus_exporter` already used) and repointing `prometheus.yml`
and Grafana's datasource config accordingly. Recorded in the authorization
record's own "What" section, since it's part of the same approved change
even though neither file is under `core/`/`connectivity/`.

**Manual verification, with a control**, per the DoD's own wording (not an
automated test — deliberately, matching what the DoD asks for): built and
ran `trading_firm` in paper mode on a throwaway port. Loopback connect
succeeded (200); a real LAN interface and the docker0 bridge IP both
refused ("Couldn't connect to server"). Control: temporarily reverted the
one-line fix, rebuilt, re-ran the identical command — the same LAN address
**was** reachable pre-fix, proving the refusal is real rather than an
unrelated artifact. Fix restored and rebuilt before proceeding. Full C++
suite (5 binaries) and Python suite (898 passed) both unaffected. CI's own
new MFT-092 authorization gate was rehearsed against this exact diff — the
first real-world exercise of that mechanism, not just its own synthetic
test. Full evidence: `docs/mft_readiness/evidence/mft-084-2026-09-09.md`.

**MFT-092 itself (Phase 0's last open gate, 19 direct `[CORE-AUTH]`
dependents, 30 total tagged) closed earlier this session** — built the
authorization-record process and CI enforcement MFT-084 was the first to
actually use. Full evidence: `docs/mft_readiness/evidence/mft-092-2026-09-09.md`.
**MFT-092 being `Done` does not itself authorize any `[CORE-AUTH]` item** —
each still needs its own record and named approval, same as MFT-084 got.

With all three accounted for (MFT-091/092/084, all `Done`), MFT-109
remains this session's last flagged-not-blocked Medium discovery
(MFT-104/105/109 all `Done`). Everything else `Not started` is now either
a human-decision/vendor-outreach item, or dependency-eligible but
requiring its own authorization record (per MFT-084's now-proven process)
before it can actually be worked.

---

## Next 5 Eligible Tasks

Dependency-respecting, priority-ordered. Do **not** start a task whose dependencies are not `Done`.

**22 items are eligible** (recomputed fresh from `BACKLOG.csv` — every
`Not started` row with every dependency `Done`, excluding the
always-`Blocked` MFT-100): MFT-034 completing (-1) unlocked nothing new, so 23 → 22. **Read
the table below with one caveat that applies to every
`[CORE-AUTH]` row: "dependency-eligible" is not "startable."** Per
MFT-092's own process — now proven eight times, on MFT-084, MFT-085,
MFT-003, MFT-024, MFT-025, MFT-026, MFT-027, and MFT-034 — each `[CORE-AUTH]` item
still needs its own
authorization record under `docs/mft_readiness/core_edit_authorizations/`,
with a real named approval, before any editing of `core/` or
`connectivity/` can begin — CI rejects the diff otherwise
(`ops/scripts/check_core_edit_authorization.py`). The next session
picking one of these must stop and get that approval first.

| # | ID | Title | Pri | CORE-AUTH? | Notes |
|---|---|---|---|---|---|
| 1 | MFT-094 | Upstox algo-desk engagement | Critical | No | **Not a code task** — vendor outreach, human action only. Guidance on exactly what to ask Upstox's algo-desk was given to the operator 2026-09-09; awaiting their written responses. |
| 2 | MFT-101 | Execute the first honest live-feed paper session | Critical | No | **The M1 acceptance criterion.** All 8 prerequisites (MFT-002/004/037/045/047/056/084/103) are now `Done`. Requires live market hours + credentials. |
| 3 | MFT-039 | Maximum position holding-time cap | High | Yes | Same authorization-record caveat as other protected-code tasks. Unblocked by MFT-038. |

**MFT-084, MFT-085, MFT-003, MFT-024, MFT-025, MFT-016, MFT-047, MFT-056,
MFT-026, MFT-027, MFT-036, MFT-021, MFT-022, MFT-023, MFT-045, MFT-044, MFT-034, MFT-028, and MFT-038 (loopback bind,
shared-secret auth, engine-level expiry gate, persisted order sequence,
ambiguous-outcome reconciliation, the hypothesis-family freeze, canonical
cost-stack parity in paper P&L, its locking test, the reject-taxonomy
correction, resting-order re-evaluation in paper, the child-slicing
design spike, the promotion evidence pack template, the
registration-blocked-until-promotable governance control, the
stage-1↔paper cost-parity test, the risk-matrix evidence replay, the
min_fill_rate passive strategy interaction, the cancel-path
state-divergence handling, moving broker I/O off the message thread,
and per-symbol notional cap in RiskGate) are all `Done`** — see the "Completed
Task"/"Current Task"/"Previous Task" sections above for the full story of
each. All nineteen removed from this
table. MFT-039 has moved up into row 3 above.
**MFT-118** (the discovery filed while working MFT-085,
"FastInternalAPIClient crashes when h2 is missing") is Low priority and
sits well behind everything above — not a `[CORE-AUTH]` item, no
authorization record needed, but a real dependency decision (pin `h2`
vs. drop `http2=True`) needing the same approval MFT-105's `cryptography`
addition got. **Every other eligible item** (18 more, freshly walked
rather than copied from an earlier session's list:
MFT-008/010/020/030/031/032/038/049/053/068/074/081/087/097/099/106/110/117/118)
is High/Medium/Low and sits behind the five above in priority order, same
authorization-record caveat applying to each `[CORE-AUTH]`-tagged one
among them. Computed by walking `BACKLOG.csv` for every `Not started` row
whose dependencies are all `Done` (excluding MFT-100); not reprinted in
full here to avoid this file drifting stale the moment one more item's
status changes — re-run the same query against the current `BACKLOG.csv`
rather than trusting this list verbatim after any further task closes.

**MFT-091 (branch protection) is `Done`** — the operator ran the
handed-off `gh api` command and this session verified it independently.
Unrelated to the MFT-092 unlock above; see Current Task for the full
story. See `docs/mft_readiness/evidence/mft-091-2026-09-09.md`.

**Protected-directory backlog-hygiene gap — now FIVE confirmed instances**
(items whose `evidence_paths` names a `core/`/`connectivity/` file but
whose title carries no `[CORE-AUTH]` marker, so a selection pass reading
titles alone would miss the protection):
- **MFT-010** (Medium) — `evidence_paths` names `connectivity/session/session_manager.h`.
- **MFT-053** (Medium) — names `core/pnl/pnl_engine.h`. Title says "Discovery," so its deliverable is a written assessment (reading `core/` is fine, editing it is not).
- **MFT-032** (Medium, "Margin-check parity in the paper path") — names `connectivity/gateway/execution_gateway.h`.
- **MFT-014** (Medium, `In progress` not `Done` — caught mid-task) — half-completed; the blocked half split off as **MFT-110** `[CORE-AUTH]` (correctly marked). See `docs/mft_readiness/evidence/mft-014-2026-09-08.md`.
- **MFT-068** (Low, "Make the heartbeat path configurable") — **found while closing out MFT-092**, checking which of its 19 direct dependents actually carry the marker. `evidence_paths` names `core/engine/trading_system.h:852`; title has no `[CORE-AUTH]` tag.

None of these five have been fixed — flagged only, per this session's standing rule against scope creep on an unrelated task. All five now also need their own MFT-092 authorization record before their protected-directory half can be edited, same as any other `[CORE-AUTH]` item.

**Flagged (human decision or vendor action, not coding-session tasks):** MFT-094, MFT-097 (vendor outreach); MFT-099 (Head of Trading decision — one of Phase 0's remaining three exit criteria, alongside MFT-022 and MFT-046, neither of which is yet dependency-eligible or itself started). **MFT-016, the other Head of Trading exit-criterion item, is now `Done`** — see Current Task above.

**MFT-117** `[CORE-AUTH]` (this session's own discovery, found while working MFT-105) is now dependency-eligible like the rest, same authorization-record caveat applying. A live (non-paper) engine has no mechanism today to pick up a refreshed Upstox access token during a running session — `reload_config()` does not propagate one to the live order-gateway/feed, which resolves its token from the environment once at process construction and never again. Not urgent (`observe_only` has always been true, live mode has never run) but a genuine live-readiness gap. See `docs/mft_readiness/evidence/mft-105-2026-09-09.md`.

**MFT-104/105/109 — this session's entire flagged-Medium-discovery bucket from before MFT-092 — are all `Done`.**

**Not eligible yet, recorded for forward reference:** MFT-114 (this session's own discovery, found while closing MFT-090) depends on MFT-083 → MFT-082 → MFT-101 (the M1 milestone). Correctly absent from the table above; do not select it before MFT-083 exists.

**MFT-101 (Critical, the M1 milestone task) progress, re-checked after MFT-045:** all 8 of its dependencies (MFT-002, MFT-004, MFT-037, MFT-103, MFT-084, MFT-047, MFT-056, and MFT-045) are now `Done` — **8 of 8**. MFT-101 is now dependency-eligible and unblocked (see row 2 in the eligible table above). As the M1 milestone task, it requires live market hours and real Upstox credentials to execute the live-feed paper session using the isolated config from MFT-103.

> **Start MFT-094 (Upstox algo-desk engagement) in parallel regardless of engineering progress.** It has no dependencies and the longest external lead time in the plan.

---

## Blocked Tasks

| ID | Title | Blocked by | Unblock condition |
|---|---|---|---|
| MFT-017 | A8 disposition decision | MFT-097 | Vendor evaluation of earnings feeds complete. All three confirmation routes for A8 are closed by a data fact (NSE's earnings record stops after 2025-02), so this is a purchase decision, not a research task. |
| MFT-035 | Sandbox order-ack dry run | MFT-025, MFT-049, MFT-063, MFT-064 | Idempotency, wall-clock audit, write-ahead journal, and startup reconciliation all `Done` **and reviewed**. May not be scheduled early under any circumstance. |
| MFT-100 | Live activation authorization package | All 33 hard-gate items; MFT-096; a promotable candidate | **Blocked indefinitely by design.** Live activation is never an assumed outcome of completing this backlog. If Phase 7 produces no promotable candidate, this item never unblocks — and that is a correct result. |

**Soft-blocked (dependencies simply not yet done):** MFT-092 (`Done`) no longer gates the 30 `[CORE-AUTH]` items as a group — each now needs its own authorization record and named approval instead (seven down: MFT-084/085/003/024/025/026/027). Everything in Phase 2 onward is gated on MFT-101.

---

## Completed Tasks

**42 of 118 items are `Done`; 2 (MFT-014, MFT-090) are `In progress`.**

```
- 2026-09-10 · MFT-023 · Backtester to paper cost-parity test
  Evidence: docs/mft_readiness/evidence/mft-023-2026-09-10.md
  Deliverable: tests/unit/test_cost_parity.py (new)
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit/test_cost_parity.py -q
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   4 passed (new file); full suite 913 passed, 1 skipped (was 909/1, +4 is exactly the
            new file). Validation task; not [CORE-AUTH]; parity already held so no production code
            changed. The cost chain was already asserted at two of three links: india_costs.py <->
            india_transaction_costs.h by tests/unit/test_india_costs.py, and
            PaperExecutionGateway::maybe_fill <-> BacktestCostModel by
            prod_core_tests.cpp::test_paper_gateway_fee_model_matches_backtest_cost_model (MFT-056,
            which also locks equity-intraday to 3.99652 bps). The missing link was the stage-1
            engine itself -- test_india_costs.py exercises the india_costs primitives directly and
            never drives bar_backtester.run_backtest, so a refactor of _cost_of_turnover (its
            docstring warns against vectorising the rupee amounts, which would misprice per-order
            brokerage) could break parity while staying green. New tests/unit/test_cost_parity.py:
            four tests, each driving a real flat->long->flat round trip through run_backtest on a
            3-bar constant-price synthetic panel (gross PnL zero -> net_pnl is exactly minus the
            statutory cost), slippage_bps=0.0 to isolate the statutory stack (the only thing the
            paper gateway charges on a limit fill; paper_market_slippage_bps is inert for limit
            orders). (1) run_backtest round-trip bps == india_costs.round_trip_bps for all 8
            instrument classes at 3 notionals (Rs 10L, Rs 37k, Rs 10k) spanning the flat-fee
            brokerage crossover; (2) per-leg side check -- buy leg == one_side(N, sell_side=False,
            cls).total, sell leg == one_side(N, sell_side=True, cls).total for intraday and
            delivery, since round-trip totals are buy/sell-symmetric and a side flip would pass
            silently; (3) equity-intraday round trip == 3.99652 bps (the MFT-056 paper-gateway
            reference); (4) run_backtest round-trip bps == the C++ round_trip_bps parsed from
            build/test_india_transaction_costs output per class, abs=1e-3 (skipif binary not built).
            Real teeth: temporarily changed _cost_of_turnover sell_side=delta<0.0 -> sell_side=False,
            all four tests failed (equity_intraday bar_backtester=1.79652 vs cpp=3.99652 -- STT
            dropped, stamp doubled), restored (git diff data/research/bar_backtester.py empty),
            suite back to 913/1. No change to india_costs.py, india_transaction_costs.h,
            backtest_engine.h, or bar_backtester.py.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-023-2026-09-10.md`
  Verified: Quant Researcher scope (assembled by Claude Code session)
```

```
- 2026-09-10 · MFT-022 · Governance: strategy registration blocked until promotable
  Evidence: docs/mft_readiness/evidence/mft-022-2026-09-10.md
  Command:  cmake --build build -j"$(nproc)" ; ./build/{prod_core_tests,test_fair_value_calc,
            test_regime_filter,test_slippage_model,latency_regression,test_india_transaction_costs}
  Result:   Compliance/docs + one prod_core_tests case; not [CORE-AUTH]; no code-path change
            (strategy_factory.h byte-identical to its pre-task state). One of Phase 0's five exit
            criteria (MFT-092, MFT-016, MFT-022 done; MFT-046, MFT-099 remain). Written control
            recorded in CLAUDE.md: a new Working Rules bullet (Strategy registration is blocked
            until a candidate is promotable, 2026-09-10, MFT-022) stating no name may be added to
            strategies/base/strategy_factory.h, is_supported_strategy(), or config.yaml
            strategy_registry without an approved promotion evidence pack -- one filled
            <alpha-name>.md under docs/mft_readiness/promotion_evidence_pack/, approved and dated by
            Head of Trading, never a Claude Code session; plus an augmentation to the C++ Invariants
            Adding a mid-frequency strategy bullet naming the approved pack as a precondition and
            pointing at the test. promotion_evidence_pack/README.md tightened to record MFT-022 as
            in force and name the test. config.yaml NOT touched. Test:
            test_factory_constructs_only_observe_only_and_paper_smoke() in prod_core_tests.cpp,
            registered after test_strategy_factory_is_fail_safe(). For a broad name list (non-trading
            names, every stale HFT name, alpha-sounding non-existent names, empty string, junk,
            near-misses PAPER_SMOKE and paper_smoke-with-trailing-space) it asserts: in paper mode
            every constructed strategy is exactly one of PaperSmokeStrategy or ObserveOnlyStrategy by
            dynamic_cast identity (never neither, never a third type), PaperSmokeStrategy only for
            the literal paper_smoke, with a behavioural check that only paper_smoke emits; in live
            mode every name including paper_smoke yields ObserveOnlyStrategy and emits nothing;
            is_supported_strategy agrees on the same boundary. The existing
            test_strategy_factory_is_fail_safe (unchanged) proves no name trades; the new test
            proves the set of constructible types is closed at two -- a registered alpha is a third
            type. Real teeth: temporarily added a third IStrategy subclass (TeethProbeAlpha) + a
            make_strategy branch routing a8pead_h5_graded_neutral to it, rebuilt, the new test
            aborted at assert(paper_is_smoke != paper_is_observe) at prod_core_tests.cpp:2603;
            restored strategy_factory.h (git diff empty), rebuilt and re-ran -- prod_core_tests
            passed. All six C++ test binaries pass. No Python file touched; Python suite unchanged
            from 909 passed / 1 skipped. DoD note: DoD text says "constructs only observe_only and
            paper_smoke" (two names); the test enforces the stronger correct property -- two
            constructible types.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-022-2026-09-10.md`
  Verified: Head of Trading review pending (assembled by Claude Code session)
```

```
- 2026-09-10 · MFT-021 · Define the candidate-to-factory promotion evidence pack
  Evidence: docs/mft_readiness/evidence/mft-021-2026-09-10.md
  Deliverable: docs/mft_readiness/promotion_evidence_pack/README.md + TEMPLATE.md
  Command:  none — per SESSION_PROMPT.md a docs-only change runs no tests
  Result:   Governance/docs, not [CORE-AUTH], no code/config/gate change. Nothing today specifies
            what a promotable alpha candidate must hand engineering before its name goes into
            strategies/base/strategy_factory.h. Delivered a new directory
            docs/mft_readiness/promotion_evidence_pack/ mirroring the core_edit_authorizations/
            (MFT-092) precedent exactly: README.md (when a pack is required, who approves it -- Head
            of Trading, never a Claude Code session -- its relationship to the 9 ranker gates,
            MFT-022, the Promotion Gates chain, MFT-035; what an approved pack does NOT grant) and
            TEMPLATE.md (one filled pack per candidate, <alpha-name>.md, 7 mandatory sections +
            approval block). The 7 DoD clauses map 1:1 to sections: (1) 9/9 gate pass = ranker
            returns PAPER_TRADE with all nine gates PASS (not MORE_RESEARCH), a per-gate table with
            each threshold in force taken from alpha_candidate_ranker.py source lines 72-221 not
            from prose, plus the DQ signal state and corpus n_families and a reproducibility line;
            (2) out-of-sample confirmation = a separate pre-declared study on data the search never
            touched, study.confirms set so the ranker pools against the parent family (gate defect
            #11), must not invert (A4->A4b), and if no route exists (A8) the candidate cannot
            complete the pack -- a correct block; (3) capacity at the actual book size = re-run at
            the real small book (Move 6 revised), per-leg capacity vs stake with margin, the ~Rs2M
            whole-share floor cleared, edge and capacity held at the SAME universe size (the A8
            shape shown absent); (4) cost-model parity = the backtest cost reconciled 3 ways at the
            child-order notional it will trade (brokerage is per-order, flat above the Rs20 cap, so
            slicing matters -- ties MFT-036); (5) instrument scope = universe_fingerprint, segment,
            count validated of available, explicit validated-only-for statement, out-of-scope
            instruments refused and counted (MFT-109 precedent); (6) sizing rule = the exact rule,
            the mapping onto RiskGate's qty caps and the notional intent each approximates, the
            known RiskGate gaps (no per-name notional cap -- MFT-038); (7) required paper evidence =
            the Promotion Gates chain on current-date evidence as a checklist, the registration act
            itself gated on approval per MFT-022. alpha_candidate_ranker.py read for the current
            gate list but not modified. README records the current state: 0 candidates promotable.
            Directly unlocks MFT-022 (Critical governance), one of Phase 0's five exit criteria.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-021-2026-09-10.md`
  Verified: Head of Trading review pending (assembled by Claude Code session)
```

```
- 2026-09-10 · MFT-036 · Design spike: child-order slicing and passive posting
  Evidence: docs/mft_readiness/evidence/mft-036-2026-09-10.md
  Deliverable: docs/mft_readiness/design/mft-036-child-order-slicing-and-passive-posting.md
  Command:  none — per SESSION_PROMPT.md a docs-only change runs no tests
  Result:   Research design spike, not [CORE-AUTH], no code/config/gate change. Written design +
            measurable paper validation plan, implementation explicitly gated behind MFT-022 and a
            real consuming strategy. Economics from CLAUDE.md: the binding constraint is the shared
            ~1.1 orders/sec order-rate budget (500/min, 2000/30min) -- a 4-way slice of a 135-leg
            rebalance is 540 orders and blows the per-minute ceiling, so the scheduler must draw
            from one global token budget; slicing is free below the Rs20,000/order flat-brokerage
            cap and an ~85% brokerage-component penalty above it, and this desk's ~Rs37k per-leg
            stake sits above the cap, so child count is made cost-aware and defaults to few;
            passive posting saves ~0.4-1 bps/side (the measured NSE half-tick floor), 8-20% of the
            >10 bps hurdle. Verified what exists (line refs): order primitives, MFT-027's
            reevaluate_open_orders as the enabling change, strict paper_limit_fill_requires_price_through
            semantics, OrderThrottleLimiter, SlippageModel's lambda*participation^0.6 impact model,
            VWAPEngine, quote_cooldown_ms, the paper_smoke pattern; flags that upstox_slice_orders
            is broker-side exchange-freeze-limit compliance, NOT temporal child scheduling. Design:
            both mechanisms as a new quant_components primitive (strategies/execution/
            child_order_scheduler + passive_quote_controller) plus ordinary child orders -- no
            core/ or connectivity/ change; TWAP/VWAP-profile/POV policies; shared token budget;
            cost-aware child sizing; deadline cleanup; follow-the-touch requoting with an
            adverse-selection guard and timeout-cross. Validation plan: 8 defined metrics
            (implementation shortfall vs arrival mid, participation, fill ratio, cleanup cost,
            spread capture, adverse selection at 5/30/60s, order-budget consumption, incremental
            brokerage); two-phase harness (Phase A deterministic synthetic replay as a
            prod_core_tests addition, Phase B a 5-session paper campaign with 4 arms reusing
            upstox_paper_validation.sh's shape); proposed numeric pass/fail thresholds; explicit
            list of 5 things paper cannot measure. Plan discrepancy recorded not worked around:
            MASTER_PLAN sec9 sketches MFT-027->MFT-044->MFT-036 but BACKLOG lists MFT-036's
            dependency as MFT-027 only; consistent -- the design needs only MFT-027 (Done) and
            itself names MFT-044 as the validation-phase prerequisite. Unlocked no further item.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-036-2026-09-10.md`
  Verified: Quant Researcher (Claude Code session)
```

```
- 2026-09-10 · MFT-027 · Resting-order re-evaluation in paper [CORE-AUTH]
  Evidence: docs/mft_readiness/evidence/mft-027-2026-09-10.md
  Authorization: docs/mft_readiness/core_edit_authorizations/mft-027.md
            (approved by Deepak Chauhan, Founder, 2026-09-10, before editing began)
  Command:  cmake --build build -j"$(nproc)" && ./build/prod_core_tests (+ 5 other C++ suites)
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q (full suite, unaffected)
  Result:   Seventh [CORE-AUTH] item under MFT-092's process. In paper mode maybe_fill() was
            reachable only from submit_impl(), so a limit that did not cross at submission could
            never fill however far the market later moved through it -- CLAUDE.md's 2026-09-05 entry
            names this the single biggest gap in paper-mode realism (passive posting and child-order
            slicing had no paper harness). New virtual
            IExecutionGateway::reevaluate_open_orders(const L2OrderBook&), no-op default, matching the
            existing expire_gtd/cancel_all/flatten_all pattern of paper-only hooks the live
            UpstoxOrderGateway inherits as no-ops. PaperExecutionGateway override iterates
            oms_.open_orders() filtered to the book's symbol, rebuilds a synthetic OrderIntent per
            OrderRecord (qty = leaves_qty(), so a partially-filled resting order is only re-checked
            for its remainder), and calls the existing private maybe_fill(..., false) directly --
            bypassing throttle/risk/queue-overflow deliberately, since the order was already accepted
            and risk-checked once at submission; re-evaluation is fill-matching, not resubmission.
            Reuses the same crosses_limit()/limit_fill_requires_price_through_ strict semantics
            maybe_fill() already applies at submission -- no new strict rule, flag default untouched.
            core/engine/trading_system.h (non-forking corollary, MFT-003/MFT-024 precedent): wired
            gateway_->reevaluate_open_orders(*book) into process_message() right after the
            expire_gtd() block (expired orders cleaned first) and before the daily-loss kill-switch
            check (a resting fill's PnL reflected same tick), with a following drain_reports(). The
            generic loop also makes bracket-order children (arm_bracket_children's TP/SL legs, never
            previously reaching maybe_fill()) fillable, no special-casing. New test
            test_paper_gateway_reevaluates_resting_order_against_new_book with helpers
            asks_touching()/bids_below(): a BUY limit resting between bid and ask stays Live with no
            report when a later book's ask reaches its price exactly (no credit at the touch); Fills
            exactly once (filled_qty 10, avg_fill_price at the new ask, one Fill report) when a later
            uncrossed book's ask moves one tick through it; a repeat re-evaluation does not
            double-fill (Filled is terminal). Proved real teeth: temporarily broke
            reevaluate_open_orders with an early return before its loop, rebuilt, confirmed the new
            test aborted at assert(rec->status == OrderStatus::Filled), restored -- git diff after
            restoration clean, confirmed via a full clean rebuild and re-run. Full C++ suite (6
            binaries) and Python suite (909 passed, 1 skipped, unchanged -- no Python file touched)
            both pass. Does not add a market-hours check, a fill-rate model beyond maybe_fill()'s, or
            any change to the live UpstoxOrderGateway. Unlocked MFT-036 and MFT-044.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-027-2026-09-10.md`
  Verified: Trading Systems Eng role (Claude Code session)
```

```
- 2026-09-09 · MFT-109 · Replace the stubbed _greeks() in options_strategy_agent with real Greeks
  Evidence: docs/mft_readiness/evidence/mft-109-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            AGENT_TEST_MODE=true .venv/bin/python agents/layer6_strategy/options_strategy_agent.py --test
  Result:   Chose the real-implementation DoD outcome over the non-functional-marker one --
            data/research/black_scholes.py (A11b's model) was directly extensible: added put_delta,
            gamma, vega, theta_call/theta_put, and a single-leg implied_vol_from_price (only a
            straddle-combined-price solver existed before). Every new function verified against a
            central finite difference of the pricer it differentiates, not just internal
            consistency -- caught a sign error in a test's own finite-difference convention this way
            (the implementation was correct throughout). Traced the real data shapes before
            designing anything: positions from /internal/positions carry no strike/expiry/type, only
            the instrument master does (94,819 real option rows, confirmed by reading it directly);
            expiry is epoch milliseconds as a string, not a date; the master also carries 226
            type=INDEX rows including NIFTY/BANKNIFTY/FINNIFTY/MIDCPNIFTY, used to resolve an
            option's underlying to its real instrument_key (not a hardcoded string), then an exact
            key lookup in the live health snapshot for spot -- deliberately not the substring search
            basis_arb_monitor_agent.py already uses for the same purpose, which can mismatch
            BANKNIFTY as NIFTY (noted, not fixed there, out of this task's scope). Scoped explicitly
            to the 4 index underlyings this desk's own options research has ever covered, out of 242
            real underlyings in the master -- a position outside that scope is skipped and COUNTED
            (positions_skipped in _greeks()'s own return value), never silently zeroed. Full
            regression: 882 passed (843 + 39 new: 18 in test_black_scholes.py, 21 in a new
            test_options_strategy_agent.py), including the DoD's own named acceptance test verbatim
            -- a synthetic position with a known nonzero delta triggering a real hedge order end to
            end. Smoke-tested the real agent's --test path (exit 0); reverted the tracked
            hedge_orders.json/rolls.json it touched (pre-existing behavior, not new to this task)
            before staging. No new discovery filed -- the seventh task in a row this session to close
            without spawning one, and the last of this session's three flagged-Medium discoveries
            (MFT-104/105/109) is now closed.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-109-2026-09-09.md`
  Verified: Quant Researcher (Claude Code session)
```

```
- 2026-09-09 · MFT-092 · Formalize the core-edit authorization record
  Evidence: docs/mft_readiness/evidence/mft-092-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit/test_check_core_edit_authorization.py -v
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q (full suite)
  Result:   Phase 0's last open gate, blocking 19 backlog items directly (30 tagged [CORE-AUTH] in
            total). Read the DoD carefully -- "a written record per authorized core edit" is a
            per-item record, not one blanket record this task itself produces -- so this delivers
            the process, template, and CI enforcement mechanism only; no core/ or connectivity/ file
            touched by this task (verified via `git log --stat` across every commit this session
            made). Built docs/mft_readiness/core_edit_authorizations/{README.md,TEMPLATE.md} (What/
            Why/Approved by/When/PR fields; states explicitly that a Claude Code session must never
            fill in "Approved by" itself) and ops/scripts/check_core_edit_authorization.py, wired
            into .github/workflows/build-and-test.yml right after checkout: fails any diff touching
            core/ or connectivity/ that does not also add/update a matching record file in the same
            diff, diffed against `git merge-base origin/master HEAD` (not github.event.before, which
            is the all-zero sentinel on a branch's first push -- exactly what happened to this branch
            after PR #3 merged). 10 new unit tests on the pure evaluate() function (898 passed total,
            up from 888); the git-diff plumbing rehearsed against a disposable throwaway repo, three
            scenarios (touch core/ no record -> exit 1 naming the path; same + record added -> exit
            0; unrelated diff -> exit 0). Updated CLAUDE.md's Working Rules (this item's own
            evidence_paths) and SESSION_PROMPT.md's Protected Directories rule. Makes 19 items
            dependency-eligible; does NOT pre-authorize any of them -- each still needs its own
            record with a real named approval. Found and flagged (not fixed) a fifth instance of this
            backlog's protected-directory labeling gap: MFT-068 depends on MFT-092 and touches
            core/engine/trading_system.h:852 but carries no [CORE-AUTH] title marker.
  Commit:   5827d45
  Verified: Compliance Lead role (Claude Code session)
```

```
- 2026-09-09 · MFT-084 · Bind the internal API to loopback [CORE-AUTH]
  Evidence: docs/mft_readiness/evidence/mft-084-2026-09-09.md
  Authorization: docs/mft_readiness/core_edit_authorizations/mft-084.md
            (approved by Deepak Chauhan, Founder, 2026-09-09, before editing began)
  Command:  cmake --build build -j"$(nproc)" && ./build/prod_core_tests (+ 4 other C++ suites)
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q (full suite)
            manual: trading_firm --mode=paper --health-port 18099 --duration-sec 15, curl from
            loopback / a real LAN interface / the docker0 bridge IP
  Result:   The first [CORE-AUTH] item worked under MFT-092's new process, end to end. One-line fix
            (core/engine/InternalAPIServer.h:58, htonl(INADDR_ANY) -> htonl(INADDR_LOOPBACK)) --
            this server has no auth and serves killswitch/pause/resume/config-reload/order-cancel.
            Reading the surrounding deployment code before editing surfaced a real conflict outside
            this item's declared evidence_paths: ops/monitoring/prometheus.yml scraped
            trading-engine:8080 over the docker bridge network and docker-compose.yaml published
            8080:8080 to the host -- neither reaches a loopback-only bind inside a bridge-networked
            container. Put to the operator as a genuine design decision before writing code (four
            options); chose to fix docker-compose.yaml too, moving trading-engine/prometheus to
            network_mode: host (matching prometheus_exporter's existing pattern) and repointing
            prometheus.yml and the Grafana datasource config at loopback/a host-gateway alias
            accordingly. Manual verification with a control: loopback connect succeeded (200); a real
            LAN interface and the docker0 bridge IP both refused ("Couldn't connect to server");
            temporarily reverted the fix, rebuilt, confirmed the same LAN address WAS reachable
            pre-fix (proving the refusal is real, not an artifact); restored and rebuilt again before
            committing. Full C++ suite (5 binaries) and Python suite (898 passed) both unaffected.
            CI's own new MFT-092 authorization gate rehearsed against this exact diff. Did not add
            authentication (a materially larger change than declared; recorded as residual risk) --
            MFT-085 ("Shared-secret authentication on POST control verbs"), already in the backlog,
            is now dependency-eligible as the natural next step.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-084-2026-09-09.md`
  Verified: Trading Systems Eng role (Claude Code session)
```

```
- 2026-09-09 · MFT-085 · Shared-secret authentication on POST control verbs [CORE-AUTH]
  Evidence: docs/mft_readiness/evidence/mft-085-2026-09-09.md
  Authorization: docs/mft_readiness/core_edit_authorizations/mft-085.md
            (approved by Deepak Chauhan, Founder, 2026-09-09, before editing began)
  Command:  cmake --build build -j"$(nproc)" && ./build/prod_core_tests (+ 4 other C++ suites)
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q (full suite)
            manual: trading_firm --health-port <port>, curl POST killswitch across all four
              secret-configured/unconfigured x correct/wrong-header combinations
  Result:   Second [CORE-AUTH] item under MFT-092's process. POST verbs now require
            INTERNAL_API_SECRET (constant-time compare) before handler_ is ever invoked --
            checked entirely inside InternalAPIServer.h (no trading_system.h change needed,
            matches the DoD's own evidence_paths exactly) by gating on the HTTP method alone,
            so a future POST route can never accidentally ship unauthenticated. Unset secret
            fails CLOSED, not open. Found two more real callers of these routes while reading
            code before editing: ops/scripts/eod_shutdown.sh's raw curl POST is genuinely live
            (wired into full_stack_paper_eod.sh, documented in the runbook) -- fixed, a real
            regression avoided. agents/shared/fast_api_client.py's FastInternalAPIClient was
            INITIALLY misdescribed in an early draft as "used by process_optimizer.py" --
            rechecked properly (grepped every real caller, not a file-path string match) and
            corrected before finalizing: it has no caller anywhere in this repo today; fixed
            anyway for the accurate reason (closes a latent gap if it's ever revived), not the
            overstated one. Proved the new C++ test has real teeth: temporarily bypassed the
            check, confirmed the test caught it, restored before proceeding -- same discipline
            as MFT-104's audit test and MFT-084's control run. End-to-end verified against the
            real trading_firm binary, all four scenarios matching unit results exactly. Python
            tests use a real local stdlib HTTP server (no mocking library added, none pinned)
            to capture actual wire-level headers; caught and fixed a real mistake while writing
            them -- AGENT_TEST_MODE=true short-circuits every InternalAPIClient method before
            any network call, silently passing every assertion -- explicitly unset per-test,
            matching test_agent_base_force_real_run.py's precedent. Full suite 905 passed, 1
            skipped (an unrelated environment gap, see MFT-118), 3 deselected (up from 898).
            New discovery MFT-118 filed (Low, not fixed): FastInternalAPIClient crashes
            uncaught on construction wherever h2 is missing (confirmed on the unmodified tree);
            InternalAPIClient degrades silently to urllib instead, meaning the actively-used
            client has never realized httpx's real async benefit here.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-085-2026-09-09.md`
  Verified: Security Eng role (Claude Code session)
```

```
- 2026-09-09 · MFT-003 · Engine-level expiry gate in StartupValidator [CORE-AUTH]
  Evidence: docs/mft_readiness/evidence/mft-003-2026-09-09.md
  Authorization: docs/mft_readiness/core_edit_authorizations/mft-003.md
            (approved by Deepak Chauhan, Founder, 2026-09-09, before editing began)
  Command:  cmake --build build -j"$(nproc)" && ./build/prod_core_tests (+ 4 other C++ suites)
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q (full suite, unaffected)
  Result:   Third [CORE-AUTH] item under MFT-092's process. validate_connectivity() already loaded
            the live instrument master but never checked the specific configured instrument_keys
            against it. New free function instrument_expiry_status() mirrors MFT-002's own
            ops/scripts/pre_market_readiness.py::_instrument_status() exactly (absent-from-master
            and expired-in-place are the same failure; no expiry field, or an unparsable one, is
            always valid), exposed via a new public static
            StartupValidator::validate_instrument_expiry(report, instrument_keys, master) -- public
            and static specifically so it is testable without a live Upstox token, which the rest
            of validate_connectivity() needs before it ever reaches the instrument master.
            StartupValidator.hpp gained the method's declaration -- a necessary corollary beyond the
            DoD's own evidence_paths (same file pair, not a design fork worth pausing on). IST-vs-UTC
            date comparison matched to the Python reference exactly: both sides reduced to integer
            days-since-epoch, reusing the same +5:30 shift connectivity/session/session_manager.h's
            own ist_seconds_from_utc_epoch() already uses. Verified the real expiry field's on-disk
            shape (JSON string of decimal epoch-ms) against a real row in
            data/reference_data/instruments.json, and UpstoxInstrumentMaster::load_json()'s expected
            bare-array shape, before writing the test fixture. New prod_core_tests case (3 scenarios)
            proven to have real teeth: temporarily bypassed the check (if (true) return;), confirmed
            the test correctly aborted, restored before proceeding -- same discipline as
            MFT-104/084/085. Full C++ suite and Python suite (905 passed, 1 skipped, 3 deselected,
            unchanged -- no Python file touched) both pass. No manual/live-mode run: this DoD asks
            for a prod_core_tests case, not manual verification (unlike MFT-084), and the public
            static method exists precisely so a live token isn't needed to verify this.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-003-2026-09-09.md`
  Verified: Trading Systems Eng role (Claude Code session)
```

```
- 2026-09-09 · MFT-024 · Persist a monotonic client-order-ID sequence [CORE-AUTH]
  Evidence: docs/mft_readiness/evidence/mft-024-2026-09-09.md
  Authorization: docs/mft_readiness/core_edit_authorizations/mft-024.md
            (approved by Deepak Chauhan, Founder, 2026-09-09, before editing began)
  Command:  cmake --build build -j"$(nproc)" && ./build/prod_core_tests (+ 4 other C++ suites)
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q (full suite, unaffected)
            manual: trading_firm --config <order_sequence_path override> run twice, real binary
  Result:   Fourth [CORE-AUTH] item, first to hit a real architectural fork requiring an operator
            decision before any code was written. next_id_ (this item's own evidence_paths line)
            is not a plain counter -- submit() uses it directly as the index into a fixed 4096-slot
            array (kMaxOrders) and refuses every future order once next_id_ exceeds it, PERMANENTLY,
            across the deployment's entire history, not per session. Naively persisting next_id_
            itself, as the DoD's literal wording suggested, would have meant the whole system
            permanently locks out of submitting orders after 4096 cumulative orders ever placed.
            Put to the operator directly, three options, before writing any code: two separate
            counters (chosen) -- next_id_/the array completely untouched, a new independent,
            unbounded persisted counter added for the one thing needing cross-restart uniqueness;
            persist next_id_ and recycle the array via modulo (rejected -- real risk of two
            still-open orders aliasing onto the same array slot); persist next_id_ with a hard
            lifetime cap and manual reset runbook (rejected -- converts a rare structural limit into
            a recurring operational burden). Traced the actual consumer before assuming what needed
            persisting: UpstoxOrderGateway.cpp's sanitize_tag(intent.tag, id) appends the local id
            to the broker-facing tag Upstox receives -- that's the value that must never repeat, not
            the internal array index. New OrderRecord::persisted_sequence field and opt-in
            OrderManager::enable_persisted_order_sequence(path) allocate the second counter
            write-ahead (next value persisted via temp-file+atomic-rename before the current one is
            ever handed out). A real implementation bug was caught by the crash-restart test itself,
            not by inspection: the first version allocated the persisted value unconditionally even
            when persistence was never enabled, contradicting the field's own documented default of
            0 -- fixed by guarding the allocation behind persistence actually being enabled. Proved
            the test has real teeth: temporarily removed the persist-write call inside submit(),
            confirmed the restart test correctly caught the resulting reuse, restored before
            proceeding -- same discipline as MFT-104/084/085/003 (a first over-broad sed attempt at
            the bypass also broke an unrelated return statement into a syntax error, caught
            immediately by the next build failing to compile, fixed before the narrower intended
            bypass). Also verified end-to-end wiring against the real trading_firm binary (file
            created at real startup, no warnings, stable across two runs) -- confirms wiring only,
            since the default paper session emits no orders; counter advancement is already covered
            with real teeth by the unit tests. Full C++ suite and Python suite (905 passed, 1
            skipped, 3 deselected, unchanged) both pass. Does not implement full idempotent
            broker-side placement/reconciliation -- that is MFT-025, a separate larger item this
            completion directly unblocked.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-024-2026-09-09.md`
  Verified: Trading Systems Eng role (Claude Code session)
```

```
- 2026-09-09 · MFT-091 · Branch protection and required checks
  Evidence: docs/mft_readiness/evidence/mft-091-2026-09-09.md
  Command:  gh api --method PUT repos/ideepakchauhan7/Event-Street-desk/branches/master/protection
              --input - <<'EOF' {required_status_checks:{strict:true,checks:[{context:build-and-test}]},
              enforce_admins:true,required_pull_request_reviews:null,restrictions:null,
              allow_force_pushes:false,allow_deletions:false} EOF
            gh api repos/.../branches/master --jq '.protected'  (verification, read-only)
  Result:   A GitHub repository-settings change, not a code edit -- this session does not execute
            changes to a repo's security settings directly regardless of authorization, so the exact
            command was prepared and handed to the operator to run themselves. Required review on
            core/connectivity/risk was put to the operator directly rather than defaulted: the repo
            has exactly one collaborator, so a required-review rule with no bypass would deadlock
            every future merge to those paths. Operator's answer, verbatim: "i am the only one who
            while use build this whole so i think there is no need or this" -- explicit decision to
            skip required review, not a silently dropped DoD clause; no inert CODEOWNERS file added.
            Operator ran the handed-off command; this session verified independently rather than
            trusting an ambiguous terminal capture -- branches/master.protected went false -> true,
            required_status_checks.contexts=[build-and-test], strict=true, enforce_admins.enabled=
            true, allow_force_pushes/allow_deletions both false. Matches the intended settings
            exactly.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-091-2026-09-09.md`
  Verified: Platform Eng role (Claude Code session)
```

```
- 2026-09-09 · MFT-105 · Encrypt the plaintext OAuth token store in auth_token_agent.py
  Evidence: docs/mft_readiness/evidence/mft-105-2026-09-09.md
  Command:  cmake --build build -j"$(nproc)" && ./build/prod_core_tests (+ full C++ suite)
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            AGENT_TEST_MODE=true .venv/bin/python agents/layer2_connectivity/auth_token_agent.py --test
            AGENT_TEST_MODE=true .venv/bin/python ops/broker/upstox_health.py --test
  Result:   This item's own note called encrypt-vs-eliminate "a real design decision... with more
            surface area than a review task should absorb unilaterally." Read both sides of the
            architecture in full before asking: connectivity/upstox/UpstoxAuth.cpp's encrypted vault
            is read ONLY by core/startup/StartupValidator.cpp (a pre-live check) -- the live engine's
            actual order-gateway/feed resolves its access token from the environment once at process
            construction and never again, so the C++ vault is not really "the" live source of truth
            either; the Python plaintext file has exactly one other real reader
            (ops/broker/upstox_health.py); no crypto library was in agents/requirements.txt. Asked the
            operator with those specifics rather than picking silently -- encryption was chosen,
            explicitly accepting the new cryptography dependency. Built
            agents/shared/upstox_token_vault.py, a byte-compatible Python implementation of
            UpstoxAuth.cpp's exact AES-256-GCM/PBKDF2-HMAC-SHA256 scheme (200,000 iterations, tag
            stored separately from ciphertext to match OpenSSL's raw API), verified real
            cross-language interoperability empirically in BOTH directions via golden fixtures
            captured once from each side's actual implementation -- a new C++ test
            (tests/unit/prod_core_tests.cpp::test_upstox_auth_encrypted_token_vault; this class's
            encrypt/decrypt path had no test at all before this) decrypts a real Python-produced
            envelope, and a new Python test decrypts a real C++-produced one. auth_token_agent.py's
            _persist_token_response() now encrypts (refuses rather than silently falling back to
            plaintext with no secret); _load_token_doc() decrypts, and migrates a legacy plaintext
            file automatically on its next successful refresh without discarding a real refresh_token
            in the meantime. Fixed ops/broker/upstox_health.py's own file read as a direct
            consequence of this change (would have silently stopped preferring the file over the env
            var once the format changed), not a separate discovery. cryptography==50.0.1 pin
            validated via a genuinely fresh throwaway venv per MFT-073's own discipline. Full
            regression: 843 passed (814 + 29 new) plus the full C++ suite including the new interop
            test. Caught and reverted one real test-pollution instance (upstox_health.py --test wrote
            to the tracked agents/signals/broker_health.json) before staging. New discovery: MFT-117
            [CORE-AUTH] (a live engine has no mechanism to pick up a refreshed token during a running
            session; not urgent today since live mode has never run, dependency MFT-092).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-105-2026-09-09.md`
  Verified: Platform Eng (Claude Code session)
```

```
- 2026-09-09 · MFT-104 · Fix run_agent_cli's missing one-shot real-run mode fleet-wide
  Evidence: docs/mft_readiness/evidence/mft-104-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            AGENT_TEST_MODE=true .venv/bin/python agents/layer8_portfolio/capital_allocation_agent.py --test
            AGENT_TEST_MODE=true .venv/bin/python agents/layer8_portfolio/drawdown_control_agent.py --test
            .venv/bin/python agents/layer8_portfolio/drawdown_control_agent.py --force-real-run   (real refusal path)
  Result:   Started by explicit user direction, not normal-queue selection (this item had been flagged
            Medium/needs-a-44-agent-audit since MFT-005 opened it). Found a substantially complete,
            uncommitted implementation of this exact item already in the shared worktree -- 14 files
            modified, matching this item's DoD precisely (TOUCHES_CONTROL_PLANE flag, force_real_once(),
            run_agent_cli's --force-real-run/--i-accept-control-plane-risk) -- left by an offline peer
            session (confirmed via git status showing no corresponding commit and ListAgents showing five
            peer sessions, all offline, several named around this same MFT effort), not this session's own
            work. Read it in full before deciding to complete rather than discard: safety-conscious,
            matched this repo's own standing control-action rule, correctly left --test/--once/--run-once
            unchanged. Verified the true agent count first rather than trusting the existing "44" figure --
            the real count is 45 (46 files mention run_agent_cli, one only in a comment). Found and fixed
            two agents the existing 13-agent audit had missed: capital_allocation_agent.py
            (write_strategy_params()+reload_config(), the very file regime_detection_agent.py's own
            MFT-107 comment already cites as the correct gated pattern) and drawdown_control_agent.py
            (can reach a live trigger_killswitch(), the highest-stakes miss in the whole audit). Also found
            ConfigManager has a third write method, write_risk_limits, the original scope did not name; no
            current agent calls it, now in-scope via a dedicated test anyway. Wrote the test file the
            existing code comment already promised existed (test_agent_base_control_plane_audit.py) -- an
            AST-derived, receiver-agnostic re-check of all 45 agents' flags against what their source can
            actually reach; demonstrated it has real teeth by temporarily un-flagging one agent and
            confirming the test fails with the exact mismatch before restoring it (via Edit, not
            git checkout -- a first attempt at reverting the temporary edit with git checkout -- reverted
            the file all the way to its last COMMIT, wiping the new flag too, since the file already had
            other uncommitted changes; caught immediately by re-running the test, re-applied, recorded as
            a process note rather than silently corrected). Added 10 further behavioral tests
            (test_agent_base_force_real_run.py) pinning force_real_once()'s AGENT_TEST_MODE-clearing and
            market-hours-bypass-and-restore behavior, and run_agent_cli's refusal/acceptance/regression
            paths. Smoke-tested both newly-flagged agents' --test path (unaffected) and the new refusal
            path end-to-end against a real, unmodified control-plane agent (exit 2, safe since refusal
            precedes any run_once() call). Full regression: 814 passed (801 + 13 new). No new discovery
            filed -- the fifth task in a row this session to close without spawning one.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-104-2026-09-09.md`
  Verified: Platform Eng (Claude Code session)
```

```
- 2026-09-09 · MFT-061 · True cross-core SPSC benchmark or an explicit non-claim
  Evidence: docs/mft_readiness/evidence/mft-061-2026-09-09.md
  Command:  cmake --build build -j"$(nproc)" --target latency_regression
            ./build/prod_core_tests / test_fair_value_calc / test_regime_filter / test_slippage_model / test_india_transaction_costs
            ./build/latency_regression   (both with and without a second CPU available, via taskset)
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   Chose the real-benchmark DoD outcome over deleting the figure: fast::SPSCQueue in
            core/engine/FastPath.hpp is a genuine lock-free SPSC ring (atomic head/tail,
            acquire/release ordering) already safe for real cross-thread use. Added a second
            measurement to tests/perf/latency_regression.cpp: a producer std::thread and a consumer
            std::thread pinned to two distinct CPUs (refuses and prints SKIPPED rather than mislabel
            a same-core run when fewer than two CPUs are available -- tested explicitly via
            taskset -c 0), pushing/popping through the same SPSCQueue type the engine's real
            tick-to-trade path uses, reporting actual wall-clock handoff latency. Found and fixed a
            real ordering bug by running the binary rather than trusting the code read: main()
            already pins the calling thread to one CPU for the other benchmarks, so querying
            available CPUs AFTER that pin saw only one CPU even on this 16-core machine -- fixed by
            moving CPU discovery earlier. Guarded the TSC-backed clock against cross-core skew
            (unsigned-subtraction underflow, counted and excluded) and against the degenerate
            all-underflowed case (would otherwise silently read as an empty-percentile 0 ns pass;
            now fails explicitly). Measured: real cross-core figure is 28-49 million msg/sec (two
            orders of magnitude below the same-thread figure's 1.7-1.8 billion, the expected cost of
            genuine cache-line handoff), p99 handoff 19,214-75,319 ns across two CPU-pairing
            scenarios, both comfortably inside the deliberately loose 1,000,000 ns threshold. The
            pre-existing single-thread figure was left in place unchanged (already correctly
            labeled) as a compute-only baseline, not deleted. Full regression: all 5 C++ suites
            pass, latency_regression passes both with and without a second CPU, Python suite
            unaffected at 801 passed. No CMakeLists.txt change needed. No new discovery filed -- the
            fourth task in a row this session to close without spawning one.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-061-2026-09-09.md`
  Verified: Trading Systems Eng (Claude Code session)
```

```
- 2026-09-09 · MFT-113 · Refresh docs/research_status.md against CLAUDE.md's later entries
  Evidence: docs/mft_readiness/evidence/mft-113-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            grep -rln "research_status" tests/ agents/ data/  (zero hits -- not a fixture)
  Result:   Grepped CLAUDE.md for every dated research-log entry after the file's 2026-09-04
            cutoff and cross-checked each against research_status.md line by line rather than
            skimming for the two staleness points this item's own discovery notes named. Found
            substantially more, confirming its own sizing caveat. Most consequential: CLAUDE.md's
            later log reused the labels A12 and A13 for two real studies it actually ran (intraday
            variance premium, and cross-sectional intraday reversal on the widened 875/879-name
            lake) without checking research_status.md's own catalogue had already assigned those
            IDs to different, never-run ideas -- a silent ID collision. Renumbered the originals to
            A14/A15 and fixed every cross-reference (5 in the original file). Updated A8's status
            through three more stages CLAUDE.md recorded after 2026-09-04: the brokerage-model
            correction (2026-09-06), the survivorship-free pit_panel re-run making point_in_time
            PASS for the first time in the programme (2026-09-07), and gate defect #11 closing the
            confirmation route -- A8 is now 8/9 failing deflated_sharpe alone, blocked by a
            confirmed NSE data ceiling, not by unfinished research. Added the two missing studies to
            the Tier A table, a new Move 7 section (option-spread measurement), gate defects #10 and
            #11 to the open-defects table (eleven found, eleven fixed, not nine), corrected two stale
            data-requirements rows and one closed resumption trigger, added five missing
            infrastructure items to the lake inventory, split Tier B's B3 row into its done/not-done
            halves, and added two reusable lessons to section 7. Deliberately left Move
            4b/4c/A8c's own historical per-cell tables unchanged as the accurate record of how the
            candidate was found, adding only a pointer to where current numbers live. Documentation-
            only change -- no code, no core/connectivity, no config.yaml. Full regression unaffected:
            801 passed (unchanged from baseline). Also found and fixed the same staleness pattern in
            this session's own persistent project memory (outside this repo, not part of
            evidence_paths) -- recorded in the evidence file for completeness, no repo file changed
            as a result. No new backlog discovery filed -- the third task in a row this session to
            close without spawning one.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-113-2026-09-09.md`
  Verified: Quant Researcher (Claude Code session)
```

```
- 2026-09-09 · MFT-108 · Fix the pairs_research_agent / statistical_arb_agent field-name mismatch
  Evidence: docs/mft_readiness/evidence/mft-108-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            AGENT_TEST_MODE=true .venv/bin/python agents/layer6_strategy/statistical_arb_agent.py --test
  Result:   statistical_arb_agent.py's run_once() read each pair as pair.get("a") or pair.get("lhs") /
            pair.get("b") or pair.get("rhs"), but pairs_research_agent.py's own _analyze_pair()/
            _structural_fallback() always write {"pair": [a, b], ...} -- a two-element list under a
            single key, never those four other names -- so a/b were always None, every pair was
            silently skipped, and stat_arb_signals.json was always {"signals": []} regardless of what
            pairs_research_agent found. Fixed by reading pair.get("pair") first and unpacking a/b from
            a two-element list/tuple, keeping the old a/b/lhs/rhs read as an explicit fallback for a row
            shape no current producer emits rather than deleting it. pairs_research_agent.py needed no
            change -- its output was already correct; the defect was entirely in what the other agent
            expected. Neither file had any pre-existing test coverage; new tests/unit/
            test_statistical_arb_agent.py (4 tests) includes the DoD's own named acceptance test
            verbatim (a real pairs_research_agent.py-shaped row reaching
            data/analytics/cointegrated_pairs.json produces a non-empty stat_arb_signals.json entry
            when its z-score crosses a threshold), the mirror negative-z case, a missing-from-prices
            skip check, and a pin on the kept a/b fallback path. Re-ran the agent's existing --test CLI
            smoke path (same invocation MFT-079 already exercised for all 9 layer6_strategy agents);
            exit 0, the real run against the absent data/analytics/cointegrated_pairs.json produced
            only a ts_ns change in the tracked agents/signals/stat_arb_signals.json, reverted before
            staging per the MFT-107/112 test-pollution discipline. stat_arb.activation_allowed stays
            false in config.yaml, untouched -- this closes a data-wiring bug, not an activation
            decision. No new discovery filed (checked explicitly; the second task in a row this session
            to close without spawning one). Full regression: 801 passed (797 + 4 new).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-108-2026-09-09.md`
  Verified: Platform Eng (Claude Code session)
```

```
- 2026-09-09 · MFT-116 · Audit and fix bare python3 subprocess invocations across agents/*.py and ops/*.py
  Evidence: docs/mft_readiness/evidence/mft-116-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            grep -rn "\"python3\"" --include="*.py" agents/ ops/ data/  (zero hits, was 11 across 4 files)
  Result:   All 11 occurrences across the 4 files this session's own MFT-112 discovery named fixed,
            each with an individually-reasoned choice rather than a blind find-and-replace: sys.executable
            for the 7 sites in code that only ever runs already under the venv (orchestrator.py's
            per-agent smoke-test launch; session_manager.py's hermes-smoke launch and its 5-step EOD
            sequence -- both only ever driven via orchestrator.py's own daemon loop, which
            start_agent_orchestrator.sh already launches under .venv/bin/python per MFT-112); sys.executable
            for process_optimizer.py's 2 sites too (a currently-uncalled shared utility, fixed proactively
            per the single-interpreter policy -- confirmed zero current callers via repo-wide grep -- with
            its PYTHON_BIN override and unrelated pypy3 branch left intact); and an explicit
            VENV_PYTHON = REPO_ROOT / .venv/bin/python for stat_arb_validation_report.py's 2 sites, the one
            file of the four with no production caller at all (a standalone operator-launched report,
            matching MFT-111's identical fix to pre_market_readiness.py -- sys.executable would be unsafe
            there since nothing guarantees the launching interpreter is itself the venv one). None of the 4
            files had any pre-existing test coverage -- one new test file per module, 15 tests total, each
            carrying the AST-based reintroduction guard MFT-107/111/115 established plus a behavioral proof
            of the real argv at every site. session_manager.py's proof needed AGENT_TEST_MODE deliberately
            UNSET (its _run_script() no-ops under AGENT_TEST_MODE=true and would hide which argv was really
            built, the same trap MFT-107/115 already documented) -- made safe by stubbing
            config_manager.write_param()/alert()/asyncio.create_subprocess_exec() rather than touching real
            config.yaml or spawning a real process. Caught one grep-literalism risk before it shipped: the
            DoD's own acceptance test is a literal grep, not the AST walk MFT-107/111/115's regression tests
            use, and an early comment draft that quoted the old default verbatim would have reintroduced one
            hit from a comment rather than code -- reworded, same self-referential-match family as this
            session's earlier .gitleaksignore fix. No new discovery filed (checked explicitly; this is the
            first task this session to close without spawning one). Full regression: 797 passed (782 + 15
            new).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-116-2026-09-09.md`
  Verified: Platform Eng (Claude Code session)
```

```
- 2026-09-09 · MFT-115 · Stop unconditional config reload from reference_data_agent
  Evidence: docs/mft_readiness/evidence/mft-115-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   Removed the unconditional await self.api.reload_config() call from
            reference_data_agent.py's run_once() real-refresh branch, matching MFT-107's fix to
            the identical defect in regime_detection_agent.py exactly -- this agent never writes
            config.yaml, only data/reference_data/instruments.json, so a just-wrote-config gate
            would always be false. 4 new tests target the real-refresh branch directly (every
            pre-existing test in the file ran under AGENT_TEST_MODE=true, which short-circuits
            before reaching that branch at all, so none of them could have caught this or proven
            the fix): direct non-call pin via a recording stand-in for agent.api, with
            AGENT_TEST_MODE unset (monkeypatch.delenv, auto-restored) and URLS emptied so no
            network call is ever attempted; an output-unchanged check; and an AST-level guard
            (walks ast.Attribute nodes, not source text) against the call being silently
            reintroduced. Scope discipline: the other four reload_config() call sites MFT-107's
            own notes flagged as unaudited were NOT re-audited here either -- this item covers
            reference_data_agent.py specifically, the one citation MFT-107 actually found wrong.
            Full regression: 782 passed (779 + 3 new).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-115-2026-09-09.md`
  Verified: Platform Eng (Claude Code session)
```

```
- 2026-09-09 · MFT-112 · Audit and fix bare python3 invocations across ops/scripts/*.sh
  Evidence: docs/mft_readiness/evidence/mft-112-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            bash -n against every ops/scripts/*.sh file (batch sweep, zero failures)
            grep -c "python3 " ops/scripts/*.sh (before: 79 across 33 files; after: 0 hits --
              only os_optimize.sh's one documented exception remains, which the grep pattern with
              trailing space does not even count as a match once explained)
  Result:   32 of 33 flagged files fixed (79 of 79 occurrences). 19 files already sourced
            common.sh (added PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"); 12 files had their own
            inline ROOT_DIR/cd pattern (same fix against that file's own root variable);
            market_data_recording_status.sh had no root resolution at all and needed a new,
            distinctly-named REPO_ROOT (it already used "ROOT" for something else). Checked every
            heredoc's imports before assuming pure-stdlib bodies were lower-risk -- found real
            third-party (yaml) and real repo-module (agents.shared.models.model_health) imports
            inside heredocs, confirming the interpreter-drift risk applies there too, not just to
            -m/.py invocations. Two nested subprocess launches found INSIDE heredocs
            (start_agent_orchestrator.sh, start_stat_arb_paper_session.sh -- both spawn a
            persistent background daemon via a literal "python3" argv element) fixed with
            sys.executable rather than a bash variable, since that code runs as Python, not bash --
            matching the pattern agent_self_test.sh's heredoc already used correctly before this
            task started. ONE deliberate, documented exception: os_optimize.sh (bare-metal OS/
            kernel tuning, no repo dependency, often runs before .venv exists on a fresh host --
            forcing the venv path would break exactly the scenario it is for). Smoke-tested 6
            representative scripts end-to-end against the real venv (temporarily symlinked in from
            the main checkout, gitignored, removed after) -- every one succeeded or failed only on
            a data-absence reason intrinsic to this worktree, never on a broken interpreter/module
            path. Caught and reverted a real side effect from that testing before staging anything
            (research_data_coverage.sh overwrote its own tracked signal file), matching the
            discipline MFT-107's test-pollution catch established one task ago. Full regression:
            779 passed (unaffected -- no .py file touched). New discovery: MFT-116 (the same
            defect one layer up, inside agents/*.py and ops/*.py files that shell out to bare
            python3 -- 4 files, 11 occurrences, out of this item's own scope).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-112-2026-09-09.md`
  Verified: Platform Eng (Claude Code session)
```

```
- 2026-09-09 · MFT-111 · Fix the remaining bare python3 call in pre_market_readiness.py
  Evidence: docs/mft_readiness/evidence/mft-111-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   Added REPO_ROOT (factored out of the existing sys.path.append(...) call) and VENV_PYTHON
            (resolved absolute against REPO_ROOT, not a relative path, so the subprocess finds the
            right interpreter regardless of invocation cwd) near the top of
            ops/scripts/pre_market_readiness.py, and replaced the bare "python3" argv element in
            run_readiness()'s orchestrator_test subprocess call with it. 3 new tests (none existed for
            run_readiness() before): VENV_PYTHON resolution, a REPO_ROOT sanity check, and an
            AST-level guard against a bare "python3" string constant anywhere in the module (not a
            text search -- the fix's own comment and the shebang both legitimately mention the
            string, matching the technique MFT-107's own test established one task ago). Deliberately
            did not call run_readiness() directly in a test -- real side effects (writes
            agents/reports/pre_market_readiness_*.json among others), disproportionate for a one-line
            fix and the exact class of pollution MFT-107's test caught. Full regression: 779 passed
            (776 + 3 new).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-111-2026-09-09.md`
  Verified: Platform Eng (Claude Code session)
```

```
- 2026-09-09 · MFT-107 · Stop unconditional config reload from regime_detection_agent
  Evidence: docs/mft_readiness/evidence/mft-107-2026-09-09.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   Removed the unconditional await self.api.reload_config() call entirely from
            regime_detection_agent.py's run_once() -- traced reload_config() end to end first
            (internal_api_client.py -> POST /internal/config/reload -> core/engine/trading_system.h's
            real ConfigReloader) to confirm it is a genuine live-engine control action, not a local
            no-op. The agent never writes config.yaml, only agents/signals/market_regime.json, so a
            just-wrote-config gate (the DoD's stated fallback) would always be false -- removed rather
            than gated, per the DoD's own "otherwise removed entirely" clause. New test file (none
            existed before), 4 tests: the direct non-call pin (via a recording stand-in for agent.api,
            since AGENT_TEST_MODE already makes the real client's reload_config() a safe no-op that
            would hide whether it was CALLED), the same pin on the regime-change branch specifically,
            a check the actual output is unchanged, and an AST-level guard (walks ast.Attribute nodes,
            not source text -- the fix's own explanatory comment mentions reload_config by name).
            DISCREPANCY FOUND: MFT-107's own DoD cited reference_data_agent.py as "the pattern already
            used correctly" (gated reload_config()) -- verified by reading that file, and it is NOT:
            same unconditional call, no config.yaml write behind it, identical defect. Not fixed here
            (out of this item's own evidence_paths); split to new item MFT-115. Full regression:
            776 passed (772 + 4 new).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-107-2026-09-09.md`
  Verified: Platform Eng (Claude Code session)
```

```
- 2026-09-08 · MFT-090 · Release tagging, artifact provenance, and SBOM (partial — see Result)
  Evidence: docs/mft_readiness/evidence/mft-090-2026-09-08.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            bash -n ops/scripts/cut_release.sh
  Result:   Two of three DoD clauses complete. (1) Tagged releases: convention (annotated tag
            release-<UTC timestamp>-<short sha>) plus ops/scripts/cut_release.sh -- refuses a dirty
            tree (exit 3), refuses to double-tag a commit (no-op, exit 0), --dry-run mode, never
            pushes. Verified end-to-end in a scratch git repo: dirty-refusal, clean dry-run, real tag
            creation with embedded provenance in the tag message, and duplicate-tag no-op -- all four
            scenarios actually run, not just read from source. (3) SBOM generated in CI: Python
            CycloneDX 1.4 via pip-audit (reused from MFT-089, no new tool -- 48 components, 4.5s) plus
            a labeled C++/system apt-package inventory (honestly not called a CycloneDX SBOM -- no
            such C++ scanner exists here and adding one, e.g. syft, is out of this task's scope), both
            plus build_provenance.json uploaded as a CI artifact every run. (2) Build hash recorded in
            every session evidence pack: NOT fully satisfiable -- the session evidence pack itself is
            MFT-083's own deliverable and MFT-083 is Not started (depends on MFT-082 depends on
            MFT-101, the M1 milestone). Built the reusable mechanism instead
            (agents/shared/build_provenance.py, 7 new tests against real temporary git repos) and
            recorded it in the one place that exists today (the CI SBOM artifact). Wiring it into the
            actual pack split to NEW item MFT-114, dependency-gated on MFT-083, following the MFT-014
            precedent from earlier this session (split rather than silently marked Done or left stuck).
            Status set to `In progress`, not `Done`. Full regression: 764 passed (757 + 7 new). Also
            corrected a genuine backlog-hygiene gap while selecting this task: both dependencies
            (MFT-073, MFT-089) were Done well before this session, but MFT-090 had never been surfaced
            in any prior session's eligible-task list.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-090-2026-09-08.md`
  Verified: Platform Eng (Claude Code session)
```

```
- 2026-09-08 · MFT-018 · Formally retire the A3 quote-recording proposal
  Evidence: docs/mft_readiness/evidence/mft-018-2026-09-08.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   CLAUDE.md's 2026-09-07 entry already stated the conclusion; this task's real job was
            finding where in the repo it had NOT been struck from despite that. Found
            docs/research_status.md -- the repo's own "next moves" working list -- still carried
            the A3 quote-recording idea live in four places: the "Move 2b" short-recording
            proposal (tagged "fallback, no longer urgent" rather than retired), the Tier A
            strategy table's A3 row ("Unresolvable without quote data"), the L1/L2-quotes row in
            the data-requirements summary (listing "A3 verdict" as something quotes would
            unblock), and the "what would justify resuming the alpha search" list (stating a
            measured spread alone would make A3 "a live candidate"). All four struck using the
            file's own ~~text~~ convention, each with the six-of-nine-gates reasoning inlined
            rather than only cross-referenced, so the retirement is legible without opening
            CLAUDE.md. Also corrected a stale gate count found in passing (A3's row said REJECT
            3/7; current gate count is nine, so REJECT 3/9). data/research/spread_estimator.py
            (the task's other evidence_paths entry) inspected and left untouched -- it is
            evidence for the conclusion, not a place the retired proposal lives. Full regression:
            757 passed (doc-only change; run to confirm nothing reads these files as fixtures).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-018-2026-09-08.md`
  Verified: Quant Researcher (Claude Code session)
```

```
- 2026-09-08 · MFT-013 · Re-run historical DQ gate and document promote-signal discipline
  Evidence: docs/mft_readiness/evidence/mft-013-2026-09-08.md
  Command:  systemd-run --user --scope -p MemoryMax=4G --quiet .venv/bin/python
              -m data.research.historical_data_quality_gate --lake-root <real lake>
              --unit {days,minutes} --interval 1 [--promote-signal]
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   Grew well beyond re-run-and-document. First real minutes-unit run FROZE THE HOST
            MACHINE (confirmed by the operator directly) -- DayStats kept a set[str] of every
            timestamp seen per instrument-day, ~1M objects x up to 375 retained strings each at
            real 879-instrument scale, tens of GB never released. Fixed with a fixed-width int
            bitmask keyed on minute-of-day (stats already keyed by date, so minute-of-day is the
            only remaining distinguishing info), cross-checked bit-for-bit identical against the
            original algorithm on a real subset before trusting it. Full minutes result: PARTIAL,
            879 instruments, 344,053,677 bars, day_coverage 0.9993, peak RSS under 1GB (was: froze
            a 15GB machine). Re-running the SAME fix against the days lake found a SECOND memory
            cost -- 2,460 instruments x 11 years is ~6.6M DayStats objects (6.5x the minute lake's
            ~1M) -- every object eagerly allocated an empty fallback set costing ~1.4GB for a field
            almost nothing uses; made lazy, peak RSS on a real subset dropped 1.17GB to 821MB
            (-31%). Full days result: PARTIAL, 2460 instruments, 4,304,541 bars, day_coverage 0.9628
            (documented illiquid-tail scoping artifact). Its own artifact
            research_historical_data_quality_days_1.json -- the ranker's own second
            DATA_QUALITY_PATHS fallback, never once written in this repo's history -- now exists.
            Asked mid-task whether the audit could be parallelized: implemented and measured
            ProcessPoolExecutor across instruments (correctness proven byte-identical at
            workers=1 vs 4), found it made everything WORSE on the real lake (110-115% CPU, slower
            wall time, more memory) because the bottleneck is pickling hundreds of thousands of
            DayStats objects through IPC, not compute -- REVERTED rather than shipped a --workers
            flag that only hurts, documented as a dead end in the function's own docstring.
            Governance rule added to CLAUDE.md (who/when for --promote-signal, plus the
            days-unit-fallback nuance) and ACTED ON: promoted the corrected minutes result as
            canonical, replacing a stale RESEARCH_CLEAN/alpha_allowed=true claim (12 instruments,
            2026-08-30) with the true PARTIAL/false -- MORE conservative, not less. Full suite 757
            passed (752 baseline + 5 net new), 0 failed. No core/connectivity touched, no
            config.yaml change. Discovery: 79 bare python3 calls across 33 ops/scripts/*.sh wrapper
            scripts, filed as MFT-112.

- 2026-09-08 · MFT-014 · Market-data recorder integrity monitoring [IN PROGRESS -- NOT DONE]
  Evidence: docs/mft_readiness/evidence/mft-014-2026-09-08.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python ops/scripts/pre_market_readiness.py --test --skip-latency
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   The DoD's two clauses split on a real fault line. Disk-headroom preflight check: DONE --
            added check_disk_headroom() to pre_market_readiness.py (config.yaml-driven path, walks up
            to the nearest existing ancestor since the recorder creates its dated subdir lazily,
            env-var-configurable threshold stated as conservative/unmeasured), 6 new tests, rehearsed
            against the real repo (49.83GB free, PASS). Metric+alert-rule half: BLOCKED, not attempted
            with a workaround. Read the actual code rather than assumed a simple wiring job:
            MarketDataRecorder::dropped() never reaches Metrics::dropped_messages at all (only a
            DIFFERENT component, the async logger, gets added, once, at shutdown) -- AND even the
            pre-existing dropped_messages field is invisible on the live /metrics endpoint regardless,
            because trading_system.h::render_prometheus_metrics() (confirmed wired to the real GET
            /metrics route) is a hand-duplicated, incomplete re-implementation that has diverged from
            infrastructure/metrics/prometheus_server.h::PrometheusMetricsServer -- which already emits
            dropped_messages/reconnects/book_gaps/stale_feed_events/malformed_messages/heartbeats/
            soft_limit_warnings but is NEVER INSTANTIATED anywhere outside its own header and its own
            isolated unit test (prod_core_tests.cpp), so that test passing is false confidence. Both
            gaps live in core/engine/trading_system.h -- protected, not named in this task's own
            evidence_paths, no [CORE-AUTH] marker on its title -- a FOURTH instance of the
            MFT-010/032/053 backlog-hygiene gap, caught mid-task this time. Split off as MFT-110
            [CORE-AUTH] (depends on MFT-092) rather than touching core/ or adding an inert rule with
            nothing to key on. Second discovery: a residual bare python3 subprocess call MFT-073's doc
            sweep didn't catch (a hardcoded argv list, not a markdown example) -- filed as MFT-111, not
            fixed inline. Full suite 752 passed (746 baseline + 6 new), 0 failed. No core/connectivity
            touched, no config.yaml change. STATUS SET TO In progress, NOT Done -- the DoD's first
            clause is genuinely unmet and structurally blocked, not a corner cut.

- 2026-09-08 · MFT-019 · Snapshot and archive current corpus state
  Evidence: docs/mft_readiness/evidence/mft-019-2026-09-08.md
  Command:  .venv/bin/python ops/scripts/archive_alpha_corpus_snapshot.py
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   Built a small re-runnable script (not a one-off dump) that imports
            rank_candidates() directly, so the snapshot is always freshly computed rather
            than trusting whatever sat in the gitignored agents/proposals/ranked_candidates.json.
            Checked the data-quality gate first (RESEARCH_CLEAN, alpha_allowed true), so the
            run is real, not the BLOCKED_DATA_QUALITY placeholder. Result: 109 backtest_*.json
            files resolve to 107 unique candidates (2 superseded by re-run), 14 families, 0
            promotable (104 REJECT, 3 MORE_RESEARCH) -- matches CLAUDE.md's 2026-09-07 A13 entry
            exactly, confirming the hand-transcribed number was right, though only by luck since
            nothing before this enforced it. point_in_time fails 106 of 107, the single most
            common gate failure. Archived to agents/reports/alpha_corpus_snapshot_20260908.json,
            force-added past agents/reports/'s gitignore rule -- following the exact precedent
            already set by agents/reports/kill_switch_fire_drill_20260811.md rather than
            inventing a new archiving mechanism. Small correction made while building it:
            gate_failure_tally was built sorted worst-first in Python, but write_json serializes
            with sort_keys=True so the file reorders alphabetically regardless -- fixed the
            comment to describe what actually survives to disk. 3 new unit tests against
            build_snapshot() directly. Full suite 746 passed (743 baseline + 3 new), 0 failed.
            alpha_candidate_ranker.py itself not modified. No core/connectivity touched, no
            config.yaml change.

- 2026-09-08 · MFT-079 · Mark inert strategy agents
  Evidence: docs/mft_readiness/evidence/mft-079-2026-09-08.md
  Command:  for agent in arbitrage_agent market_making_agent momentum_agent options_strategy_agent
                          statistical_arb_agent pairs_research_agent basis_arb_monitor_agent
                          intraday_mr_agent regime_detection_agent; do
              AGENT_TEST_MODE=true .venv/bin/python agents/layer6_strategy/${agent}.py --test
            done   (all exit 0)
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   Checked the exact count rather than "about 11": agents/layer6_strategy/ holds 10
            agent modules + __init__.py; 9 of 10 referenced a strategy strategy_factory.h
            cannot construct, signal_generation_agent.py (generic indicators, no strategy
            claim) correctly untouched. None needed archiving -- every one computes
            something real. Added agents/shared/strategy_capability.py mirroring
            strategy_factory.h::is_supported_strategy() so is_constructible() tracks the C++
            factory's actual state rather than a hardcoded literal (4 new tests). Each of the
            9 agents now emits strategy_constructible via that function. regime_detection_agent
            needed more: its LLM-fallback default asserted market_making/arbitrage were
            "enabled" every 30 minutes with no ground-truth check -- enabled_strategies is now
            filtered through is_constructible(), raw proposal kept visible as
            requested_enabled_strategies. SCOPE EXTENSION recorded explicitly: the declared
            evidence_paths didn't include ops/monitoring/live_dashboard.py, but the DoD's
            "dashboards no longer show them as live" clause needed it -- its render_strategies()
            fallback panel rendered a DATA-READINESS flag as a green "ON" marker for
            pairs/basis_arb/intraday_mr, plus an orphan "etf_arb" label backed by no agent at
            all. Fixed to check is_constructible() first; now shows ADV/OFF, etf_arb dropped
            entirely, style changed bright_green -> yellow. Three real defects found while
            reading these agents, flagged not fixed as new items MFT-107 (unconditional
            reload_config() every 30 minutes from regime_detection_agent, violating the
            standing config-reload safety rule), MFT-108 (statistical_arb_agent /
            pairs_research_agent field-name mismatch -> stat_arb_signals.json always empty),
            MFT-109 (options_strategy_agent's _greeks() stub always returns zero, delta-hedge
            alert path unreachable) -- each a different defect class than capability-labeling.
            All 9 agents smoke-tested individually, --test mode, exit 0; each written JSON
            inspected directly to confirm the field lands; test-run side effects on tracked
            agents/signals/*.json fixtures reverted before commit. Full suite 743 passed (739
            baseline + 4 new), 0 failed. No core/connectivity touched, no config.yaml change.

- 2026-09-08 · MFT-057 · Add latency_regression and perf_bench to CI
  Evidence: docs/mft_readiness/evidence/mft-057-2026-09-08.md
  Command:  cmake --build build -j"$(nproc)" --target latency_regression perf_bench
            ./build/latency_regression   (exit 0)
            ./build/perf_bench            (exit 0)
  Result:   Read both binaries' source before wiring either in, not just their names.
            latency_regression.cpp is a real gate -- assert_latency() exits 20 on a p99
            threshold breach, a separate SPSC throughput check exits 21. perf_bench.cpp
            has NO threshold anywhere and always returns 0 -- observational only, cannot
            fail this step; stated in a workflow comment so "added to CI" is not misread
            as both being gates. Neither needed a CMakeLists.txt change (no
            EXCLUDE_FROM_ALL, both already build under the existing unconditional build
            step). New "Run latency and performance benchmarks" CI step added right
            after the existing C++ test suites step. Rehearsed both locally: every
            latency_regression stage far inside its threshold (tick_parse 47ns vs
            5000ns limit) -- consistent with CLAUDE.md's 2026-09-05 note that these
            thresholds are deliberately loose, which this task's DoD does not ask to
            change ("at current thresholds"). Both complete in well under a second.
            Full regression: 5 existing C++ test binaries still exit 0, Python suite
            739/0. No core/connectivity touched, no config.yaml change, no
            CMakeLists.txt change.

- 2026-09-08 · MFT-089 · CI dependency and security scanning
  Evidence: docs/mft_readiness/evidence/mft-089-2026-09-08.md
  Command:  pip install pip-audit; pip-audit -r agents/requirements.txt  (twice: existing venv + fresh venv)
            gitleaks detect --source . -v --report-format json --report-path report.json  (first run, 3 findings)
            gitleaks detect --source . -v  (after .gitleaksignore added, exit 0)
  Result:   Checked PROGRESS.md's own flagged risk first -- runtime/upstox_token.enc is gitignored
            and never committed, no high-entropy/JWT/AWS-key-shaped literal anywhere in tracked
            source, MFT-088's "sample"/"sample2" fixtures too short/low-entropy to trip a generic
            rule. Added pip-audit (PyPA's own tool, no GitHub-Advanced-Security dependency this
            private repo can't assume is licensed) as a CI step against agents/requirements.txt --
            clean both against the existing pinned venv and a from-scratch one. Added the plain
            gitleaks v8.30.1 CLI (checksum-verified download; NOT the gitleaks-action wrapper,
            which needs a paid license for org-owned repos -- this repo is personal-account-owned
            today, which is a fragile thing for CI to depend on) over full repo history
            (fetch-depth:0 added to checkout, 103 commits, ~9s). First run found 3 false positives
            from the generic-api-key rule -- none were the token-vault format anyone guessed:
            a FUTURES_KEY instrument-identifier constant, agents/.env.example's deliberately-blank
            credential template lines, and an instrument_key_v2 CSV-header literal in
            UpstoxInstrumentMaster.cpp. Verified each against current source, suppressed by exact
            fingerprint in new .gitleaksignore (reason stated for each), not by weakening the rule
            -- re-run clean, exit 0. Both new steps rehearsed verbatim as CI will run them (fresh
            dirs, no pre-existing binaries). Scope: Python deps only, not the C++ toolchain's apt
            packages (no pinned manifest to audit; out of this task's declared evidence_paths).
            Discovery: MFT-032 ("Margin-check parity in the paper path") names
            connectivity/gateway/execution_gateway.h in evidence_paths with no [CORE-AUTH] marker
            on its title -- a third instance of the MFT-010/MFT-053 backlog-hygiene gap, flagged
            not fixed. Full suite unaffected: 739 passed, 0 failed. No core/connectivity touched,
            no config.yaml change.

- 2026-09-08 · MFT-073 · Pin Python dependencies and set a single-interpreter policy
  Evidence: docs/mft_readiness/evidence/mft-073-2026-09-08.md
  Command:  python3 -c "import pandas,numpy,pyarrow; print(...)" vs .venv/bin/python -c "..."
            .venv/bin/pip install -r agents/requirements.txt --dry-run
            (fresh throwaway venv) pip install -r agents/requirements.txt; run 3 test files
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   Measured the drift live rather than assuming it: system python3 has pandas
            2.1.4/numpy 1.26.4/pyarrow 24.0.0, .venv/bin/python has pandas 3.0.5/numpy
            2.4.4/pyarrow 25.0.1 -- major-version disagreement. Rewrote agents/requirements.txt
            with exact == pins against .venv's set (the canonical research interpreter per
            CLAUDE.md's own words), adding pyarrow and consolidating pytest in from CI's
            separate install line. Validated via a genuinely FRESH throwaway venv -- exact
            version match, real tests pass, venv deleted after. Found and fixed the same
            python3-vs-venv inconsistency in 4 more docs beyond the 3 named evidence paths:
            agents/README.md told developers to create a venv named .venv-agents, which does
            not exist anywhere and is not gitignored (only .venv/ is); README.md, AGENTS.md (9
            occurrences), and CLAUDE.md's own canonical Build/Test/Run block (likely the exact
            command its own history says two interpreters once disagreed about) all used bare
            python3. Fixed all four. Deliberately did NOT rewrite CLAUDE.md's historical
            research-log entries. Self-critical finding recorded rather than quietly fixed:
            this session's own MFT-001/103 evidence used bare python3 for agent scripts,
            inconsistent with this policy -- not retroactively edited, since doing so would
            misrepresent history the same way. Full suite unaffected, 739/0 (dependency and
            documentation change only).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-073-2026-09-08.md`
  Verified: Platform Eng (session operator)

- 2026-09-08 · MFT-088 · Secret-handling review
  Evidence: docs/mft_readiness/evidence/mft-088-2026-09-08.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit/test_auth_token_agent.py -v
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            git log --all --diff-filter=A --name-only | grep -x '\.env'
            git log --all -p | grep for a literal secret value ever assigned to any enumerated env var
  Result:   NOT a clean review -- enumerated every secret-bearing env var from .env.example, found and
            triaged all 31 files referencing any of them, read and traced every value-handling one.
            FINDING 1 (fixed): auth_token_agent.py wrote the full OAuth token bundle to
            runtime/upstox_token.json in PLAINTEXT with default permissions, while the C++ engine's
            own vault (UpstoxAuth.cpp, runtime/upstox_token.enc) is AES-256-GCM encrypted at 0600.
            Fixed with the same 0600 restriction (not encryption -- that is a bigger design decision,
            tracked as MFT-105). Factored the write into a standalone _persist_token_response() so it
            is testable without mocking the network call. FINDING 2 (not fixed, needs MFT-092): three
            call sites in connectivity/ embed the full raw Upstox response body into thrown exception
            messages that reach stderr or the log file -- tracked as MFT-106, since this codebase
            already has a safer, narrower-field pattern in data/research/expired_instruments.py that
            connectivity/ does not follow. FINDING 3 (informational, no fix possible): Telegram bot
            token is in a URL, inherent to Telegram's own Bot API, mitigated by blanket exception-
            swallowing. Everything else confirmed clean, including a full git-history check for any
            ever-committed secret value (zero found) -- not just current file contents. 3 new tests
            pin the permission fix. Full suite 736/0 -> 739/0.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-088-2026-09-08.md`
  Verified: Security Eng (session operator)

- 2026-09-08 · MFT-103 · Create an isolated paper-session config for diagnostics
  Evidence: docs/mft_readiness/evidence/mft-103-2026-09-08.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit/test_prepare_paper_smoke_config.py -v
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            python3 ops/scripts/prepare_paper_smoke_config.py
            ops/scripts/paper_smoke_session.sh
            ./build/trading_firm --config=<generated> --duration-sec=1 --health-port=0
  Result:   full_stack_paper_session.sh confirmed to be the wrong integration point (its own
            prepare_paper_strategy_scope() writes to config.yaml via --apply-config; its
            validate_config() hard-requires active_strategy==market_making, unconstructible
            per the factory) -- built ops/scripts/prepare_paper_smoke_config.py instead,
            mirroring the already-established prepare_stat_arb_paper_config.py pattern.
            Dynamically resolves a live instrument key each run from paper_strategy_scope.json,
            reusing MFT-002's own _instrument_status() classifier -- never hardcodes a key.
            Found and fixed before it could bite: the current scope is F&O-only and paper_smoke
            sends qty=1 regardless of lot size, which enforce_fo_lot_size would reject --
            disabled that flag in the generated config only, mirroring prepare_stat_arb's
            identical existing exception. 12 new tests pass, including the DoD's literal
            config.yaml:observe_only==true canary. Confirmed the generated config loads in the
            real trading_firm binary (reached the no-credentials failure at exit 3, not a parse
            error, with zero network calls -- resolve_upstox_access_token only reads local env
            state). config.yaml diff empty throughout. Full suite 724/0 -> 736/0. Deliberately
            did NOT launch the engine -- printed but did not execute the launch command,
            respecting MFT-101's scope boundary.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-103-2026-09-08.md`
  Verified: Trading Ops (session operator)

- 2026-09-08 · MFT-005 · Automated instrument-master staleness alert
  Evidence: docs/mft_readiness/evidence/mft-005-2026-09-08.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit/test_reference_data_agent.py -v
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            python3 agents/layer3_data/reference_data_agent.py --test
            python3 agents/layer3_data/reference_data_agent.py --run-once
  Result:   Architectural correction found before implementing: ops/monitoring/alerts/rules.json
            scrapes the C++ engine's live /metrics and cannot inspect an on-disk file's age --
            used AgentBase.alert() instead (same mechanism clock_sync_agent.py/feed_health_agent.py
            already use). Added check_staleness() (WARN 30h/CRITICAL 72h, env-var configurable,
            missing-file also CRITICAL), called first in run_once() so it fires under
            AGENT_TEST_MODE with no network access. Traced the real production invocation path
            before touching the CLI: the orchestrator drives this agent directly via
            agent.start()/_run_loop_fallback(), never through this file's __main__ -- so the CLI
            fix (bespoke main(), --run-once now performs a REAL refresh, mirroring
            instrument_universe_agent.py's pattern) is isolated and does not touch production
            scheduling. 9 new tests pass (one test-design mistake caught and fixed along the
            way -- an exact-boundary fixture raced real wall-clock time). Black-box confirmed via
            real subprocess: --test correctly ran the check before the network-skip (confirmed via
            the agent's own log); --run-once genuinely advanced instruments.json's ts_ns via a
            real fetch. Full suite 715/0 -> 724/0.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-005-2026-09-08.md`
  Verified: Platform Eng (session operator)

  DISCOVERY RECORDED: the CLI defect fixed above (no CLI-safe one-shot real run) is shared by
  all 44 agents using agents.shared.agent_base.run_agent_cli, not just this one. Fixing the
  shared helper has much wider blast radius than this task's scope -- tracked as MFT-104
  rather than folded in here unaudited. See BACKLOG.csv.

- 2026-09-08 · MFT-048 · Delete the third cost model in firm_management
  Evidence: docs/mft_readiness/evidence/mft-048-2026-09-08.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit/test_full_reconcile.py
            tests/unit/test_india_costs.py -v
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            AGENT_TEST_MODE=true python3 ops/{reconciliation/full_reconcile,tax/tax_tracker,
            compliance/sebi_monitor}.py --test
  Result:   Scope widened beyond the backlog's listed evidence_paths: found 2 more real
            callers of transaction_costs not named there (ops/tax/tax_tracker.py,
            ops/compliance/sebi_monitor.py) -- deleting the function without fixing them
            would have broken both with ImportError. Added costs_for_fills() to the
            canonical data/research/india_costs.py (keeps rates+aggregation in one place);
            all 3 real callers now build (order_key,side,notional) tuples inline and call
            it directly. Ported the old once-per-order brokerage semantics correctly --
            verified explicitly (single order/2 fills, same order/3 partial fills, 2
            distinct orders) before writing tests, since a naive per-fill port would have
            over-counted brokerage. transaction_costs() fully removed from
            firm_management.py (confirmed via hasattr() and a repo-wide grep for the bare
            name). 4 new tests in test_full_reconcile.py pin cost_summary() to the
            canonical rate constants, not a literal, so the two cannot silently drift
            apart again. test_india_costs.py (C++ cross-check) unaffected, 14/14 pass.
            Full suite 711/0 -> 715/0.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-048-2026-09-08.md`
  Verified: Platform Eng (session operator)

- 2026-09-08 · MFT-037 · Fail-closed config loading
  Evidence: docs/mft_readiness/evidence/mft-037-2026-09-08.md
  Command:  cmake --build build -j4 && ./build/prod_core_tests (+ 4 other C++ suites)
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
            Black-box: ./build/backtest_runner --config <malformed|missing|valid>
  Result:   Inventoried all 6 call sites of load_config() before changing it.
            5 already had a top-level try/catch (core/engine/main.cpp,
            force_reload_config, upstox_live_feed.cpp, backtester/main.cpp,
            optimizer/main.cpp) -- verified by reading each, none in core/ or
            connectivity/ touched. The 1 real gap, ConfigReloader's hot-reload
            path (infrastructure/, not protected), fixed to propagate on first
            load but catch-and-refuse on a hot reload -- keeps last-known-good
            config rather than crashing the ~1Hz live loop or silently
            swapping in defaults. load_config() now throws std::runtime_error
            on open/parse failure. 3 new C++ tests added, all pass. Black-box:
            backtest_runner now exits 1 with a clear message on a missing or
            malformed config.yaml; a valid config still loads (confirmed via a
            different, expected downstream message, not a load_config error).
            Full C++ suite green, Python suite unaffected at 711/0.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-037-2026-09-08.md`
  Verified: Platform Eng (session operator)

- 2026-09-08 · MFT-004 · Regenerate approved universe and paper strategy scope
  Evidence: docs/mft_readiness/evidence/mft-004-2026-09-08.md
  Command:  python3 agents/research/instrument_universe_agent.py --run-once
            python3 agents/research/paper_universe_tuner.py
            AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit -q
  Result:   Pre-check finding: instrument_universe_agent.py's own CLI does NOT
            share reference_data_agent.py's forced-test-mode bug (confirmed by
            reading its bespoke main()/_run_cli(), not assumed) -- --run-once
            performs a real run. data/universe/approved_trading_universe_latest.json:
            tier_a_core 0 -> 23 rows, index_futures 0 -> 4 rows. paper_strategy_scope.json
            policy.source_mode: active_instrument_ranking_fallback ->
            approved_trading_universe. Both target tests pass. Full suite:
            710 passed/1 failed -> 711 passed/0 failed -- every test failure the
            original 2026-09-07 audit found is now resolved. config.yaml
            untouched (config_update: NOT_APPLIED_REVIEW_ONLY on both runs, no
            --apply-config passed) -- MFT-002's instrument_expiry preflight
            still correctly blocks, confirmed unaffected as expected.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-004-2026-09-08.md`
  Verified: Trading Ops (session operator)

- 2026-09-08 · MFT-002 · Pre-session instrument expiry preflight
  Evidence: docs/mft_readiness/evidence/mft-002-2026-09-08.md
  Command:  AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit/test_pre_market_readiness.py -v
            AGENT_TEST_MODE=true python3 ops/scripts/pre_market_readiness.py --test --skip-latency
  Result:   Added check_instrument_expiry()/_instrument_status() to
            ops/scripts/pre_market_readiness.py — treats absent-from-master and
            expired-in-place as the same failure, per MFT-001's finding. 13 new
            unit tests pass (expired / absent / valid / boundary / malformed-input
            cases, plus a regression test against the real committed config.yaml
            that currently and correctly asserts FAIL). End-to-end: script now
            exits 10 (non-zero) with "instrument_expiry" in blockers against
            today's real config. Full suite: 697 passed/1 failed -> 710 passed/1
            failed, zero regressions (the 1 failure is unchanged, MFT-004's scope).
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-002-2026-09-08.md`
  Verified: Platform Eng (session operator)

- 2026-09-08 · MFT-001 · Refresh Upstox instrument master
  Evidence: docs/mft_readiness/evidence/mft-001-2026-09-08.md
  Command:  ReferenceDataAgent().run_once() invoked directly (see evidence file for why
            --run-once/--test could not be used — recorded as a new finding under MFT-005)
  Result:   data/reference_data/instruments.json ts_ns 2026-05-22 05:53 UTC -> 2026-09-08
            03:46:35 UTC; 154,397 -> 118,705 rows, all segments present (NSE_FO, NSE_EQ,
            NSE_COM, MCX_FO, BCD_FO, NCD_FO, BSE_EQ, BSE_FO, indices). Re-checked
            config.yaml:instrument_keys against the new master: 19/23 absent, 0 expired-
            in-place, 4 live -- confirms MFT-002/004 are still required and unaffected in
            scope. Side effect: `pytest tests/unit -q` moved 696 passed/2 failed (audit
            baseline) -> 697 passed/1 failed; test_instrument_universe_agent now passes.
  Commit:   see `git log --oneline -- docs/mft_readiness/evidence/mft-001-2026-09-08.md`
            (a self-referencing exact SHA can't be embedded in its own commit;
            not chasing that further — the commit is uniquely findable by path)
  Verified: Trading Ops (session operator)
```

Every completed task must be appended here with: date, ID, exact evidence (test output, command run, commit SHA, or artifact path), and who verified it. Format:

```
- YYYY-MM-DD · MFT-0NN · <title>
  Evidence: <exact command or artifact path>
  Result:   <what it showed>
  Commit:   <sha>
  Verified: <role>
```

---

## Pre-existing Evidence (context, not backlog completion)

Recorded so prior work is not lost. **None of this closes a backlog item.**

- **2026-08-11 — Operator kill-switch fire drill: PASS.** `agents/reports/kill_switch_fire_drill_20260811.md`. Ran `ops/scripts/kill_switch.sh` against a live `trading_engine`; `event_street_kill_switches_total` 0→1 and `event_street_risk_locked` 0→1 within ~2 s. **Superseded for gate purposes** — it used a mock feed and an idle strategy, and every engine change since invalidates it. MFT-042 re-runs it; MFT-043 repeats it under a live feed with open orders.
- **2026-09-05 — Paper smoke run.** `logs/paper_smoke/` (trades.log 14,987 B, metrics.csv). Demonstrated `strategy → OrderIntent → gateway → RiskGate → OMS → fill` end to end on a synthetic replay: 2 orders, 1 fill, 98 amends over two runs under conservative fill flags. Not a live-feed session and not evidence for MFT-101.
- **2026-09-07 — Audit baseline test run.** Build clean; `prod_core_tests`, `test_fair_value_calc`, `test_regime_filter`, `test_slippage_model`, `test_india_transaction_costs` all pass. `latency_regression` passes (tick_parse p99 47 ns, full_pipeline 179 ns). Python suite: 696 passed, 2 failed — `test_instrument_universe_agent.py` and `test_paper_universe_tuner.py`, both on `approved_trading_universe.index_futures == []`. **Superseded by MFT-001 (2026-09-08): now 697 passed, 1 failed** — see Completed Tasks above.
- **Last live-feed paper session on record:** 2026-05-18, 12 messages (`logs/system.log`). `logs/trades.log` and `logs/risk.log` are 0 bytes. `runtime/upstox_paper_validation_sessions.jsonl` does not exist — **0 of 5 required sessions.**

---

## Standing Constraints for Every Session

1. Paper mode only. Never enable live trading or place a real/sandbox order.
2. Never weaken a risk control. Every risk change in this plan is a tightening.
3. `config.yaml: observe_only` stays `true`. Diagnostics use the isolated session config (MFT-103).
4. `core/` and `connectivity/` edits require an MFT-092 authorization record first.
5. One task per session. Do not start dependent work early.
6. Evidence or it did not happen.
