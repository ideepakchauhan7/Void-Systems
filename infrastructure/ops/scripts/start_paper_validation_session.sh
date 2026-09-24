#!/usr/bin/env bash
# One command to start an MFT-102 paper validation session: the path that WRITES a
# manifest record (upstox_paper_validation.sh, append mode), run as its own systemd
# user unit so it outlives the shell or app that started it.
#
# Not to be confused with run_mft101_session.sh, which launches the engine directly
# and writes no manifest record -- fine for MFT-101, useless for MFT-102, which is
# judged only on manifest records. Both detach for the same reason: on 2026-09-22 and
# again on 2026-09-24 a session died mid-run with the app/cgroup that launched it
# (the second time, systemd-oomd killed the Claude app's cgroup under memory pressure).
#
#   start_paper_validation_session.sh            wait for 09:15 IST, run 22,500 s
#   start_paper_validation_session.sh --now      start now, end 15:25 IST (shortened:
#                                                fails MFT-102's 22,500 s minimum)
#   start_paper_validation_session.sh --dry-run  checks only, launches nothing
#
# Status: systemctl --user status void-paper-session    Output: <run_dir>/validation.out
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv

UNIT="void-paper-session"
PORT=18140
WAIT=true
DRY_RUN=false
for arg in "$@"; do
  case "${arg}" in
    --now) WAIT=false ;;
    --dry-run) DRY_RUN=true ;;
    *) echo "unknown argument: ${arg}" >&2; exit 2 ;;
  esac
done

require_cmd systemd-run
require_cmd curl
require_cmd jq

if systemctl --user is-active --quiet "${UNIT}"; then
  echo "${UNIT} is already running; refusing to start a second session." >&2
  exit 3
fi
if ss -ltn | grep -q ":${PORT} "; then
  echo "port ${PORT} is already in use; is another engine running?" >&2
  exit 3
fi

# Fail now, not at 09:15, on a missing or expired token. Only the status code is printed.
[[ -n "${UPSTOX_ACCESS_TOKEN:-}" ]] || { echo "UPSTOX_ACCESS_TOKEN is not set (.env); refresh it first." >&2; exit 4; }
code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 \
  -H "Authorization: Bearer ${UPSTOX_ACCESS_TOKEN}" -H "Accept: application/json" \
  https://api.upstox.com/v2/user/profile || true)"
[[ "${code}" == "200" ]] || { echo "Upstox token check returned HTTP ${code}; refresh it first." >&2; exit 4; }
# MFT-129: not fatal -- without it the engine runs paper-only and logs sandbox_shadow_disabled.
[[ -n "${UPSTOX_SANDBOX_ACCESS_TOKEN:-}" ]] || echo "warning: UPSTOX_SANDBOX_ACCESS_TOKEN not set; orders will NOT be shadowed to the sandbox." >&2

if [[ "${WAIT}" == true ]]; then
  now="$(date +%s)"; open="$(TZ=Asia/Kolkata date -d 'today 09:15' +%s)"
  # upstox_paper_validation.sh allows a 300 s grace; later than that it would sleep to TOMORROW.
  (( now <= open + 300 )) || { echo "past 09:20 IST: a full session no longer fits today. Use --now for a shortened one." >&2; exit 5; }
  duration=22500
else
  duration="$(( $(TZ=Asia/Kolkata date -d 'today 15:25' +%s) - $(date +%s) ))"
  (( duration > 600 )) || { echo "less than 10 minutes to 15:25 IST; nothing worth running." >&2; exit 5; }
fi

if [[ "${DRY_RUN}" == true ]]; then
  log_info "dry run OK: token HTTP ${code}, port ${PORT} free, duration ${duration}s, wait_for_market=${WAIT}. Launched nothing."
  exit 0
fi

VOID_SYSTEMS_PAPER_SMOKE_DURATION_SEC="${duration}" VOID_SYSTEMS_PAPER_SMOKE_HEALTH_PORT="${PORT}" \
  infrastructure/ops/scripts/paper_smoke_session.sh >/dev/null
signal="intelligence/agents/signals/paper_smoke_session.json"
run_dir="$(jq -r .run_dir "${signal}")"
config_path="$(jq -r .config_path "${signal}")"

systemd-run --user --unit="${UNIT}" --collect \
  -p WorkingDirectory="${REPO_ROOT}" \
  -p StandardOutput="file:${REPO_ROOT}/${run_dir}/validation.out" \
  -p StandardError="file:${REPO_ROOT}/${run_dir}/validation.out" \
  --setenv=PATH="${PATH}" \
  --setenv=VOID_SYSTEMS_CONFIG="${config_path}" \
  --setenv=VOID_SYSTEMS_HEALTH_PORT="${PORT}" \
  --setenv=UPSTOX_PAPER_SESSIONS=1 \
  --setenv=UPSTOX_PAPER_APPEND=true \
  --setenv=UPSTOX_WAIT_FOR_MARKET="${WAIT}" \
  --setenv=UPSTOX_PAPER_SESSION_SECONDS="${duration}" \
  systemd-inhibit --what=sleep:idle --who=void-systems --why="paper validation session" \
  "${REPO_ROOT}/infrastructure/ops/scripts/upstox_paper_validation.sh"

log_info "started ${UNIT}: run_dir=${run_dir} duration=${duration}s wait_for_market=${WAIT}"
log_info "status: systemctl --user status ${UNIT}    output: ${run_dir}/validation.out"
