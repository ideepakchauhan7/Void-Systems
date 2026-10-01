#!/usr/bin/env bash
# MFT-202 re-score of record (protocol: docs/mft_readiness/evidence/mft-202-rescore-protocol-2026-10-01.md, section 2).
set -euo pipefail
cd "$(dirname "$0")/../../../.."
export AGENT_TEST_MODE=true PYTHONPATH=intelligence:research:infrastructure
E=2026-09-04
run() { echo "=== $(date -Is) $*"; systemd-run --user --scope -p MemoryMax=8G -q .venv/bin/python -m "$@"; }
run data.research.momentum_study --price-source pit --capital 5000000 --end-date $E
run data.research.momentum_confirmation_study --end-date $E
run data.research.momentum_riskadjusted_study --end-date $E
run data.research.momentum_riskadjusted_study --end-date $E --confirm
run data.research.momentum_ensemble_study --end-date $E
run data.research.residual_momentum_study --end-date $E
run data.research.beta_hedged_momentum_study --end-date $E
echo "=== $(date -Is) done"
