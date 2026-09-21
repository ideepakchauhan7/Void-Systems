# Full-Stack Paper Session Test

This run validates the platform from bottom to top while staying in paper execution mode.
The scripts use the current IST date automatically for report paths.

## Scope

- OS/kernel tuning snapshot: isolated cores, SMT, THP, sysctl latency knobs.
- Network readiness: socket/NIC tuning evidence and Upstox credential presence.
- Build and tests: release build, `prod_core_tests`, `latency_regression`, Python memory/model tests, orchestrator smoke test.
- Remaining live-readiness tests: live-negative startup lock, replay acceptance, malformed replay rejection, disconnect/heartbeat failure injection, all-agent self-test, and optional Upstox sandbox order lifecycle.
- Live market data paper path: Upstox feed into order book, strategy, risk, OMS, paper gateway, positions, PnL.
- Internal API: health, metrics, latency, risk, orders, positions, PnL.
- Monitoring: latency monitor, service healthcheck, optional 44-agent orchestrator.
- Operations: final status, EOD kill switch, reconciliation, backup, EOD report.

## Safety

Required config gates:

- `mode=paper`
- `paper_trade=true`
- `use_live_feed=true`
- `enable_live_execution=false`
- `execution_reports_enabled=false`

Orders must route only to the internal paper gateway. No live Upstox order placement is part of this test.

## Start

Run before the market opens:

```bash
ops/scripts/full_stack_paper_session.sh
```

This builds, tests, starts the engine on health port `18081`, starts monitoring, and writes:

```text
runtime/full_stack_paper_session.json
data/analytics/session_tests/<YYYYMMDD>/
```

The start script also runs:

```bash
ops/scripts/today_remaining_tests.sh --pre-session
```

By default the Upstox sandbox order lifecycle is recorded as skipped so the run never places even sandbox orders unless explicitly enabled. To test sandbox place/modify/details/cancel before the session:

```bash
VOID_SYSTEMS_RUN_UPSTOX_SANDBOX_ORDER_LIFECYCLE=true \
VOID_SYSTEMS_SANDBOX_INSTRUMENT='NSE_EQ|INE002A01018' \
ops/scripts/today_remaining_tests.sh --pre-session
```

## Monitor

Use this during the session:

```bash
ops/scripts/full_stack_paper_status.sh
tail -f logs/system.log logs/risk.log logs/trades.log logs/latency.log logs/errors.log
```

The status script fails nonzero if any critical layer check fails.

## EOD

Run after market close:

```bash
ops/scripts/full_stack_paper_eod.sh
```

This captures final status, stops the agent/monitoring helpers, runs canonical EOD shutdown, reconciliation, backup, and writes:

```text
data/analytics/session_tests/<YYYYMMDD>/full_stack_eod_<YYYYMMDD>.md
```

EOD also runs:

```bash
ops/scripts/today_remaining_tests.sh --eod
```

This appends today to:

```text
data/analytics/session_tests/paper_soak_ledger.jsonl
```

The five-session soak requirement is marked `PENDING` until five clean market days are present.

## Acceptance Criteria

- Build and unit tests pass.
- `latency_regression` passes.
- Engine remains in paper mode for the whole session.
- Live feed produces ticks across at least five instruments.
- Risk is not locked except during expected EOD kill-switch shutdown.
- `feed_to_signal` p99 stays under `500us`.
- `end_to_end` p99 stays under `1000us`.
- Logs are written: `system.log`, `risk.log`, `trades.log`, `latency.log`, `errors.log`.
- EOD shutdown completes, reconciliation runs, and the final report is generated.
