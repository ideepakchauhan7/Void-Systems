import hashlib
import json

import pytest

from research.data.research.alpha_proposal_assessment import assess_frozen_batch


def _write_batch(path):
    proposal = {
        "proposal_id": "alpha-001",
        "expression": "rank(close / rolling_mean(close, 20))",
        "rationale": "Test proposal rationale.",
        "data_dependencies": ["close"],
        "horizon": "daily",
        "expected_decay": "weeks",
        "cost_class": "cash_equity_daily",
        "falsifying_test": "Net test edge must be positive.",
    }
    payload = {"schema_version": 1, "batch_id": "batch-01", "family": "momentum",
               "source_hash": "1" * 64, "model_hash": "2" * 64,
               "prompt_hash": "3" * 64, "proposal_count": 1,
               "proposals": [proposal]}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    payload["batch_hash"] = hashlib.sha256(canonical.encode()).hexdigest()
    path.write_text(json.dumps(payload))
    return payload["batch_hash"], proposal


def _evidence(tmp_path, batch_hash, proposal):
    root = tmp_path / "analytics"
    root.mkdir()
    evidence_path = root / "backtest_alpha-001_20261003.json"
    evidence_path.write_text(json.dumps({
        "engine": "data.research.bar_backtester",
        "alpha_name": proposal["proposal_id"],
        "proposal_provenance": {
            "batch_hash": batch_hash,
            "proposal_id": proposal["proposal_id"],
            "expression_sha256": hashlib.sha256(proposal["expression"].encode()).hexdigest(),
        },
    }))
    ranker_path = root / "ranked.json"
    ranker_path.write_text(json.dumps([{
        "alpha_name": proposal["proposal_id"],
        "source": str(evidence_path),
        "source_sha256": hashlib.sha256(evidence_path.read_bytes()).hexdigest(),
        "recommendation": "PAPER_TRADE",
        "failed_gates": [],
        "requires_your_approval": True,
        "data_quality": {"global_platform": {"classification": "RESEARCH_CLEAN", "alpha_allowed": True}},
    }]))
    return {proposal["proposal_id"]: {
        "evidence_path": str(evidence_path), "ranker_report_path": str(ranker_path),
    }}


def test_assessment_links_exact_backtest_and_ranker_evidence_without_promoting(tmp_path):
    batch_path = tmp_path / "batch.json"
    batch_hash, proposal = _write_batch(batch_path)
    analytics = tmp_path / "analytics"
    artifacts = _evidence(tmp_path, batch_hash, proposal)
    dq_path = tmp_path / "dq.json"
    dq_path.write_text(json.dumps({"classification": "RESEARCH_CLEAN", "alpha_allowed": True}))

    result = assess_frozen_batch(
        batch_path=batch_path, data_quality_path=dq_path, artifacts=artifacts,
        output_path=tmp_path / "assessment.json", analytics_root=analytics,
    )

    assert result["status"] == "ASSESSMENT_RECORDED"
    assert result["promotion_allowed"] is False
    assert result["results"][0]["status"] == "PAPER_ELIGIBLE_REQUIRES_REVIEW"
    assert result["results"][0]["evidence_sha256"]


def test_partial_data_quality_blocks_even_when_backtest_and_ranker_claim_pass(tmp_path):
    batch_path = tmp_path / "batch.json"
    batch_hash, proposal = _write_batch(batch_path)
    analytics = tmp_path / "analytics"
    artifacts = _evidence(tmp_path, batch_hash, proposal)
    dq_path = tmp_path / "dq.json"
    dq_path.write_text(json.dumps({"classification": "PARTIAL", "alpha_allowed": False}))

    result = assess_frozen_batch(
        batch_path=batch_path, data_quality_path=dq_path, artifacts=artifacts,
        output_path=tmp_path / "assessment.json", analytics_root=analytics,
    )

    assert result["results"][0]["status"] == "BLOCKED_DATA_QUALITY"
    assert result["promotion_allowed"] is False


def test_assessment_rejects_forged_batch_hash_and_out_of_root_evidence(tmp_path):
    batch_path = tmp_path / "batch.json"
    batch_hash, proposal = _write_batch(batch_path)
    payload = json.loads(batch_path.read_text())
    payload["proposals"][0]["rationale"] = "changed after freezing"
    batch_path.write_text(json.dumps(payload))
    dq_path = tmp_path / "dq.json"
    dq_path.write_text(json.dumps({"classification": "RESEARCH_CLEAN", "alpha_allowed": True}))
    with pytest.raises(ValueError, match="content hash"):
        assess_frozen_batch(batch_path=batch_path, data_quality_path=dq_path,
                            output_path=tmp_path / "out.json")

    _write_batch(batch_path)
    external = tmp_path / "external.json"
    external.write_text(json.dumps({}))
    result = assess_frozen_batch(
        batch_path=batch_path, data_quality_path=dq_path,
        artifacts={proposal["proposal_id"]: {
            "evidence_path": str(external), "ranker_report_path": str(external),
        }}, output_path=tmp_path / "out.json", analytics_root=tmp_path / "analytics",
    )
    assert result["results"][0]["status"] == "BLOCKED_INVALID_EVIDENCE_PATH"
