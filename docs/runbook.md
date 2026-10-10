# Runbook

This runbook is for operating VOID SYSTEMS in dev and paper modes. Live execution remains locked in this build until a real execution-report stream is connected and validated through the same OMS, risk, and PnL path.

## Pre-Market Checklist

Run from `/home/deepak/void-systems`. For a live-feed **paper** session, check the session config (the validation launcher generates an isolated copy): `mode=paper`, `paper_trade=true`, `use_live_feed=true`, `enable_live_execution=false`, `execution_reports_enabled=false`, and the intended instrument and strategy scope. Keep `config.yaml` unchanged for a diagnostic session. Confirm the Upstox access token is fresh for today; sandbox acknowledgement evidence also needs `UPSTOX_SANDBOX_ACCESS_TOKEN`.

1. Build and run the core checks.

   ```bash
   cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF
   cmake --build build -j2
   ./build/prod_core_tests
   ```

2. Run the read-only paper preflight. It checks credentials by presence only, config and approved scope, instrument expiry, recording-disk headroom, internal health, feed artifacts, and the last sandbox-probe artifact. `--test` skips an active sandbox probe; `--skip-latency` skips the latency binary. It writes `intelligence/agents/reports/pre_market_readiness_YYYYMMDD.json` with `status`, `blockers`, `warnings`, and per-check details. A warning needs review; a blocker exits nonzero.

   ```bash
   .venv/bin/python infrastructure/ops/scripts/pre_market_readiness.py --test --skip-latency
   ```

3. For a counting paper validation session, preview the launcher before market open. This checks the token and build and launches nothing. The launcher refuses uncommitted ops/shared Python code, then runs the session from a clean committed checkout; it does not use uncommitted engine edits.

   ```bash
   infrastructure/ops/scripts/start_paper_validation_session.sh --dry-run
   ```

`infrastructure/ops/scripts/pre_live_check.sh` is a separate live-start gate. It updates `previous_day_pnl_reconciled` from a same- or prior-day clean, broker-backed report before the C++ validator; a missing, stale, paper-only, or unclean report blocks it. Do not use this live gate as the paper preflight.

## Upstox Authentication

After completing the Upstox login redirect, exchange the auth code:

```bash
./build/trading_firm --config=config.yaml --upstox-auth-code <code-from-redirect>
```

The command stores the access token encrypted at `upstox_token_file`. For sandbox order testing, export the sandbox token generated from the Upstox developer portal:

```bash
export UPSTOX_ACCESS_TOKEN=<sandbox-token>
export UPSTOX_SANDBOX=true
```

## Upstox Paper Validation

Phase 7 requires five full normal-market sessions using real Upstox market data and internal paper execution. The default window length is `22500` seconds, matching 09:15-15:30 IST. The validation runner waits for the next eligible weekday 09:15 IST start when `UPSTOX_WAIT_FOR_MARKET=true`, which is the default.

```bash
infrastructure/ops/scripts/start_paper_validation_session.sh   # before 09:15 IST, token refreshed in .env
```

It builds `trading_firm` and `prod_core_tests` from a clean git worktree of the committed `HEAD` (`~/.cache/void-systems/validation-src`, reused so rebuilds are incremental), refuses to launch while `infrastructure/ops/scripts/` or `intelligence/agents/shared/` Python has uncommitted changes, and records `engine_commit` in each manifest record — an evidence session never runs uncommitted code. `--dry-run` does all of that and launches nothing; run it the evening before. It runs `upstox_paper_validation.sh` as its own systemd user unit (`void-paper-session`), so the session survives the terminal, the app that started it, or a desktop restart (2026-09-22 and 2026-09-24 sessions died with the process group that launched them).

`pnl_reconciled` is measured after each session by `infrastructure/ops/scripts/paper_pnl_reconcile.py`: journal fills must match `trades.log`, and independent realized P&L after product-specific Indian costs must match the engine. Open lots also need fresh recorded marks for daily P&L; missing marks or carried positions without prior-close marks leave the result incomplete. `UPSTOX_PNL_RECONCILED` is ignored. The separate daily report from `infrastructure/ops/reconciliation/full_reconcile.py` records `total_costs`, `net_pnl`, and `reconciliation_status`; a paper-only result is evidence, not broker reconciliation. `reconnect_test_passed` is measured too (MFT-144, MFT-066): it is `true` only when a passing reconnect-drill report (below) was recorded inside the session's window **and** metrics show `reconnects > 0` and `malformed_messages == 0`. A session without a drill records `false` and fails the validator; `UPSTOX_RECONNECT_TEST_PASSED` is ignored. `token_valid_through_session` replaced the declared `token_refresh_test_passed` (MFT-067, approved 2026-09-26). It is measured by `infrastructure/ops/scripts/token_validity.py`, and `UPSTOX_TOKEN_REFRESH_TEST_PASSED` is ignored. It is `true` only when the token's own `exp` claim falls after the session's end and no authentication failure (HTTP 401/403, `UDAPI100050`) was logged inside the session. An Upstox token lasts until 03:30 the next morning, so **refresh the token each morning before 09:15**. A token from the day before dies at 03:30. Once per campaign, run the token expiry drill in a non-counting session: `.venv/bin/python infrastructure/ops/scripts/token_expiry_drill.py`. It starts an observe-only paper engine with a fake token and checks that the engine stays safe, places no orders, and writes no token to any log. Its report goes to `intelligence/agents/reports/token_drill/`.

### Reconnect drill (MFT-066), once per validation session

While the session runs, and before 15:15 IST, from the repo root:

```bash
.venv/bin/python infrastructure/ops/scripts/reconnect_drill.py --dry-run
```

This prints the socket it would cut: `trading_firm`'s busiest established `:443` socket, which is the market-data websocket. Then run it for real:

```bash
.venv/bin/python infrastructure/ops/scripts/reconnect_drill.py
```

It captures `/metrics`, `/internal/{health,positions,orders}`, and runs `sudo ss -K` on that one socket (you type the sudo password). It then polls until the engine counts a reconnect and 100 more messages arrive (timeout 180 s), captures the same state again, and writes `intelligence/agents/reports/reconnect_drill/<UTC ts>.json`. It passes when a reconnect is observed, the feed resumes, and no malformed messages appear in the window. Exit 0 means passed and 1 means failed. The engine's `Disconnect` path and the handler's reconnect backoff are what get exercised, and nothing in the engine is drill-aware.

Until MFT-145 lands, Upstox `market_info` frames at 15:15–15:30 count as malformed, so a full session's `malformed_messages` is never 0 and `reconnect_test_passed` stays `false` even after a passing drill.

Preview the planned session windows without building or connecting:

```bash
UPSTOX_PAPER_DRY_RUN=true infrastructure/ops/scripts/upstox_paper_validation.sh
```

The script writes per-session stdout and metrics under `logs/upstox_validation/`, appends validation evidence to `runtime/upstox_paper_validation_sessions.jsonl`, and then runs:

```bash
./build/trading_firm --config=config.yaml --validate-upstox-paper-manifest runtime/upstox_paper_validation_sessions.jsonl
```

Validation acceptance checks:

- every session ran for at least `paper_validation_min_session_seconds`
- no session crashed
- the session observed at least one feed reconnect with no malformed messages (`reconnect_test_passed`, from metrics; never declared)
- `token_valid_through_session` is measured true
- risk tests passed through `prod_core_tests`
- kill-switch latency is below `paper_validation_kill_switch_us` — measured by `prod_core_tests` through `POST /internal/killswitch` (`runtime/kill_switch_report.json`, max of 10 runs); `UPSTOX_KILL_SWITCH_US` is ignored and a missing report fails the gate. Since MFT-135 the live feed wakes the engine after 25 ms without a message, so a live kill waits at most ~25 ms on top of `kill_switch_us`; the manifest records `idle_polls` (> 0 shows that path ran) beside `avg_inter_tick_gap_us`
- `pnl_reconciled` is measured true
- feed-to-signal latency is within `paper_validation_feed_to_signal_us`
- each session recorded at least one Upstox sandbox broker ack and its slowest (`broker_ack_max_us`) is within `paper_validation_broker_ack_us`; that key defaults to 0, which fails validation until the Head of Trading sets it (MFT-140). In-process signal-to-order time, averaged over every gateway call (`gateway_ops`, MFT-136), is printed as a warning above `paper_validation_signal_to_order_us`, not a failure

For a dry operational rehearsal, lower `UPSTOX_PAPER_SESSIONS` and `UPSTOX_PAPER_SESSION_SECONDS` and set `UPSTOX_WAIT_FOR_MARKET=false`, but do not use that shortened manifest for live readiness.

After each session, check `systemctl --user status void-paper-session`, the generated run directory's `validation.out`, the matching row in `runtime/upstox_paper_validation_sessions.jsonl`, `intelligence/agents/reports/reconciliation_YYYYMMDD.json`, and the journal-side `pnl_reconciliation.json`. The wrapper archives `runtime/evidence_packs/<session_id>/manifest.json` with metrics, logs, data quality, reconciliation, measured clock offset, and build provenance. Its `complete` field means the artifacts were captured; inspect their verdicts separately before accepting the session. The wrapper appends one manifest row per day and defers the five-session validator until enough rows exist; a successful one-day exit is not five-session acceptance.

**Second-person walkthrough for this runbook:** ask a reviewer to follow the pre-market checks above, inspect `/internal/health` and `/internal/risk_metrics` against the health guidance below during an authorized paper session, then trace one manifest row to its evidence pack, metrics, P&L, and reconciliation artifacts. Record the reviewer, date, session ID, and any corrections in the session evidence. A document edit alone does not complete this operational check.

## Pre-Live Startup Gate

Every live startup runs `StartupValidator` before the trading system is constructed. The standalone operator command is:

```bash
infrastructure/ops/scripts/pre_live_check.sh
```

The C++ gate can also be invoked directly:

```bash
./build/trading_firm --mode=live --config=config.yaml --pre-live-check
```

The gate aborts on any failed check:

- OAuth token missing, invalid, or expiring within 30 minutes
- Upstox REST profile ping failure
- Upstox WebSocket tick check delivers zero messages
- instrument master missing or stale beyond one day
- risk limits, DLL, fat-finger, or max order sanity missing
- kill-switch dry run fails or exceeds the configured latency threshold
- available margin cannot be fetched or is below the configured threshold
- broker reports unreconciled open positions
- previous-day PnL reconciliation flag is not set
- log files are not writable
- disk free space is below `startup_min_disk_free_bytes`
- NTP synchronization is not confirmed
- `cpu_core` is missing or CPU pinning fails

## Phase 10 Latency Profile

Run the local latency profile after any feed, gateway, risk, OMS, or config change:

```bash
ops/scripts/profile_latency.sh
```

The script builds release binaries, runs `perf_bench`, fails if Upstox payload serialization exceeds `VOID_SYSTEMS_MAX_UPSTOX_PAYLOAD_NS`, and runs `perf stat` when available. For memory diagnostics:

```bash
VOID_SYSTEMS_RUN_VALGRIND=true ops/scripts/profile_latency.sh
```

Live-host tuning checklist:

- deploy live tests in AWS Mumbai `ap-south-1` or Azure Central India
- set `cpu_core` to the isolated trading core
- keep `pre_resolve_dns=true` and `dns_cache_ttl_sec` at a stable intraday TTL
- tune `socket_busy_poll_us` only after checking host kernel permissions and CPU budget
- keep the Upstox WebSocket persistent across the session
- use the pre-live gate after any DNS, kernel, or host-affinity change

## Startup

Preferred local startup:

```bash
ops/scripts/start.sh
```

The script builds the engine and starts paper mode with the internal agent API and health endpoint on port `18081`. Override defaults with:

```bash
VOID_SYSTEMS_CONFIG=config.yaml VOID_SYSTEMS_MODE=paper VOID_SYSTEMS_HEALTH_PORT=18081 ops/scripts/start.sh
```

Direct startup:

```bash
./build/trading_engine --mode=paper --config config.yaml --health-port 18081
./build/trading_firm --mode=paper --config=config.yaml --health-port 18081
```

Replay startup:

```bash
./build/trading_engine --mode=paper --config config.yaml --replay data/market_data/prod_replay.jsonl --health-port 18081
```

Docker startup:

```bash
docker compose -f ops/docker/docker-compose.yaml up --build
```

## India Market Session Controls

The engine classifies the current IST session on every book event when live mode, live-feed paper, or `enforce_india_market_hours=true` is active.

- 09:00-09:08: pre-open order collection; strategies enter pre-open mode and cancels are blocked.
- 09:08-09:15: pre-open matching; strategies stay non-quoting.
- 09:15-15:30: normal market; order placement is allowed. **Since 2026-08-03 cash stocks with derivatives stop continuous trading at 15:15 and close by auction** (orders 15:20–15:30, limit-only from 15:25, within ±3% of the 15:00–15:15 VWAP; matching 15:30–15:35). The engine does not model this yet (MFT-228).
- 15:20: EOD flatten cancels open orders and submits reduce-only flatten orders.
- 15:25: intraday square-off repeats cancel and flatten.
- 15:45: the feed sink refuses new messages so the Upstox stream exits cleanly.

For deterministic rehearsal of a specific session branch, set `session_time_override_seconds` in a local config copy. Do not commit an override other than `-1`.

## Health Checks

For a script-managed full-stack paper session (port `18081`), use:

```bash
infrastructure/ops/scripts/full_stack_paper_status.sh
```

For any running paper engine, use its actual health port (`18140` for `start_paper_validation_session.sh`):

```bash
curl -fsS http://127.0.0.1:18140/healthz
curl -fsS http://127.0.0.1:18140/internal/health | jq '{ok,mode,paper_trade,strategy,gateway,paused,risk_locked,feed_stale,last_tick_timestamp,messages,orders,fills}'
curl -fsS http://127.0.0.1:18140/internal/risk_metrics | jq '{risk_locked,paused,intraday_pnl_paise,daily_loss_limit_paise,flatten_pending,portfolio}'
curl -fsS http://127.0.0.1:18140/metrics
```

`/healthz` and `/readyz` return plain `ok` when the API responds; they do not prove feed freshness or trading readiness. During an active live-feed paper session, confirm `mode=paper`, `paper_trade=true`, the intended `strategy` and `gateway`, increasing `messages`, `feed_stale=false`, and no unexpected `paused` or `risk_locked` state. `last_tick_timestamp` is nanoseconds since the Unix epoch; `tick_count_per_minute` and `feed_quality.currentts_regressions` help diagnose a quiet or poor feed. Compare `intraday_pnl_paise` with the daily loss limit; `daily_pnl_paise` includes delivery positions. Check `flatten_pending` before declaring a flatten complete. A healthy HTTP response alone does not clear a failed preflight or paper-validation gate.

The session should produce these logs under its run directory (or `logs/` for a direct process):

- `logs/system.log`
- `logs/trades.log`
- `logs/risk.log`
- `logs/errors.log`
- `logs/latency.log`
- `logs/metrics.csv`

The terminal should end paper acceptance with a summary similar to:

```text
VOID SYSTEMS paper session complete
messages=42 orders=8 fills=8 metrics=logs/metrics.csv
```

## Shutdown

For script-managed local sessions:

```bash
ops/scripts/stop.sh
```

For a foreground direct process, send `SIGINT` once and let the process drain logs. If it does not exit, preserve `logs/` before a stronger signal.

For Docker:

```bash
docker compose -f ops/docker/docker-compose.yaml down
```

## Manual Kill Switch

Trigger the operator-side kill switch flag:

```bash
ops/scripts/kill_switch.sh
```

The script writes `runtime/kill_switch.flag` (path configurable via `kill_switch_flag_path` in `config.yaml`). A running `trading_engine`/`trading_firm` process polls this path roughly once per second (same cadence as config hot-reload) and, on finding it, drives the same kill path already used by the DLL auto-trigger and the `POST /internal/killswitch` endpoint — this stops a currently running live or paper session, not just the next session's pre-start gate. Remove the flag file before starting a new session; startup scripts also check for it as a pre-start gate and will refuse to start while it exists. The in-process risk kill switch is also triggered automatically by DLL breaches and is enforced by `RiskGate`.

**What every kill path does (MFT-152 step 5, 2026-09-26):**
- trigger the kill switch (every order blocked);
- cancel all orders;
- flatten **intraday** positions;
- **freeze a delivery book, without selling it**. The portfolio lock is set with the kill's reason (see § Portfolio Lock), and paced delivery orders are dropped.

To liquidate the delivery book, call `POST /internal/portfolio/flatten` with `{"reason": "..."}`. It cancels all orders, flattens everything in each position's own product, keeps the book locked, and logs the caller. Dumping a 100-name delivery book at market is itself the largest risk, which is why it is a deliberate act and not a reflex. With no delivery position, a kill behaves exactly as before.

**Pending flattens (MFT-156).** A flatten cannot reach a position whose symbol has no valid book yet, which is common just after a restart. Such a position is not skipped silently:
- the engine logs `flatten_pending` (risk log, WARN) with the symbol and cause;
- it lists the position under `flatten_pending` / `flatten_pending_symbols` on `GET /internal/risk_metrics`;
- it flattens that one symbol when its first valid book arrives (`flatten_pending_done`).

A kill, an EOD flatten or a portfolio liquidation is **complete only when `flatten_pending` is 0**. If a symbol stays pending (no ticks: suspended, illiquid, or not subscribed), close it by hand at the broker and record it.

After any kill-switch event:

1. Confirm open orders are cancelled in `logs/trades.log`.
2. Confirm reduce-only flatten orders are emitted in paper mode for **intraday** positions. Delivery positions stay, locked, unless you called `POST /internal/portfolio/flatten`.
3. Confirm `void_systems_kill_switches_total` and `void_systems_risk_locked` from `/metrics`.
4. Do not restart until positions, marks, and risk limits are reconciled.

## Connectivity Loss

1. Check system and error logs.

   ```bash
   tail -n 100 logs/system.log
   tail -n 100 logs/errors.log
   ```

2. Check feed health counters.

   ```bash
   grep -E 'reconnects|stale_feed_events|book_gaps|malformed_messages' logs/metrics.csv
   curl -fsS http://127.0.0.1:18081/metrics | grep -E 'reconnects|stale_feed|book_gaps|malformed'
   ```

3. If `use_live_feed=true`, confirm `UPSTOX_ACCESS_TOKEN` is present in the process environment and that no malformed-frame counter is increasing rapidly.

4. Keep live execution disabled until the feed has been stable through replay or paper soak.

5. For Upstox v3, check that the authorized WebSocket URL can be retrieved and the subscription mode matches `upstox_market_data_mode`.

## DLL Or Risk Breach

1. Inspect `logs/risk.log` for the first reject or DLL event.

   ```bash
   tail -n 200 logs/risk.log
   ```

2. Confirm the engine stopped increasing orders.

   ```bash
   grep -E 'orders|fills|cancels|reject' logs/metrics.csv
   ```

3. Confirm paper flatten behavior if positions were open.

   ```bash
   grep -E 'emergency_flatten|fill|cancel' logs/trades.log
   ```

4. Reconcile `void_systems_realized_pnl_paise`, `void_systems_unrealized_pnl_paise`, `void_systems_daily_pnl_paise`, and `void_systems_max_drawdown_paise`.

5. Restart only after desk approval and a clean replay acceptance.

## Portfolio Lock (delivery book, MFT-152 step 4)

**What it is.** A delivery book (a strategy with `execution_profiles: portfolio`) is locked when any of these holds:
- its equity falls `portfolio_max_drawdown_pct` of capital below its **persisted peak**;
- it falls `portfolio_max_day_loss_pct` below the IST day's baseline;
- delivery positions exist but the limits are unset.

**What the engine does.** RiskGate rejects every delivery order with `PORTFOLIO_RISK_LIMIT`. The strategy can neither buy nor sell, and **nothing is liquidated**: the book is frozen for review. The log shows `portfolio_lock_triggered` (CRITICAL) with the reason. The lock, peak and baseline live in `portfolio_state_path` (default `runtime/portfolio_risk_state.json`) and survive a restart. An unreadable state file locks the book.

**Review, then act:**
1. **Continue:** `POST /internal/portfolio/acknowledge`. This clears the lock and re-bases peak and day baseline to the current equity; the caller's address is logged. It also drops any sale still pending from a portfolio flatten (`flatten_pending_dropped`): the review decided to keep the book.
2. **Exit:** liquidate deliberately. Reduce-only flatten orders still pass.

**Do not** edit or delete the state file to clear a lock. That erases the peak, and the audit trail with it.

**Calibration:** `docs/mft_readiness/evidence/mft-046-portfolio-limits-2026-09-26.md`. The limits deliberately freeze rather than sell: every liquidating stop tighter than ~50% would have sold into a market-wide drawdown historically.

## Fill Rate Anomaly And Passive Strategies

Pre-trade risk enforcement in `RiskGate` evaluates execution quality via `RejectReason::FillRateAnomaly` (`risk/pretrade/risk_gate.h:94-98`).

### The Rule
Once 20 or more orders have been submitted (`submitted_ >= 20`), the engine computes:
$$\text{fill\_rate} = \frac{\text{fills\_}}{\text{submitted\_}}$$
If $\text{fill\_rate} < \text{min\_fill\_rate}$ (configured default: `0.05` / 5%), all subsequent orders (except reduce-only orders) are rejected with `RejectReason::FillRateAnomaly`.

### Interaction With Passive Strategies
- **Passive / Maker Strategies**: Passive execution places resting limit orders inside or away from the touch, rather than crossing the spread immediately.
- **Historical Paper Defect**: Prior to MFT-027, paper execution evaluated matching only once at initial order submission (`submit_impl()`). Resting orders in paper mode never filled, permanently fixing `fills_ = 0`. As a result, any passive strategy tested in paper mode was spuriously rejected with `FillRateAnomaly` upon reaching its 21st order.
- **MFT-027 Resolution**: `PaperExecutionGateway::reevaluate_open_orders()` now re-evaluates all open orders against every incoming L2 book snapshot under strict price-through semantics (`limit_fill_requires_price_through = true`). When market prices move through the resting limit price, orders fill and register via `risk_.record_fill()`, keeping `fill_rate` healthy for viable passive strategies.

### Operational Guidance
1. **Detection**:
   - Check Prometheus metrics: `void_systems_rejects_total{reason="FILL_RATE_ANOMALY"}`.
   - Inspect `logs/risk.log` for `REJECT reason=FillRateAnomaly`.
2. **Quiet / Stationary Market Regimes**:
   - If running passive execution diagnostics or market-making strategies in non-trending or wide-spread regimes where resting orders naturally wait longer to fill, `min_fill_rate` may trigger prematurely.
   - **Hot Reload Action**: Operators can safely edit `min_fill_rate` in `config.yaml` while the engine is running:
     ```yaml
     # Set to 0.0 to disable fill-rate anomaly checking during passive diagnostics
     min_fill_rate: 0.0
     ```
   - Setting `min_fill_rate: 0.0` disables only the fill-rate anomaly rejection; all other pre-trade gates (`max_position_qty`, `max_gross_exposure`, `daily_loss_limit`, `fat_finger`, `circuit_breaker`) remain strictly active.

## Basket Replay Sessions (MFT-102, MFT-143)

**What they are.** The five MFT-102 sessions replay the frozen a2mom forward holdout's basket through the paper engine as a held delivery book (MFT-141 route, MFT-142 basket and criteria).
- The diagnostic `basket_replay` is paper only. It is not a strategy and never appears in `strategy_registry`.
- A campaign lives in `runtime/basket_replay/<decision_date>/`: `basket.json`, one shared `order_fill_journal.jsonl`, `portfolio_risk_state.json`, `sessions/<stamp>/`, and a report per session in `reports/`.

**Each trading morning (before 09:15 IST), from a real terminal, after refreshing the Upstox token:**

```bash
infrastructure/ops/scripts/basket_replay_session.sh                 # sessions 1, 2, 4
infrastructure/ops/scripts/basket_replay_session.sh --kill-drill    # session 3
infrastructure/ops/scripts/basket_replay_session.sh --liquidation   # session 5
```

**What the wrapper does:**
- detaches into a `systemd --user` scope in its own session (`setsid`, no controlling terminal) and inhibits sleep, so the session survives the shell and the app that launched it (a scope alone did not: 2026-09-28 15:12);
- loads `.env`;
- runs `basket_replay.py prepare`, which reads the latest hash-verified ledger row, builds the basket once per campaign, and writes an isolated session config. `config.yaml` is never modified;
- runs one `upstox_paper_validation.sh` session, which waits for 09:15, scores the session with `basket_replay.py report` and appends `basket_replay_clean` to the manifest record.

It refuses when the ledger holds no forward decision, or when the decision is not from the counting ledger.

**Corporate actions (MFT-176).** The engine cannot adjust a held position for a bonus, split, rights issue or demerger (MFT-053). Its lots keep the pre-action qty and price while the feed is raw, so after a 1:1 bonus the name reads as a ~50% loss.
- Before every session, `prepare` fetches NSE's corporate actions from the oldest open position's entry date to 45 days ahead, into `research/data/lake/reference/corporate_actions_upcoming/`. Never put them under `pit_panel`'s root: a future ex-date there would rescale the panel, and the holdout hash, now.
- It refuses (`REFUSING (MFT-176)`) when a held name has passed such an ex-date. It also refuses when the fetch fails: an unchecked book is not a checked one.
- It writes `<campaign>/corporate_actions.json`, which the desk terminal's BOOK view shows (upcoming in yellow, passed in red). Dividends are listed but never block; paper does not credit them.
- `basket_replay.py actions --campaign-dir <campaign>` runs the same check alone. It reads the journal and writes only that file, so it is safe beside a running session.

**There is no override, by design** (MFT-053 recommendation 4: no silent adjustment). A refusal also blocks the liquidation session, which goes through `prepare`. In paper the book exists only in the campaign journal, so the resolution is a human decision:
- close the campaign as it stands and start a new campaign directory, recording why in the report; or
- wait for an in-engine adjustment (not built; CORE-AUTH).

**Before the first session, check `.env` has a non-empty `INTERNAL_API_SECRET`.** The engine reads it once at startup. Empty or unset, it fails closed: every control route (resume, pause, `killswitch`, `portfolio/acknowledge`, `portfolio/flatten`) returns `unauthorized` to everyone, and a restart is the only fix (found 2026-09-28). The kill-switch flag file in the session directory works either way.

**Restarting mid-day.** `upstox_paper_validation.sh` starts only within 300 s of 09:15; later, it silently waits for the next trading day. For a same-day restart, set both:

```bash
UPSTOX_WAIT_FOR_MARKET=false UPSTOX_PAPER_SESSION_SECONDS=$(( $(date -d 15:29 +%s) - $(date +%s) )) infrastructure/ops/scripts/basket_replay_session.sh --rehearsal
```

The engine restores the held book from the shared campaign journal. A leg whose entry order was cut mid-fill (a pause, kill or restart) is topped up by exactly that order's unfilled rest: `prepare` computes it from the journal into the session's own `basket.json` (`top_up_qty`; the manifest lists them under `top_ups`), and the report expects that order. Never a re-weight at today's price (2026-09-28: RICOAUTO held 57 of 345).

**Two limits the basket must respect** (both set in `basket_replay.py`'s session config, never in `config.yaml`):
- Upstox V3 caps `full_d30` at 50 keys and sends nothing above it, so baskets over 50 names subscribe in `full`.
- A 105-leg entry at 60 orders/min tripped `max_fills_per_minute` (120), which latches a pause, so baskets are paced at 40 orders/min. `--dry-run` prepares and prints the launch without running anything. The log is `logs/basket_replay_<date>.log`.

**During the drill sessions:**
- **Session 3:** `POST /internal/killswitch`, confirm the delivery book is frozen and not sold, then `POST /internal/portfolio/acknowledge`.
- **Session 5:** `POST /internal/portfolio/flatten` before the close, then wait for `flatten_pending` to reach 0 on `/internal/risk_metrics`.

**Rehearsal (not counting).** Add `--rehearsal` to any of the three commands. It replays the in-sample 2026-08-31 basket from `runtime/basket_replay_rehearsal/`, scored into `runtime/basket_replay_rehearsal/manifest.jsonl`; the counting manifest is never touched. Planned for 2026-09-28 to 09-30:
1. Mon: enter.
2. Tue: restart and hold.
3. Wed: `--kill-drill --liquidation` (kill drill, acknowledge, then liquidate).

This shakes out the live feed, the 105-name subscription and the sandbox, and gives ~105 sandbox ack samples for the MFT-140 limit before the first counting session.

**What counts.** Only a session with `basket_replay_clean: true` counts toward the five. Criterion 8 compares the journaled delivery fees (`pnl_fee`) with `india_costs` (MFT-159). `pnl_reconciled` covers the session's own fills, starting from the positions the engine restored.

## Margin Parity: Paper vs Live Execution

Pre-trade risk enforcement differs between live trading (`UpstoxOrderGateway`) and paper execution (`PaperExecutionGateway`) regarding broker margin validation (MFT-032).

### Architectural Divergence
- **Live Path (`UpstoxOrderGateway::margin_check()`)**:
  Before forwarding an order to Upstox, the gateway queries the Upstox REST endpoint `/v3/user/get-funds-and-margin` via `fetch_available_margin_paise()`. It computes required margin as:
  $$\text{required} = \text{safe\_notional}(\text{ref\_price}, \text{qty}) \times \text{required\_margin\_multiplier}$$
  (where `required_margin_multiplier` defaults to `1.10`, or 110%). If $\text{available\_margin} < \text{minimum\_available\_margin\_paise}$ or $\text{available\_margin} < \text{required}$, the order is rejected immediately with `RejectReason::GrossExposure`.
- **Paper Path (`PaperExecutionGateway`)**:
  Paper mode does **not** model broker-side margin accounts and does not query broker APIs. All pre-trade capital and sizing checks in paper are enforced exclusively by the in-process `RiskGate` (`max_gross_exposure_paise`, `max_order_value_paise`, `max_position_qty`, `daily_loss_limit_paise`).

### Why Paper Mode Does Not Simulate Broker Margin
Simulating Upstox RMS margin in paper mode without real-time exchange VAR and SPAN arrays creates artificial divergence:
1. Exchange margin requirements (SPAN + Exposure on F&O, VAR + ELM on equities) fluctuate intraday based on dynamic volatility files.
2. Broker-specific MIS multipliers change discretionarily during volatile market conditions.
3. Attempting to hardcode static margin formulas creates false confidence and brittle simulation drift.

### What Paper Execution Hides
Operators must recognize that paper sessions deliberately omit broker-side margin mechanics:
1. **Broker Cash & Collateral Depletion**: Paper mode permits orders up to `max_gross_exposure_paise` (e.g. ₹20,00,000) regardless of the actual cash or collateral pledged in the Upstox trading account.
2. **Contract-Specific Leverage Spikes**: Intraday margin requirements for F&O legs or high-beta equities that spike above 20% upfront margin will not cause rejections in paper, whereas live mode would reject them if total available margin is breached.
3. **SEBI Peak Margin Compliance & Broker RMS Liquidations**: Paper mode does not model the four random intraday snapshots SEBI mandates for peak margin reporting, nor does it model broker RMS auto-square-off actions triggered by collateral shortfall.
4. **Pre-Trade HTTP Latency**: In live mode, `fetch_available_margin_paise()` incurs a ~50–150ms HTTP round-trip prior to order submission. In paper mode, `RiskGate` executes in sub-microsecond in-memory time, so order submission latency in paper does not reflect the live margin-check latency overhead.

### Operational Pre-Live Checklist
Before transitioning any strategy from paper to live execution:
1. **Verify Broker Funds**: Confirm that the Upstox account available margin exceeds the operational capital requirement (nominal target book ₹50,00,000 with gross exposure cap ₹20,00,000 per MFT-041).
2. **Run Pre-Live Gate**: Run `./build/trading_firm --mode=live --config=config.yaml --pre-live-check` to verify that the live broker margin query succeeds and returns valid funds (`available margin cannot be fetched or is below the configured threshold` check).
3. **Monitor Peak Margin Buffers**: Ensure peak utilization across open legs remains under 70% of total collateral to prevent broker RMS intervention during volatile expansions.

## Order Slot Capacity & Exhaustion (MFT-030)

`OrderManager` allocates orders from a fixed pre-allocated array of `kMaxOrders = 4096` slots to ensure zero heap allocations and deterministic $O(1)$ order lookup on the trading hot path.

### Capacity Lifecycle & Thresholds
- **Normal Operation (0 – 3,071 orders)**: Orders are allocated sequentially with monotonic `client_order_id` values indexing directly into the internal orders array.
- **75% Warning Threshold (3,072 orders)**: When the 3,072nd order is submitted, `OrderManager` emits a loud `WARN` log (`channel: "oms"`, `event: "order_slots_warning"`, `pct: 75`) to the async JSON logger and writes `[OMS WARN] Order slots reached 75% capacity (3072/4096)` to `stderr`.
- **Exhaustion (4,096 orders reached)**: After 4,096 orders have been submitted in a process lifetime, no additional slots can be allocated. The 4,097th order submission:
  1. Emits a `CRITICAL` alert (`event: "order_slots_exhausted"`) to `logger` and `stderr`.
  2. Sets `last_reject_reason_ = RejectReason::OrderSlotsExhausted` in `OrderManager`.
  3. Pre-trade check in `RiskGate` rejects all new non-reducing order intents with `RejectReason::OrderSlotsExhausted`.
  4. Direct submission to `PaperExecutionGateway` or `UpstoxOrderGateway` returns `0` and sets `last_reject() = RejectReason::OrderSlotsExhausted`.

### Operational Guidance
1. **Detection**:
   - Prometheus metrics: `void_systems_rejects_total{reason="ORDER_SLOTS_EXHAUSTED"}`.
   - Inspect JSON logs for `order_slots_warning` or `order_slots_exhausted`.
2. **Session Planning**:
   - A typical intraday paper or live session generates 500–2,000 orders.
   - High-frequency quoting or multi-strategy deployments approaching 3,000 orders will trigger the 75% warning.
   - If the 75% warning is observed during trading, operators should monitor capacity or schedule an orderly restart during an inter-session pause (e.g. 12:30–13:00 IST), since slot exhaustion halts all new risk-increasing order placements.

## Hot Reload

Safe fields can be edited in `config.yaml` while the engine is running:

- `order_qty`
- `max_single_order_qty`
- `max_position_qty`
- `max_open_orders`
- `max_order_value`
- `max_gross_exposure`
- `daily_loss_limit`
- `price_sanity_bps`
- `min_fill_rate`
- `quote_spread_ticks`
- `inventory_skew_ticks`
- `soft_limit_ratio`
- `auto_eod_flatten`
- `auto_intraday_squareoff`
- `equity_circuit_limit_bps`
- `index_circuit_limit_bps`
- `fo_client_position_limit_qty`
- `default_fo_lot_size`
- `enforce_fo_lot_size`
- `brokerage_per_executed_order`

Do not expect these fields to reload during a running process:

- `mode`
- `use_live_feed`
- `enable_live_execution`
- `execution_reports_enabled`
- `enforce_india_market_hours`
- `session_time_override_seconds`
- `instrument_keys`
- `log_dir`
- `metrics_path`
- credentials

## Risk Limit Change-Control

**Policy document:** [`docs/mft_readiness/risk_limit_change_control_policy.md`](mft_readiness/risk_limit_change_control_policy.md)
**MFT reference:** MFT-046 (Phase 0 exit criterion — satisfied 2026-09-10)

Risk limits in `config.yaml` are hot-reloadable and agent-writable via
`agents/shared/config_manager.py`. `ConfigManager` automatically calls
`backup_before_write()` before every write, creating a timestamped backup
under `runtime/config_backups/`. This backup directory is the authoritative
audit trail for all limit changes.

### Tightenings (allowed without extra approval)

Any change that *decreases* a limit (or *increases* a floor such as
`min_fill_rate`) may be applied directly, provided:

1. The write goes through `ConfigManager` (never direct file I/O).
2. A note is added to the session log or a dated comment in `config.yaml`.

### Loosenings (require named approval + dated record)

Any change that *increases* a limit (or *decreases* a floor) requires **all**:

1. **Named approval** from a real, named individual (not an AI session).
2. **Dated record** under `docs/mft_readiness/evidence/` naming which field,
   from what value, to what value, the justification, and the approver.
3. **ConfigManager write** so `runtime/config_backups/` captures the
   pre-change state.

**The dated record must exist before the config write is applied.**

### Audit

```bash
# Inspect the backup directory
ls -lt runtime/config_backups/ | head -10

# Diff current config against the latest backup
diff <(cat config.yaml) <(cat runtime/config_backups/$(ls -t runtime/config_backups/ | head -1))
```

The MFT-041 baseline (`docs/mft_readiness/evidence/mft-041-2026-09-10.md`)
is the mathematical derivation of every current limit against the ₹5M /
135-leg book. Any loosening relative to that baseline requires the process
above.

## Paper Soak

Run a longer local soak with the provided script:

```bash
ops/scripts/soak.sh
```

During soak, watch:

- increasing message count
- stable reject count
- no stale feed spikes
- no book gap spikes
- bounded end-to-end latency buckets
- PnL and drawdown within configured limits

## Post-Market Reconciliation

1. Stop the process cleanly.
2. Archive `logs/` for the session.
3. Reconcile order lifecycle from `logs/trades.log` against OMS audit expectations.
4. Reconcile risk decisions from `logs/risk.log`.
5. Reconcile `logs/metrics.csv` against Prometheus scrape history.
6. Re-run deterministic replay with the session configuration before changing strategy parameters.
7. Record any parameter changes and the replay result in the desk change log.

## Market Data Recording

Raw normalized tick/book recording is enabled by default in `config.yaml`:

```json
"market_data_recording_enabled": true,
"market_data_recording_dir": "data/market_data/live_ticks"
```

Live-paper sessions write replay-compatible JSONL to:

```text
data/market_data/live_ticks/YYYYMMDD/ticks.jsonl
```

Each row preserves the Upstox/source `ts_ns`, adds local `capture_ns`, and stores top-of-book L2 levels in the same `snapshot`/`update` shape consumed by `backtest_runner`.

Check the current session archive:

```bash
ops/scripts/market_data_recording_status.sh
```

Replay a captured day:

```bash
./build/backtest_runner --config=config.yaml --replay=data/market_data/live_ticks/YYYYMMDD/ticks.jsonl --out-dir=data/analytics/backtests/YYYYMMDD
```

Disable recording only for local debugging:

```bash
VOID_SYSTEMS_RECORD_MARKET_DATA=false ./build/trading_firm --mode=paper --config=config.yaml
```

**Known failure mode: the recorder's queue is a fixed 8,192-slot `SpscQueue`
(`data/market_data/market_data_recorder.h:187`) and silently drops entries past that if
its background disk-writer thread cannot keep pace with burst arrival.** A dropped entry
is a gap in the durable tick archive, not a trading fault — the book itself is still
processed correctly; only the audit/replay copy is incomplete. If you ever see
`void_systems_dropped_messages_total` nonzero on a real session, check
`logs/system.log` for `"event":"market_data_recorder_stop","dropped":N` (recorder) versus
`"event":"log_queue_overflow","dropped":N` (the separate audit-trail logger, same 8,192
capacity) to know which pipeline is the source before investigating further. See
`docs/mft_readiness/evidence/mft-058-2026-09-14.md` for how this was found and confirmed
to be a burst-volume ceiling rather than an instrument-count one.

## Option Order-Book Recorder (MFT-223)

Separate from the engine's own tick recording above. A Python research recorder
(`research/data/research/quote_recorder.py`) streams Upstox Market Data Feed V3 for
about 400 option, future and underlying keys. 50 of them are in `full_d30` (30 levels,
Upstox Plus) and the rest in `full` (5 levels). It writes raw frames as the permanent
truth and ClickHouse as the serving layer. It is read-only market data: no order
endpoint exists in it, and the engine is untouched.

| Piece | Where |
|---|---|
| Raw frames | `research/data/lake/option_feed/raw/date=D/frames_HHMMSS.bin.zst` + `subscriptions.jsonl` (`VOID_OPTION_FEED_ROOT` overrides) |
| ClickHouse 25.8 LTS | binary `runtime/clickhouse/bin/clickhouse` (sha256 `6a96266c…`), config `infrastructure/ops/clickhouse/`, data `research/data/lake/clickhouse/`, 127.0.0.1:8123/9000 only |
| Tables | `void_md.book_ticks`, `book_corrections`, view `book_clean`, `subscriptions`, `recorder_runs` |
| Heartbeat, log | `runtime/quote_recorder/status.json`, `runtime/quote_recorder/D.log` |
| Units | `void-clickhouse.service` (enabled at login), `void-quote-recorder.timer` (weekdays 09:14, not Persistent) |

**Before 09:14 each weekday: refresh the Upstox token** (MFT-067). On an expired token,
the authorize call returns 401 `UDAPI100050`. The recorder then logs `auth_refused:401`
and exits 1 without retrying, and that day is a gap. A missed start (machine asleep) is
also a gap: the timer does not catch up.

```bash
.venv/bin/python research/data/research/quote_recorder.py plan --verbose
.venv/bin/python research/data/research/quote_recorder.py status
systemctl --user status void-quote-recorder void-clickhouse
.venv/bin/python research/data/research/quote_recorder.py replay --date D
.venv/bin/python research/data/research/quote_recorder.py correct --key K --from T1 --to T2 --reason R
.venv/bin/python research/data/research/quote_recorder.py spreads --from D1 --to D2 --lots 1 5 13
.venv/bin/python research/data/research/quote_recorder.py sql "SELECT ..."
```

- `plan --verbose` shows today's contracts without connecting.
- `status` shows the heartbeat, raw files, tick counts, minutes with no ticks, and events.
- `replay` rebuilds a day in ClickHouse from its raw frames; run it whenever `db_errors` > 0.
- `correct` hides a key's ticks over a range from `book_clean`. Ticks themselves are never edited.
- `sql` is read-only.

Stops on its own:
- at 15:40:30;
- when free disk falls below 5 GB;
- after 09:30 if NSE_FO is not open (a holiday);
- on a 401/403;
- after 20 reconnects.

If ClickHouse is down, raw frames still record; run `replay` once it is back.

**Moneyness is live, never a label.** ATM/ITM/OTM is computed per tick in the view
`void_md.book_moneyness`. Each option tick is ASOF-joined to its underlying's print in
the same feed message, giving:
- `spot`;
- `otm_steps`: (K − S)/step for a call and (S − K)/step for a put, so < 0 is ITM, 0 is ATM and > 0 is OTM;
- `delta_bucket` from Upstox's delta: ITM 0.90/0.75, ATM 0.50, OTM 0.25/0.10, wing;
- `log_moneyness`, `itm` and `days_to_expiry`.

A strike that was ATM at 09:15 reads ITM or OTM once spot moves. `subscriptions.atm_offset`
records only the opening ATM. `spreads` reports by delta bucket, then by strike steps
(`--by delta|steps|both`, `--by-hour`). Calls and puts are never pooled.

**Seeing the data.**
- **Terminal, live:** run `quote_recorder.py watch [--key K] [--depth 30]`. It reads ClickHouse, never a second WebSocket, and shows three things:
  - recorder health: state, last-tick age, keys live in the last 60 s against those subscribed, ticks per second, reconnects, database errors and free disk;
  - "ATM now": for each index set and for call and put, the strike nearest the live spot, its half-spread, and the cost of buying 1/5/13 lots through the book;
  - a 30-level ladder in lots.
- **Every other command:** `plan`, `status`, `spreads` and `sql` print tables; add `--tsv` for scripts.
- **Metabase:** the dashboard "Option order book" (collection "Option order book (MFT-223)") has six cards:
  - spread by delta bucket (with `{{set_name}}`);
  - ATM spread through the day, in 5-minute buckets;
  - fill cost against order size, 1–30 lots, for the ATM keys at 30 levels;
  - ticks and live keys per minute;
  - the latest ATM books;
  - recorder events.

  Use `#refresh=60` during the session. It is provisioned by `infrastructure/ops/scripts/metabase_option_book.py`, which is idempotent and uses an API key saved alone in `runtime/metabase/api_key`. `--check` runs every card's SQL against ClickHouse only. Metabase connects as the ClickHouse user `metabase` (`readonly=2`), so no dashboard query can write or drop anything.

**In the desk terminal (MFT-225).** `monitoring_main.py --dashboard-only` now has two more views. They read ClickHouse as the read-only, quota-capped user `terminal`, on their own poller (`market_data.py`), so the engine views can never go STALE behind a slow query.

- **8 CHAIN** shows one option chain:
  - calls left, strike in the centre, puts right;
  - per side: OI, IV, Δ, bid, ask and half-spread (HS) in bps of premium, plus ΔOI, VOL and size at ≥ 234 columns;
  - the ATM row highlighted from **live** spot, and `•` marking strikes recorded at 30 levels;
  - a futures-basis line, DTE and an IV-smile sparkline (Upstox IV);
  - the 30-level LADDER beside it at ≥ 170 columns, or on Enter. The ladder shows cumulative lots, ◆1/◆5/◆13 where those sizes complete, the buy and sell fill cost for 1–30 lots, and top-5 imbalance (descriptive only).
- **9 LIQUIDITY** shows:
  - recorder health;
  - the ATM books now, with buy/sell cost for 1/5/13 lots;
  - today's ATM half-spread in 5-minute sparklines;
  - the **cross-day distribution** from `spread_daily`, captioned **NOT EVIDENCE until the MFT-223 checks pass** with its session count.
- **Keys:**
  - `8`/`9` switch views; `[`/`]` cycle the 33 chains;
  - `j`/`k` move along the strikes (the ladder follows); `h`/`l` or ←/→ pick the call or put side;
  - Enter opens the full-screen ladder or distribution; Esc goes back.
- **`:` line:** navigation only, e.g. `:CHAIN BANKNIFTY`, `:CHAIN NIFTY M`, `:LADDER NIFTY 22500 CE`, `:LIQ`, `:VIEW 3`. Words like BUY, SELL or KILL are audited and refused, like the disabled keys.
- **The REC chip** on the desk line (every view) reads the recorder heartbeat:
  - green while recording;
  - **red "REC DOWN"** if it is silent for 15 s during the session;
  - yellow on rising database errors or less than 10 GB of free disk;
  - grey once stopped.
- **Failure behaviour:**
  - an old book keeps its values, greyed, with its age and a STALE label;
  - N/A means no tick this session;
  - the terminal pauses its queries for 5 min if the recorder's database errors rise.
- **After each full session** the recorder writes `void_md.spread_daily` itself. Back-fill a day with `quote_recorder.py summarize --date D`.

**Coverage follows spot.**
- The 5-level strike set widens when spot moves more than 2 strikes, and nothing is unsubscribed.
- Each index chain's 30-level window (NIFTY weekly ±5, NIFTY and BANKNIFTY monthly ±3) moves to the live ATM through `change_mode` when spot is more than 2 strikes from its centre, at most every 15 min per chain. It drops the far strikes to 5 levels first, so the 50-key Plus budget is never exceeded.
- Every move is logged (`depth_follow` in `recorder_runs`), and every tick records its own `mode`.

## Pre-open Auction Recorder

A second read-only research recorder (`research/data/research/preopen_recorder.py`) records the NSE
pre-open call auction for the ~500 most liquid EQ stocks (median turnover over the last 126 bhavcopy
sessions, printed on >= 80% of them), in `full` mode: LTP, 5-level depth, total buy/sell quantity.
It exists for the A1 morning-auction study (research log 159). No order endpoint exists in it.

| Piece | Where |
|---|---|
| Raw frames | `research/data/lake/preopen_feed/raw/date=D/frames_HHMMSS.bin.zst` + `keys.json` (same frame format as the option recorder) |
| Decoded | `research/data/lake/preopen_feed/decoded/D.parquet` (from `decode`) |
| Log | `runtime/preopen_recorder/D.log` |
| Units | `void-preopen-recorder.timer` (weekdays 08:58, not Persistent) -> `void-preopen-recorder.service` |

It runs 08:58 -> 09:14:00 and stops before the option recorder connects at 09:14:30, so the two never
hold WebSocket connections at once. **Refresh the Upstox token before ~09:05**: on a 401 the recorder
re-reads the token every 30 s until 09:07, then gives up for the day (logged `auth_refused`).

```bash
.venv/bin/python research/data/research/preopen_recorder.py plan            # the 500 keys, self-check
.venv/bin/python research/data/research/preopen_recorder.py decode --date D  # frames -> parquet, per-minute summary
systemctl --user status void-preopen-recorder.timer
```

## Daily Operations Scripts

Morning startup:

```bash
ops/scripts/morning_start.sh
```

EOD shutdown, reconciliation, and backup:

```bash
ops/scripts/eod_shutdown.sh
```

Manual reconciliation and archive. `full_reconcile.py` is the canonical daily report
(`intelligence/agents/reports/reconciliation_<date>.json`, MASTER_PLAN M-row "five daily
reconciliation reports"); `upstox_paper_validation.sh` writes it after every session (MFT-051).
For a past session pass its own date, logs and journal; a past date never queries the broker
(`get-trades-for-day` is today-only). Blank the token for paper sessions so the real account's
trades are not compared. (`reconcile.sh`, an older uncosted duplicate, was removed by MFT-164.)

```bash
UPSTOX_ACCESS_TOKEN= .venv/bin/python infrastructure/ops/reconciliation/full_reconcile.py --run-once --no-alert \
  --date YYYYMMDD --trades-log <run_dir>/logs/trades.log --journal <order_fill_journal.jsonl>
ops/scripts/backup_logs.sh
```

Weekly performance PDF:

```bash
ops/scripts/weekly_report.sh
```

Starting monitoring:

```bash
PYTHONPATH=intelligence:research:infrastructure .venv/bin/python infrastructure/ops/monitoring/monitoring_main.py --mode paper
```

`PYTHONPATH` is no longer needed: since 2026-10-05 the entrypoint adds `intelligence/`, `research/` and `infrastructure/` itself, so `.venv/bin/python infrastructure/ops/monitoring/monitoring_main.py --dashboard-only` works from any directory. Before that it failed at import (`No module named 'agents'`). `--dashboard-only` opens the read-only desk terminal without starting the Telegram monitor.

This is the single entrypoint for the full monitoring stack: it spawns
`infrastructure/ops/monitoring/prometheus_exporter.py` (port from `VOID_SYSTEMS_EXPORTER_PORT`,
default `9108`) and `infrastructure/ops/monitoring/telegram_monitor.py` as child processes,
then runs `infrastructure/ops/monitoring/live_dashboard.py` in the foreground. Useful flags:

- `--mode live` when monitoring a live session instead of paper.
- `--dashboard-only` skips spawning the exporter/Telegram monitor (use when
  those are already running separately).
- `--headless` runs the exporter and Telegram monitor without the foreground
  dashboard (for a supervised/background session).
- `--post-market` runs `latency_heatmap.py` and `pnl_chart_generator.py`
  for the current date instead of starting the live stack.

**Reading the delivery book on the dashboard (MFT-162).** View 3 (RISK):
- **PROD** is `CNC` for a delivery position (held across days) and `MIS` for intraday (flattened at 15:20).
- **Daily loss limit** is measured on **Intraday P&L**, the figure the engine judges. **Daily P&L** above it includes the delivery book, which the limit does not judge.
- **Delivery book** shows the lock, equity against capital, and the drawdown from peak and loss from the day's open against the 25% and 7% limits. A limit reads N/A until the engine has marked every delivery position once.
- **Flatten pending** must read `none` before a kill or liquidation is complete (MFT-156). The header's RISK field shows `BOOK LOCKED …` and `FLATTEN PENDING n` too.
- View 5 (RESEARCH) shows each candidate's pilot status and its relative stop (MFT-153, MFT-157).

**Desk views (MFT-163).** The header's third line shows:
- the market phase and the next desk event (open, 15:20 EOD flatten, square-off, close). Holidays after the engine's holiday file ends are unknown and shown as trading days;
- the access token's remaining life. `DIES hh:mm, before the close` means refresh it now; a session whose token dies does not count (MFT-067);
- the MFT-102 campaign score and unacknowledged alerts.

View 6 (BOOK):
- **rebalance progress:** every basket leg filled, working, rejected with its reason, not started or unaffordable, and ₹ deployed against the 97% floor;
- **concentration;**
- **execution quality:** fill VWAP against the touch each order was sized on, and fees against india_costs;
- **the forward test against its own universe.**

View 7 (DESK):
- the counting and rehearsal scoreboards: a display mirror, where `trading_firm --validate-upstox-paper-manifest` decides;
- reconciliation status;
- control actions from risk.log and system.log;
- alerts. `a` acknowledges the alerts shown, recorded in `runtime/dashboard_alert_acks.json`; nothing reaches the engine.

`infrastructure/ops/monitoring/healthcheck.sh` and `infrastructure/ops/monitoring/alerts/check_metrics_alerts.sh`
are independent of `monitoring_main.py` - they poll `/healthz` and `/metrics`
respectively and are meant to be run on their own loop or cron cadence
(alongside `monitoring_main.py`, not instead of it):

```bash
VOID_SYSTEMS_HEALTH_PORT=18081 infrastructure/ops/monitoring/healthcheck.sh --once
infrastructure/ops/monitoring/alerts/check_metrics_alerts.sh
```

Set `VOID_SYSTEMS_BACKUP_S3_URI` for S3 upload, `VOID_SYSTEMS_BACKUP_GDRIVE_REMOTE` for `rclone` Google Drive upload, and Telegram or SMTP variables from `.env.example` for remote alerts.

### Paper monitoring SLO draft (COD-80)

These targets are provisional for paper sessions and need Trading Ops signoff before they count as a live gate. The measured baseline is the 2026-09-24 and 2026-09-25 Upstox paper session metrics in `logs/upstox_validation/`: feed-to-signal and end-to-end p99 were 250 µs in both sessions, across 39,388 and 78,640 measured messages respectively. Both sessions had zero `dropped_messages`. The 2026-09-14 capacity replay (`docs/mft_readiness/evidence/mft-058-2026-09-14.md`) measured the recorder's 8,191-message burst limit; its unpaced burst drops are excluded from the paper-session baseline.

| Objective | Session target | Error budget and alert |
|---|---|---|
| Feed-to-signal latency | At least 99% of measured events at or below 250 µs | At most 1% above 250 µs per engine process. `latency_slo_p99_us.feed_to_signal` emits `WARN` once the cumulative histogram p99 exceeds 250 µs. |
| End-to-end latency | At least 99% of measured events at or below 250 µs | Same 1% budget and `WARN` rule for `end_to_end`. |
| Durable message loss | Zero dropped messages in a paced paper session | Zero budget; `max_dropped_messages_delta: 0` warns on any increase, including a nonzero first poll. Investigate recorder versus audit-log loss before counting the session. |

The latency budget is `floor(0.01 × stage sample count)` events per process; use the `void_systems_latency_us_bucket{stage="...",le="250"}` and `le="+Inf"` counters to count good and total events. A missing or zero sample count is **unknown**, not a pass. The checker uses the same cumulative histogram's p99 bucket; it is an alert, not a session acceptance decision. The existing drawdown, risk-lock, reconnect, book-gap, stale-feed, and general 1,000 µs latency rules remain separate safety/diagnostic thresholds.

Availability, fill rate, reject rate, and broker acknowledgement latency have **no approved SLO or error budget yet**. The two available sessions do not provide an archived minute-by-minute availability denominator; their one order per session is too small for a fill or reject baseline, and `fills / orders` can exceed 100% when an order fills in parts. The 25-order sandbox probe (`docs/mft_readiness/evidence/mft-059-2026-09-25.md`) measured acknowledgement time, not fills or production availability. Record several complete, clean paper sessions with health samples and order-level outcomes, then set those targets and regenerate alert rules from that evidence. Until then, COD-80 remains open as a live gate.

For the next baseline, archive one health sample per minute during each complete paper session, and count distinct client order IDs by terminal outcome (filled, rejected, or still open at session end). Report availability as healthy sampled minutes / expected sampled minutes; fill and reject rates use submitted order IDs as the denominator, with partial fills counted once per order. Record the broker acknowledgement distribution separately from engine latency. Keep a missing sample or an unresolved order explicit in the evidence; do not turn it into a successful outcome. Trading Ops must review the resulting targets before changing `rules.json`.

### Alert routing and escalation (COD-81)

Deepak Chauhan, Head of Trading, is the approved duty operator. Before a paper session, record a separate named backup and reachable Telegram/email destinations in that session's evidence pack. If either person or either remote route is unavailable, record the coverage gap and do not count the session toward live readiness. The dashboard's `a` key records acknowledgement locally; it does not acknowledge delivery to a person.

| Severity | Trigger examples | Delivery | First responder | Escalation |
|---|---|---|---|---|
| CRITICAL | Risk lock, drawdown breach, engine health loss | Local alert log plus Telegram and email | Trading Ops duty operator, acknowledge within 2 minutes | Call the named backup at 2 minutes without acknowledgement; at 5 minutes or if unreachable, stop counting the session and use the incident procedure below. |
| WARN | Latency SLO warning, dropped message, reconnect or book gap | Local alert log plus configured Telegram and email | Trading Ops duty operator, acknowledge within 10 minutes | Notify the named backup at 10 minutes; open an incident if the condition persists for 15 minutes or makes validation evidence untrustworthy. |
| INFO | Recovery or scheduled status | Local alert log plus configured Telegram and email | Trading Ops duty operator reviews during session | Include unresolved items in the session handoff. |

The source of truth for local alerts is `logs/alerts.log`; `infrastructure/ops/monitoring/alerts/send_alert.sh` sends Telegram when its bot/chat settings exist and email when an SMTP or sendmail route exists. Configure and verify both remote destinations before relying on this policy. A local log entry alone proves emission, not delivery. Keep the escalation clock from the alert timestamp, and record acknowledgement time, responder, action, and resolution in the incident log. Never treat a WARN about data quality as permission to promote a session.

The synthetic route check for this policy uses a fake local `curl` executable and dummy destination values, so it exercises the Telegram invocation without contacting an external service. Run it before the first counted session and after routing changes. A separate operator-confirmed receipt check is required for the real Telegram and email destinations; record the recipient and timestamp in the session pack. Until that check and the named rota are filed, COD-81 remains an open live gate.

### Incident log and postmortem (COD-82)

Create one file per incident in `intelligence/agents/reports/incidents/` using [the template](../intelligence/agents/reports/incidents/TEMPLATE.md). Start the timeline from the first alert or observed symptom. Include the alert ID, affected session, response and escalation times, evidence paths, impact, root cause, corrective action owner, and closure evidence. Keep tokens and account secrets out of the record. Incident 000 retro-files the 2026-08-11 kill-switch drill discovery; it was a planned test, not a market-session outage. Review open actions at the next paper-session handoff.

### a2mom forward holdout refresh timer (MFT-154)

The weekday 20:45 IST refresh (`infrastructure/ops/scripts/momentum_forward_refresh.sh`: bhavcopy → corporate actions → PIT panel → observer → relative-stop monitor) runs as a systemd user timer, not cron. The cron entry never fired, because the machine was off at 20:45 (2026-09-26/28). `Persistent=true` runs one missed trigger at the next boot. A failed run retries every 10 minutes, at most 4 starts in 2 hours. It places no orders.

```bash
install -D -m 0644 infrastructure/ops/systemd/user/void-momentum-forward-refresh.service ~/.config/systemd/user/void-momentum-forward-refresh.service
install -D -m 0644 infrastructure/ops/systemd/user/void-momentum-forward-refresh.timer ~/.config/systemd/user/void-momentum-forward-refresh.timer
systemctl --user daemon-reload
systemctl --user enable --now void-momentum-forward-refresh.timer
systemctl --user list-timers void-momentum-forward-refresh.timer   # next and last run
```

Output is appended to `runtime/momentum_forward_refresh.log`. Check `intelligence/agents/reports/momentum_forward_holdout_20260918/status.json`: `latest_panel_date` should be the last session and `source_hashes_verified` true. Do not also schedule the script in cron: two concurrent panel builds write the same files.

**The other scheduled research jobs are timers too (2026-09-29); the crontab is empty.** Each has `Persistent=true` and the same bounded retry, and each is installed the same way from `infrastructure/ops/systemd/user/`:

| Timer | When (IST) | Runs | Log |
|---|---|---|---|
| `void-upstox-market-info` | Mon–Thu 16:15 | `upstox_market_info.py` | `runtime/upstox_market_info.log` |
| `void-upstox-market-info-fundamentals` | Fri 16:15 | `upstox_market_info.py --fundamentals` (~7 min) | same |
| `void-tom-shadow-ledger` | Mon–Fri 16:30 | `infrastructure/ops/scripts/tom_shadow_refresh.sh` (NIFTY 50 candles, then `tom_shadow_ledger.py`, MFT-149) | `runtime/tom_shadow_ledger.log` |

- **Market-info needs the day's access token.** A boot-time catch-up the next morning fails until the token is refreshed, and it stops after 4 tries. Re-run it by hand with `systemctl --user start void-upstox-market-info.service`.
- **Shared quota.** Both Upstox jobs take `runtime/upstox_api.lock` with `flock`, so a catch-up at boot runs them one after the other. A manual backfill does not take the lock, so don't start one at 16:15–16:45.

### Research UIs as user services (COD-141)

From `/home/deepak/void-systems`, install the tracked templates for this checkout and enable them for future logins:

```bash
install -D -m 0644 infrastructure/ops/systemd/user/void-metabase.service ~/.config/systemd/user/void-metabase.service
install -D -m 0644 infrastructure/ops/systemd/user/void-duckdb-lake-ui.service ~/.config/systemd/user/void-duckdb-lake-ui.service
systemctl --user daemon-reload
systemctl --user enable --now void-metabase.service void-duckdb-lake-ui.service
```

The Metabase wrapper binds `127.0.0.1:3000`, keeps its state under `runtime/metabase/data/`, and runs Java with `-Xmx1g` and `nice 10`; its unit caps total memory at 1536 MiB. The DuckDB UI attaches `research/data/lake/warehouse/lake.duckdb` `READ_ONLY` and its unit caps memory at 1 GiB. DuckDB's UI extension [documents a localhost-only server](https://duckdb.org/docs/lts/core_extensions/ui); the unit does not set its bind address. Check the actual listener after startup and stop the service if it is not loopback-only:

```bash
systemctl --user status void-metabase.service void-duckdb-lake-ui.service
ss -ltn '( sport = :3000 or sport = :4213 )'
```

Manage and inspect the services without changing the trading engine:

```bash
systemctl --user start void-metabase.service void-duckdb-lake-ui.service
systemctl --user stop void-metabase.service void-duckdb-lake-ui.service
journalctl --user -u void-duckdb-lake-ui.service -n 100 --no-pager
tail -n 100 runtime/metabase/metabase.log
systemctl --user show void-metabase.service void-duckdb-lake-ui.service -p MemoryCurrent -p MemoryMax
free -h
```

After a logout/login, confirm both are active with `systemctl --user status` and repeat the listener check. During an authorized paper session, record `MemAvailable` from `free -h` and each service's `MemoryCurrent` beside the session evidence to confirm memory headroom; an enabled unit alone does not establish this acceptance check.

### Warehouse refresh after market-info (COD-142)

In the two market-info units (`void-upstox-market-info.service` and `-fundamentals.service`; the crontab entry became these on 2026-09-29), replace the `upstox_market_info.py` command in `ExecStart` with `infrastructure/ops/scripts/market_info_warehouse_refresh.sh`, keeping the lock and the Friday `--fundamentals` flag, then re-install the unit and run `systemctl --user daemon-reload`. Do not add a separate warehouse timer: the wrapper starts the low-priority build only after market-info exits successfully. After the job, check `runtime/lake_warehouse_refresh.log` for the timestamped `warehouse refresh OK` or `FAILED` line and confirm `research/data/lake/warehouse/_build.json` has today's `built_at`. A failed build leaves the prior warehouse in place. Reconnect the DuckDB UI after a successful refresh to pick up the new catalog; Metabase may also need its connection refreshed.

## Disaster Recovery and Restore

**Owner role:** Platform Eng. Backups already run (`ops/scripts/backup_logs.sh`,
invoked automatically from `ops/scripts/eod_shutdown.sh` every session close);
this section is what was missing — what gets restored, in what order, by
whom, and how a restore is verified rather than merely performed.

### What is backed up, and what is not

`ops/scripts/backup_logs.sh` archives three directories into one
`runtime/backups/void-systems-ops-<timestamp>.tar.gz`, with a SHA-256
sidecar and a JSON manifest (upload status included when S3/GDrive is
configured):

| Included | Contents | Restore priority |
|---|---|---|
| `runtime/` | `order_fill_journal.jsonl` (the MFT-063 write-ahead journal — the one thing that must survive a crash intact), `config_backups/`, `session_manifest.json`, `order_sequence.dat`, `audit_trail.jsonl`, `upstox_token.enc`/`.json`, `kill_switch.flag`, `reference_data/upstox/`, `stat_arb_paper/` | **Critical — restore first** |
| `logs/` | `system.log`, `trades.log`, `risk.log`, `metrics.csv` | Medium — needed for reconciliation and audit, not for the engine to start |
| `data/analytics/` | Research candidate documents, evidence, backtests | Low — reconstructible from source data, never blocks resumption |

**Not covered by `backup_logs.sh`, and this is a known gap rather than an
oversight to silently work around:** `data/market_data/` (the raw tick
recording archive, see "Market Data Recording" above) and `data/lake/`
(the research candle lake) are both gitignored and both excluded from the
tar. Losing them loses replay-quality tick history and the research lake,
but neither blocks the engine from resuming — the lake is rebuildable from
Upstox's historical APIs and the loss is a research-continuity cost, not a
trading-safety one. If a stricter tick-archive RPO is ever needed, that is
a scope change to `backup_logs.sh`, not implied by this runbook.

**Code and `config.yaml`** are not part of the backup archive at all — they
are restored from the git remote, which is the authoritative copy already.

### Restore order

A restore is never "start the engine and see" — do it in this order, each
step gated on the previous one succeeding:

1. **Code**: `git clone`/`git checkout` the exact commit the last known-good
   session ran under (cross-check against `build_provenance.json` /
   `agents/shared/build_provenance.py`, MFT-090, when available).
2. **Config**: restore `config.yaml` from the git commit above, or from
   `runtime/config_backups/` if a hot-reloaded change needs to be
   reproduced exactly — diff the two before trusting either
   (`docs/runbook.md` § Risk Limit Change-Control has the diff command).
3. **`runtime/` from the latest verified archive.** This is the step that
   matters: extract `runtime/order_fill_journal.jsonl` before anything
   else in `runtime/`, because the engine's own startup reconciliation
   (below) depends on it being present and intact.
4. **Do not blindly restore `runtime/kill_switch.flag` or the token
   files.** A stale kill-switch flag from an old backup can wrongly gate
   (or wrongly fail to gate) a restart depending on why the backup was
   taken — decide its state deliberately rather than restoring it as data.
   Token files (`upstox_token.enc`/`.json`) expire daily regardless of
   backup age (see `docs/mft_readiness/evidence/mft-117-2026-09-14.md` for
   the current token-refresh mechanism) — a restored token is almost
   certainly stale; re-authenticate instead of restoring it.
5. **`logs/` and `data/analytics/`** last — needed for reconciliation and
   research continuity, never gate engine startup.

### Verification — do not declare a restore complete without this

The engine already self-verifies order/position state on **live-mode**
startup (`StartupValidator::reconcile_journal_with_broker`,
`core/startup/StartupValidator.cpp:316`, MFT-063/MFT-064): it replays
`runtime/order_fill_journal.jsonl` and fails startup if the replayed
positions or open-order set disagree with a fresh broker snapshot. This is
the real verification step for a restore — not a human eyeballing a file
count. **Note the gap already documented in `core/engine/main.cpp`: a
normal paper session does not invoke this path at all.** To verify a
restore in paper mode, run the same check explicitly:

```bash
./build/trading_firm --mode=live --config=config.yaml --pre-live-check
```

This runs `StartupValidator` (including the journal/broker reconciliation)
without ever placing an order — it either passes, or names exactly which
of positions or open orders disagree with the broker. Treat a `--pre-live-check`
failure as the restore having failed, even if the process would otherwise
start.

Manual checks to run alongside the automated one:

1. `sha256sum -c` the `.sha256` sidecar against the restored archive before
   extracting it — do not restore from an archive that fails its own
   checksum.
2. Confirm `runtime/order_fill_journal.jsonl`'s last few lines are
   well-formed JSON and its last event's `ts_ns` is close to the last
   known session's shutdown time — a truncated journal (crash mid-write)
   is a real possibility MFT-063's append-before-commit design tolerates,
   but it should be visible here, not discovered later.
3. Reconcile `logs/trades.log` from the restored archive against the
   journal's own fill events for the same session — they should agree;
   if they do not, the journal (not the log) is authoritative for
   position/PnL state, per its role as the write-ahead source of truth.

### RTO / RPO targets

Set against this desk's own holding period (days-to-months, per
`CLAUDE.md`'s frequency-band finding), not an HFT desk's — a multi-hour
restore is a non-event to a book that holds positions for weeks:

| | Target | Why |
|---|---|---|
| **RPO — order/position state** | Effectively zero (last committed journal write) | MFT-063 appends to `order_fill_journal.jsonl` before committing any in-memory state change, so anything the engine acted on is already durable before a crash could lose it. |
| **RPO — logs/analytics/research** | One trading day | `backup_logs.sh` runs once, at EOD, via `eod_shutdown.sh`. Intraday, these exist only in `logs/` on the live machine. |
| **RTO — resume trading (paper or live)** | Same trading day | Bounded by build time, archive extraction, and one `--pre-live-check` run — minutes of mechanical work, not the bottleneck. The real gate is verification passing, not wall-clock speed. |

These targets are a starting point for MFT-070 (the restore drill on a
copy) to confirm or revise with a measured number, not a promise made
without having timed a restore.

## Script Organization Note

`ops/scripts/` has two multi-script clusters -
`full_universe_batch_recorder*` (recorder, status, starter) and the
`research_*.sh` family (backfill, coverage, pipeline, status, feature
store, candidate pipeline, backtest scorecard, all-universe) - each a
thin wrapper around one `python3 -m data.research.*`/`agents.research.*`
module. These were deliberately kept as separate scripts rather than
collapsed into one subcommand-style entrypoint: every script in both
clusters has real external references (other scripts, docs, or both),
so consolidating would mean updating every call site to rename a
single operational entrypoint per task into a shared subcommand -
cosmetic risk for a safety-critical operations directory, no
functional gain. Revisit if the cluster grows further or the wrapper
logic diverges enough to be worth centralizing.
