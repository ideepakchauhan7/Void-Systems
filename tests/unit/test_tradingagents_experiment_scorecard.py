from __future__ import annotations

import json

import pytest

from intelligence.agents.research.tradingagents_experiment_scorecard import (
    ScorecardInputError,
    build_scorecard,
    main,
)


def _run(run_id: str, case_id: str, condition: str, rating: str, *, latency=100.0,
         cost=None, snapshot="a" * 64, evidence_mode="live_model", failure=None):
    return {
        "schema_version": 1,
        "status": "ADVISORY_REVIEW",
        "rating": rating,
        "abstained": rating == "REVIEW",
        "snapshot_sha256": snapshot,
        "source_commit": "8b22d43d01d9ddda5d686d093d5385884622f3de",
        "authority": "review_only_no_orders_or_risk_approval",
        "models": {"provider": "ollama", "quick": "q@sha256:111", "deep": "d@sha256:222"},
        "prompt_version": "void-adapter-v1:tradingagents-8b22d43",
        "experiment": {
            "run_id": run_id,
            "case_id": case_id,
            "condition": condition,
            "outcome_state": "failed" if failure else ("abstained" if rating == "REVIEW" else "completed"),
            "failure_type": failure,
            "latency_ms": latency,
            "latency_scope": "graph_construct_and_propagate_wall_time" if evidence_mode == "live_model" else None,
            "cost": cost,
            "evidence_mode": evidence_mode,
        },
    }


def test_paired_scorecard_reports_cost_latency_abstention_and_review_agreement():
    runs = [
        _run("run-1", "case-1", "market_only", "Hold", latency=100,
             cost={"amount": 0.01, "currency": "USD", "basis": "metered"}),
        _run("run-2", "case-1", "bull_bear_review", "Buy", latency=300, cost=None),
        _run("run-3", "case-2", "market_only", "REVIEW", latency=200,
             cost={"amount": 0.02, "currency": "USD", "basis": "metered"}),
        _run("run-4", "case-2", "bull_bear_review", "REVIEW", latency=400,
             cost={"amount": 0.03, "currency": "USD", "basis": "metered"}),
    ]
    reviews = [
        {"schema_version": 1, "run_id": "run-1", "reviewer_id": "r1", "rating": "Hold"},
        {"schema_version": 1, "run_id": "run-1", "reviewer_id": "r2", "rating": "Hold"},
        {"schema_version": 1, "run_id": "run-2", "reviewer_id": "r1", "rating": "Buy"},
        {"schema_version": 1, "run_id": "run-2", "reviewer_id": "r2", "rating": "Hold"},
    ]

    report = build_scorecard(runs, reviews)

    assert report["status"] == "MEASURED"
    assert report["paired_case_count"] == 2
    assert report["rating_change_rate"] == 0.5
    assert report["abstention_rate"] == 0.5
    assert report["timeout_rate"] == 0
    assert report["schema_failure_rate"] == 0
    assert report["latency"] == {"n": 4, "mean_ms": 250, "p50_ms": 250, "p95_ms": 385, "max_ms": 400}
    assert report["cost"] == {
        "known_run_count": 3,
        "unknown_run_count": 1,
        "totals_by_currency": {"USD": pytest.approx(0.06)},
    }
    assert report["reviewer_agreement"]["pairwise_exact_agreement"] == 0.5
    assert report["reviewer_agreement"]["runs_with_multiple_reviewers"] == 2
    assert report["reviewer_agreement"]["model_vs_unanimous_or_majority"] == 1


def test_fixture_only_scorecard_is_preparation_only_and_unknown_cost_is_not_zero():
    report = build_scorecard([
        _run("fixture-1", "case-1", "market_only", "Hold", latency=None, evidence_mode="test_fixture"),
    ])

    assert report["status"] == "PREPARATION_ONLY"
    assert report["live_model_run_count"] == 0
    assert report["test_fixture_run_count"] == 1
    assert report["latency"]["n"] == 0
    assert report["cost"]["totals_by_currency"] == {}
    assert report["cost"]["unknown_run_count"] == 0


def test_scorecard_rejects_pair_with_different_snapshots():
    with pytest.raises(ScorecardInputError, match="different snapshots"):
        build_scorecard([
            _run("run-1", "case-1", "market_only", "Hold"),
            _run("run-2", "case-1", "bull_bear_review", "Buy", snapshot="b" * 64),
        ])


def test_scorecard_rejects_pair_with_different_models_or_prompt_versions():
    market = _run("run-1", "case-1", "market_only", "Hold")
    debate = _run("run-2", "case-1", "bull_bear_review", "Buy")
    debate["models"]["deep"] = "another-model@sha256:333"
    with pytest.raises(ScorecardInputError, match="different model versions"):
        build_scorecard([market, debate])
    debate["models"] = market["models"]
    debate["prompt_version"] = "other-prompt"
    with pytest.raises(ScorecardInputError, match="different prompt versions"):
        build_scorecard([market, debate])


def test_timeout_and_schema_failure_rates_use_live_model_attempts():
    timeout = _run("run-timeout", "case-timeout", "market_only", "REVIEW", failure="timeout")
    schema = _run("run-schema", "case-schema", "market_only", "REVIEW", failure="schema_failure")
    done = _run("run-done", "case-done", "market_only", "Hold")

    report = build_scorecard([timeout, schema, done])

    assert report["live_model_run_count"] == 3
    assert report["failure_counts"] == {"error": 0, "input_rejected": 0, "schema_failure": 1, "timeout": 1}
    assert report["timeout_rate"] == pytest.approx(1 / 3)
    assert report["schema_failure_rate"] == pytest.approx(1 / 3)


def test_scorecard_rejects_duplicate_condition_and_unknown_reviewer_run():
    with pytest.raises(ScorecardInputError, match="one run per case"):
        build_scorecard([
            _run("run-1", "case-1", "market_only", "Hold"),
            _run("run-2", "case-1", "market_only", "Buy"),
        ])
    with pytest.raises(ScorecardInputError, match="unknown run_id"):
        build_scorecard([_run("run-1", "case-1", "market_only", "Hold")], [
            {"schema_version": 1, "run_id": "missing", "reviewer_id": "r1", "rating": "Hold"},
        ])


def test_scorecard_rejects_non_advisory_artifact_and_malformed_cost():
    live = _run("run-1", "case-1", "market_only", "Hold")
    live["authority"] = "order_authority"
    with pytest.raises(ScorecardInputError, match="advisory-only"):
        build_scorecard([live])
    live = _run("run-2", "case-2", "market_only", "Hold", cost={"amount": -1, "currency": "USD", "basis": "x"})
    with pytest.raises(ScorecardInputError, match="non-negative"):
        build_scorecard([live])


def test_cli_writes_reproducible_preparation_report(tmp_path, capsys):
    run_dir = tmp_path / "runs"
    run_dir.mkdir()
    (run_dir / "run.json").write_text(json.dumps(
        _run("fixture-1", "case-1", "market_only", "Hold", latency=None, evidence_mode="test_fixture")
    ))
    output = tmp_path / "reports" / "scorecard.json"
    args = ["--run-dir", str(run_dir), "--output", str(output)]

    assert main(args) == 0
    first = output.read_bytes()
    assert main(args) == 0
    assert output.read_bytes() == first
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["status"] == "PREPARATION_ONLY"
