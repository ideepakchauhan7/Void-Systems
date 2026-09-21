#!/usr/bin/env bash
set -euo pipefail

CONFIG_PATH="${VOID_SYSTEMS_CONFIG:-config.yaml}"
MODE="${VOID_SYSTEMS_MODE:-paper}"
HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"

cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF
cmake --build build -j2
exec ./build/trading_engine --mode="${MODE}" --config "${CONFIG_PATH}" --health-port "${HEALTH_PORT}"
