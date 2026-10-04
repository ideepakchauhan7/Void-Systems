from __future__ import annotations

import hashlib
import json

import pytest

from data.research.instrument_lifecycle import (
    LifecycleEvidenceError,
    build_expected_sessions,
    load_lifecycle_manifest,
)


def _manifest(tmp_path, *, include_b=False):
    evidence = tmp_path / "official-source.csv"
    evidence.write_text("fixture evidence; synthetic, not an exchange source\n", encoding="utf-8")
    manifest = {
        "schema_version": "void-instrument-lifecycle-v1",
        "source": {
            "name": "synthetic-test-only",
            "version": "fixture-v1",
            "retrieved_at": "2026-10-03T00:00:00Z",
            "evidence_file": evidence.name,
            "sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
        },
        "coverage": {"start_date": "20240102", "through_date": "20240105"},
        "universe_instrument_keys": ["NSE_EQ|A", "NSE_EQ|B"],
        "sessions_by_segment": {"NSE_EQ": ["20240102", "20240103", "20240104", "20240105"]},
        "instruments": [{
            "instrument_key": "NSE_EQ|A",
            "segment": "NSE_EQ",
            "mapping": {"status": "mapped", "source": "fixture-map", "version": "1",
                         "record_id": "map-A", "observed_at": "2026-10-03T00:00:00Z"},
            "active_intervals": [{"start_date": "20240102", "end_date": "20240105",
                                  "source_record_id": "listing-A"}],
            "suspensions": [{"start_date": "20240103", "end_date": "20240103",
                             "source_record_id": "suspend-A"}],
        }],
    }
    if include_b:
        manifest["instruments"].append({
            "instrument_key": "NSE_EQ|B",
            "segment": "NSE_EQ",
            "mapping": {"status": "mapped", "source": "fixture-map", "version": "1",
                         "record_id": "map-B", "observed_at": "2026-10-03T00:00:00Z"},
            "active_intervals": [{"start_date": "20240104", "end_date": "20240105",
                                  "source_record_id": "listing-B"}],
        })
    path = tmp_path / "lifecycle.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_builds_expected_sessions_from_active_periods_and_documented_suspensions(tmp_path):
    manifest = load_lifecycle_manifest(_manifest(tmp_path, include_b=True))

    expected, issues = build_expected_sessions(manifest, {"NSE_EQ|A", "NSE_EQ|B"})

    assert expected == {
        "NSE_EQ|A": {"20240102", "20240104", "20240105"},
        "NSE_EQ|B": {"20240104", "20240105"},
    }
    assert issues == []


def test_unmapped_universe_member_is_reported_instead_of_inferred(tmp_path):
    manifest = load_lifecycle_manifest(_manifest(tmp_path))

    expected, issues = build_expected_sessions(manifest, set(manifest["universe_instrument_keys"]))

    assert "NSE_EQ|B" in expected and expected["NSE_EQ|B"] == set()
    assert issues == [{"instrument_key": "NSE_EQ|B", "reason": "unknown_lifecycle_or_missing_mapping"}]


def test_audit_window_outside_source_coverage_is_reported(tmp_path):
    manifest = load_lifecycle_manifest(_manifest(tmp_path))

    _, issues = build_expected_sessions(manifest, {"NSE_EQ|A"}, end_date="20240106")

    assert issues == [{"instrument_key": "*", "reason": "source_coverage_does_not_cover_audit_window"}]


def test_source_hash_and_interval_validation_fail_closed(tmp_path):
    path = _manifest(tmp_path)
    payload = json.loads(path.read_text())
    payload["source"]["sha256"] = "0" * 64
    path.write_text(json.dumps(payload))
    with pytest.raises(LifecycleEvidenceError, match="SHA-256 mismatch"):
        load_lifecycle_manifest(path)

    path = _manifest(tmp_path)
    payload = json.loads(path.read_text())
    payload["instruments"][0]["suspensions"][0]["start_date"] = "20240101"
    path.write_text(json.dumps(payload))
    with pytest.raises(LifecycleEvidenceError, match="outside source coverage"):
        load_lifecycle_manifest(path)
