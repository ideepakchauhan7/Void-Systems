# VOID SYSTEMS Force-Directed Project Graph

Generated: `2026-05-14T18:45:44.893040+00:00`

Open the interactive force-directed viewer:

```text
ops/visualization/system_graph_3d.html
```

The viewer is a standalone HTML file with the graph embedded. It does not call the trading engine, load credentials, or require a dev server.

Machine-readable graph:

```text
data/analytics/system_graph.json
```

## What It Shows

- C++ hot path: feed, order book, strategy hooks, risk gate, gateway, OMS, PnL, metrics, logs
- Upstox boundaries: live WebSocket, REST API, sandbox order-ack probe
- Python agents: all discovered agents, model routing, memory usage, logs, signals, proposals, reports
- Hermes/OpenClaw: memory/evolution, review-only skills, review evidence
- Research pipeline: market data, data lake, feature store, backtests, proposals
- Operations: pre-market, session, EOD, reconciliation, Grafana/Prometheus

## Summary

- Nodes: 117
- Edges: 435

## Groups

- config: 2
- connectivity: 6
- core: 2
- data: 6
- execution: 5
- external: 7
- governance: 7
- intelligence: 7
- model: 3
- observability: 7
- operations: 14
- portfolio: 5
- research: 9
- risk: 9
- runtime: 7
- storage: 10
- strategy: 8
- trading: 3

## Refresh

```bash
python3 ops/visualization/build_system_graph.py
```

Then reopen:

```text
ops/visualization/system_graph_3d.html
```

## Controls

- Drag empty space to pan the graph
- Mouse wheel or `-` / `+` to zoom
- `Fit` to refit the current view
- `Charge` to loosen or tighten force spacing
- `Overview map` for the readable grouped system map
- `Agent layer` for individual agents with shared services
- `Full detail` for every discovered node and edge
- `Smart labels` and focus fading to keep dense views readable

Optional camera parameters:

```text
ops/visualization/system_graph_3d.html?view=overview&zoom=1&spread=1.35&labels=smart
```
