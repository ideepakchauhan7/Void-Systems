# Incident 000: Kill-switch control gap found in a planned drill

- Date and timezone: 2026-08-11, UTC; exact start time is not recorded in the source report
- Severity: control finding from a planned drill; no market-session severity assigned
- Status: resolved for the tested path; continuing paper-session evidence remains separate
- Incident commander and backup: not recorded in the 2026-08-11 drill report
- Session ID and mode: mock-feed paper session; session ID not recorded
- First alert or symptom: drill setup found that the running engine did not poll `runtime/kill_switch.flag`
- Acknowledged and escalated: not recorded in the source report
- Resolved: drill result recorded on 2026-08-11

## Impact

Before the fix, the documented flag stopped startup but did not stop a running paper engine. The source report records 42 mock-feed messages and zero orders and fills. This was a planned test, not a production outage.

## Timeline

| Time | Observation or action | Evidence |
|---|---|---|
| Before the drill | Running engine lacked a flag poll | `intelligence/agents/reports/kill_switch_fire_drill_20260811.md` |
| 18:25:15 UTC | Operator ran the documented flag action | Same report, procedure step 3 |
| 18:25:17 UTC | Metrics showed one kill-switch event and risk locked | Same report, procedure step 4 |

## Cause and recovery

The flag was checked at startup but not by the running loop. The engine gained a once-per-second check; the mock-feed drill observed the risk lock within about two seconds. The source report also records a deterministic unit test. This retro-filed record does not claim the drill was a live-feed or broker reconciliation test.

## Follow-up

| Action | Owner | Due date | Closure evidence |
|---|---|---|---|
| Keep the running-session kill-switch check in regression tests | Trading Systems Eng | Ongoing | `tests/unit/prod_core_tests.cpp` and the 2026-08-11 drill report |
| Verify on a live-feed paper session under the separate MFT-043 gate | Trading Ops | Pending | MFT-043 evidence, when performed |

## Review

- Reviewed by and date: pending Trading Ops review of this retro-filed entry
- Source: `intelligence/agents/reports/kill_switch_fire_drill_20260811.md`
