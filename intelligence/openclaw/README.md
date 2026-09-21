# VOID SYSTEMS OpenClaw Integration

This directory is a workspace-scoped OpenClaw integration for VOID SYSTEMS. It gives OpenClaw a safe operator interface to read status, latency, reports, Hermes memory, and proposed skills without giving it trading authority.

## Safety Contract

- OpenClaw is read-only by default.
- OpenClaw must not place, modify, or cancel orders.
- OpenClaw must not trigger kill switch, pause/resume trading, reload config, or edit `.env`.
- OpenClaw may write only review notes and inert Hermes skill status metadata outside the trading path if the operator explicitly asks.
- All runtime access goes through `ops/scripts/openclaw_bridge.py`.

## Workspace

Use `openclaw/workspace` as the OpenClaw workspace. It contains the bootstrap files and workspace skills:

- `AGENTS.md`
- `SOUL.md`
- `TOOLS.md`
- `IDENTITY.md`
- `USER.md`
- `skills/void-systems-*`
- `../reviews/` for redacted, review-only operator notes

If your OpenClaw config supports workspace skills, point `agents.defaults.workspace` to:

```text
/home/deepak/void-systems/openclaw/workspace
```

A ready-to-copy example is available at:

```text
openclaw/openclaw.example.json
```

## Smoke Tests

From the VOID SYSTEMS repo root:

```bash
python3 ops/scripts/openclaw_bridge.py status
python3 ops/scripts/openclaw_bridge.py latency
python3 ops/scripts/openclaw_bridge.py hermes
python3 ops/scripts/openclaw_bridge.py hermes-report
python3 ops/scripts/openclaw_bridge.py skill-status --id "skill-id" --status REVIEWED --reason "Operator reviewed evidence"
python3 ops/scripts/openclaw_bridge.py reports
python3 ops/scripts/openclaw_bridge.py logs --files 2 --lines 5
python3 ops/scripts/openclaw_bridge.py review --title "Session observation" --body "Review-only note" --tags paper
python3 ops/scripts/openclaw_bridge.py reviews
```
