---
name: void-systems-latency
description: Read-only latency report for internal engine and latest sandbox order-ack probe artifact.
---

# VOID SYSTEMS Latency Review

Use when the operator asks about latency, tick-to-signal, signal-to-order, sandbox order ack, or bottom-to-top timing.

From the VOID SYSTEMS repo root run:

```bash
python3 ops/scripts/openclaw_bridge.py latency
```

Summarize:
- internal engine end-to-end p50/p95/p99
- feed-to-signal and signal timing
- latest Upstox sandbox order-ack probe if present
- obvious gaps, such as no gateway samples or no fills

Safety:
- Do not run network tuning scripts, OS tuning scripts, or sandbox order probes unless the operator explicitly asks outside OpenClaw.
- Do not mutate config or restart services.
