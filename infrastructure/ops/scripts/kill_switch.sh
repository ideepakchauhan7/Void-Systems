#!/usr/bin/env bash
set -euo pipefail

mkdir -p runtime
printf '%s\n' "$(date -u +%FT%TZ)" > runtime/kill_switch.flag
