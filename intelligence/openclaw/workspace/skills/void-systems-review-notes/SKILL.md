---
name: void-systems-review-notes
description: Create and list safe OpenClaw review notes for operator observations and decisions.
---

# VOID SYSTEMS Review Notes

Use when the operator asks to record what OpenClaw observed, recommended, accepted, rejected, or wants to follow up on.

Create a note:

```bash
python3 ops/scripts/openclaw_bridge.py review \
  --title "Session observation" \
  --body "Plain-English review note" \
  --source "openclaw" \
  --decision OBSERVATION \
  --tags paper latency
```

List notes:

```bash
python3 ops/scripts/openclaw_bridge.py reviews --limit 10
```

Safety:
- Notes are written only under `openclaw/reviews/`.
- Notes are redacted before persistence.
- Notes are review-only and never mutate trading state, config, logs, or live execution.
