#!/usr/bin/env bash
# Use this as the ExecStart command of the two market-info systemd user units
# (void-upstox-market-info{,-fundamentals}.service), keeping the Friday
# --fundamentals flag. Do not schedule the warehouse separately.
# The DuckDB UI attaches lake.duckdb once; reconnect/restart that UI after a
# refresh to see the new catalog. Metabase may also need a connection refresh.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"
export PYTHONPATH="${ROOT}/research${PYTHONPATH:+:${PYTHONPATH}}"
PY="${ROOT}/.venv/bin/python"
LOG="${ROOT}/runtime/lake_warehouse_refresh.log"

"$PY" research/data/research/upstox_market_info.py "$@"
mkdir -p "$(dirname "$LOG")"
if nice -n 19 ionice -c3 "$PY" -m data.research.lake_warehouse >>"$LOG" 2>&1; then
  printf '[%s] warehouse refresh OK\n' "$(TZ=Asia/Kolkata date -Is)" | tee -a "$LOG"
else
  printf '[%s] warehouse refresh FAILED; previous warehouse retained when present; inspect %s\n' \
    "$(TZ=Asia/Kolkata date -Is)" "$LOG" | tee -a "$LOG" >&2
  exit 1
fi
