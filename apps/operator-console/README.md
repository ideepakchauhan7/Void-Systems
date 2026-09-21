# VOID SYSTEMS Operator Console

Read-only React/TypeScript operations console with a separate Python gateway.
It does not add libraries, callbacks, serialization, sockets, database access,
or logging to the trading hot path.

## Architecture

```mermaid
flowchart LR
    E["C++ trading engine"] -->|"loopback GET, bounded poll"| G["Python gateway :18082"]
    G -->|"cached /api/v1/snapshot"| B["React browser process"]
    M["Bundled mock fixture"] --> G
```

The gateway polls each engine endpoint once per interval and replaces one
in-memory snapshot. Browser count therefore does not multiply engine load.
There is no queue and no command proxy.

## Install and build

```bash
cd /home/deepak/void-systems/apps/operator-console
npm install
npm run build
```

## Mock mode

From the repository root:

```bash
PYTHONPATH=intelligence .venv/bin/python apps/operator-console/gateway.py --mock
```

Open `http://127.0.0.1:18082`.

## Trading-core connection

Start the existing paper engine through its normal session script, then run:

```bash
PYTHONPATH=intelligence \
INTERNAL_API_URL=http://127.0.0.1:18081 \
.venv/bin/python apps/operator-console/gateway.py
```

`INTERNAL_API_SECRET`, when configured, is read only by the server-side
`InternalAPIClient`. It is never sent to the browser.

For frontend development, run the gateway and then `npm run dev`; Vite proxies
`/api` to the loopback gateway.

## Supported in v1

- Engine, mode, feed, promotion and risk-lock state
- L1 market snapshots and sequence numbers
- Aggregate P&L and gross exposure
- Open positions and open orders
- Risk ratios, counters and reasons
- Engine latency histograms
- Explicit stale/unavailable states

## Not supported in v1

- Trading or risk commands
- Full-depth books and delta streams
- Executions and completed-order history
- Strategy lifecycle controls
- Per-position P&L, margin, Greeks or capital
- Logs, alerts and historical chart APIs
- Remote or multi-user access

These require authoritative backend contracts and a separately approved safety
design; the UI does not fabricate them from mock data.
