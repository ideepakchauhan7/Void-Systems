#!/usr/bin/env bash
set -euo pipefail

load_dotenv() {
  local key value
  [[ -f ".env" ]] || return 0
  while IFS='=' read -r key value || [[ -n "${key}" ]]; do
    [[ "${key}" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    [[ -n "${!key+x}" ]] && continue
    export "${key}=${value}"
  done < ".env"
}

load_dotenv

CONFIG_PATH="${VOID_SYSTEMS_CONFIG:-config.yaml}"
BUILD_DIR="${VOID_SYSTEMS_BUILD_DIR:-build}"

if [[ ! -f "${CONFIG_PATH}" ]]; then
  echo "config not found: ${CONFIG_PATH}" >&2
  exit 2
fi

if [[ -z "${UPSTOX_ACCESS_TOKEN:-}" && ! -f "runtime/upstox_token.enc" ]]; then
  echo "missing Upstox token: export UPSTOX_ACCESS_TOKEN or create runtime/upstox_token.enc" >&2
  exit 3
fi

.venv/bin/python infrastructure/ops/scripts/pre_market_readiness.py \
  --set-pnl-reconciliation-flag --config "${CONFIG_PATH}"

cmake -S . -B "${BUILD_DIR}" -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF
cmake --build "${BUILD_DIR}" -j2

disk_available_kb="$(df -Pk . | awk 'NR == 2 { print $4 }')"
if [[ "${disk_available_kb}" -lt 10485760 ]]; then
  echo "disk space below 10GB" >&2
  exit 4
fi

if command -v timedatectl >/dev/null 2>&1; then
  ntp_state="$(timedatectl show -p NTPSynchronized --value 2>/dev/null || true)"
  if [[ "${ntp_state}" != "yes" && "${VOID_SYSTEMS_NTP_SYNCED:-}" != "true" ]]; then
    echo "system clock is not confirmed NTP synchronized" >&2
    exit 5
  fi
elif [[ "${VOID_SYSTEMS_NTP_SYNCED:-}" != "true" ]]; then
  echo "timedatectl unavailable; set VOID_SYSTEMS_NTP_SYNCED=true after external NTP verification" >&2
  exit 5
fi

"${BUILD_DIR}/trading_firm" --mode=live --config="${CONFIG_PATH}" --pre-live-check
