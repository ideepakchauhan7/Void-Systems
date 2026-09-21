#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "${ROOT}"
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${ROOT}/.venv/bin/python"

MODE="${VOID_SYSTEMS_MODE:-paper}"
HEALTH_PORT="${VOID_SYSTEMS_HEALTH_PORT:-18081}"
TEST_MODE=false
if [[ "${1:-}" == "--test" ]]; then
  TEST_MODE=true
  export AGENT_TEST_MODE=true
fi
LOG="logs/startup_$(TZ=Asia/Kolkata date +%Y%m%d).log"
mkdir -p logs runtime void-systems/research/data/eod

log() {
  printf '[%s] %s\n' "$(TZ=Asia/Kolkata date '+%F %T %Z')" "$*" | tee -a "${LOG}"
}

check_cpu_isolation() {
  if grep -qE 'isolcpus|nohz_full|rcu_nocbs' /proc/cmdline; then
    log "PASS cpu isolation kernel args present"
  else
    log "WARN cpu isolation kernel args missing"
  fi
}

check_huge_pages() {
  local pages
  pages="$(awk '/HugePages_Total/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)"
  if [[ "${pages}" -ge 1024 ]]; then
    log "PASS huge pages ${pages}"
  else
    log "WARN huge pages ${pages}"
  fi
}

check_ntp_sync() {
  if command -v timedatectl >/dev/null 2>&1 && timedatectl show -p NTPSynchronized --value 2>/dev/null | grep -qi yes; then
    log "PASS ntp synchronized"
  else
    log "WARN ntp synchronization not confirmed"
  fi
}

check_disk_space() {
  local free_kb
  free_kb="$(df -Pk . | awk 'NR==2 {print $4}')"
  if [[ "${free_kb}" -gt 20971520 ]]; then
    log "PASS disk free above 20GB"
  else
    log "WARN disk free below 20GB free_kb=${free_kb}"
  fi
}

wait_for_endpoint() {
  local url="http://127.0.0.1:${HEALTH_PORT}/internal/health"
  for _ in $(seq 1 60); do
    if curl -fsS --max-time 1 "${url}" >/dev/null 2>&1; then
      log "PASS core API ready ${url}"
      return 0
    fi
    sleep 1
  done
  log "FAIL core API not ready ${url}"
  return 1
}

core_pid_for_port() {
  ps -eo pid,comm,args | awk -v port="${HEALTH_PORT}" \
    '$2 == "trading_firm" && index($0, "--health-port=" port) > 0 {print $1; exit}'
}

log "Starting VOID SYSTEMS HFT firm mode=${MODE} test_mode=${TEST_MODE}"
check_cpu_isolation
check_huge_pages
check_ntp_sync
check_disk_space

if [[ "${TEST_MODE}" == "true" ]]; then
  AGENT_TEST_MODE=true "${PYTHON_BIN}" void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py --test >> "${LOG}" 2>&1
  AGENT_TEST_MODE=true "${PYTHON_BIN}" void-systems/intelligence/agents/governance/firm_state_agent.py --test >> "${LOG}" 2>&1
  log "Startup test complete"
  exit 0
fi

if [[ -n "$(core_pid_for_port)" ]]; then
  log "core already running on health_port=${HEALTH_PORT}"
else
  CORE_CMD=(./build/trading_firm --mode="${MODE}" --config=config.yaml --health-port="${HEALTH_PORT}")
  if command -v numactl >/dev/null 2>&1; then
    CORE_CMD=(numactl --cpunodebind=0 --membind=0 taskset -c "${VOID_SYSTEMS_TRADING_CORES:-0,1,2,3}" "${CORE_CMD[@]}")
  else
    CORE_CMD=(taskset -c "${VOID_SYSTEMS_TRADING_CORES:-0,1,2,3}" "${CORE_CMD[@]}")
  fi
  setsid -f "${CORE_CMD[@]}" >> "${LOG}" 2>&1
  sleep 1
  core_pid_for_port > runtime/trading_firm.pid
  if [[ ! -s runtime/trading_firm.pid ]]; then
    log "FAIL core process not found after launch"
    exit 1
  fi
  log "started core pid=$(cat runtime/trading_firm.pid)"
fi

wait_for_endpoint

if command -v ollama >/dev/null 2>&1; then
  if ! curl -fsS --max-time 1 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
    nohup ollama serve >/tmp/void_systems_ollama.log 2>&1 &
    sleep 5
  fi
  log "ollama checked"
else
  log "WARN ollama command unavailable"
fi

AGENT_TEST_MODE=true "${PYTHON_BIN}" - <<'PY' >> "${LOG}" 2>&1 || true
from agents.shared.models.model_health import ModelHealthChecker
import asyncio, json
async def main():
    print(json.dumps(await ModelHealthChecker().check_all(), default=str)[:2000])
asyncio.run(main())
PY

if ! pgrep -af "void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py --mode=${MODE}" >/dev/null 2>&1; then
  INTERNAL_API_URL="http://127.0.0.1:${HEALTH_PORT}" nohup "${PYTHON_BIN}" void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py --mode="${MODE}" \
    >> logs/full_stack_agents.log 2>&1 &
  echo "$!" > runtime/full_stack_agents.pid
  log "started orchestrator pid=$(cat runtime/full_stack_agents.pid)"
fi

if [[ "${MODE}" == "paper" && "${VOID_SYSTEMS_START_FULL_UNIVERSE_RECORDER:-true}" == "true" ]]; then
  if [[ -f "void-systems/research/data/universe/instrument_catalog.sqlite" ]]; then
    "${PYTHON_BIN}" -m data.research.all_market_universe \
      --requested-scope=all \
      --batch-size="${VOID_SYSTEMS_FULL_UNIVERSE_BATCH_SIZE:-500}" \
      >> "${LOG}" 2>&1 || log "WARN full-universe batch planning failed"
  fi
  void-systems/infrastructure/ops/scripts/start_full_universe_batch_recorder.sh \
    --wait-for-market-open \
    --scope="${VOID_SYSTEMS_FULL_UNIVERSE_SCOPE:-all}" \
    --duration-sec="${VOID_SYSTEMS_FULL_UNIVERSE_BATCH_DURATION_SEC:-45}" \
    >> "${LOG}" 2>&1 || log "WARN full-universe recorder launch failed"
fi

if [[ "${VOID_SYSTEMS_START_MONITORING:-true}" == "true" ]]; then
  EXPORTER_PORT="${VOID_SYSTEMS_EXPORTER_PORT:-9108}"
  if ! pgrep -af "void-systems/infrastructure/ops/monitoring/prometheus_exporter.py.*--port ${EXPORTER_PORT}" >/dev/null 2>&1; then
    INTERNAL_API_URL="http://127.0.0.1:${HEALTH_PORT}" nohup "${PYTHON_BIN}" void-systems/infrastructure/ops/monitoring/prometheus_exporter.py --port "${EXPORTER_PORT}" \
      >> logs/prometheus_exporter.log 2>&1 &
    echo "$!" > runtime/prometheus_exporter.pid
    log "started prometheus exporter pid=$(cat runtime/prometheus_exporter.pid) port=${EXPORTER_PORT}"
  fi
  if ! pgrep -af "void-systems/infrastructure/ops/monitoring/telegram_monitor.py" >/dev/null 2>&1; then
    INTERNAL_API_URL="http://127.0.0.1:${HEALTH_PORT}" nohup "${PYTHON_BIN}" void-systems/infrastructure/ops/monitoring/telegram_monitor.py \
      >> logs/telegram_monitor.log 2>&1 &
    echo "$!" > runtime/telegram_monitor.pid
    log "started telegram monitor pid=$(cat runtime/telegram_monitor.pid)"
  fi
  for _ in $(seq 1 15); do
    if curl -fsS --max-time 1 "http://127.0.0.1:${EXPORTER_PORT}/healthz" >/dev/null 2>&1; then
      log "PASS prometheus exporter ready http://127.0.0.1:${EXPORTER_PORT}/metrics"
      break
    fi
    sleep 1
  done
  if [[ "${VOID_SYSTEMS_START_LIVE_DASHBOARD:-true}" == "true" ]]; then
    log "starting live dashboard foreground"
    INTERNAL_API_URL="http://127.0.0.1:${HEALTH_PORT}" "${PYTHON_BIN}" void-systems/infrastructure/ops/monitoring/live_dashboard.py --mode="${MODE}"
  fi
fi

AGENT_TEST_MODE=true "${PYTHON_BIN}" void-systems/intelligence/agents/layer10_orchestrator/orchestrator.py --test >> "${LOG}" 2>&1 || log "WARN orchestrator test failed"
AGENT_TEST_MODE=true "${PYTHON_BIN}" void-systems/intelligence/agents/governance/firm_state_agent.py --run-once >> "${LOG}" 2>&1 || log "WARN firm briefing smoke failed"

log "Startup complete"
