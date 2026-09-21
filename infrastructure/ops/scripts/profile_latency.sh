#!/usr/bin/env bash
set -euo pipefail

BUILD_DIR="${VOID_SYSTEMS_BUILD_DIR:-build}"
MAX_PAYLOAD_NS="${VOID_SYSTEMS_MAX_UPSTOX_PAYLOAD_NS:-1000000}"

cmake -S . -B "${BUILD_DIR}" -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF
cmake --build "${BUILD_DIR}" -j2

output="$("${BUILD_DIR}/perf_bench")"
echo "${output}"

payload_ns="$(printf '%s\n' "${output}" | awk '{
  for (i = 1; i <= NF; ++i) {
    split($i, kv, "=")
    if (kv[1] == "upstox_payload_ns") print kv[2]
  }
}')"

if [[ -z "${payload_ns}" || "${payload_ns}" -gt "${MAX_PAYLOAD_NS}" ]]; then
  echo "Upstox payload serialization latency above threshold: ${payload_ns:-missing} ns" >&2
  exit 2
fi

if command -v perf >/dev/null 2>&1; then
  perf stat -e cycles,instructions,cache-misses "${BUILD_DIR}/perf_bench" >/dev/null || true
fi

if [[ "${VOID_SYSTEMS_RUN_VALGRIND:-false}" == "true" ]]; then
  if ! command -v valgrind >/dev/null 2>&1; then
    echo "valgrind requested but not installed" >&2
    exit 3
  fi
  valgrind --leak-check=summary --error-exitcode=4 "${BUILD_DIR}/perf_bench" >/dev/null
fi
