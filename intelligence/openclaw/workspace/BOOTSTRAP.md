# Bootstrap

Confirm that this OpenClaw workspace is read-only for trading operations.

First safe checks:

```bash
cd /home/deepak/void-systems
python3 ops/scripts/openclaw_bridge.py status
python3 ops/scripts/openclaw_bridge.py hermes
```

After confirming the checks work, continue using the workspace skills. Do not request or execute trading mutations from OpenClaw.
