from __future__ import annotations

import json

from data.research.candidate_pit_quality_gate import evaluate_candidate


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return str(path)


def _verified_execution_ledger(tmp_path):
    import hashlib

    ledger = tmp_path / "ledger.csv"
    ledger.write_text("synthetic,verified\n", encoding="utf-8")
    return {"ledger": str(ledger), "sha256": hashlib.sha256(ledger.read_bytes()).hexdigest()}


def test_candidate_scope_fails_closed_on_unpriced_holdings(tmp_path) -> None:
    evidence = tmp_path / "backtest_x.json"
    validation = tmp_path / "validation.json"
    validation_check = tmp_path / "validation_check.json"
    execution = tmp_path / "execution.json"
    execution_check = tmp_path / "execution_check.json"
    _write(evidence, {"alpha_name": "x", "point_in_time_data": True})
    _write(validation, {
        "panel": {"last": "2026-09-04", "duplicate_dates": 0, "nonpositive_prices": 0},
        "raw_price_audit": {"conflicting_cells": 0, "adjusted_without_raw": 0,
                            "archive_content_sha256": "same"},
    })
    _write(validation_check, {"status": "PASS"})
    _write(execution, {
        "complete": True,
        "evidence": {"archive_content_sha256": "same"},
        "scenarios": {"s": {"raw": {"audit": {
            "held_missing_price_name_days": 1, "final_unliquidated_mark_inr": 0,
        }}}},
    })
    _write(execution_check, {"input_hashes_match": True,
                             "ledgers": [_verified_execution_ledger(tmp_path)]})
    protocol = {
        "scope": "test",
        "validation_path": str(validation),
        "validation_verification_path": str(validation_check),
        "execution_results_path": str(execution),
        "execution_verification_path": str(execution_check),
    }
    result = evaluate_candidate({
        "alpha_name": "x", "evidence_path": str(evidence), "evidence_end": "2026-09-04",
        "scenario": "s", "book": "raw",
    }, protocol)

    assert result["classification"] == "PARTIAL"
    assert result["alpha_allowed"] is False
    assert "held_missing_price_name_days=1" in result["reason"]


def test_candidate_scope_uses_only_hash_bound_residual_resolution(tmp_path) -> None:
    evidence = tmp_path / "backtest_x.json"
    validation = tmp_path / "validation.json"
    validation_check = tmp_path / "validation_check.json"
    execution = tmp_path / "execution.json"
    execution_check = tmp_path / "execution_check.json"
    successor = tmp_path / "successor.json"
    residual_protocol = tmp_path / "residual_protocol.json"
    residual = tmp_path / "residual.json"
    _write(evidence, {"alpha_name": "x", "point_in_time_data": True})
    _write(validation, {"panel": {"last": "2026-09-04", "duplicate_dates": 0, "nonpositive_prices": 0},
                        "raw_price_audit": {"conflicting_cells": 0, "adjusted_without_raw": 0,
                                            "archive_content_sha256": "same"}})
    _write(validation_check, {"status": "PASS"})
    _write(execution, {"complete": True, "evidence": {"archive_content_sha256": "same"},
                       "scenarios": {"s": {"raw": {"audit": {
                           "held_missing_price_name_days": 1, "final_unliquidated_mark_inr": 100,
                       }}}}})
    _write(execution_check, {"input_hashes_match": True,
                             "ledgers": [_verified_execution_ledger(tmp_path)]})
    _write(successor, {})
    _write(residual_protocol, {})
    import hashlib
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    _write(residual, {"status": "COMPLETE", "scenario": "s",
                      "protocol_path": str(residual_protocol), "protocol_sha256": digest(residual_protocol),
                      "execution_results_path": str(execution), "execution_results_sha256": digest(execution),
                      "successor_protocol_path": str(successor), "successor_protocol_sha256": digest(successor),
                      "candidates": {"raw": {"status": "COMPLETE", "book": "raw",
                          "unresolved_held_missing_price_name_days": 0,
                          "unresolved_unliquidated_mark_inr": 0}}})
    protocol = {"scope": "test", "validation_path": str(validation),
                "validation_verification_path": str(validation_check),
                "execution_results_path": str(execution),
                "execution_verification_path": str(execution_check),
                "residual_resolution_path": str(residual)}
    spec = {"alpha_name": "x", "evidence_path": str(evidence), "evidence_end": "2026-09-04",
            "scenario": "s", "book": "raw"}

    assert evaluate_candidate(spec, protocol)["classification"] == "RESEARCH_CLEAN"
    result = evaluate_candidate(spec, protocol)
    assert next(c for c in result["checks"] if c["check"] == "execution_ledgers_verified_now")["passed"]
    (tmp_path / "ledger.csv").write_text("mutated after verification\n", encoding="utf-8")
    result = evaluate_candidate(spec, protocol)
    assert result["classification"] == "PARTIAL"
    assert not next(c for c in result["checks"] if c["check"] == "execution_ledgers_verified_now")["passed"]
    successor.write_text('{"changed": true}', encoding="utf-8")
    assert evaluate_candidate(spec, protocol)["classification"] == "PARTIAL"
