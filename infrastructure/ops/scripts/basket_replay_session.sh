#!/usr/bin/env bash
# MFT-143: run ONE basket_replay session end to end: prepare the session config
# from the campaign's basket, run one live-feed paper session through
# upstox_paper_validation.sh (which scores it and appends the manifest record).
# Start it from a real terminal before 09:15 IST, after refreshing the Upstox token.
#
#   infrastructure/ops/scripts/basket_replay_session.sh [--rehearsal] [--kill-drill] [--liquidation] [--dry-run]
#
#   --rehearsal    the non-counting 2026-08-31 in-sample basket (runtime/basket_replay_rehearsal/),
#                  scored into its own manifest; the counting manifest is never touched
#   --kill-drill   MFT-142 session 3; --liquidation: session 5 (see runbook § Basket Replay Sessions)
#   --dry-run      prepare and print the launch, run nothing
set -euo pipefail
SELF="$(readlink -f "${BASH_SOURCE[0]}")"
source "$(dirname "${SELF}")/common.sh"   # repo root, PYTHONPATH, load_dotenv, log_info

REHEARSAL=false DRY_RUN=false FLAGS=()
for arg in "$@"; do
  case "${arg}" in
    --rehearsal) REHEARSAL=true ;;
    --kill-drill|--liquidation) FLAGS+=("${arg}") ;;
    --dry-run) DRY_RUN=true ;;
    *) echo "unknown argument: ${arg}" >&2; exit 2 ;;
  esac
done

# Survive the invoking shell and keep the machine awake (the 2026-09-22 session died with its shell).
# A --scope only moves the cgroup: the session stays on the terminal and dies of its SIGHUP
# (2026-09-28 15:12, when the launching app quit). setsid gives it its own session, no terminal.
if [[ "${DRY_RUN}" == "false" && -z "${BASKET_REPLAY_DETACHED:-}" ]] && command -v systemd-run >/dev/null 2>&1 \
   && systemd-run --user --scope --collect --unit="basket-replay-probe-$$" -- true >/dev/null 2>&1; then
  export BASKET_REPLAY_DETACHED=1
  inhibit=()
  command -v systemd-inhibit >/dev/null 2>&1 && inhibit=(systemd-inhibit --what=sleep:idle --who=void-systems --why="basket replay session")
  exec systemd-run --user --scope --collect --unit="basket-replay-$(date +%Y%m%d%H%M%S)" -- setsid -w "${inhibit[@]}" "${SELF}" "$@" </dev/null
fi

load_dotenv
prepare=(.venv/bin/python infrastructure/ops/scripts/basket_replay.py prepare)
manifest_env=()
if [[ "${REHEARSAL}" == "true" ]]; then
  prepare+=(--ledger runtime/basket_replay_rehearsal/ledger.jsonl --campaign-dir runtime/basket_replay_rehearsal/2026-08-31)
  manifest_env=(UPSTOX_PAPER_MANIFEST=runtime/basket_replay_rehearsal/manifest.jsonl)
fi
prepared="$("${prepare[@]}")" || { echo "REFUSING: basket_replay.py prepare failed (see above)" >&2; exit 1; }
config_path="$(.venv/bin/python -c 'import json,sys; m=json.loads(sys.argv[2]); print(m["config_path"]) if m["counting_ledger"] or sys.argv[1]=="true" else sys.exit("a non-counting ledger outside --rehearsal: refusing")' "${REHEARSAL}" "${prepared}")"
log_info "session config: ${config_path}  rehearsal=${REHEARSAL}  flags=${FLAGS[*]:-none}"
launch=(env "${manifest_env[@]}" VOID_SYSTEMS_CONFIG="${config_path}" UPSTOX_PAPER_SESSIONS=1 UPSTOX_PAPER_APPEND=true
        BASKET_REPLAY_FLAGS="${FLAGS[*]:-}" infrastructure/ops/scripts/upstox_paper_validation.sh)
if [[ "${DRY_RUN}" == "true" ]]; then
  printf 'would run:'; printf ' %q' "${launch[@]}"; echo
  exit 0
fi
mkdir -p logs
exec "${launch[@]}" >> "logs/basket_replay_$(date +%Y%m%d).log" 2>&1
