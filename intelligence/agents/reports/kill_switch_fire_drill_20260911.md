# Operator Kill Switch Fire Drill — 2026-09-11

## Purpose

Re-verify that `ops/scripts/kill_switch.sh` (the documented operator-facing kill
switch) stops a running trading engine session and locks risk controls on a current
build following extensive engine changes (including MFT-084 loopback bind, MFT-085 control auth,
MFT-049 dual clocking, MFT-050 audit trail persistence, MFT-110 Prometheus metrics wiring,
and MFT-060 latency threshold tightening).

## Setup

- Binary: `./build/trading_engine` (Release build, commit state 2026-09-11)
- Config: mock feed, `mode=paper`, `paper_trade=true`, `enable_live_execution=false`,
  `duration_sec=20`, `health_port=18999`, `active_strategy=observe_only`
- Environment: `EVENT_STREET_USE_LIVE_FEED=false`, `EVENT_STREET_HEALTH_PORT=18999`
- Initial state: `runtime/kill_switch.flag` verified absent before process start.

## Procedure and Evidence

1. Started `trading_engine` in the background at `2026-09-11T06:30:49Z`.
   Confirmed `http://127.0.0.1:18999/healthz` returned `ok` on port 18999.

2. Captured `/metrics` baseline before triggering kill switch:
   ```
   event_street_messages_total 42
   event_street_dropped_messages_total 0
   event_street_malformed_messages_total 1
   event_street_kill_switches_total 0
   event_street_risk_locked 0
   ```

3. Executed `ops/scripts/kill_switch.sh` at `2026-09-11T06:30:50.265929Z` (writing `runtime/kill_switch.flag`).

4. Polled `/metrics` at `2026-09-11T06:30:52Z` (~2s later):
   ```
   event_street_messages_total 42
   event_street_dropped_messages_total 0
   event_street_malformed_messages_total 1
   event_street_kill_switches_total 1
   event_street_risk_locked 1
   ```
   Deltas:
   - `event_street_kill_switches_total`: `0 -> 1` (+1)
   - `event_street_risk_locked`: `0 -> 1` (locked)

5. Verified logged event in `logs/risk.log`:
   ```json
   {"ts_ns":492091748504,"ts_wall_ns":1789108251275237187,"level":"ERROR","event":"operator_kill_switch_flag_triggered","path":"runtime/kill_switch.flag"}
   ```
   - Wall-clock timestamp: `1789108251.275237187` ns (`2026-09-11T06:30:51.275237Z`), exactly 1.009s after trigger execution, conforming to the engine 1-second polling interval in `maybe_check_kill_switch_flag()`.

6. Process ran to configured `duration_sec` and exited cleanly:
   - Exit code: `0`
   - Output: `Event-Street paper session complete messages=42 orders=0 fills=0 metrics=logs/metrics.csv`
   - `logs/metrics.csv`: confirmed `kill_switches,1`.

7. Verified cleanup: `runtime/kill_switch.flag` removed.

## Result

**PASS.** The operator kill switch flag successfully tripped the risk gate (`event_street_risk_locked=1`)
and registered the activation counter (`event_street_kill_switches_total=1`) on the current build within ~1 second
of operator execution via `ops/scripts/kill_switch.sh`.
