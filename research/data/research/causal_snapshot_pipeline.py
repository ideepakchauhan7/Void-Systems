"""Callable bridge from captured VOID event datasets to causal snapshots.

Only timestamped rows are admitted. The current approved news/filing capture
stores a source publication field and collected_ns; the collection timestamp
is used as the conservative receipt/processing-complete bound because the row is
written only after parsing. Date-only publication fields remain diagnostic.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

from data.research.backfill import load_latest_lake_records, write_atomic_json
from data.research.causal_features import FeatureEvent, FeatureSnapshot, build_feature_snapshot
from data.research.data_lake import DataLakeWriter, LakeWriteResult
from data.research.prospective_event_capture import (
    SCHEMA_VERSION as PROSPECTIVE_EVENT_SCHEMA,
    ProspectiveEventCaptureWriter,
)


IST = ZoneInfo("Asia/Kolkata")
APPROVED_EVENT_DATASETS: Mapping[str, Path] = {
    "nse_announcements": Path("research/data/lake/normalized/corporate/announcements_raw"),
    "bse_filings": Path("research/data/lake/normalized/sentiment/bse_filings"),
    "sebi_filings": Path("research/data/lake/normalized/sentiment/sebi_filings"),
    "news_rss": Path("research/data/lake/raw/alternative/news_rss"),
}
DEFAULT_HORIZON_TTLS = {
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "60m": timedelta(hours=1),
    "1d": timedelta(days=1),
}


def _parse_time(value: Any, *, bse_display: bool = False) -> datetime | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        stamp = value
    else:
        raw = str(value).strip()
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            try:
                stamp = parsedate_to_datetime(raw)
            except (TypeError, ValueError, OverflowError):
                stamp = None
            if stamp is None and bse_display:
                for fmt in ("%b %d %Y, %I:%M %p", "%b %d %Y %I:%M %p", "%d %b %Y, %I:%M %p"):
                    try:
                        stamp = datetime.strptime(raw, fmt).replace(tzinfo=IST)
                        break
                    except ValueError:
                        pass
    if stamp is None or stamp.tzinfo is None or stamp.utcoffset() is None:
        return None
    return stamp.astimezone(timezone.utc)


def _collected_timestamp(row: Mapping[str, Any]) -> datetime | None:
    explicit = _parse_time(row.get("received_at"))
    if explicit is not None:
        return explicit
    try:
        ns = int(row.get("collected_ns"))
        if ns <= 0:
            return None
        return datetime.fromtimestamp(ns / 1_000_000_000, timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _content_hash(row: Mapping[str, Any]) -> str:
    stable = {
        str(key): value for key, value in row.items()
        if key not in {"collected_ns", "received_at", "processed_at", "retrieved_at", "ingested_at"}
    }
    encoded = json.dumps(stable, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _event_id(source: str, row: Mapping[str, Any], content_hash: str) -> str:
    source_identity = next(
        (str(row[key]).strip() for key in ("event_id", "guid", "link", "detail_url", "url", "announcement_id")
         if row.get(key)),
        content_hash,
    )
    return hashlib.sha256(f"{source}\0{source_identity}".encode("utf-8")).hexdigest()


def _instrument_ids(row: Mapping[str, Any]) -> tuple[str, ...]:
    mapping = row.get("instrument_mapping")
    if isinstance(mapping, Mapping):
        explicit = mapping.get("instrument_ids")
        if isinstance(explicit, str):
            explicit = [explicit]
        mapped = (
            [str(value).strip().upper() for value in explicit if str(value).strip()]
            if isinstance(explicit, (tuple, list, set)) else []
        )
        if mapping.get("status") == "mapped":
            return tuple(sorted(set(mapped)))
        if mapping.get("status") == "unmapped":
            return ()
    explicit = row.get("instrument_ids")
    if isinstance(explicit, str):
        explicit = [explicit]
    values = ([str(value).strip().upper() for value in explicit if str(value).strip()]
              if isinstance(explicit, (tuple, list, set)) else [])
    for key in ("instrument_id", "instrument_key", "trading_symbol", "symbol", "security_id", "scrip_code"):
        value = row.get(key)
        if value not in (None, ""):
            values.append(str(value).strip().upper())
    return tuple(sorted(set(values)))


def adapt_captured_event(row: Mapping[str, Any], *, source: str) -> FeatureEvent | None:
    """Convert one captured row; return None when timing evidence is incomplete."""
    if row.get("schema_version") == PROSPECTIVE_EVENT_SCHEMA:
        ProspectiveEventCaptureWriter.verify_record(row)
        if str(row.get("source", "")) != source:
            raise ValueError("prospective event source does not match configured dataset")
        # Unknown publication is retained in the capture store for diagnostics,
        # but FeatureEvent snapshots require point-in-time publication evidence.
        if row.get("publication_status") != "known" or row.get("published_at") is None:
            return None
        score = row.get("sentiment_score")
        try:
            score = float(score) if score not in (None, "") else None
        except (TypeError, ValueError):
            score = None
        return FeatureEvent.from_record(
            {
                "event_id": row["event_id"],
                "source": row["source"],
                "source_version": row["source_version"],
                "published_at": row["published_at"],
                "received_at": row["received_at"],
                "processed_at": row["processed_at"],
                "content_hash": row["content_hash"],
                "instrument_ids": _instrument_ids(row),
                "revision_of": row.get("revision_of"),
                "sentiment_score": score,
            }
        )
    received = _collected_timestamp(row)
    if received is None:
        return None
    published = None
    for key in ("published_at", "published", "pub_date", "published_display",
                "announcement_timestamp", "filing_timestamp"):
        if row.get(key):
            published = _parse_time(row[key], bse_display=(key == "published_display" and source == "bse_filings"))
            break
    if published is None:
        return None
    # These backfill rows are persisted after parsing; collected_ns is therefore
    # a conservative observed completion bound when processing_at is absent.
    processed = _parse_time(row.get("processed_at")) or received
    content_hash = _content_hash(row)
    score = row.get("sentiment_score")
    try:
        score = float(score) if score not in (None, "") else None
    except (TypeError, ValueError):
        score = None
    return FeatureEvent.from_record(
        {
            "event_id": _event_id(source, row, content_hash),
            "source": source,
            "source_version": str(row.get("source_version") or "void-captured-event-v1"),
            "published_at": published,
            "received_at": received,
            "processed_at": processed,
            "content_hash": content_hash,
            "instrument_ids": _instrument_ids(row),
            "revision_of": row.get("revision_of"),
            "sentiment_score": score,
        }
    )


def _load_approved_capture_rows(root: Path, loader) -> list[dict[str, Any]]:
    """Load normal lake rows plus verified one-file prospective captures."""
    rows = list(loader(Path(root)))
    if loader is not load_latest_lake_records or not Path(root).is_dir():
        return rows
    known_ids = {str(row.get("event_id")) for row in rows if row.get("event_id")}
    for path in sorted(Path(root).glob("*.json")):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(row, dict) or row.get("schema_version") != PROSPECTIVE_EVENT_SCHEMA:
            continue
        ProspectiveEventCaptureWriter.verify_record(row)
        if row.get("event_id") in known_ids:
            continue
        rows.append(row)
        known_ids.add(str(row.get("event_id")))
    return rows


def load_approved_events(
    *,
    sources: Mapping[str, Path] = APPROVED_EVENT_DATASETS,
    loader=load_latest_lake_records,
) -> tuple[list[FeatureEvent], dict[str, int]]:
    """Load latest local snapshots from the approved filing/news datasets."""
    events: list[FeatureEvent] = []
    counts: dict[str, int] = {}
    for source, root in sources.items():
        rows = _load_approved_capture_rows(Path(root), loader)
        counts[source] = len(rows)
        for row in rows:
            event = adapt_captured_event(row, source=source)
            if event is not None:
                events.append(event)
    return events, counts


def build_capture_coverage_report(
    *,
    sources: Mapping[str, Path] = APPROVED_EVENT_DATASETS,
    loader=load_latest_lake_records,
) -> dict[str, Any]:
    """Describe whether approved local captures can support causal snapshots.

    This is deliberately an inventory, not a repair path: it never infers
    publication/receipt times or creates entity mappings. Missing roots are
    recorded explicitly so an empty snapshot cannot be mistaken for coverage.
    """
    source_reports: dict[str, Any] = {}
    for source, root in sorted(sources.items()):
        root = Path(root)
        root_exists = root.is_dir()
        files = sorted(root.glob("*.json")) if root_exists else []
        rows = _load_approved_capture_rows(root, loader) if root_exists else []
        adapted = 0
        with_publication = 0
        with_receipt = 0
        with_entity_mapping = 0
        with_explicit_source_version = 0
        with_explicit_processing_time = 0
        with_revision_link = 0
        with_causal_mapping = 0
        reasons: dict[str, int] = {}
        for row in rows:
            if any(
                row.get(key) and _parse_time(
                    row[key], bse_display=(key == "published_display" and source == "bse_filings")
                ) is not None
                for key in ("published_at", "published", "pub_date", "published_display",
                            "announcement_timestamp", "filing_timestamp")
            ):
                with_publication += 1
            else:
                reasons["missing_or_unparseable_publication_timestamp"] = reasons.get(
                    "missing_or_unparseable_publication_timestamp", 0
                ) + 1
            if _collected_timestamp(row) is not None:
                with_receipt += 1
            else:
                reasons["missing_or_unparseable_receipt_timestamp"] = reasons.get(
                    "missing_or_unparseable_receipt_timestamp", 0
                ) + 1
            instrument_ids = _instrument_ids(row)
            if instrument_ids:
                with_entity_mapping += 1
            else:
                reasons["missing_instrument_mapping"] = reasons.get("missing_instrument_mapping", 0) + 1
            if row.get("source_version"):
                with_explicit_source_version += 1
            else:
                reasons["missing_explicit_source_version"] = reasons.get("missing_explicit_source_version", 0) + 1
            if _parse_time(row.get("processed_at")) is not None:
                with_explicit_processing_time += 1
            else:
                reasons["missing_explicit_processing_timestamp"] = reasons.get(
                    "missing_explicit_processing_timestamp", 0
                ) + 1
            if row.get("revision_of"):
                with_revision_link += 1
            event = adapt_captured_event(row, source=source)
            if event is not None:
                adapted += 1
                if instrument_ids:
                    with_causal_mapping += 1

        absent_reason = None
        if not root_exists:
            absent_reason = "approved capture root does not exist"
        elif not files:
            absent_reason = "approved capture root contains no top-level JSON snapshots"
        elif not rows:
            absent_reason = "approved capture snapshots contain no loadable records"
        elif not adapted:
            absent_reason = "no records have both usable publication and receipt timestamps"
        elif not with_causal_mapping:
            absent_reason = "causal records lack instrument/entity mappings"
        source_reports[source] = {
            "root": str(root),
            "root_exists": root_exists,
            "snapshot_file_count": len(files),
            "record_count": len(rows),
            "causally_adapted_count": adapted,
            "publication_timestamp_count": with_publication,
            "receipt_timestamp_count": with_receipt,
            "explicit_processing_timestamp_count": with_explicit_processing_time,
            "explicit_source_version_count": with_explicit_source_version,
            "instrument_mapping_count": with_entity_mapping,
            "causally_adapted_and_mapped_count": with_causal_mapping,
            "revision_link_count": with_revision_link,
            "rejection_or_gap_counts": dict(sorted(reasons.items())),
            "blocked_reason": absent_reason,
        }

    any_records = any(item["record_count"] for item in source_reports.values())
    all_roots_present = all(item["root_exists"] for item in source_reports.values())
    usable_mapped_records = sum(
        item["causally_adapted_and_mapped_count"]
        for item in source_reports.values()
    )
    status = "READY_FOR_REVIEW" if all_roots_present and any_records and usable_mapped_records else "BLOCKED"
    return {
        "schema_version": "void-causal-capture-coverage-v1",
        "status": status,
        "source_reports": source_reports,
        "summary": {
            "approved_source_count": len(source_reports),
            "roots_present": sum(item["root_exists"] for item in source_reports.values()),
            "record_count": sum(item["record_count"] for item in source_reports.values()),
            "causally_adapted_count": sum(item["causally_adapted_count"] for item in source_reports.values()),
            "mapped_causal_record_count": usable_mapped_records,
        },
    }


def persist_capture_coverage_report(
    report: Mapping[str, Any],
    *,
    analytics_root: Path = Path("research/data/analytics/research"),
    created_at: datetime | None = None,
) -> Path:
    """Persist a timestamped, explicit coverage/blocker artifact."""
    created = (created_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    path = analytics_root / f"causal_capture_coverage_{created:%Y%m%dT%H%M%SZ}.json"
    write_atomic_json(path, {"created_at": created.isoformat().replace("+00:00", "Z"), **dict(report)})
    return path


def build_horizon_snapshots(
    events: Iterable[FeatureEvent],
    *,
    decision_times: Mapping[str, datetime | str],
    horizon_ttls: Mapping[str, timedelta] = DEFAULT_HORIZON_TTLS,
    event_ttl: timedelta | None = None,
    instrument_id: str | None = None,
) -> dict[str, FeatureSnapshot]:
    """Build one causal snapshot for each supplied horizon decision time."""
    unknown = set(decision_times) - set(horizon_ttls)
    if unknown:
        raise ValueError(f"no TTL configured for horizons: {', '.join(sorted(unknown))}")
    immutable_events = tuple(events)
    return {
        horizon: build_feature_snapshot(
            immutable_events,
            decision_time=decision,
            horizon=horizon,
            snapshot_ttl=horizon_ttls[horizon],
            event_ttl=event_ttl,
            instrument_id=instrument_id,
        )
        for horizon, decision in sorted(decision_times.items())
    }


def persist_horizon_snapshots(
    snapshots: Mapping[str, FeatureSnapshot],
    *,
    source_counts: Mapping[str, int],
    analytics_root: Path = Path("research/data/analytics/research"),
    lake: DataLakeWriter | None = None,
    created_at: datetime | None = None,
) -> tuple[Path, LakeWriteResult]:
    """Write analytics JSON and a cataloged immutable lake snapshot."""
    created = (created_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    payload = {
        "created_at": created.isoformat().replace("+00:00", "Z"),
        "source_counts": dict(sorted(source_counts.items())),
        "snapshots": {name: snapshot.to_dict() for name, snapshot in sorted(snapshots.items())},
    }
    batch_hash = hashlib.sha256(
        json.dumps(payload["snapshots"], sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:16]
    analytics_path = analytics_root / f"causal_feature_snapshots_{created:%Y%m%dT%H%M%SZ}_{batch_hash}.json"
    write_atomic_json(analytics_path, payload)
    lake_write = (lake or DataLakeWriter()).write_json(
        "features/causal_event_snapshots", payload, name=f"snapshots_{batch_hash}"
    )
    return analytics_path, lake_write


def run_causal_snapshot_pipeline(
    *,
    decision_times: Mapping[str, datetime | str],
    sources: Mapping[str, Path] = APPROVED_EVENT_DATASETS,
    loader=load_latest_lake_records,
    analytics_root: Path = Path("research/data/analytics/research"),
    lake: DataLakeWriter | None = None,
    event_ttl: timedelta | None = None,
    instrument_id: str | None = None,
) -> tuple[dict[str, FeatureSnapshot], Path, LakeWriteResult, dict[str, int]]:
    """Read approved captured rows, build requested horizons, persist review artifacts."""
    events, source_counts = load_approved_events(sources=sources, loader=loader)
    snapshots = build_horizon_snapshots(
        events,
        decision_times=decision_times,
        event_ttl=event_ttl,
        instrument_id=instrument_id,
    )
    analytics_path, lake_write = persist_horizon_snapshots(
        snapshots,
        source_counts=source_counts,
        analytics_root=analytics_root,
        lake=lake,
    )
    return snapshots, analytics_path, lake_write, source_counts
