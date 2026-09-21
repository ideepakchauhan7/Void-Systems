#!/usr/bin/env bash
set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"
load_dotenv
# MFT-073 single-interpreter policy: never bare python3.
PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"

BACKUP_DIR="${VOID_SYSTEMS_BACKUP_DIR:-runtime/backups}"
STAMP="$(timestamp_compact)"
ARCHIVE="${BACKUP_DIR}/void-systems-ops-${STAMP}.tar.gz"
MANIFEST="${ARCHIVE}.json"

mkdir -p "${BACKUP_DIR}" logs void-systems/research/data/analytics runtime

log_info "creating operations archive ${ARCHIVE}"
tar \
  --ignore-failed-read \
  --exclude="${BACKUP_DIR}" \
  --exclude="runtime/backups" \
  -czf "${ARCHIVE}" \
  logs \
  void-systems/research/data/analytics \
  runtime

sha256="$(sha256sum "${ARCHIVE}" | awk '{print $1}')"
size_bytes="$(stat -c '%s' "${ARCHIVE}")"
printf '%s  %s\n' "${sha256}" "$(basename "${ARCHIVE}")" > "${ARCHIVE}.sha256"

s3_status="not_configured"
gdrive_status="not_configured"

if [[ -n "${VOID_SYSTEMS_BACKUP_S3_URI:-}" ]]; then
  require_cmd aws
  aws s3 cp "${ARCHIVE}" "${VOID_SYSTEMS_BACKUP_S3_URI%/}/$(basename "${ARCHIVE}")"
  aws s3 cp "${ARCHIVE}.sha256" "${VOID_SYSTEMS_BACKUP_S3_URI%/}/$(basename "${ARCHIVE}").sha256"
  s3_status="uploaded"
fi

if [[ -n "${VOID_SYSTEMS_BACKUP_GDRIVE_REMOTE:-}" ]]; then
  require_cmd rclone
  rclone copy "${ARCHIVE}" "${VOID_SYSTEMS_BACKUP_GDRIVE_REMOTE}"
  gdrive_status="uploaded"
fi

"${PYTHON_BIN}" - "${MANIFEST}" "${ARCHIVE}" "${sha256}" "${size_bytes}" "${s3_status}" "${gdrive_status}" <<'PY'
import json
import sys
import time
from pathlib import Path

manifest, archive, sha256, size_bytes, s3_status, gdrive_status = sys.argv[1:7]
Path(manifest).write_text(json.dumps({
    "ts_ns": time.time_ns(),
    "archive": archive,
    "sha256": sha256,
    "size_bytes": int(size_bytes),
    "s3_status": s3_status,
    "gdrive_status": gdrive_status,
}, indent=2) + "\n", encoding="utf-8")
PY

notify_event "INFO" "logs archived $(basename "${ARCHIVE}")"
printf '%s\n' "${ARCHIVE}"
