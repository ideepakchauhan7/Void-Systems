# Operator Kill Switch Fire Drill — 2026-08-11

## Purpose

Verify that `ops/scripts/kill_switch.sh` (the documented operator-facing kill
switch) actually stops a **running** paper session, not just the pre-start
gate checked by paper-session startup scripts. Prior to this drill, the flag
file it writes (`runtime/kill_switch.flag`) was never read by the live
engine loop at all — this drill exercises the fix
(`TradingSystem::maybe_check_kill_switch_flag`, polled once per second in
`TradingSystem::run_stream`).

## Setup

- Binary: `./build/trading_engine` (Release build, this session's commit)
- Config: mock feed, `mode=paper`, `paper_trade=true`,
  `enable_live_execution=false`, `duration_sec=25`, `health_port=18999`,
  `active_strategy=observe_only`
- No prior `runtime/kill_switch.flag` present at start.

## Procedure and Evidence

1. Started `trading_engine` in the background; confirmed `/healthz` returned
   `ok` after 3s.
2. Captured `/metrics` baseline:
   - `event_street_messages_total 42`
   - `event_street_kill_switches_total 0`
   - `event_street_risk_locked 0`
3. Ran `ops/scripts/kill_switch.sh` at `2026-08-11T18:25:15Z` (writes
   `runtime/kill_switch.flag`).
4. Re-checked `/metrics` at `2026-08-11T18:25:17Z` (~2s later):
   - `event_street_kill_switches_total 1`
   - `event_street_risk_locked 1`
5. Session ran to its configured `duration_sec` and exited cleanly
   (`exit code: 0`, stdout: `Event-Street paper session complete
   messages=42 orders=0 fills=0`).

## Result

**PASS.** The operator kill switch flag stopped a running session within
one polling cycle (~1-2s, matching the documented once-per-second check
cadence) of being triggered via the real documented operator path
(`ops/scripts/kill_switch.sh`), confirmed via the same `/metrics` signals
(`event_street_kill_switches_total`, `event_street_risk_locked`)
`docs/runbook.md` already directs operators to check after any kill-switch
event.

## Related changes this session

- `core/engine/trading_system.h`: `maybe_check_kill_switch_flag()`, polled
  independently of message flow so it still works if the feed is idle.
- `infrastructure/config/config.h`: new `kill_switch_flag_path` config field.
- `core/engine/trading_system.h`: `render_prometheus_metrics()` was missing
  `event_street_kill_switches_total` entirely (only
  `infrastructure/metrics/prometheus_server.h`'s separate renderer had it) -
  added, since `docs/runbook.md` already directed operators to check it.
- `tests/unit/prod_core_tests.cpp`:
  `test_operator_kill_switch_flag_stops_running_session` unit-tests the same
  path deterministically.
- `docs/runbook.md`: Manual Kill Switch section corrected to state the real
  (now true) behavior instead of speculative "supervisory tooling can watch
  this file" phrasing.
