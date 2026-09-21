#!/usr/bin/env bash
set -euo pipefail

OUT_DIR="${VOID_SYSTEMS_CLOUD_BENCH_DIR:-ops/profiles/cloud}"
BUILD_DIR="${VOID_SYSTEMS_BUILD_DIR:-build}"
URL="${VOID_SYSTEMS_UPSTOX_PROFILE_URL:-https://api.upstox.com/v3/user/profile}"
mkdir -p "${OUT_DIR}"
TS="$(date -u +%Y%m%dT%H%M%SZ)"

printf 'VOID SYSTEMS cloud latency benchmark %s\n' "${TS}"

if command -v curl >/dev/null 2>&1; then
  CURL_OUT="${OUT_DIR}/upstox_curl_${TS}.txt"
  for _ in $(seq 1 100); do
    curl -w "%{time_connect},%{time_appconnect},%{time_total}\n" -o /dev/null -s "${URL}" || true
  done > "${CURL_OUT}"
  awk -F, 'NF==3{c+=$1; t+=$3; n++} END{if(n) printf "curl_connect_avg_ms=%.3f curl_total_avg_ms=%.3f samples=%d\n", c/n*1000, t/n*1000, n}' "${CURL_OUT}"
fi

if command -v hping3 >/dev/null 2>&1; then
  hping3 -S -p 443 api.upstox.com -c 100 > "${OUT_DIR}/hping3_${TS}.txt" 2>&1 || true
fi

if command -v cyclictest >/dev/null 2>&1; then
  cyclictest -t1 -p99 -n -i1000 -l10000 > "${OUT_DIR}/cyclictest_${TS}.txt"
fi

if command -v mlc >/dev/null 2>&1; then
  mlc --latency_matrix > "${OUT_DIR}/mlc_latency_${TS}.txt" || true
fi

if [[ -x "${BUILD_DIR}/latency_regression" ]]; then
  "${BUILD_DIR}/latency_regression" > "${OUT_DIR}/latency_regression_${TS}.txt"
elif [[ -x "${BUILD_DIR}/perf_bench" ]]; then
  "${BUILD_DIR}/perf_bench" > "${OUT_DIR}/perf_bench_${TS}.txt"
fi

if command -v perf >/dev/null 2>&1 && [[ -x "${BUILD_DIR}/trading_firm" ]]; then
  perf stat -e cache-misses,cache-references,L1-dcache-loads,L1-dcache-misses \
    "${BUILD_DIR}/trading_firm" --mode=paper --config=config.yaml --duration-sec=1 \
    > "${OUT_DIR}/perf_trading_${TS}.out" 2> "${OUT_DIR}/perf_trading_${TS}.txt" || true
fi

printf 'Reports written to %s\n' "${OUT_DIR}"
