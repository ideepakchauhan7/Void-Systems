#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"

cd "${REPO_ROOT}"

# Make `agents`, `data` and `ops` importable. The venv has no .pth for this (see
# void_systems_paths.pth, which was never installed), so without it every script
# below fails on `import agents`.
export PYTHONPATH="${REPO_ROOT}/intelligence:${REPO_ROOT}/research:${REPO_ROOT}/infrastructure${PYTHONPATH:+:${PYTHONPATH}}"

timestamp_utc() {
  date -u +%FT%TZ
}

timestamp_compact() {
  date -u +%Y%m%dT%H%M%SZ
}

load_dotenv() {
  [[ -f ".env" ]] || return 0
  local line key value
  while IFS= read -r line || [[ -n "${line}" ]]; do
    line="${line%$'\r'}"
    [[ -z "${line//[[:space:]]/}" ]] && continue
    [[ "${line}" =~ ^[[:space:]]*# ]] && continue
    [[ "${line}" == *"="* ]] || continue
    key="${line%%=*}"
    value="${line#*=}"
    key="${key//[[:space:]]/}"
    [[ "${key}" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    [[ -n "${!key+x}" ]] && continue
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    if [[ "${value}" == \"*\" && "${value}" == *\" ]]; then
      value="${value:1:${#value}-2}"
    elif [[ "${value}" == \'*\' && "${value}" == *\' ]]; then
      value="${value:1:${#value}-2}"
    fi
    export "${key}=${value}"
  done < ".env"
}

log_info() {
  printf '[%s] %s\n' "$(timestamp_utc)" "$*"
}

require_file() {
  local path="$1"
  if [[ ! -f "${path}" ]]; then
    printf 'required file not found: %s\n' "${path}" >&2
    exit 2
  fi
}

require_cmd() {
  local cmd="$1"
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    printf 'required command not found: %s\n' "${cmd}" >&2
    exit 2
  fi
}

trading_pid_file() {
  printf '%s\n' "${VOID_SYSTEMS_PID_FILE:-runtime/trading_firm.pid}"
}

pid_is_alive() {
  local pid="${1:-}"
  [[ -n "${pid}" ]] && kill -0 "${pid}" >/dev/null 2>&1
}

notify_event() {
  local severity="${1:-INFO}"
  local message="${2:-}"
  if [[ -x "infrastructure/ops/monitoring/alerts/send_alert.sh" ]]; then
    "infrastructure/ops/monitoring/alerts/send_alert.sh" "${severity}" "${message}" "ops" >/dev/null 2>&1 || true
  fi
}

DEFAULT_HEALTH_PORT="18081"

health_port() {
  printf '%s\n' "${VOID_SYSTEMS_HEALTH_PORT:-18081}"
}
