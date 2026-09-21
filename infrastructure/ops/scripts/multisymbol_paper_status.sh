#!/usr/bin/env bash
set -euo pipefail

HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
BASE="http://127.0.0.1:${HEALTH_PORT}"

printf '== health ==\n'
curl -fsS --max-time 2 "${BASE}/internal/health" | jq .
printf '\n== latency ==\n'
curl -fsS --max-time 2 "${BASE}/internal/latency" | jq .
printf '\n== risk ==\n'
curl -fsS --max-time 2 "${BASE}/internal/risk_metrics" | jq .
printf '\n== orders ==\n'
curl -fsS --max-time 2 "${BASE}/internal/orders" | jq .
printf '\n== pnl ==\n'
curl -fsS --max-time 2 "${BASE}/internal/pnl" | jq .
