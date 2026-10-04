"""Small, deterministic core for point-in-time feature snapshots.

This module deliberately performs no ingestion, network, model, or trading work.
Callers pass immutable event records with observed publication and arrival times.
Historical records without a publication timestamp remain diagnostic only.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from types import MappingProxyType
from typing import Any, Iterable, Mapping


def _timestamp(value: datetime | str | None, *, field: str, optional: bool = False) -> datetime | None:
    if value is None and optional:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{field} must be an ISO-8601 timestamp") from exc
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return value.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canonical_hash(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class FeatureEvent:
    """An immutable event with separate publication and system-arrival clocks."""

    event_id: str
    source: str
    source_version: str
    published_at: datetime | None
    received_at: datetime
    processed_at: datetime
    content_hash: str
    instrument_ids: tuple[str, ...] = ()
    revision_of: str | None = None
    sentiment_score: float | None = None

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "FeatureEvent":
        required = ("event_id", "source", "source_version", "received_at", "processed_at")
        missing = [key for key in required if not str(record.get(key, "")).strip()]
        if missing:
            raise ValueError(f"event is missing required fields: {', '.join(missing)}")
        content_hash = str(record.get("content_hash", "")).strip()
        if not content_hash:
            content = record.get("content")
            if content is None:
                raise ValueError("event requires content_hash or content")
            content_hash = _canonical_hash({"content": content})
        sentiment = record.get("sentiment_score")
        if sentiment is not None:
            sentiment = float(sentiment)
            if not math.isfinite(sentiment):
                raise ValueError("sentiment_score must be finite")
        instruments = record.get("instrument_ids", ())
        if isinstance(instruments, str):
            instruments = (instruments,)
        received_at = _timestamp(record["received_at"], field="received_at")
        processed_at = _timestamp(record["processed_at"], field="processed_at")
        assert received_at is not None and processed_at is not None
        if processed_at < received_at:
            raise ValueError("processed_at cannot precede received_at")
        return cls(
            event_id=str(record["event_id"]).strip(),
            source=str(record["source"]).strip(),
            source_version=str(record["source_version"]).strip(),
            published_at=_timestamp(record.get("published_at"), field="published_at", optional=True),
            received_at=received_at,
            processed_at=processed_at,
            content_hash=content_hash,
            instrument_ids=tuple(sorted({str(item).strip().upper() for item in instruments if str(item).strip()})),
            revision_of=(str(record["revision_of"]).strip() if record.get("revision_of") else None),
            sentiment_score=sentiment,
        )

    @property
    def available_at(self) -> datetime | None:
        # Unknown publication time cannot support historical point-in-time use.
        if self.published_at is None:
            return None
        return max(self.published_at, self.received_at, self.processed_at)


@dataclass(frozen=True)
class FeatureValue:
    value: float | int | None
    status: str  # observed, neutral, or missing
    available_at: str | None


@dataclass(frozen=True)
class FeatureSnapshot:
    snapshot_id: str
    decision_time: str
    horizon: str
    expires_at: str
    values: Mapping[str, FeatureValue]
    event_ids: tuple[str, ...]
    event_hashes: Mapping[str, str]
    source_versions: Mapping[str, str]

    def valid_at(self, when: datetime | str) -> bool:
        stamp = _timestamp(when, field="when")
        assert stamp is not None
        expires = _timestamp(self.expires_at, field="expires_at")
        assert expires is not None
        return _timestamp(self.decision_time, field="decision_time") <= stamp < expires  # type: ignore[operator]

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "decision_time": self.decision_time,
            "horizon": self.horizon,
            "expires_at": self.expires_at,
            "values": {
                name: {"value": value.value, "status": value.status, "available_at": value.available_at}
                for name, value in sorted(self.values.items())
            },
            "event_ids": list(self.event_ids),
            "event_hashes": dict(sorted(self.event_hashes.items())),
            "source_versions": dict(sorted(self.source_versions.items())),
        }


def build_feature_snapshot(
    events: Iterable[FeatureEvent | Mapping[str, Any]],
    *,
    decision_time: datetime | str,
    horizon: str,
    snapshot_ttl: timedelta,
    event_ttl: timedelta | None = None,
    instrument_id: str | None = None,
) -> FeatureSnapshot:
    """Build a replay-stable snapshot from events actually available by decision time.

    Revisions replace their parent only after the revision itself is available.
    Unknown-publication events are excluded. Missing sentiment is represented as
    ``(None, missing)``; an actual zero score is represented as ``(0.0, neutral)``.
    """
    decision = _timestamp(decision_time, field="decision_time")
    assert decision is not None
    if not horizon.strip() or snapshot_ttl <= timedelta(0):
        raise ValueError("horizon and positive snapshot_ttl are required")
    if event_ttl is not None and event_ttl <= timedelta(0):
        raise ValueError("event_ttl must be positive")
    normalized = [event if isinstance(event, FeatureEvent) else FeatureEvent.from_record(event) for event in events]
    ids = [event.event_id for event in normalized]
    if len(ids) != len(set(ids)):
        raise ValueError("event_id values must be unique within a snapshot input")

    eligible: list[FeatureEvent] = []
    for event in normalized:
        available = event.available_at
        if available is None or available > decision:
            continue
        if instrument_id and instrument_id.upper() not in event.instrument_ids:
            continue
        if event_ttl is not None and decision - available > event_ttl:
            continue
        eligible.append(event)

    # A revision only supersedes its parent after the revision is itself usable.
    superseded = {event.revision_of for event in eligible if event.revision_of}
    selected = sorted((event for event in eligible if event.event_id not in superseded), key=lambda e: e.event_id)
    scored = [event for event in selected if event.sentiment_score is not None]
    if scored:
        score = sum(event.sentiment_score for event in scored if event.sentiment_score is not None) / len(scored)
        status = "neutral" if score == 0.0 else "observed"
        available_at = max(event.available_at for event in scored if event.available_at is not None)
        sentiment = FeatureValue(float(score), status, _iso(available_at))
    else:
        sentiment = FeatureValue(None, "missing", None)

    if selected:
        event_available = max(event.available_at for event in selected if event.available_at is not None)
        event_count = FeatureValue(len(selected), "observed", _iso(event_available))
    else:
        event_count = FeatureValue(0, "missing", None)

    versions_by_source: dict[str, set[str]] = {}
    for event in selected:
        versions_by_source.setdefault(event.source, set()).add(event.source_version)
    source_versions = {
        source: ",".join(sorted(versions)) for source, versions in sorted(versions_by_source.items())
    }
    payload = {
        "decision_time": _iso(decision),
        "horizon": horizon.strip(),
        "expires_at": _iso(decision + snapshot_ttl),
        "values": {
            "event_count": {"value": event_count.value, "status": event_count.status,
                            "available_at": event_count.available_at},
            "sentiment_score": {"value": sentiment.value, "status": sentiment.status,
                                 "available_at": sentiment.available_at},
        },
        "event_ids": [event.event_id for event in selected],
        "event_hashes": {event.event_id: event.content_hash for event in selected},
        "source_versions": dict(sorted(source_versions.items())),
    }
    return FeatureSnapshot(
        snapshot_id=_canonical_hash(payload),
        decision_time=payload["decision_time"],
        horizon=payload["horizon"],
        expires_at=payload["expires_at"],
        values=MappingProxyType({"event_count": event_count, "sentiment_score": sentiment}),
        event_ids=tuple(payload["event_ids"]),
        event_hashes=MappingProxyType(payload["event_hashes"]),
        source_versions=MappingProxyType(source_versions),
    )
