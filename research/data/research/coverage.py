from __future__ import annotations

import json
import sqlite3
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from data.research.source_registry import REQUIRED_DATASETS, DataRequirement, registry_as_dict, write_registry


IST = ZoneInfo("Asia/Kolkata")


def _read_watermarks(catalog_db: str | Path = "research/data/lake/catalog/catalog.sqlite") -> dict[str, dict[str, Any]]:
    path = Path(catalog_db)
    if not path.exists():
        return {}
    with sqlite3.connect(path) as conn:
        rows = conn.execute(
            "SELECT dataset,last_path,last_rows,updated_ns FROM dataset_watermarks"
        ).fetchall()
    return {
        str(row[0]): {
            "dataset": row[0],
            "path": row[1],
            "rows": int(row[2]),
            "updated_ns": int(row[3]),
        }
        for row in rows
    }


def _dataset_has_any_prefix(watermarks: dict[str, dict[str, Any]], prefix: str) -> dict[str, Any] | None:
    if prefix in watermarks:
        return watermarks[prefix]
    matches = [item for name, item in watermarks.items() if name.startswith(prefix.rstrip("/") + "/")]
    if not matches:
        return None
    matches.sort(key=lambda item: item.get("updated_ns", 0), reverse=True)
    return matches[0]


def _status_for(requirement: DataRequirement, watermarks: dict[str, dict[str, Any]]) -> dict[str, Any]:
    watermark = _dataset_has_any_prefix(watermarks, requirement.lake_dataset)
    mode = requirement.collection_mode
    if watermark and int(watermark.get("rows", 0)) > 0:
        status = "COLLECTING"
    elif mode == "derived":
        deps = [
            _dataset_has_any_prefix(watermarks, dep_req.lake_dataset)
            for dep_req in REQUIRED_DATASETS
            if dep_req.dataset in set(requirement.derived_from)
        ]
        status = "DERIVABLE" if deps and all(dep and int(dep.get("rows", 0)) > 0 for dep in deps) else "WAITING_FOR_INPUT"
    elif mode in {"licensed_or_news", "restricted_api", "public_csv_or_manual", "public_pdf", "public_pdf_and_derived", "filings_or_transcripts"}:
        status = "NEEDS_ADAPTER_OR_LICENSE"
    else:
        status = "MISSING"
    return {
        "dataset": requirement.dataset,
        "category": requirement.category,
        "description": requirement.description,
        "source": requirement.source,
        "frequency": requirement.frequency,
        "required_depth_years": requirement.required_depth_years,
        "lake_dataset": requirement.lake_dataset,
        "collection_mode": requirement.collection_mode,
        "status": status,
        "rows": int(watermark.get("rows", 0)) if watermark else 0,
        "path": watermark.get("path", "") if watermark else "",
        "updated_ns": int(watermark.get("updated_ns", 0)) if watermark else 0,
        "source_url": requirement.source_url,
        "derived_from": list(requirement.derived_from),
        "notes": requirement.notes,
    }


def build_coverage_report(
    *,
    catalog_db: str | Path = "research/data/lake/catalog/catalog.sqlite",
    out_path: str | Path | None = None,
    signal_path: str | Path | None = None,
    registry_path: str | Path | None = None,
) -> dict[str, Any]:
    watermarks = _read_watermarks(catalog_db)
    rows = [_status_for(item, watermarks) for item in REQUIRED_DATASETS]
    status_counts = Counter(row["status"] for row in rows)
    category_counts = Counter(row["category"] for row in rows)
    category_status: dict[str, Counter[str]] = {}
    for row in rows:
        category_status.setdefault(row["category"], Counter())[row["status"]] += 1
    report = {
        "ts_ns": time.time_ns(),
        "ts_ist": datetime.now(IST).isoformat(),
        "dataset_count": len(rows),
        "status_counts": dict(status_counts),
        "category_counts": dict(category_counts),
        "category_status": {k: dict(v) for k, v in sorted(category_status.items())},
        "datasets": rows,
        "registry": registry_as_dict(),
        "registry_path": str(write_registry(registry_path) if registry_path else write_registry()),
    }
    path = Path(out_path) if out_path else Path("research/data/analytics/research/data_coverage_latest.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    signal = Path(signal_path) if signal_path else Path("intelligence/agents/signals/research_data_coverage.json")
    signal.parent.mkdir(parents=True, exist_ok=True)
    tmp_signal = signal.with_suffix(signal.suffix + ".tmp")
    tmp_signal.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp_signal.replace(signal)
    return report


def main() -> int:
    report = build_coverage_report()
    print(
        json.dumps(
            {
                "dataset_count": report["dataset_count"],
                "status_counts": report["status_counts"],
                "category_status": report["category_status"],
                "path": "research/data/analytics/research/data_coverage_latest.json",
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

