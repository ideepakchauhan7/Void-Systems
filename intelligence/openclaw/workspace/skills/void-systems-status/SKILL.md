---
name: void-systems-status
description: Read-only VOID SYSTEMS system status, PnL, risk, positions, and health summary.
---

# VOID SYSTEMS Status

Use when the operator asks for system status, readiness, current paper/live state, PnL, risk, or positions.

From the VOID SYSTEMS repo root run:

```bash
python3 ops/scripts/openclaw_bridge.py status
```

Summarize:
- engine mode and health
- paused/risk-locked state
- PnL and positions if available
- current risk metrics
- latency p99 if present

Safety:
- Read-only only.
- Do not call pause, resume, kill switch, order, or config endpoints.
- If the operator asks for a mutating action, run `python3 ops/scripts/openclaw_bridge.py refuse "<request>"` and offer a status/risk diagnostic instead.
