#!/usr/bin/env bash
# MFT-101: run ONE full-length live-feed paper session, starting itself at the open.
#
# Run it any time before 09:15 IST after refreshing the Upstox token. It checks
# everything it can up front (so a problem surfaces at 08:00, not at 09:15), waits
# for the open, launches the isolated paper_smoke session (MFT-103 config,
# config.yaml untouched), and prints a summary against MFT-101's definition of done.
#
# It re-execs itself into a transient `systemd --user` scope on its own (see the
# block below), so the run survives the invoking shell -- including a Claude Code
# session -- ending. `nohup ... &` is still worth keeping as a first line of
# defence for the few seconds before that re-exec completes:
#
#   nohup infrastructure/ops/scripts/run_mft101_session.sh > logs/mft101_$(date +%Y%m%d).log 2>&1 &
#   infrastructure/ops/scripts/run_mft101_session.sh --dry-run     # checks only, no wait, no launch
#
# To confirm it is genuinely detached once running: `systemctl --user status
# 'mft101-session-*.scope'`. If that reports nothing, the systemd-run re-exec did
# not happen -- check the WARNING line near the top of the log.
#
# Test overrides: MFT101_START_TIME=HH:MM:SS (IST, today), MFT101_DURATION_SEC, MFT101_TEST_LAUNCH (a harmless stand-in command).
set -euo pipefail

SELF="$(readlink -f "${BASH_SOURCE[0]}")"
source "$(dirname "${SELF}")/common.sh"   # cds to the repo root, exports PYTHONPATH, provides load_dotenv/log_info

MARKET_TZ="Asia/Kolkata"
START_TIME="${MFT101_START_TIME:-09:15:00}"
DURATION_SEC="${MFT101_DURATION_SEC:-22500}"   # 09:15:00 -> 15:30:00, the validator's minimum session
GRACE_SEC=300                                   # tolerate a late start up to this long; beyond it, refuse
HEALTH_PORT="${VOID_SYSTEMS_PAPER_SMOKE_HEALTH_PORT:-18140}"
DRY_RUN=false
[[ "${1:-}" == "--dry-run" ]] && DRY_RUN=true

die() { printf '[%s] REFUSING: %s\n' "$(timestamp_utc)" "$*" >&2; exit 2; }

# 2026-09-22: a session launched with plain `nohup ... & disown` died mid-run at
# 12:05 IST with no crash, no OOM signature and no clean shutdown -- the process
# simply vanished, coinciding with the Claude Code session that launched it
# ending. `nohup`/`disown` only detach from the controlling terminal (SIGHUP);
# they do nothing if the whole process tree sits inside a cgroup that gets torn
# down when that session's sandbox exits, which is what appears to have happened.
#
# Fix: re-exec into a transient systemd --user scope FIRST, before anything else
# runs. `--user` scopes live under user@<uid>.service, which is owned by the
# user's persistent systemd instance (parented by PID 1, kept alive by
# `loginctl enable-linger`) -- a completely different cgroup from any per-session
# sandbox, and one that outlives a login session, let alone one coding session.
# Verified empirically before wiring this in: a probe process launched this way
# showed up under /user.slice/user-<uid>.slice/user@<uid>.service/app.slice/...,
# ran to completion, and was cleaned up (`--collect`) with no observer attached.
#
# MFT101_DETACHED guards against re-entering this block once already inside the
# scope. If `systemd-run --user` is unavailable (no systemd, no lingering, no
# user bus), this step is skipped with a loud warning rather than refusing --
# degraded protection is better than none, but the operator should know.
if [[ -z "${MFT101_DETACHED:-}" ]]; then
  if command -v systemd-run >/dev/null 2>&1 \
     && systemd-run --user --scope --collect --unit="mft101-probe-$$" -- true >/dev/null 2>&1; then
    export MFT101_DETACHED=1
    unit="mft101-session-$(date +%Y%m%d%H%M%S)"
    log_info "detaching into systemd --user scope '${unit}' so this session outlives the invoking shell"
    exec systemd-run --user --scope --collect --unit="${unit}" -- "${SELF}" "$@"
  else
    log_info "WARNING: systemd-run --user scoping unavailable -- running undetached. A session/sandbox teardown here WILL kill this run, exactly as it did on 2026-09-22. Prefer launching from a real terminal instead."
  fi
fi

# Keep the machine awake for the wait and the ~6 hour session. A suspend mid-session
# kills the feed. Only used if this user is actually allowed to take the inhibitor.
if [[ -z "${MFT101_INHIBITED:-}" ]] && command -v systemd-inhibit >/dev/null 2>&1 \
   && systemd-inhibit --what=sleep:idle --who=void-systems --why=probe true >/dev/null 2>&1; then
  export MFT101_INHIBITED=1
  exec systemd-inhibit --what=sleep:idle --who=void-systems --why="MFT-101 paper session" "${SELF}" "$@"
fi

load_dotenv   # env wins over .env, exactly like the engine's env_or_dotenv

# ---------------------------------------------------------------- pre-flight
dow="$(TZ=${MARKET_TZ} date +%u)"
[[ "${dow}" -le 5 ]] || die "today is a weekend in ${MARKET_TZ}; the market is closed."
start_epoch="$(TZ=${MARKET_TZ} date -d "today ${START_TIME}" +%s)"
now_epoch="$(date +%s)"
if (( now_epoch > start_epoch + GRACE_SEC )); then
  die "${START_TIME} IST has already passed by more than ${GRACE_SEC}s. A full-length session can no longer fit before the close. Run it on the next trading morning."
fi

[[ -x build/trading_firm ]] || die "build/trading_firm is missing. Run: cmake --build build -j2"
[[ -x .venv/bin/python ]] || die ".venv/bin/python is missing (single-interpreter policy)."
[[ -n "${UPSTOX_ACCESS_TOKEN:-}" ]] || die "UPSTOX_ACCESS_TOKEN is empty in both the environment and .env."

# Warn about the one silent trap: a token exported in this shell beats the refreshed one in .env.
env_file_token="$(sed -n 's/^UPSTOX_ACCESS_TOKEN=//p' .env 2>/dev/null | head -1 | sed -e 's/^["'\'']//' -e 's/["'\'']$//')"
if [[ -n "${env_file_token}" && "${env_file_token}" != "${UPSTOX_ACCESS_TOKEN}" ]]; then
  log_info "WARNING: UPSTOX_ACCESS_TOKEN exported in this shell differs from .env. The engine uses the SHELL one. If you just refreshed the token, run 'unset UPSTOX_ACCESS_TOKEN' and start this again."
fi

# Probe the very token the engine will use. A browser User-Agent is required: Cloudflare
# answers Python's default one with a 403 that is indistinguishable from a bad token.
.venv/bin/python - <<'PY' || die "the Upstox token was rejected (or the API is unreachable). Refresh it, then start this again."
import json, os, sys, urllib.request
req = urllib.request.Request(
    "https://api.upstox.com/v2/user/profile",
    headers={"Authorization": "Bearer " + os.environ["UPSTOX_ACCESS_TOKEN"], "Accept": "application/json",
             "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"})
try:
    data = json.load(urllib.request.urlopen(req, timeout=20)).get("data", {})
except Exception as exc:
    print(f"token probe failed: {type(exc).__name__} {getattr(exc, 'code', '')}", file=sys.stderr); sys.exit(1)
print(f"Upstox token OK (account active: {data.get('is_active')})")
PY

if (exec 3<>"/dev/tcp/127.0.0.1/${HEALTH_PORT}") 2>/dev/null; then
  die "port ${HEALTH_PORT} is already in use; another engine may be running."
fi

# ---------------------------------------------------------------- isolated config
log_info "generating the isolated paper_smoke config (${DURATION_SEC}s); config.yaml is not modified"
config_sha_before="$(sha256sum config.yaml | cut -d' ' -f1)"
VOID_SYSTEMS_PAPER_SMOKE_DURATION_SEC="${DURATION_SEC}" "${SCRIPT_DIR}/paper_smoke_session.sh"
[[ "$(sha256sum config.yaml | cut -d' ' -f1)" == "${config_sha_before}" ]] || die "config.yaml changed while generating the session config. Investigate before running."

SIGNAL=intelligence/agents/signals/paper_smoke_session.json
read -r RUN_DIR CONFIG_PATH INSTRUMENT < <(.venv/bin/python - "${SIGNAL}" <<'PY'
import json, sys
s = json.load(open(sys.argv[1])); print(s["run_dir"], s["config_path"], s["instrument_key"])
PY
)
LAUNCH_COMMAND="$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1]))["launch_command"])' "${SIGNAL}")"
gen_duration="$(.venv/bin/python -c 'import json,sys; print(json.load(open(sys.argv[1]))["duration_sec"])' "${CONFIG_PATH}")"
[[ "${gen_duration}" == "${DURATION_SEC}" ]] || die "generated config has duration_sec=${gen_duration}, expected ${DURATION_SEC}."

# Context an MFT-101 evidence pack needs, captured while it is cheap.
{
  echo "captured_at_utc=$(timestamp_utc)"
  echo "git_head=$(git rev-parse HEAD)"
  echo "git_dirty_files=$(git status --porcelain | wc -l)"
  echo "trading_firm_sha256=$(sha256sum build/trading_firm | cut -d' ' -f1)"
  echo "config_yaml_sha256=${config_sha_before}"
  echo "instrument_key=${INSTRUMENT}"
  echo "clock_ntp_synchronized=$(timedatectl show --property=NTPSynchronized --value 2>/dev/null || echo unknown)"
  command -v chronyc >/dev/null 2>&1 && echo "chrony=$(chronyc tracking 2>/dev/null | grep -E 'System time|Last offset' | tr '\n' ';')"
} > "${RUN_DIR}/session_context.txt"

# TEST HOOK ONLY: lets the wait/launch/summary logic be exercised with a harmless command.
if [[ -n "${MFT101_TEST_LAUNCH:-}" ]]; then
  LAUNCH_COMMAND="${MFT101_TEST_LAUNCH}"
  log_info "TEST OVERRIDE ACTIVE: the real engine will NOT be launched"
fi

log_info "READY  run_dir=${RUN_DIR}  instrument=${INSTRUMENT}  health_port=${HEALTH_PORT}"
log_info "will launch: ${LAUNCH_COMMAND}"
if [[ "${DRY_RUN}" == "true" ]]; then
  log_info "--dry-run: all pre-flight checks passed. Not waiting, not launching."
  exit 0
fi

# ---------------------------------------------------------------- wait for the open
last_print=0
while :; do
  now_epoch="$(date +%s)"; remaining=$(( start_epoch - now_epoch ))
  (( remaining <= 0 )) && break
  if (( now_epoch - last_print >= 1800 || remaining <= 60 && now_epoch - last_print >= 20 )); then
    log_info "waiting for ${START_TIME} IST: $(( remaining / 3600 ))h $(( remaining % 3600 / 60 ))m $(( remaining % 60 ))s to go"
    last_print="${now_epoch}"
  fi
  sleep $(( remaining > 30 ? 30 : remaining ))     # re-reads the clock each pass, so a suspend cannot make it oversleep
done

# ---------------------------------------------------------------- run
started="$(date +%s)"
"${REPO_ROOT}/.venv/bin/python" -c \
  'import json,sys; from pathlib import Path; from agents.shared.build_provenance import get_build_provenance; Path(sys.argv[1]).write_text(json.dumps(get_build_provenance(Path(sys.argv[2]))) + "\n")' \
  "${RUN_DIR}/build_provenance.json" "${REPO_ROOT}" || log_info "build provenance unavailable"
"${REPO_ROOT}/.venv/bin/python" infrastructure/ops/scripts/clock_sync_evidence.py \
  --output "${RUN_DIR}/clock_sync.json" >/dev/null
log_info "LAUNCHING NOW ($(TZ=${MARKET_TZ} date '+%H:%M:%S IST'))"
set +e
bash -c "${LAUNCH_COMMAND}" > "${RUN_DIR}/engine.out" 2>&1
rc=$?
set -e
ended="$(date +%s)"

session_date="$(TZ=Asia/Kolkata date -d "@${started}" +%Y%m%d)"
read -r session_journal session_ticks < <(.venv/bin/python -c \
  'import json,sys; c=json.load(open(sys.argv[1])); print(c.get("order_fill_journal_path") or "-", c.get("market_data_recording_dir") or "-")' \
  "${CONFIG_PATH}" 2>/dev/null || echo "- -")
UPSTOX_ACCESS_TOKEN= .venv/bin/python infrastructure/ops/reconciliation/full_reconcile.py --run-once --no-alert \
  --date "${session_date}" --trades-log "${RUN_DIR}/logs/trades.log" --journal "${session_journal}" \
  > "${RUN_DIR}/reconciliation.out" 2>&1 || log_info "full_reconcile failed; pack will record missing or incomplete evidence"
if [[ "${session_ticks}" != "-" ]]; then
  .venv/bin/python -m data.research.data_quality_gate --date "${session_date}" \
    --tick-root "${session_ticks}" > "${RUN_DIR}/data_quality.out" 2>&1 \
    || log_info "data_quality_gate failed; pack will record missing or incomplete evidence"
fi
pack_complete=true
if ! .venv/bin/python infrastructure/ops/scripts/session_evidence_pack.py \
    --run-dir "${RUN_DIR}" --session-id "mft101_$(basename "${RUN_DIR}")" \
    --session-start "${started}" --session-end "${ended}" \
    --session-manifest "${RUN_DIR}/manifest.json" \
    --dq "research/data/analytics/research/data_quality_${session_date}.json" \
    --reconciliation "intelligence/agents/reports/reconciliation_${session_date}.json" \
    --build-provenance "${RUN_DIR}/build_provenance.json"; then
  pack_complete=false
  log_info "session evidence pack incomplete"
fi

# ---------------------------------------------------------------- summary vs MFT-101's definition of done
metric() { awk -F, -v k="$1" '$1 == k { print $2; found=1 } END { if (!found) print 0 }' "${RUN_DIR}/metrics.csv" 2>/dev/null || echo 0; }
duration=$(( ended - started ))
messages="$(metric messages)"; orders="$(metric orders)"; fills="$(metric fills)"; reconnects="$(metric reconnects)"
trades_lines=0; [[ -f "${RUN_DIR}/logs/trades.log" ]] && trades_lines="$(wc -l < "${RUN_DIR}/logs/trades.log")"

verdict() { [[ "$1" == "true" ]] && echo PASS || echo FAIL; }
c_exit=$([[ "${rc}" -eq 0 ]] && echo true || echo false)
c_len=$([[ "${duration}" -ge $(( DURATION_SEC - 120 )) ]] && echo true || echo false)
c_ord=$([[ "${orders}" -gt 0 ]] && echo true || echo false)
c_fil=$([[ "${fills}" -gt 0 ]] && echo true || echo false)
c_trd=$([[ "${trades_lines}" -gt 0 ]] && echo true || echo false)

log_info "================ MFT-101 SESSION SUMMARY ================"
log_info "engine exit code : ${rc}                 [$(verdict ${c_exit})]"
log_info "duration         : ${duration}s (need ~${DURATION_SEC}s)  [$(verdict ${c_len})]"
log_info "orders           : ${orders}              [$(verdict ${c_ord})]"
log_info "fills            : ${fills}               [$(verdict ${c_fil})]"
log_info "trades.log lines : ${trades_lines}        [$(verdict ${c_trd})]"
log_info "messages/reconnects: ${messages} / ${reconnects}"
log_info "artifacts        : ${RUN_DIR}/  (metrics.csv, logs/, engine.out, session_context.txt)"
log_info "evidence pack    : runtime/evidence_packs/mft101_$(basename "${RUN_DIR}")/manifest.json (complete=${pack_complete})"
[[ "${rc}" -eq 0 ]] || { log_info "engine exited non-zero; last lines of engine.out:"; tail -15 "${RUN_DIR}/engine.out" || true; }
[[ "${pack_complete}" == true && "${c_exit}${c_len}${c_ord}${c_fil}${c_trd}" == "truetruetruetruetrue" ]]
