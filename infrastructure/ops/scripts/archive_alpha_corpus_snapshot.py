#!/usr/bin/env python3
"""MFT-019: archive the alpha-candidate ranker's output as a dated snapshot.

`void-systems/intelligence/agents/research/alpha_candidate_ranker.py` writes its full ranked output to
`void-systems/intelligence/agents/proposals/ranked_candidates.json` on every run -- but that path is
gitignored and overwritten each time, so "107 candidates and 0 promotable"
has been living only in CLAUDE.md's prose, restated by hand after each
research entry rather than backed by a committed, dated artifact. This
script runs the ranker for real (no test-mode shortcuts, no synthetic
data) and writes a compact, dated summary -- family count and a per-gate
failure tally, per this task's DoD -- to `void-systems/intelligence/agents/reports/`, which this repo
already force-commits dated snapshots into despite being gitignored for
ordinary generated output (see `void-systems/intelligence/agents/reports/kill_switch_fire_drill_20260811.md`).

Usage:
    .venv/bin/python void-systems/infrastructure/ops/scripts/archive_alpha_corpus_snapshot.py

Writes void-systems/intelligence/agents/reports/alpha_corpus_snapshot_<YYYYMMDD>.json and prints its
path. Safe to re-run: each run's date is its own file, so a later day's
snapshot never overwrites an earlier one.
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.research.alpha_candidate_ranker import rank_candidates  # noqa: E402
from agents.shared.firm_management import write_report  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")


def build_snapshot(rows: list[dict]) -> dict:
    date_key = datetime.now(IST).strftime("%Y%m%d")
    if not rows:
        return {
            "date": date_key,
            "generated_at": datetime.now(IST).isoformat(),
            "status": "BLOCKED_OR_EMPTY",
            "note": (
                "rank_candidates() returned no rows -- either data quality "
                "blocked alpha promotion (see void-systems/intelligence/agents/proposals/ranked_candidates.json "
                "for the reason) or void-systems/research/data/analytics/backtest_*.json is empty."
            ),
        }

    families = {row["deflated_sharpe"]["family"] for row in rows}
    recommendations = Counter(row["recommendation"] for row in rows)
    gate_failures: Counter[str] = Counter()
    for row in rows:
        gate_failures.update(row["failed_gates"])

    sample = rows[0]["deflated_sharpe"]
    return {
        "date": date_key,
        "generated_at": datetime.now(IST).isoformat(),
        "status": "OK",
        "candidates_screened": len(rows),
        "families": len(families),
        "documents_superseded_by_rerun": sample.get("n_documents_superseded"),
        "required_deflated_probability": sample.get("required_probability"),
        "recommendations": dict(recommendations),
        "promotable": recommendations.get("PAPER_TRADE", 0),
        # Per-gate failure tally -- this is the DoD's own wording, not a
        # derived convenience. write_report/write_json serializes with
        # sort_keys=True, so the written file orders these alphabetically
        # by gate name regardless of what order they're built in here; the
        # counts themselves are what a reader wants, not the key order.
        "gate_failure_tally": dict(gate_failures),
        "source": "void-systems/intelligence/agents/research/alpha_candidate_ranker.py::rank_candidates()",
        "underlying_evidence": "void-systems/research/data/analytics/backtest_*.json",
        "full_ranked_detail": "void-systems/intelligence/agents/proposals/ranked_candidates.json (gitignored, regenerated every run -- this file is the durable, dated record)",
    }


def main() -> int:
    rows = rank_candidates()
    snapshot = build_snapshot(rows)
    path = write_report(f"void-systems/intelligence/agents/reports/alpha_corpus_snapshot_{snapshot['date']}.json", snapshot)
    print(str(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
