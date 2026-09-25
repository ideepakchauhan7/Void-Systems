"""Fail-closed checks for Jenkins orchestration and output isolation."""
import json
from pathlib import Path

import pytest

from agents.research import alpha_candidate_ranker as ranker
from agents.shared.utils import write_json
from ops.scripts import jenkins_research as pipeline


def test_evidence_paths_cannot_escape_or_copy_secrets():
    for value in ("/etc/passwd", "../secret.json", ".env", "research/data/analytics/../../secret.json",
                  "intelligence/agents/reports/token.txt"):
        with pytest.raises(ValueError):
            pipeline.evidence_path(value)
    assert pipeline.evidence_path("research/data/analytics/backtest_one.json").suffix == ".json"


def test_freeze_preserves_losing_trials_and_detects_missing_reference(tmp_path):
    source, snapshot = tmp_path / "source", tmp_path / "snapshot"
    candidate = "research/data/analytics/backtest_winner.json"
    loser = "research/data/analytics/backtest_loser.json"
    write_json(source / candidate, {"alpha_name": "winner"})
    write_json(source / loser, {"alpha_name": "loser", "net_edge_bps": -100})
    write_json(source / pipeline.DEFAULT_PROTOCOL, {"candidates": [{"evidence_path": candidate}]})
    write_json(source / pipeline.REPLAY_PROTOCOL, {"promotion_allowed": False})
    hashes = pipeline.freeze_inputs(source, snapshot)
    assert candidate in hashes and loser in hashes
    assert json.loads((snapshot / loser).read_text())["net_edge_bps"] == -100
    (source / candidate).unlink()
    with pytest.raises(ValueError, match="Missing"):
        pipeline.freeze_inputs(source, tmp_path / "missing")


def test_manifest_rejects_changed_evidence(tmp_path):
    relative = "research/data/analytics/backtest_one.json"
    write_json(tmp_path / "inputs" / relative, {"value": 1})
    write_json(tmp_path / "manifest.json", {
        "input_sha256": {relative: pipeline.digest(tmp_path / "inputs" / relative)},
        "source_sha256": {}, "packages": {},
    })
    pipeline.verify_inputs(tmp_path)
    write_json(tmp_path / "inputs" / relative, {"value": 2})
    with pytest.raises(ValueError, match="Frozen input"):
        pipeline.verify_inputs(tmp_path)


def test_ranker_redirects_blocked_output_without_logging(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    def unexpected_log(*args, **kwargs):
        raise AssertionError("Shared agent logging is forbidden")
    monkeypatch.setattr(ranker, "log_agent", unexpected_log)
    out = tmp_path / "isolated.json"
    assert ranker.rank_candidates(report_path=out, emit_log=False) == []
    assert json.loads(out.read_text())["status"] == "BLOCKED_DATA_QUALITY"
    assert not (tmp_path / "intelligence/agents/proposals/ranked_candidates.json").exists()


def test_ranker_redirects_success_output_without_logging(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / ranker.DATA_QUALITY_PATHS[0], {"classification": "RESEARCH_CLEAN", "alpha_allowed": True})
    write_json(tmp_path / "research/data/analytics/backtest_one.json", {"alpha_name": "one"})
    monkeypatch.setattr(ranker, "log_agent", lambda *a, **k: pytest.fail("Shared log write"))
    out = tmp_path / "isolated.json"
    rows = ranker.rank_candidates(report_path=out, emit_log=False)
    assert len(rows) == 1 and rows[0]["recommendation"] != "PAPER_TRADE"
    assert json.loads(out.read_text()) == rows


def test_report_cannot_turn_missing_or_failed_stages_green(tmp_path):
    assert pipeline.report(tmp_path, "LOCAL") == "INCOMPLETE"
    write_json(tmp_path / "stages.json", {key: {"status": "PASSED"} for key in pipeline.STAGES if key != "replay"})
    assert pipeline.report(tmp_path, "LOCAL") == "BLOCKED_DATA_QUALITY"
    write_json(tmp_path / "ranked.json", [{
        "alpha_name": "review_candidate", "recommendation": "PAPER_TRADE",
        "gates": [{"gate": "net_edge_bps", "passed": True, "detail": "verified"}],
        "gates_passed": 1, "gates_total": 1,
    }])
    assert pipeline.report(tmp_path, "LOCAL") == "REVIEW_REQUIRED"
    assert not list(tmp_path.glob("*.html"))
    assert (tmp_path / "REPORT.md").is_file()
    assert pipeline.report(tmp_path, "ABORTED") == "EXECUTION_FAILED"
    summary = json.loads((tmp_path / "summary.json").read_text())
    assert summary["promotion_allowed"] is False and summary["activation_allowed"] is False
