from __future__ import annotations

import argparse
import json
import math
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from data.research.backfill import write_atomic_json


IST = ZoneInfo("Asia/Kolkata")

RESEARCH_CLEAN = "RESEARCH_CLEAN"
PARTIAL = "PARTIAL"
OPS_ONLY = "OPS_ONLY"
REJECTED = "REJECTED"

DEFAULT_TICK_ROOTS = (
    Path("research/data/market_data/full_universe_live_ticks"),
    Path("research/data/market_data/live_ticks"),
)
DEFAULT_ANALYTICS_ROOT = Path("research/data/analytics/research")
DEFAULT_SIGNAL_PATH = Path("intelligence/agents/signals/research_data_quality.json")


@dataclass
class InstrumentStats:
    ticks: int = 0
    snapshots: int = 0
    stale_ticks: int = 0
    first_capture_ns: int | None = None
    last_capture_ns: int | None = None
    last_ts_ns: int | None = None
    max_gap_ns: int = 0

    def add(self, row: dict[str, Any], capture_ns: int, ts_ns: int, is_snapshot: bool) -> None:
        self.ticks += 1
        if is_snapshot:
            self.snapshots += 1
        if self.last_capture_ns is not None and capture_ns >= self.last_capture_ns:
            self.max_gap_ns = max(self.max_gap_ns, capture_ns - self.last_capture_ns)
        self.first_capture_ns = capture_ns if self.first_capture_ns is None else min(self.first_capture_ns, capture_ns)
        self.last_capture_ns = capture_ns if self.last_capture_ns is None else max(self.last_capture_ns, capture_ns)
        if self.last_ts_ns is not None and ts_ns and ts_ns <= self.last_ts_ns:
            self.stale_ticks += 1
        if ts_ns:
            self.last_ts_ns = ts_ns

    def active_seconds(self) -> float:
        if self.first_capture_ns is None or self.last_capture_ns is None:
            return 0.0
        return max(0.0, (self.last_capture_ns - self.first_capture_ns) / 1_000_000_000.0)


@dataclass
class AuditState:
    date_key: str
    max_lines: int = 0
    tick_files: int = 0
    meta_files: int = 0
    lines_read: int = 0
    parse_errors: int = 0
    malformed_rows: int = 0
    first_capture_ns: int | None = None
    last_capture_ns: int | None = None
    max_file_gap_ns: int = 0
    event_counts: Counter[str] = field(default_factory=Counter)
    roots: Counter[str] = field(default_factory=Counter)
    instruments: dict[str, InstrumentStats] = field(default_factory=dict)
    sampled: bool = False

    def add_row(self, row: dict[str, Any], path: Path) -> None:
        symbol = str(row.get("symbol") or row.get("instrument_key") or "").strip()
        typ = str(row.get("type") or "snapshot").strip() or "snapshot"
        self.event_counts[typ] += 1
        capture_ns = int(_safe_float(row.get("capture_ns") or row.get("ts_ns") or time.time_ns()))
        ts_ns = int(_safe_float(row.get("ts_ns") or 0))
        self.first_capture_ns = capture_ns if self.first_capture_ns is None else min(self.first_capture_ns, capture_ns)
        self.last_capture_ns = capture_ns if self.last_capture_ns is None else max(self.last_capture_ns, capture_ns)
        if not symbol:
            self.malformed_rows += 1
            return
        inst = self.instruments.setdefault(symbol, InstrumentStats())
        is_snapshot = typ not in {"heartbeat", "disconnect", "recorder_meta"}
        inst.add(row, capture_ns, ts_ns, is_snapshot)

    def active_seconds(self) -> float:
        if self.first_capture_ns is None or self.last_capture_ns is None:
            return 0.0
        return max(0.0, (self.last_capture_ns - self.first_capture_ns) / 1_000_000_000.0)


def compact_date(value: str) -> str:
    cleaned = str(value).strip()
    if len(cleaned) == 10 and cleaned[4] == "-" and cleaned[7] == "-":
        return cleaned.replace("-", "")
    return cleaned


def iso_date(date_key: str) -> str:
    key = compact_date(date_key)
    if len(key) == 8:
        return f"{key[:4]}-{key[4:6]}-{key[6:8]}"
    return key


def iter_tick_files(date_key: str, roots: Iterable[Path] = DEFAULT_TICK_ROOTS) -> list[Path]:
    key = compact_date(date_key)
    files: set[Path] = set()
    for root in roots:
        if not root.exists():
            continue
        day_root = root / key
        direct = day_root / "ticks.jsonl"
        if direct.exists():
            files.add(direct)
        files.update(path for path in root.glob(f"**/{key}/ticks.jsonl") if path.is_file())
    return sorted(files)


def iter_meta_files(date_key: str, roots: Iterable[Path] = DEFAULT_TICK_ROOTS) -> list[Path]:
    key = compact_date(date_key)
    files: set[Path] = set()
    for root in roots:
        if not root.exists():
            continue
        direct = root / key / "recorder_meta.jsonl"
        if direct.exists():
            files.add(direct)
        files.update(path for path in root.glob(f"**/{key}/recorder_meta.jsonl") if path.is_file())
    return sorted(files)


def audit_session_data(
    date_key: str,
    *,
    roots: Iterable[Path] = DEFAULT_TICK_ROOTS,
    expected_session_seconds: int = 22_500,
    expected_min_instruments: int = 500,
    max_lines: int = 0,
) -> dict[str, Any]:
    key = compact_date(date_key)
    state = AuditState(date_key=key, max_lines=max_lines)
    tick_files = iter_tick_files(key, roots)
    meta_files = iter_meta_files(key, roots)
    state.tick_files = len(tick_files)
    state.meta_files = len(meta_files)

    for path in tick_files:
        state.roots[_source_bucket(path)] += 1
        previous_capture_ns: int | None = None
        with path.open(encoding="utf-8", errors="ignore") as handle:
            for line in handle:
                if max_lines and state.lines_read >= max_lines:
                    state.sampled = True
                    break
                if not line.strip():
                    continue
                state.lines_read += 1
                try:
                    row = json.loads(line)
                except Exception:
                    state.parse_errors += 1
                    continue
                if not isinstance(row, dict):
                    state.malformed_rows += 1
                    continue
                capture_ns = int(_safe_float(row.get("capture_ns") or row.get("ts_ns") or time.time_ns()))
                if previous_capture_ns is not None and capture_ns >= previous_capture_ns:
                    state.max_file_gap_ns = max(state.max_file_gap_ns, capture_ns - previous_capture_ns)
                previous_capture_ns = capture_ns
                state.add_row(row, path)
        if state.sampled:
            break

    metrics = summarize_state(
        state,
        expected_session_seconds=expected_session_seconds,
        expected_min_instruments=expected_min_instruments,
    )
    quality = classify_quality(metrics)
    payload = {
        "date": iso_date(key),
        "date_key": key,
        "generated_at": datetime.now(IST).isoformat(),
        "classification": quality["classification"],
        "alpha_allowed": quality["classification"] == RESEARCH_CLEAN,
        "reason": quality["reason"],
        "recommended_use": recommended_use(quality["classification"]),
        "metrics": metrics,
        "thresholds": {
            "expected_session_seconds": expected_session_seconds,
            "expected_min_instruments": expected_min_instruments,
            "clean_min_coverage_ratio": 0.90,
            "clean_max_parse_error_rate": 0.001,
            "clean_max_stale_rate": 0.02,
            "clean_max_global_gap_seconds": 120.0,
            "clean_disconnect_events": 0,
        },
        "notes": quality["notes"],
    }
    return payload


def summarize_state(state: AuditState, *, expected_session_seconds: int, expected_min_instruments: int) -> dict[str, Any]:
    active_seconds = state.active_seconds()
    instrument_rows = [
        {
            "instrument_key": symbol,
            "ticks": stats.ticks,
            "snapshots": stats.snapshots,
            "active_seconds": round(stats.active_seconds(), 3),
            "max_gap_seconds": round(stats.max_gap_ns / 1_000_000_000.0, 3),
            "stale_ticks": stats.stale_ticks,
        }
        for symbol, stats in state.instruments.items()
    ]
    instrument_rows.sort(key=lambda row: (-int(row["ticks"]), row["instrument_key"]))
    active_instruments = [row for row in instrument_rows if int(row["snapshots"]) > 0]
    stale_ticks = sum(stats.stale_ticks for stats in state.instruments.values())
    snapshot_events = sum(count for event, count in state.event_counts.items() if event not in {"heartbeat", "disconnect", "recorder_meta"})
    parse_error_rate = state.parse_errors / max(1, state.lines_read)
    stale_rate = stale_ticks / max(1, state.lines_read)
    file_count_ratio = state.tick_files / max(1, expected_min_instruments)
    return {
        "expected_session_seconds": expected_session_seconds,
        "expected_min_instruments": expected_min_instruments,
        "tick_files": state.tick_files,
        "meta_files": state.meta_files,
        "lines_read": state.lines_read,
        "sampled": state.sampled,
        "parse_errors": state.parse_errors,
        "parse_error_rate": round(parse_error_rate, 8),
        "malformed_rows": state.malformed_rows,
        "event_counts": dict(sorted(state.event_counts.items())),
        "snapshot_events": snapshot_events,
        "heartbeat_events": int(state.event_counts.get("heartbeat", 0)),
        "disconnect_events": int(state.event_counts.get("disconnect", 0)),
        "unique_instruments": len(state.instruments),
        "active_instruments": len(active_instruments),
        "active_seconds": round(active_seconds, 3),
        "coverage_ratio": round(active_seconds / max(1, expected_session_seconds), 6),
        "max_global_gap_seconds": round(state.max_file_gap_ns / 1_000_000_000.0, 3),
        "stale_ticks": stale_ticks,
        "stale_rate": round(stale_rate, 8),
        "source_buckets": dict(sorted(state.roots.items())),
        "source_bucket_count": len(state.roots),
        "file_count_ratio_vs_expected_instruments": round(file_count_ratio, 6),
        "top_instruments": instrument_rows[:25],
    }


def classify_quality(metrics: dict[str, Any]) -> dict[str, Any]:
    notes: list[str] = []
    lines = int(metrics.get("lines_read", 0) or 0)
    snapshots = int(metrics.get("snapshot_events", 0) or 0)
    unique_instruments = int(metrics.get("unique_instruments", 0) or 0)
    disconnects = int(metrics.get("disconnect_events", 0) or 0)
    coverage_ratio = float(metrics.get("coverage_ratio", 0.0) or 0.0)
    parse_error_rate = float(metrics.get("parse_error_rate", 0.0) or 0.0)
    stale_rate = float(metrics.get("stale_rate", 0.0) or 0.0)
    max_gap = float(metrics.get("max_global_gap_seconds", 0.0) or 0.0)
    source_bucket_count = int(metrics.get("source_bucket_count", 0) or 0)
    expected_min_instruments = int(metrics.get("expected_min_instruments", 500) or 500)

    if lines == 0 or snapshots == 0:
        return {
            "classification": REJECTED,
            "reason": "No usable snapshot ticks were found for this session.",
            "notes": ["No tick data available for alpha research."],
        }

    if coverage_ratio < 0.05:
        return {
            "classification": REJECTED,
            "reason": "Recorded span is too short to represent a trading session.",
            "notes": [f"coverage_ratio={coverage_ratio:.3f}"],
        }

    if parse_error_rate > 0.10:
        return {
            "classification": REJECTED,
            "reason": "Malformed tick data rate is too high.",
            "notes": [f"parse_error_rate={parse_error_rate:.4f}"],
        }

    if coverage_ratio >= 0.90 and disconnects == 0 and parse_error_rate <= 0.001 and stale_rate <= 0.02 and max_gap <= 120.0:
        if unique_instruments >= expected_min_instruments:
            return {
                "classification": RESEARCH_CLEAN,
                "reason": "Full-session data passed alpha-research quality thresholds.",
                "notes": [],
            }
        notes.append(f"unique_instruments={unique_instruments} below research minimum {expected_min_instruments}")

    if disconnects:
        notes.append(f"disconnect_events={disconnects}")
    if coverage_ratio < 0.90:
        notes.append(f"coverage_ratio={coverage_ratio:.3f} below clean threshold")
    if max_gap > 120.0:
        notes.append(f"max_global_gap_seconds={max_gap:.3f} above clean threshold")
    if parse_error_rate > 0.001:
        notes.append(f"parse_error_rate={parse_error_rate:.5f} above clean threshold")
    if stale_rate > 0.02:
        notes.append(f"stale_rate={stale_rate:.5f} above clean threshold")
    if source_bucket_count > 1:
        notes.append(f"multiple_source_buckets={source_bucket_count}")

    if coverage_ratio >= 0.25 and snapshots >= 1_000 and unique_instruments >= 25:
        return {
            "classification": PARTIAL,
            "reason": "Session has useful diagnostics/features but fails clean alpha thresholds.",
            "notes": notes,
        }

    return {
        "classification": OPS_ONLY,
        "reason": "Data is useful for recorder/feed operations only, not alpha research.",
        "notes": notes or ["Insufficient continuous coverage or instrument breadth."],
    }


def recommended_use(classification: str) -> list[str]:
    if classification == RESEARCH_CLEAN:
        return ["alpha_feature_store", "candidate_generation", "backtest_input", "paper_universe_ranking"]
    if classification == PARTIAL:
        return ["diagnostics", "feature_generation_test", "liquidity_ranking_preview"]
    if classification == OPS_ONLY:
        return ["recorder_validation", "feed_stability_debug", "monitoring_validation"]
    return ["ignore_for_research"]


def write_quality_report(
    payload: dict[str, Any],
    *,
    analytics_root: Path = DEFAULT_ANALYTICS_ROOT,
    signal_path: Path = DEFAULT_SIGNAL_PATH,
    promote: bool = True,
) -> dict[str, str]:
    # `latest` and the signal are read by paper_universe_tuner and the ranker's
    # fallback list, so only a promoted run may write them (MFT-012).
    date_key = str(payload["date_key"])
    report_path = analytics_root / f"data_quality_{date_key}.json"
    write_atomic_json(report_path, payload)
    if not promote:
        return {"report": str(report_path)}
    latest_path = analytics_root / "data_quality_latest.json"
    write_atomic_json(latest_path, payload)
    write_atomic_json(signal_path, payload)
    return {"report": str(report_path), "latest": str(latest_path), "signal": str(signal_path)}


def load_quality_report(date_or_asof: str, *, analytics_root: Path = DEFAULT_ANALYTICS_ROOT) -> dict[str, Any] | None:
    key = compact_date(date_or_asof)
    path = analytics_root / f"data_quality_{key}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return payload if isinstance(payload, dict) else None


def quality_allows_alpha(report: dict[str, Any] | None) -> bool:
    return bool(report and report.get("classification") == RESEARCH_CLEAN and report.get("alpha_allowed") is True)


def quality_gate_summary(report: dict[str, Any] | None) -> dict[str, Any]:
    if not report:
        return {
            "classification": REJECTED,
            "alpha_allowed": False,
            "reason": "No data-quality report found for the feature-store date.",
            "notes": ["Run .venv/bin/python -m data.research.data_quality_gate --date YYYYMMDD --promote-signal before candidate generation."],
        }
    return {
        "classification": report.get("classification", REJECTED),
        "alpha_allowed": bool(report.get("alpha_allowed")),
        "reason": report.get("reason", ""),
        "notes": report.get("notes", []),
        "metrics": {
            key: report.get("metrics", {}).get(key)
            for key in ("lines_read", "unique_instruments", "coverage_ratio", "disconnect_events", "max_global_gap_seconds")
        },
    }


def _source_bucket(path: Path) -> str:
    parts = path.parts
    for marker in ("full_universe_live_ticks", "live_ticks"):
        if marker in parts:
            idx = parts.index(marker)
            return "/".join(parts[idx : min(len(parts), idx + 3)])
    return str(path.parent)


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
        return out if math.isfinite(out) else default
    except Exception:
        return default


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit market-data session quality before alpha research.")
    parser.add_argument("--date", default=datetime.now(IST).strftime("%Y%m%d"))
    parser.add_argument("--tick-root", action="append", type=Path, dest="tick_roots")
    parser.add_argument("--expected-session-seconds", type=int, default=22_500)
    parser.add_argument("--expected-min-instruments", type=int, default=500)
    parser.add_argument("--max-lines", type=int, default=0)
    parser.add_argument("--test", action="store_true")
    parser.add_argument(
        "--promote-signal",
        action="store_true",
        help="Also overwrite data_quality_latest.json and the governing research_data_quality.json. "
        "Without it only data_quality_<date>.json is written.",
    )
    args = parser.parse_args(argv)
    roots = tuple(args.tick_roots) if args.tick_roots else DEFAULT_TICK_ROOTS
    max_lines = args.max_lines
    if args.test and max_lines == 0:
        max_lines = 20_000
    payload = audit_session_data(
        args.date,
        roots=roots,
        expected_session_seconds=max(1, args.expected_session_seconds),
        expected_min_instruments=max(1, args.expected_min_instruments),
        max_lines=max(0, max_lines),
    )
    paths = write_quality_report(
        payload,
        analytics_root=DEFAULT_ANALYTICS_ROOT,
        signal_path=DEFAULT_SIGNAL_PATH,
        promote=args.promote_signal,
    )
    print(
        json.dumps(
            {
                "status": "OK",
                "date": payload["date_key"],
                "classification": payload["classification"],
                "alpha_allowed": payload["alpha_allowed"],
                "reason": payload["reason"],
                "paths": paths,
            },
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
