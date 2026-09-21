#!/usr/bin/env bash
set -euo pipefail

CONFIG_PATH="${VOID_SYSTEMS_CONFIG:-config.yaml}"
DURATION_SEC="${SOAK_DURATION_SEC:-900}"
HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
BINARY="${VOID_SYSTEMS_BINARY:-./build/trading_firm}"

if [[ ! -x "${BINARY}" ]]; then
  echo "trading binary not found or not executable: ${BINARY}" >&2
  echo "build with: cmake --build build -j2" >&2
  exit 2
fi

exec "${BINARY}" --mode=paper --config "${CONFIG_PATH}" --duration-sec "${DURATION_SEC}" --health-port "${HEALTH_PORT}"
