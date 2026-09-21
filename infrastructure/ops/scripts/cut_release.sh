#!/usr/bin/env bash
# MFT-090: cut a tagged, provenance-stamped release.
#
# Convention: an annotated tag named `release-<UTC compact timestamp>-<short
# sha>`, e.g. `release-20260908T231624Z-d8be903def4a`. Annotated (not
# lightweight) so the tag object itself carries a message, tagger identity,
# and timestamp independent of the commit it points at -- git's own record
# of when a release was actually cut, not just when the commit was made.
#
# Refuses to tag a dirty tree: a release tag is a claim that "this exact,
# reproducible state is what ran," and a dirty tree makes that claim false
# before the tag even exists. Refuses to tag a commit that already has a
# release tag pointing at it, to keep `git describe` unambiguous per commit.
#
# Usage:
#   void-systems/infrastructure/ops/scripts/cut_release.sh              # create the tag
#   void-systems/infrastructure/ops/scripts/cut_release.sh --dry-run     # print what would happen, tag nothing
#
# Does NOT push the tag anywhere -- pushing is a publishing action and stays
# a deliberate, separate step (`git push origin <tag>`), not something a
# script does on the operator's behalf without being asked.

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

PYTHON_BIN="${REPO_ROOT}/.venv/bin/python"
DRY_RUN=0

for arg in "$@"; do
  case "${arg}" in
    --dry-run) DRY_RUN=1 ;;
    *)
      printf 'unknown argument: %s\n' "${arg}" >&2
      exit 2
      ;;
  esac
done

require_cmd git
require_file "${PYTHON_BIN}"

PROVENANCE_JSON="$("${PYTHON_BIN}" -m agents.shared.build_provenance)"

git_sha="$(printf '%s' "${PROVENANCE_JSON}" | "${PYTHON_BIN}" -c 'import json,sys; print(json.load(sys.stdin)["git_sha"] or "")')"
git_sha_short="$(printf '%s' "${PROVENANCE_JSON}" | "${PYTHON_BIN}" -c 'import json,sys; print(json.load(sys.stdin)["git_sha_short"] or "")')"
dirty="$(printf '%s' "${PROVENANCE_JSON}" | "${PYTHON_BIN}" -c 'import json,sys; print(json.load(sys.stdin)["dirty"])')"

if [[ -z "${git_sha}" ]]; then
  printf 'not a git repository (or git is unavailable) -- refusing to tag\n' >&2
  exit 2
fi

if [[ "${dirty}" != "False" ]]; then
  printf 'working tree is not clean (build_provenance reports dirty=%s) -- refusing to tag\n' "${dirty}" >&2
  printf 'commit or stash first, then re-run.\n' >&2
  exit 3
fi

existing_tag="$(git describe --tags --exact-match "${git_sha}" 2>/dev/null || true)"
if [[ -n "${existing_tag}" ]]; then
  printf 'HEAD (%s) is already tagged: %s -- nothing to do\n' "${git_sha_short}" "${existing_tag}"
  exit 0
fi

tag_name="release-$(timestamp_compact)-${git_sha_short}"
tag_message="$(printf 'MFT-090 release tag\n\n%s\n' "${PROVENANCE_JSON}")"

if [[ "${DRY_RUN}" -eq 1 ]]; then
  log_info "dry run -- would create annotated tag ${tag_name} at ${git_sha_short}"
  printf '%s\n' "${tag_message}"
  exit 0
fi

git tag -a "${tag_name}" -m "${tag_message}"
log_info "created annotated tag ${tag_name} at ${git_sha_short} (not pushed -- run: git push origin ${tag_name})"
printf '%s\n' "${tag_name}"
