---
name: void-systems-reports
description: Discover and summarize recent VOID SYSTEMS reports, EOD reviews, and proposals.
---

# VOID SYSTEMS Reports

Use when the operator asks for daily reports, EOD reviews, reconciliation output, alpha proposals, optimizer proposals, or report locations.

From the VOID SYSTEMS repo root run:

```bash
python3 ops/scripts/openclaw_bridge.py reports --limit 8
```

Summarize:
- latest report paths
- latest proposal paths
- latest EOD review paths
- short previews where available

Safety:
- Do not rewrite reports.
- Do not edit alpha or parameter proposals.
- Do not promote proposals to live trading.
