---
name: void-systems-log-review
description: Read-only review of recent redacted VOID SYSTEMS agent logs.
---

# VOID SYSTEMS Log Review

Use when the operator asks what happened, what failed, which agents are noisy, or what needs attention.

From the VOID SYSTEMS repo root run:

```bash
python3 ops/scripts/openclaw_bridge.py logs --files 6 --lines 10
```

Summarize:
- critical/warning/error entries
- recurring agent names
- likely operational themes
- safe next diagnostic steps

Safety:
- Logs are redacted by the bridge, but do not repeat secrets even if they appear.
- Do not write to C++ logs or agent logs.
- Do not call mutating internal endpoints.
