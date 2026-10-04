from __future__ import annotations

from datetime import timedelta

import pytest

from data.research.causal_features import FeatureEvent, build_feature_snapshot


DECISION = "2026-10-03T10:00:00+05:30"


def event(event_id: str, **overrides):
    record = {
        "event_id": event_id,
        "source": "exchange",
        "source_version": "v1",
        "published_at": "2026-10-03T09:00:00+05:30",
        "received_at": "2026-10-03T09:01:00+05:30",
        "processed_at": "2026-10-03T09:02:00+05:30",
        "content": {"headline": event_id},
        "instrument_ids": ["NSE:ABC"],
        **overrides,
    }
    return record


def build(records, *, when=DECISION, ttl=timedelta(hours=1)):
    return build_feature_snapshot(records, decision_time=when, horizon="5m", snapshot_ttl=ttl)


def test_late_or_unknown_publication_event_cannot_change_prior_snapshot():
    visible = event("visible", sentiment_score=0.3)
    late = event("late", sentiment_score=-0.8, received_at="2026-10-03T10:01:00+05:30",
                 processed_at="2026-10-03T10:02:00+05:30")
    unknown_publish = event("unknown", sentiment_score=1.0, published_at=None)

    base = build([visible])
    with_late = build([visible, late, unknown_publish])

    assert with_late.snapshot_id == base.snapshot_id
    assert with_late.event_ids == ("visible",)
    assert with_late.values["sentiment_score"].value == 0.3


def test_missing_sentiment_is_distinct_from_neutral_sentiment():
    missing = build([event("no-score")])
    neutral = build([event("zero-score", sentiment_score=0.0)])

    assert missing.values["sentiment_score"].status == "missing"
    assert missing.values["sentiment_score"].value is None
    assert neutral.values["sentiment_score"].status == "neutral"
    assert neutral.values["sentiment_score"].value == 0.0
    assert missing.snapshot_id != neutral.snapshot_id


def test_available_revision_replaces_original_and_future_revision_does_not():
    original = event("original", sentiment_score=0.4)
    revision = event("revision", revision_of="original", sentiment_score=-0.2,
                     received_at="2026-10-03T10:01:00+05:30",
                     processed_at="2026-10-03T10:02:00+05:30")
    assert build([original, revision]).event_ids == ("original",)

    arrived_revision = {**revision, "received_at": "2026-10-03T09:30:00+05:30",
                        "processed_at": "2026-10-03T09:31:00+05:30"}
    snapshot = build([original, arrived_revision])
    assert snapshot.event_ids == ("revision",)
    assert snapshot.values["sentiment_score"].value == -0.2


def test_expiry_and_replay_hash_are_deterministic():
    records = [event("a", sentiment_score=0.1), event("b", sentiment_score=0.5)]
    first = build(records)
    second = build(reversed(records))
    assert first.snapshot_id == second.snapshot_id
    assert first.valid_at(DECISION)
    assert not first.valid_at("2026-10-03T11:00:00+05:30")
    with pytest.raises(TypeError):
        first.values["other"] = first.values["sentiment_score"]


def test_event_requires_timezone_aware_arrival_times():
    with pytest.raises(ValueError, match="timezone"):
        FeatureEvent.from_record(event("bad-time", received_at="2026-10-03T09:01:00"))


def test_instrument_scoped_snapshot_excludes_events_without_verified_mapping():
    snapshot = build_feature_snapshot(
        [
            event("mapped", sentiment_score=0.2),
            event("unmapped", sentiment_score=0.8, instrument_ids=[]),
        ],
        decision_time=DECISION,
        horizon="5m",
        snapshot_ttl=timedelta(minutes=5),
        instrument_id="NSE:ABC",
    )
    assert snapshot.event_ids == ("mapped",)
