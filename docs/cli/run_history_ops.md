# MFT run history and operations (Phase 6)

Phase 6 adds read-only navigation for MFT audit runs and a small set of local operational checks. Every invocation still gets its own normal MFT audit manifest.

## Run history

```text
mft runs list [--limit 20]
mft runs show RUN_ID
mft runs artifacts RUN_ID
mft runs logs RUN_ID [--tail 50]
```

`list` is limited to 1–100 records and includes other in-progress directories as `RUNNING` (it omits the list command's own incomplete run). `show` returns the redacted manifest, or the started record when a run has not finished. `artifacts` resolves manifest artifact paths and reports only regular files located inside the selected run directory; paths outside it and symlinks are omitted. `logs` reads only `events.jsonl`, returns the last 1–200 entries, and exposes only timestamp, event, and status fields. Run IDs are validated, direct child directories only, and symlinked run directories are rejected.

## Local services and metrics

```text
mft ops services list
mft ops services status [--service engine|prometheus|grafana]
mft ops metrics
```

The allowlist is the configured engine health port, Prometheus readiness on `127.0.0.1:9090`, and Grafana health on `127.0.0.1:3000`. Status makes GET requests only. Engine output includes a small allowlist of health fields; it does not return health payloads wholesale. Metrics reads the engine `/metrics` endpoint with a 256 KiB response cap and reports metric names and sample counts without values or labels.

## Alerts and logs

```text
mft ops alerts
mft ops logs --service agents|engine [--tail 50]
```

`ops alerts` first reads the local Prometheus `/api/v1/alerts` endpoint and returns only alert name, severity, state, and activation time. If Prometheus is unavailable, it may report the repository's local configured thresholds; it labels them as thresholds and marks active alerts unavailable. It does not claim they are firing alerts.

Agent logs are read from the 20 newest files in the known JSONL directory and expose timestamp, level, and agent name only; reads are capped at 100 KiB per file. Engine logs are limited to `logs/system.log`, `logs/risk.log`, and `logs/latency.log`; the tail is bounded to 200 lines per command and 1 MiB per file. Credential, account, and order-identifier fields are redacted; matching raw lines are replaced with a redaction marker. No trading process is started, stopped, paused, or controlled.

## Jobs and dashboard navigation

```text
mft ops jobs list
mft ops jobs status --job trading_engine|prometheus_exporter|telegram_monitor|full_universe_recorder|stat_arb_paper|mft:RUN_ID
mft dashboard status [--view research|paper|live|risk|agents]
mft dashboard open [--view research|paper|live|risk|agents]
```

Job inspection reads only the named PID files under `runtime/` and direct MFT run directories. A PID is reported as running only when the process exists and its command line matches that job's allowlisted program name; the PID itself and command line are not returned. Missing, invalid, stale, and unreadable PID files are distinct. `mft:RUN_ID` reads the corresponding start/finish manifest. There is no kill action.

Dashboard status maps the requested view to the existing terminal console. `open` starts that console in the current interactive terminal; it does not launch Grafana or start any service. The `live` view passes `--mode live` only as the dashboard's expected-mode label; engine-reported mode remains authoritative and is not changed. The console's existing order, pause/resume, and kill-switch actions remain disabled.

## Verification limits

Automated Phase 6 tests use temporary run folders, synthetic logs, and a fake GET transport. Implementation does not probe the operator's currently running services or modify runtime state beyond the normal MFT audit record for a command invocation. An unavailable local endpoint remains unavailable; it is not treated as proof that the engine or trading session is healthy.
