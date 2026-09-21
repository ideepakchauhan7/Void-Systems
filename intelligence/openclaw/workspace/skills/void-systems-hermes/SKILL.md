---
name: void-systems-hermes
description: Review Hermes memory summaries and proposed reusable skills.
---

# VOID SYSTEMS Hermes Review

Use when the operator asks about Hermes, self-evolving memory, learned skills, recurring lessons, or proposed playbooks.

From the VOID SYSTEMS repo root run:

```bash
python3 ops/scripts/openclaw_bridge.py hermes
```

Generate the full Hermes/OpenClaw review dashboard:

```bash
python3 ops/scripts/openclaw_bridge.py hermes-report
```

After the operator reviews a proposed skill, mark the review outcome without enabling anything:

```bash
python3 ops/scripts/openclaw_bridge.py skill-status --id "skill-id" --status REVIEWED --reason "Evidence reviewed and accepted"
python3 ops/scripts/openclaw_bridge.py skill-status --id "skill-id" --status REJECTED --reason "Rejected after review"
python3 ops/scripts/openclaw_bridge.py skill-status --id "skill-id" --status ARCHIVED --reason "No longer relevant"
```

Summarize:
- latest Hermes learning summary
- latest Hermes review report path
- proposed skills and their status
- OpenClaw review outcomes
- recurring agent patterns
- evidence paths
- whether proposals are review-only

Safety:
- Never auto-enable a Hermes skill.
- Never import or execute generated skill content.
- `skill-status` is review metadata only; it does not modify trading config or runtime behavior.
- If the operator wants to adopt a skill, recommend manual code review and tests first.
