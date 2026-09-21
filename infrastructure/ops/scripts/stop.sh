#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv

PID_FILE="$(trading_pid_file)"

if [[ -f "${PID_FILE}" ]] && pid_is_alive "$(cat "${PID_FILE}")"; then
  pid="$(cat "${PID_FILE}")"
  kill -TERM "${pid}" >/dev/null 2>&1 || true
  for _ in $(seq 1 10); do
    pid_is_alive "${pid}" || break
    sleep 1
  done
  if pid_is_alive "${pid}"; then
    kill -KILL "${pid}" >/dev/null 2>&1 || true
  fi
  rm -f "${PID_FILE}"
elif [[ -f "${PID_FILE}" ]]; then
  rm -f "${PID_FILE}"
fi

pkill -TERM -f "trading_engine" || true
pkill -TERM -f "trading_firm" || true
