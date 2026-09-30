from __future__ import annotations

from ops.scripts.archive_alpha_corpus_snapshot import build_snapshot


def _row(strategy: str, recommendation: str, failed_gates: list[str], superseded: int = 0) -> dict:
    return {
        "recommendation": recommendation,
        "failed_gates": failed_gates,
        "deflated_sharpe": {
            "strategy": strategy,
            "n_documents_superseded": superseded,
            "required_probability": 0.996429,
        },
    }


def test_empty_rows_reports_blocked_or_empty_rather_than_zero_counts() -> None:
    snapshot = build_snapshot([])
    assert snapshot["status"] == "BLOCKED_OR_EMPTY"
    assert "candidates_screened" not in snapshot


def test_counts_strategies_and_gate_failures_correctly() -> None:
    rows = [
        _row("A8", "REJECT", ["point_in_time", "capacity"], superseded=1),
        _row("A8", "MORE_RESEARCH", ["point_in_time"], superseded=1),
        _row("A4", "REJECT", ["deflated_sharpe", "capacity"]),
    ]
    snapshot = build_snapshot(rows)
    assert snapshot["status"] == "OK"
    assert snapshot["candidates_screened"] == 3
    assert snapshot["strategies"] == 2
    assert snapshot["promotable"] == 0
    assert snapshot["recommendations"] == {"REJECT": 2, "MORE_RESEARCH": 1}
    assert snapshot["gate_failure_tally"] == {
        "point_in_time": 2,
        "capacity": 2,
        "deflated_sharpe": 1,
    }
    # n_documents_superseded and required_probability are read off the first
    # row, matching the shape rank_candidates() actually writes (the same
    # value on every row within one run, not per-candidate).
    assert snapshot["documents_superseded_by_rerun"] == 1
    assert snapshot["required_deflated_probability"] == 0.996429


def test_a_promotable_candidate_is_counted() -> None:
    rows = [_row("A8", "PAPER_TRADE", [])]
    snapshot = build_snapshot(rows)
    assert snapshot["promotable"] == 1
    assert snapshot["recommendations"] == {"PAPER_TRADE": 1}
