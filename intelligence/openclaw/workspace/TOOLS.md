# VOID SYSTEMS Tools

Run VOID SYSTEMS OpenClaw commands from the repository root:

```bash
python3 ops/scripts/openclaw_bridge.py status
python3 ops/scripts/openclaw_bridge.py latency
python3 ops/scripts/openclaw_bridge.py hermes
python3 ops/scripts/openclaw_bridge.py hermes-report
python3 ops/scripts/openclaw_bridge.py skill-status --id "skill-id" --status REVIEWED --reason "Operator reviewed evidence"
python3 ops/scripts/openclaw_bridge.py reports
python3 ops/scripts/openclaw_bridge.py logs --files 4 --lines 10
python3 ops/scripts/openclaw_bridge.py review --title "Session observation" --body "Review-only note" --tags paper
python3 ops/scripts/openclaw_bridge.py reviews --limit 10
python3 ops/scripts/openclaw_bridge.py refuse "requested action"
```

The bridge is read-only for trading. It never sends POST/PUT/DELETE requests to trading APIs and never loads `.env`.
`skill-status` only updates inert Hermes proposal metadata and writes an OpenClaw review note.

If a request asks for order placement, cancellation, kill switch, pause/resume, config writes, token display, or live execution, use the `refuse` command and provide a safe diagnostic alternative.
