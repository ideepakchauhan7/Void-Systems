"""Fail-closed loader for versioned exchange instrument lifecycle evidence.

This module does not infer listings, delistings, or suspensions from prices.
An authoritative manifest and its archived source file are required before
lifecycle intervals can alter expected-session coverage.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


SCHEMA_VERSION = "void-instrument-lifecycle-v1"
_DATE = re.compile(r"^\d{8}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class LifecycleEvidenceError(ValueError):
    """Lifecycle source, mapping, or interval evidence is invalid."""


def _date(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        raise LifecycleEvidenceError(f"{name} must be YYYYMMDD")
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError as exc:
        raise LifecycleEvidenceError(f"{name} is not a calendar date") from exc
    return value


def _timestamp(value: Any, name: str) -> datetime:
    if not isinstance(value, str):
        raise LifecycleEvidenceError(f"{name} must be timezone-aware ISO-8601")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise LifecycleEvidenceError(f"{name} must be timezone-aware ISO-8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise LifecycleEvidenceError(f"{name} must include a timezone")
    return parsed.astimezone(timezone.utc)


def _nonempty(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LifecycleEvidenceError(f"{name} is required")
    return value.strip()


def load_lifecycle_manifest(path: str | Path) -> dict[str, Any]:
    """Load and validate a manifest and verify its archived source file hash."""
    path = Path(path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LifecycleEvidenceError("lifecycle manifest is missing or invalid JSON") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        raise LifecycleEvidenceError(f"schema_version must be {SCHEMA_VERSION}")
    source = payload.get("source")
    if not isinstance(source, Mapping):
        raise LifecycleEvidenceError("source metadata is required")
    for key in ("name", "version", "evidence_file"):
        _nonempty(source.get(key), f"source.{key}")
    retrieved = _timestamp(source.get("retrieved_at"), "source.retrieved_at")
    if retrieved > datetime.now(timezone.utc):
        raise LifecycleEvidenceError("source.retrieved_at cannot be in the future")
    source_hash = source.get("sha256")
    if not isinstance(source_hash, str) or not _SHA256.fullmatch(source_hash):
        raise LifecycleEvidenceError("source.sha256 must be a lowercase SHA-256 digest")
    evidence_relative = Path(source["evidence_file"])
    if evidence_relative.is_absolute() or ".." in evidence_relative.parts:
        raise LifecycleEvidenceError("source.evidence_file must stay beside or below the manifest")
    evidence_path = (path.parent / evidence_relative).resolve()
    if not evidence_path.is_relative_to(path.parent.resolve()):
        raise LifecycleEvidenceError("source.evidence_file escapes the manifest directory")
    try:
        evidence_hash = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
    except OSError as exc:
        raise LifecycleEvidenceError("archived source evidence file is missing or unreadable") from exc
    if evidence_hash != source_hash:
        raise LifecycleEvidenceError("archived source evidence SHA-256 mismatch")

    coverage = payload.get("coverage")
    if not isinstance(coverage, Mapping):
        raise LifecycleEvidenceError("coverage metadata is required")
    coverage_start = _date(coverage.get("start_date"), "coverage.start_date")
    coverage_through = _date(coverage.get("through_date"), "coverage.through_date")
    if coverage_start > coverage_through:
        raise LifecycleEvidenceError("coverage start_date is after through_date")
    sessions_by_segment = payload.get("sessions_by_segment")
    if not isinstance(sessions_by_segment, Mapping) or not sessions_by_segment:
        raise LifecycleEvidenceError("sessions_by_segment must provide authoritative session dates")
    clean_sessions: dict[str, list[str]] = {}
    for segment, dates in sessions_by_segment.items():
        segment = _nonempty(segment, "segment")
        if not isinstance(dates, list) or not dates:
            raise LifecycleEvidenceError(f"sessions for {segment} must be a non-empty date list")
        parsed_dates = [_date(value, f"sessions_by_segment.{segment} date") for value in dates]
        if parsed_dates != sorted(set(parsed_dates)):
            raise LifecycleEvidenceError(f"sessions for {segment} must be sorted and unique")
        if any(value < coverage_start or value > coverage_through for value in parsed_dates):
            raise LifecycleEvidenceError(f"session date for {segment} is outside source coverage")
        clean_sessions[segment] = parsed_dates

    universe_keys = payload.get("universe_instrument_keys")
    if not isinstance(universe_keys, list) or not universe_keys:
        raise LifecycleEvidenceError("universe_instrument_keys must be a non-empty reviewed key list")
    clean_universe = [_nonempty(key, "universe instrument key") for key in universe_keys]
    if len(clean_universe) != len(set(clean_universe)):
        raise LifecycleEvidenceError("universe_instrument_keys must be unique")

    instruments = payload.get("instruments")
    if not isinstance(instruments, list):
        raise LifecycleEvidenceError("instruments must be a list")
    seen: set[str] = set()
    for row in instruments:
        if not isinstance(row, Mapping):
            raise LifecycleEvidenceError("each lifecycle row must be an object")
        key = _nonempty(row.get("instrument_key"), "instrument_key")
        if key not in clean_universe:
            raise LifecycleEvidenceError(f"{key} is outside universe_instrument_keys")
        if key in seen:
            raise LifecycleEvidenceError(f"duplicate lifecycle row for {key}")
        seen.add(key)
        segment = _nonempty(row.get("segment"), f"{key}.segment")
        if segment not in clean_sessions:
            raise LifecycleEvidenceError(f"{key} has no verified session calendar for {segment}")
        mapping = row.get("mapping")
        if not isinstance(mapping, Mapping) or mapping.get("status") != "mapped":
            raise LifecycleEvidenceError(f"{key} is missing verified instrument mapping")
        for field in ("source", "version", "record_id"):
            _nonempty(mapping.get(field), f"{key}.mapping.{field}")
        _timestamp(mapping.get("observed_at"), f"{key}.mapping.observed_at")
        active = row.get("active_intervals")
        if not isinstance(active, list) or not active:
            raise LifecycleEvidenceError(f"{key} must have at least one documented active interval")
        prior_end = ""
        for interval in active:
            if not isinstance(interval, Mapping):
                raise LifecycleEvidenceError(f"{key} active intervals must be objects")
            start = _date(interval.get("start_date"), f"{key}.start_date")
            end = _date(interval.get("end_date"), f"{key}.end_date")
            _nonempty(interval.get("source_record_id"), f"{key}.active source_record_id")
            if start > end or start < coverage_start or end > coverage_through:
                raise LifecycleEvidenceError(f"{key} active interval is invalid or outside source coverage")
            if prior_end and start <= prior_end:
                raise LifecycleEvidenceError(f"{key} active intervals overlap or are unsorted")
            prior_end = end
        suspensions = row.get("suspensions", [])
        if not isinstance(suspensions, list):
            raise LifecycleEvidenceError(f"{key}.suspensions must be a list")
        suspension_dates: list[tuple[str, str]] = []
        for suspension in suspensions:
            if not isinstance(suspension, Mapping):
                raise LifecycleEvidenceError(f"{key} suspension intervals must be objects")
            start = _date(suspension.get("start_date"), f"{key}.suspension.start_date")
            end = _date(suspension.get("end_date"), f"{key}.suspension.end_date")
            _nonempty(suspension.get("source_record_id"), f"{key}.suspension source_record_id")
            if start > end or start < coverage_start or end > coverage_through:
                raise LifecycleEvidenceError(f"{key} suspension interval is invalid or outside source coverage")
            if not any(a <= start and end <= b for a, b in ((_date(i["start_date"], "active start"),
                                                             _date(i["end_date"], "active end")) for i in active)):
                raise LifecycleEvidenceError(f"{key} suspension must lie within one active interval")
            suspension_dates.append((start, end))
        suspension_dates.sort()
        if any(current[0] <= previous[1] for previous, current in zip(suspension_dates, suspension_dates[1:])):
            raise LifecycleEvidenceError(f"{key} suspension intervals overlap")

    return payload


def build_expected_sessions(
    manifest: Mapping[str, Any],
    instrument_keys: set[str],
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> tuple[dict[str, set[str]], list[dict[str, str]]]:
    """Return per-instrument expected exchange sessions and fail-closed gaps."""
    lo = _date(start_date, "start_date") if start_date is not None else manifest["coverage"]["start_date"]
    hi = _date(end_date, "end_date") if end_date is not None else manifest["coverage"]["through_date"]
    coverage_lo, coverage_hi = manifest["coverage"]["start_date"], manifest["coverage"]["through_date"]
    issues: list[dict[str, str]] = []
    if lo > hi:
        raise LifecycleEvidenceError("requested date range is reversed")
    if lo < coverage_lo or hi > coverage_hi:
        issues.append({"instrument_key": "*", "reason": "source_coverage_does_not_cover_audit_window"})

    rows = {str(row["instrument_key"]): row for row in manifest["instruments"]}
    expected: dict[str, set[str]] = {}
    for key in sorted(instrument_keys):
        row = rows.get(key)
        if row is None:
            issues.append({"instrument_key": key, "reason": "unknown_lifecycle_or_missing_mapping"})
            expected[key] = set()
            continue
        segment_sessions = manifest["sessions_by_segment"][row["segment"]]
        active_sessions = {
            day for day in segment_sessions if lo <= day <= hi and
            any(interval["start_date"] <= day <= interval["end_date"] for interval in row["active_intervals"])
        }
        for suspension in row.get("suspensions", []):
            active_sessions.difference_update(
                day for day in tuple(active_sessions)
                if suspension["start_date"] <= day <= suspension["end_date"]
            )
        if not active_sessions:
            issues.append({"instrument_key": key, "reason": "no_verified_active_sessions_in_audit_window"})
        expected[key] = active_sessions
    return expected, issues
