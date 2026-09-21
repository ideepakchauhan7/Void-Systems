#!/usr/bin/env bash
set -euo pipefail

HEALTH_URL="${VOID_SYSTEMS_HEALTH_URL:-http://127.0.0.1:18081/internal/latency}"
OUT="${VOID_SYSTEMS_LATENCY_REALTIME_LOG:-infrastructure/logs/latency_realtime.log}"
BASELINE_US="${VOID_SYSTEMS_LATENCY_BASELINE_US:-100}"
INTERVAL="${VOID_SYSTEMS_LATENCY_SAMPLE_INTERVAL:-0.1}"

mkdir -p "$(dirname "${OUT}")"

alert() {
  local message="$1"
  printf '%s\n' "${message}" >&2
  if [[ -x void-systems/infrastructure/ops/monitoring/alerts/send_alert.sh ]]; then
    void-systems/infrastructure/ops/monitoring/alerts/send_alert.sh WARNING "${message}" latency >/dev/null 2>&1 || true
  fi
}

while true; do
  ts_ns="$(date +%s%N)"
  body="$(curl -fsS --max-time 0.08 "${HEALTH_URL}" 2>/dev/null || true)"
  if [[ -z "${body}" ]]; then
    printf '{"ts_ns":%s,"status":"unreachable"}\n' "${ts_ns}" >> "${OUT}"
    sleep "${INTERVAL}"
    continue
  fi
  printf '{"ts_ns":%s,"status":"ok","latency":%s}\n' "${ts_ns}" "${body}" >> "${OUT}"
  p99="$(printf '%s' "${body}" | jq -r '.end_to_end.p99_us // .tick_to_trade.p99_us // 0' 2>/dev/null || printf '0')"
  if awk -v p="${p99}" -v b="${BASELINE_US}" 'BEGIN{exit !(p > b * 2)}'; then
    alert "Latency spike: p99 ${p99}us exceeded 2x baseline ${BASELINE_US}us"
  fi
  sleep "${INTERVAL}"
done
