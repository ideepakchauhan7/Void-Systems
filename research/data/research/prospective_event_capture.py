"""Minimal immutable writer for prospectively observed external events.

This module has no feed clients or instrument resolver. A collector must pass
raw content and explicit timing/mapping evidence; unknown publication time is
retained for diagnostics but never made causally eligible.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


SCHEMA_VERSION = "void-prospective-event-v1"


def _timestamp(value: datetime | str, field: str) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{field} must be ISO-8601") from exc
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone")
    return value.astimezone(timezone.utc)


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("raw_content must be finite JSON data") from exc


def _nonempty(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field} is required")
    return text


def _event_id(source: str, source_event_id: str) -> str:
    return hashlib.sha256(f"{source}\0{source_event_id}".encode("utf-8")).hexdigest()


class ProspectiveEventCaptureWriter:
    """Append one source event per immutable file using exclusive creation."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def append(
        self,
        *,
        source: str,
        source_version: str,
        source_event_id: str,
        published_at: datetime | str | None,
        publication_unknown: bool,
        received_at: datetime | str,
        processed_at: datetime | str,
        revision_of: str | None,
        raw_content: Any,
        content_hash: str | None,
        instrument_mapping: Mapping[str, Any],
    ) -> dict[str, Any]:
        source = _nonempty(source, "source")
        source_version = _nonempty(source_version, "source_version")
        source_event_id = _nonempty(source_event_id, "source_event_id")
        received = _timestamp(received_at, "received_at")
        processed = _timestamp(processed_at, "processed_at")
        if processed < received:
            raise ValueError("processed_at cannot precede received_at")
        if (published_at is None) != bool(publication_unknown):
            raise ValueError("set publication_unknown=true exactly when published_at is unknown")
        published = _timestamp(published_at, "published_at") if published_at is not None else None
        if published is not None and published > received:
            raise ValueError("published_at cannot imply availability after first receipt")

        if not isinstance(instrument_mapping, Mapping):
            raise ValueError("instrument_mapping evidence is required")
        mapping_status = _nonempty(instrument_mapping.get("status"), "instrument_mapping.status")
        if mapping_status not in {"mapped", "unmapped"}:
            raise ValueError("instrument_mapping.status must be mapped or unmapped")
        evidence_source = _nonempty(instrument_mapping.get("evidence_source"), "instrument_mapping.evidence_source")
        evidence_version = _nonempty(instrument_mapping.get("evidence_version"), "instrument_mapping.evidence_version")
        evidence_at = _timestamp(instrument_mapping.get("observed_at"), "instrument_mapping.observed_at")
        ids_raw = instrument_mapping.get("instrument_ids")
        if isinstance(ids_raw, str):
            ids_raw = [ids_raw]
        if not isinstance(ids_raw, (list, tuple)):
            raise ValueError("instrument_mapping.instrument_ids must be a list")
        instrument_ids = sorted({_nonempty(item, "instrument id").upper() for item in ids_raw})
        if mapping_status == "mapped" and not instrument_ids:
            raise ValueError("mapped instrument evidence requires instrument_ids")
        if mapping_status == "unmapped" and (instrument_ids or not str(instrument_mapping.get("reason", "")).strip()):
            raise ValueError("unmapped evidence requires no instrument_ids and a reason")
        if evidence_at > processed:
            raise ValueError("instrument mapping evidence cannot postdate processing")

        raw_bytes = _canonical(raw_content)
        computed_hash = hashlib.sha256(raw_bytes).hexdigest()
        if content_hash is not None and content_hash.lower() != computed_hash:
            raise ValueError("raw content hash mismatch")
        stable_id = _event_id(source, source_event_id)
        record = {
            "schema_version": SCHEMA_VERSION,
            "event_id": stable_id,
            "source": source,
            "source_version": source_version,
            "source_event_id": source_event_id,
            "published_at": _iso(published) if published else None,
            "publication_status": "known" if published else "unknown",
            "received_at": _iso(received),
            "processed_at": _iso(processed),
            "available_at": _iso(max(published, received, processed)) if published else None,
            "revision_of": revision_of,
            "raw_content": raw_content,
            "content_hash": computed_hash,
            "instrument_mapping": {
                "status": mapping_status,
                "instrument_ids": instrument_ids,
                "evidence_source": evidence_source,
                "evidence_version": evidence_version,
                "observed_at": _iso(evidence_at),
                **({"reason": str(instrument_mapping["reason"]).strip()} if mapping_status == "unmapped" else {}),
            },
            "causal_eligible": published is not None and mapping_status == "mapped",
        }
        record["record_hash"] = hashlib.sha256(_canonical(record)).hexdigest()
        self.root.mkdir(parents=True, exist_ok=True)
        self._validate_revision(record)
        target = self.root / f"{stable_id}.json"
        payload = _canonical(record) + b"\n"
        fd, temp_name = tempfile.mkstemp(prefix=".event-", suffix=".tmp", dir=self.root)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            # Hard-link creation is atomic and fails if the immutable id exists.
            os.link(temp_name, target)
        except FileExistsError as exc:
            raise ValueError(f"duplicate event id; append-only record already exists: {stable_id}") from exc
        finally:
            try:
                os.unlink(temp_name)
            except FileNotFoundError:
                pass
        return record

    def _validate_revision(self, record: Mapping[str, Any]) -> None:
        revision_of = record.get("revision_of")
        if revision_of is None:
            return
        if not isinstance(revision_of, str) or len(revision_of) != 64:
            raise ValueError("revision_of must be a prior stable event_id or null")
        parent_path = self.root / f"{revision_of}.json"
        try:
            parent = json.loads(parent_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("revision parent is missing or unreadable") from exc
        self._verify_record(parent, expected_id=revision_of)
        if parent.get("source") != record.get("source"):
            raise ValueError("revision parent must have the same source")
        parent_received = _timestamp(parent["received_at"], "parent.received_at")
        child_received = _timestamp(record["received_at"], "received_at")
        if child_received <= parent_received:
            raise ValueError("revision must be received after its parent")

    @staticmethod
    def _verify_record(record: Mapping[str, Any], *, expected_id: str | None = None) -> None:
        if record.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("unsupported event record schema")
        source = _nonempty(record.get("source"), "source")
        _nonempty(record.get("source_version"), "source_version")
        source_event_id = _nonempty(record.get("source_event_id"), "source_event_id")
        stable_id = _event_id(source, source_event_id)
        if record.get("event_id") != stable_id or (expected_id and expected_id != stable_id):
            raise ValueError("stable event id mismatch")
        actual_hash = hashlib.sha256(_canonical(record.get("raw_content"))).hexdigest()
        if record.get("content_hash") != actual_hash:
            raise ValueError("raw content hash mismatch")
        unsigned_record = {key: value for key, value in record.items() if key != "record_hash"}
        expected_record_hash = hashlib.sha256(_canonical(unsigned_record)).hexdigest()
        if record.get("record_hash") != expected_record_hash:
            raise ValueError("event record integrity hash mismatch")
        received = _timestamp(record.get("received_at"), "received_at")
        processed = _timestamp(record.get("processed_at"), "processed_at")
        if processed < received:
            raise ValueError("processed_at cannot precede received_at")
        published = record.get("published_at")
        if record.get("publication_status") == "unknown":
            if published is not None or record.get("available_at") is not None or record.get("causal_eligible"):
                raise ValueError("unknown publication must remain diagnostic-only")
        elif record.get("publication_status") == "known":
            published_at = _timestamp(published, "published_at")
            if published_at > received:
                raise ValueError("published_at cannot postdate first receipt")
            expected_available = _iso(max(published_at, received, processed))
            if record.get("available_at") != expected_available:
                raise ValueError("available_at does not match observed timestamps")
        else:
            raise ValueError("publication_status must be known or unknown")
        mapping = record.get("instrument_mapping")
        if not isinstance(mapping, Mapping):
            raise ValueError("instrument mapping evidence missing")
        _nonempty(mapping.get("evidence_source"), "instrument_mapping.evidence_source")
        _nonempty(mapping.get("evidence_version"), "instrument_mapping.evidence_version")
        mapping_observed_at = _timestamp(mapping.get("observed_at"), "instrument_mapping.observed_at")
        if mapping_observed_at > processed:
            raise ValueError("instrument mapping evidence cannot postdate processing")
        if mapping.get("status") == "mapped" and not mapping.get("instrument_ids"):
            raise ValueError("mapped instrument evidence is empty")
        if mapping.get("status") == "unmapped" and (mapping.get("instrument_ids") or not mapping.get("reason")):
            raise ValueError("unmapped instrument evidence is invalid")
        if record.get("causal_eligible") != (
            record.get("publication_status") == "known" and mapping.get("status") == "mapped"
        ):
            raise ValueError("causal eligibility does not match timing and mapping evidence")

    @classmethod
    def verify_record(cls, record: Mapping[str, Any]) -> None:
        """Validate one serialized event before another pipeline consumes it."""
        cls._verify_record(record)

    @classmethod
    def verify_directory(cls, root: str | Path) -> int:
        """Verify every immutable record and all revision references; return count."""
        root = Path(root)
        records: dict[str, Mapping[str, Any]] = {}
        for path in sorted(root.glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
                cls._verify_record(record, expected_id=path.stem)
            except (json.JSONDecodeError, OSError, TypeError, KeyError) as exc:
                raise ValueError(f"invalid event record {path.name}: {exc}") from exc
            records[path.stem] = record
        for event_id, record in records.items():
            parent_id = record.get("revision_of")
            if parent_id:
                parent = records.get(parent_id)
                if parent is None:
                    raise ValueError(f"{event_id}: revision parent missing")
                if parent.get("source") != record.get("source"):
                    raise ValueError(f"{event_id}: revision source mismatch")
                if _timestamp(record["received_at"], "received_at") <= _timestamp(
                    parent["received_at"], "parent.received_at"
                ):
                    raise ValueError(f"{event_id}: revision receipt is not later than parent")
        return len(records)
