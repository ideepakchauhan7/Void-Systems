#!/usr/bin/env bash
# Refresh the NSE point-in-time panel and run the frozen a2mom forward holdout
# observer (MFT-154). Research only: writes advisory target weights for completed
# post-cutoff months, places no orders. Run after NSE publishes the bhavcopy.
#
# Order matters: raw bhavcopy -> corporate actions -> adjusted PIT panel -> observer.
# Any step failing stops the chain, so the observer never reads a half-built panel.
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PYTHONPATH=research:intelligence
PY=.venv/bin/python
today=$(date +%F)

echo "== $(date -Iseconds) momentum forward refresh"
"$PY" research/data/research/bhavcopy_backfill.py --start "$(date -d '-10 days' +%F)" --end "$today"
# Actions are fetched over a wider window: an ex-date inside the panel can be
# announced, and occasionally corrected, weeks after the fact.
"$PY" research/data/research/corporate_actions.py --start "$(date -d '-60 days' +%F)" --end "$today"
"$PY" research/data/research/pit_panel.py
"$PY" -m data.research.momentum_forward_holdout
# Shadow relative stop (MFT-157): trailing net excess vs the universe from the ledger. Advisory only.
"$PY" -m data.research.momentum_relative_stop_monitor
