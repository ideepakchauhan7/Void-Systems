from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from data.research.prospective_event_capture import ProspectiveEventCaptureWriter


BASE = datetime(2026, 10, 3, 5, 0, tzinfo=timezone.utc)


def mapping(at: datetime = BASE + timedelta(seconds=2)) -> dict:
    return {
        "status": "mapped",
        "instrument_ids": ["NSE:ABC"],
        "evidence_source": "approved_symbol_map",
        "evidence_version": "map-2026-10-01",
        "observed_at": at,
    }


def append(writer, *, event_id="feed-1", received=BASE + timedelta(seconds=1), **overrides):
    args = {
        "source": "approved_news_feed",
        "source_version": "feed-schema-3",
        "source_event_id": event_id,
        "published_at": BASE,
        "publication_unknown": False,
        "received_at": received,
        "processed_at": received + timedelta(seconds=1),
        "revision_of": None,
        "raw_content": {"headline": "raw source text", "revision": event_id},
        "content_hash": None,
        "instrument_mapping": mapping(received + timedelta(seconds=1)),
    }
    args.update(overrides)
    return writer.append(**args)


def test_late_arrival_is_available_only_after_receipt_and_processing(tmp_path):
    writer = ProspectiveEventCaptureWriter(tmp_path)
    received = BASE + timedelta(minutes=10)
    record = append(writer, received=received)

    assert datetime.fromisoformat(record["published_at"].replace("Z", "+00:00")) < received
    assert record["available_at"] == (received + timedelta(seconds=1)).isoformat(timespec="microseconds").replace("+00:00", "Z")
    assert record["causal_eligible"] is True
    assert ProspectiveEventCaptureWriter.verify_directory(tmp_path) == 1


def test_revision_requires_and_records_prior_event_link(tmp_path):
    writer = ProspectiveEventCaptureWriter(tmp_path)
    first = append(writer, event_id="item-v1", received=BASE + timedelta(seconds=1))
    second = append(
        writer,
        event_id="item-v2",
        received=BASE + timedelta(seconds=5),
        revision_of=first["event_id"],
        raw_content={"headline": "corrected raw source text", "revision": "item-v2"},
    )

    assert second["revision_of"] == first["event_id"]
    assert second["event_id"] != first["event_id"]
    assert ProspectiveEventCaptureWriter.verify_directory(tmp_path) == 2


def test_unknown_publication_is_explicit_and_diagnostic_only(tmp_path):
    record = append(
        ProspectiveEventCaptureWriter(tmp_path),
        published_at=None,
        publication_unknown=True,
    )

    assert record["publication_status"] == "unknown"
    assert record["available_at"] is None
    assert record["causal_eligible"] is False
    assert ProspectiveEventCaptureWriter.verify_directory(tmp_path) == 1


def test_duplicate_stable_id_and_tampering_fail_closed(tmp_path):
    writer = ProspectiveEventCaptureWriter(tmp_path)
    record = append(writer)
    with pytest.raises(ValueError, match="duplicate event id"):
        append(writer)

    path = tmp_path / f"{record['event_id']}.json"
    changed = json.loads(path.read_text(encoding="utf-8"))
    changed["raw_content"]["headline"] = "tampered"
    path.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(ValueError, match="raw content hash mismatch"):
        ProspectiveEventCaptureWriter.verify_directory(tmp_path)


def test_metadata_tampering_fails_integrity_check(tmp_path):
    record = append(ProspectiveEventCaptureWriter(tmp_path))
    path = tmp_path / f"{record['event_id']}.json"
    changed = json.loads(path.read_text(encoding="utf-8"))
    changed["source_version"] = "silently-replaced-version"
    path.write_text(json.dumps(changed), encoding="utf-8")

    with pytest.raises(ValueError, match="event record integrity hash mismatch"):
        ProspectiveEventCaptureWriter.verify_directory(tmp_path)


def test_rejects_future_publication_bad_hash_and_noncausal_timestamps(tmp_path):
    writer = ProspectiveEventCaptureWriter(tmp_path)
    with pytest.raises(ValueError, match="after first receipt"):
        append(writer, published_at=BASE + timedelta(seconds=5))
    with pytest.raises(ValueError, match="content hash mismatch"):
        append(writer, event_id="bad-hash", content_hash="0" * 64)
    with pytest.raises(ValueError, match="cannot precede received_at"):
        append(writer, event_id="bad-process", processed_at=BASE)
