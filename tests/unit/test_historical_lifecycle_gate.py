from __future__ import annotations

import hashlib
import json

from data.research.historical_data_quality_gate import PARTIAL, REJECTED, RESEARCH_CLEAN, audit_historical_lake


def _lifecycle(tmp_path, *, include_b=True, corrupt_hash=False):
    evidence = tmp_path / "source.csv"
    evidence.write_text("synthetic fixture only\n", encoding="utf-8")
    source_hash = hashlib.sha256(evidence.read_bytes()).hexdigest()
    if corrupt_hash:
        source_hash = "0" * 64
    rows = [{
        "instrument_key": "NSE_EQ|A", "segment": "NSE_EQ",
        "mapping": {"status": "mapped", "source": "fixture", "version": "1",
                     "record_id": "map-A", "observed_at": "2026-10-03T00:00:00Z"},
        "active_intervals": [{"start_date": "20240102", "end_date": "20240105",
                              "source_record_id": "listed-A"}],
        "suspensions": [{"start_date": "20240103", "end_date": "20240103",
                         "source_record_id": "suspended-A"}],
    }]
    if include_b:
        rows.append({
            "instrument_key": "NSE_EQ|B", "segment": "NSE_EQ",
            "mapping": {"status": "mapped", "source": "fixture", "version": "1",
                         "record_id": "map-B", "observed_at": "2026-10-03T00:00:00Z"},
            "active_intervals": [{"start_date": "20240104", "end_date": "20240105",
                                  "source_record_id": "listed-B"}],
        })
    payload = {
        "schema_version": "void-instrument-lifecycle-v1",
        "source": {"name": "synthetic-test-only", "version": "1",
                   "retrieved_at": "2026-10-03T00:00:00Z", "evidence_file": evidence.name,
                   "sha256": source_hash},
        "coverage": {"start_date": "20240102", "through_date": "20240105"},
        "universe_instrument_keys": ["NSE_EQ|A", "NSE_EQ|B"],
        "sessions_by_segment": {"NSE_EQ": ["20240102", "20240103", "20240104", "20240105"]},
        "instruments": rows,
    }
    path = tmp_path / "lifecycle.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _daily_row(instrument, date):
    return {"instrument_key": instrument, "unit": "days", "interval": 1,
            "ts": f"{date[:4]}-{date[4:6]}-{date[6:]}T00:00:00+05:30",
            "open": 100, "high": 101, "low": 99, "close": 100, "volume": 1000}


def _write_daily(root, instrument, dates):
    safe = instrument.replace("|", "_")
    folder = root / "intraday_days_1" / safe / "date=20240105"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "part.jsonl").write_text(
        "\n".join(json.dumps(_daily_row(instrument, date)) for date in dates) + "\n",
        encoding="utf-8",
    )


def test_lifecycle_manifest_changes_expected_daily_sessions_without_weakening_threshold(tmp_path):
    lake = tmp_path / "lake"
    _write_daily(lake, "NSE_EQ|A", ["20240102", "20240104", "20240105"])
    _write_daily(lake, "NSE_EQ|B", ["20240104", "20240105"])

    report = audit_historical_lake(lake_root=lake, unit="days", lifecycle_manifest=_lifecycle(tmp_path))

    assert report["classification"] == RESEARCH_CLEAN
    assert report["alpha_allowed"] is True
    assert report["metrics"]["calendar_dates"] == ["20240102", "20240103", "20240104", "20240105"]
    assert report["metrics"]["expected_lifecycle_sessions"] == 5
    assert report["metrics"]["day_coverage"] == 1.0
    assert report["metrics"]["lifecycle_status"] == "VERIFIED"
    assert report["metrics"]["coverage_by_cause"] == {
        "missing_candle_on_verified_active_session": 0,
        "pre_listing_sessions": 2,
        "between_active_intervals": 0,
        "after_last_active_interval": 0,
        "documented_suspension_sessions": 1,
        "unknown_or_unmapped_instruments": 0,
        "source_coverage_gaps": 0,
    }
    assert report["thresholds"]["clean_min_day_coverage"] == 0.99


def test_missing_lifecycle_mapping_keeps_report_partial(tmp_path):
    lake = tmp_path / "lake"
    _write_daily(lake, "NSE_EQ|A", ["20240102", "20240104", "20240105"])
    _write_daily(lake, "NSE_EQ|B", ["20240104", "20240105"])

    report = audit_historical_lake(
        lake_root=lake, unit="days", lifecycle_manifest=_lifecycle(tmp_path, include_b=False),
    )

    assert report["classification"] == PARTIAL
    assert report["alpha_allowed"] is False
    assert report["metrics"]["lifecycle_status"] == "INCOMPLETE"
    assert report["metrics"]["lifecycle_unresolved_sample"] == [
        {"instrument_key": "NSE_EQ|B", "reason": "unknown_lifecycle_or_missing_mapping"},
    ]


def test_corrupt_lifecycle_source_hash_rejects_even_clean_candle_data(tmp_path):
    lake = tmp_path / "lake"
    _write_daily(lake, "NSE_EQ|A", ["20240102", "20240104", "20240105"])
    _write_daily(lake, "NSE_EQ|B", ["20240104", "20240105"])

    report = audit_historical_lake(
        lake_root=lake, unit="days", lifecycle_manifest=_lifecycle(tmp_path, corrupt_hash=True),
    )

    assert report["classification"] == REJECTED
    assert report["alpha_allowed"] is False
    assert report["metrics"]["lifecycle_status"] == "REJECTED"
    assert "SHA-256 mismatch" in report["metrics"]["lifecycle_validation_error"]
