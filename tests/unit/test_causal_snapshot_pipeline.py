from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from data.research.causal_snapshot_pipeline import (
    adapt_captured_event,
    build_capture_coverage_report,
    build_horizon_snapshots,
    load_approved_events,
    persist_capture_coverage_report,
    persist_horizon_snapshots,
)
from data.research.data_lake import DataLakeWriter
from data.research.prospective_event_capture import ProspectiveEventCaptureWriter


DECISION = datetime(2026, 10, 3, 5, 0, tzinfo=timezone.utc)


def collected_ns(stamp: datetime) -> int:
    return int(stamp.timestamp() * 1_000_000_000)


def test_approved_capture_adapter_requires_real_publication_and_receipt_times():
    row = {
        "title": "Company update",
        "published": "Sat, 03 Oct 2026 09:00:00 +0530",
        "collected_ns": collected_ns(DECISION - timedelta(minutes=2)),
        "link": "https://feed.example/item-1",
        "symbol": "ABC",
    }
    adapted = adapt_captured_event(row, source="news_rss")
    assert adapted is not None
    assert adapted.instrument_ids == ("ABC",)
    assert adapted.received_at == DECISION - timedelta(minutes=2)
    assert adapted.sentiment_score is None
    assert adapt_captured_event({**row, "published": "2026-10-03"}, source="news_rss") is None
    assert adapt_captured_event({**row, "collected_ns": None}, source="news_rss") is None


def test_load_builds_each_requested_horizon_and_persists_review_artifacts(tmp_path):
    captured = {
        "title": "A source event",
        "published": "Sat, 03 Oct 2026 09:00:00 +0530",
        "collected_ns": collected_ns(DECISION - timedelta(minutes=1)),
        "link": "https://feed.example/item-2",
        "sentiment_score": 0.25,
    }
    source_root = tmp_path / "approved-source"
    events, counts = load_approved_events(
        sources={"news_rss": source_root},
        loader=lambda path: [captured] if path == source_root else [],
    )
    decisions = {horizon: DECISION for horizon in ("5m", "15m", "60m", "1d")}
    snapshots = build_horizon_snapshots(events, decision_times=decisions)

    assert set(snapshots) == {"5m", "15m", "60m", "1d"}
    assert {snapshot.values["sentiment_score"].value for snapshot in snapshots.values()} == {0.25}
    assert snapshots["5m"].expires_at != snapshots["1d"].expires_at

    analytics, lake_write = persist_horizon_snapshots(
        snapshots,
        source_counts=counts,
        analytics_root=tmp_path / "analytics",
        lake=DataLakeWriter(tmp_path / "lake"),
        created_at=DECISION,
    )
    payload = json.loads(analytics.read_text(encoding="utf-8"))
    assert set(payload["snapshots"]) == set(decisions)
    assert lake_write.path.exists()
    assert lake_write.dataset == "features/causal_event_snapshots"


def test_horizon_builder_rejects_missing_ttl():
    try:
        build_horizon_snapshots([], decision_times={"20m": DECISION})
    except ValueError as exc:
        assert "20m" in str(exc)
    else:
        raise AssertionError("expected a missing TTL to be rejected")


def test_capture_coverage_report_explicitly_blocks_absent_roots(tmp_path):
    absent = tmp_path / "missing-capture"
    report = build_capture_coverage_report(sources={"news_rss": absent})

    assert report["status"] == "BLOCKED"
    assert report["summary"] == {
        "approved_source_count": 1,
        "roots_present": 0,
        "record_count": 0,
        "causally_adapted_count": 0,
        "mapped_causal_record_count": 0,
    }
    assert report["source_reports"]["news_rss"]["blocked_reason"] == "approved capture root does not exist"
    artifact = persist_capture_coverage_report(
        report, analytics_root=tmp_path / "analytics", created_at=DECISION
    )
    saved = json.loads(artifact.read_text(encoding="utf-8"))
    assert saved["status"] == "BLOCKED"
    assert saved["source_reports"]["news_rss"]["record_count"] == 0


def test_capture_coverage_report_counts_schema_gaps_without_inventing_times(tmp_path):
    root = tmp_path / "news"
    root.mkdir()
    row = {"title": "No timing or mapping", "published": "2026-10-03"}
    report = build_capture_coverage_report(
        sources={"news_rss": root}, loader=lambda _path: [row]
    )
    source = report["source_reports"]["news_rss"]

    assert source["record_count"] == 1
    assert source["causally_adapted_count"] == 0
    assert source["rejection_or_gap_counts"] == {
        "missing_instrument_mapping": 1,
        "missing_explicit_processing_timestamp": 1,
        "missing_explicit_source_version": 1,
        "missing_or_unparseable_publication_timestamp": 1,
        "missing_or_unparseable_receipt_timestamp": 1,
    }


def test_capture_coverage_never_combines_mapping_and_timing_from_different_rows(tmp_path):
    root = tmp_path / "news"
    root.mkdir()
    (root / "snapshot.json").write_text("{}", encoding="utf-8")
    valid_timing_unmapped = {
        "title": "Timed event without an instrument mapping",
        "published": "Sat, 03 Oct 2026 09:00:00 +0530",
        "collected_ns": collected_ns(DECISION - timedelta(minutes=1)),
        "link": "https://feed.example/unmapped",
    }
    invalid_timing_mapped = {
        "title": "Mapped event without usable publication time",
        "published": "2026-10-03",
        "collected_ns": collected_ns(DECISION - timedelta(minutes=1)),
        "link": "https://feed.example/mapped",
        "symbol": "ABC",
    }
    report = build_capture_coverage_report(
        sources={"news_rss": root},
        loader=lambda _path: [valid_timing_unmapped, invalid_timing_mapped],
    )

    assert report["status"] == "BLOCKED"
    assert report["summary"]["causally_adapted_count"] == 1
    assert report["summary"]["mapped_causal_record_count"] == 0
    assert report["source_reports"]["news_rss"]["causally_adapted_and_mapped_count"] == 0


def test_prospective_writer_records_load_into_verified_causal_snapshots(tmp_path):
    source_root = tmp_path / "news_rss"
    writer = ProspectiveEventCaptureWriter(source_root)
    first = writer.append(
        source="news_rss",
        source_version="rss-schema-4",
        source_event_id="headline-v1",
        published_at=DECISION - timedelta(minutes=8),
        publication_unknown=False,
        received_at=DECISION - timedelta(minutes=6),
        processed_at=DECISION - timedelta(minutes=5),
        revision_of=None,
        raw_content={"headline": "original source text"},
        content_hash=None,
        instrument_mapping={
            "status": "mapped", "instrument_ids": ["NSE:ABC"],
            "evidence_source": "approved_symbol_map", "evidence_version": "map-v1",
            "observed_at": DECISION - timedelta(minutes=5),
        },
    )
    revised = writer.append(
        source="news_rss",
        source_version="rss-schema-4",
        source_event_id="headline-v2",
        published_at=DECISION - timedelta(minutes=7),
        publication_unknown=False,
        received_at=DECISION - timedelta(minutes=4),
        processed_at=DECISION - timedelta(minutes=3),
        revision_of=first["event_id"],
        raw_content={"headline": "corrected source text"},
        content_hash=None,
        instrument_mapping={
            "status": "mapped", "instrument_ids": ["NSE:ABC"],
            "evidence_source": "approved_symbol_map", "evidence_version": "map-v1",
            "observed_at": DECISION - timedelta(minutes=3),
        },
    )

    events, source_counts = load_approved_events(sources={"news_rss": source_root})
    snapshots = build_horizon_snapshots(
        events, decision_times={"5m": DECISION}, instrument_id="NSE:ABC"
    )
    snapshot = snapshots["5m"]

    assert source_counts == {"news_rss": 2}
    assert len(events) == 2
    assert snapshot.event_ids == (revised["event_id"],)
    assert snapshot.event_hashes[revised["event_id"]] == revised["content_hash"]
    assert snapshot.source_versions == {"news_rss": "rss-schema-4"}
    assert snapshot.values["event_count"].value == 1


def test_prospective_unknown_publication_is_counted_but_not_snapshotted(tmp_path):
    source_root = tmp_path / "news_rss"
    ProspectiveEventCaptureWriter(source_root).append(
        source="news_rss",
        source_version="rss-schema-4",
        source_event_id="unknown-pub",
        published_at=None,
        publication_unknown=True,
        received_at=DECISION - timedelta(minutes=2),
        processed_at=DECISION - timedelta(minutes=1),
        revision_of=None,
        raw_content={"headline": "timestamp unavailable"},
        content_hash=None,
        instrument_mapping={
            "status": "mapped", "instrument_ids": ["NSE:ABC"],
            "evidence_source": "approved_symbol_map", "evidence_version": "map-v1",
            "observed_at": DECISION - timedelta(minutes=1),
        },
    )

    events, source_counts = load_approved_events(sources={"news_rss": source_root})
    assert source_counts == {"news_rss": 1}
    assert events == []
