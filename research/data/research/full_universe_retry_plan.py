from __future__ import annotations

import argparse
import json
import shutil
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class RetryCandidate:
    batch_index: int
    batch_path: Path
    status: str
    reason: str
    lines: int
    unique_symbols: int
    source_manifest: Path


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def read_manifest_rows(root: Path) -> list[tuple[Path, dict[str, Any]]]:
    rows: list[tuple[Path, dict[str, Any]]] = []
    for manifest in sorted(root.glob("*/manifest.jsonl")):
        try:
            lines = manifest.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            continue
        for line in lines:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append((manifest, row))
    return rows


def parse_candidate(manifest: Path, row: dict[str, Any]) -> RetryCandidate | None:
    try:
        batch_index = int(row.get("batch_index") or 0)
    except Exception:
        batch_index = 0
    batch_path = Path(str(row.get("batch_path") or ""))
    if batch_index <= 0 or not batch_path.exists():
        return None
    return RetryCandidate(
        batch_index=batch_index,
        batch_path=batch_path,
        status=str(row.get("status") or "UNKNOWN"),
        reason=str(row.get("reason") or ""),
        lines=int(row.get("lines") or 0),
        unique_symbols=int(row.get("unique_symbols") or 0),
        source_manifest=manifest,
    )


def needs_retry(candidate: RetryCandidate, min_lines: int, min_unique_symbols: int) -> bool:
    status = candidate.status.upper()
    if status in {"FAIL", "PARTIAL", "BLOCKED"}:
        return True
    if status == "SKIPPED" and (candidate.lines < min_lines or candidate.unique_symbols < min_unique_symbols):
        return True
    if status == "OK" and (candidate.lines < min_lines or candidate.unique_symbols < min_unique_symbols):
        return True
    return False


def build_retry_plan(
    *,
    manifest_root: Path,
    batch_root: Path,
    output_root: Path,
    min_lines: int,
    min_unique_symbols: int,
) -> dict[str, Any]:
    grouped: dict[int, list[RetryCandidate]] = defaultdict(list)
    for manifest, row in read_manifest_rows(manifest_root):
        candidate = parse_candidate(manifest, row)
        if candidate is not None:
            grouped[candidate.batch_index].append(candidate)

    selected: list[RetryCandidate] = []
    for batch_index, candidates in sorted(grouped.items()):
        weak = [item for item in candidates if needs_retry(item, min_lines, min_unique_symbols)]
        if not weak:
            continue
        latest = sorted(weak, key=lambda item: item.source_manifest.stat().st_mtime if item.source_manifest.exists() else 0)[-1]
        selected.append(latest)

    retry_dir = output_root / "retry"
    retry_dir.mkdir(parents=True, exist_ok=True)

    retry_entries: list[dict[str, Any]] = []
    for candidate in selected:
        dst = retry_dir / f"batch_{candidate.batch_index:04d}.json"
        payload = read_json(candidate.batch_path)
        payload["scope"] = "retry"
        payload["retry_of_scope"] = payload.get("retry_of_scope") or Path(candidate.batch_path).parent.name
        payload["retry_reason"] = {
            "status": candidate.status,
            "reason": candidate.reason,
            "lines": candidate.lines,
            "unique_symbols": candidate.unique_symbols,
            "source_manifest": str(candidate.source_manifest),
            "min_lines": min_lines,
            "min_unique_symbols": min_unique_symbols,
        }
        dst.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        retry_entries.append(
            {
                "batch_index": candidate.batch_index,
                "retry_batch_path": str(dst),
                "source_batch_path": str(candidate.batch_path),
                "status": candidate.status,
                "reason": candidate.reason,
                "lines": candidate.lines,
                "unique_symbols": candidate.unique_symbols,
                "source_manifest": str(candidate.source_manifest),
            }
        )

    plan_path = output_root / "retry_plan.json"
    run_script = output_root / "run_retry_after_rotation.sh"
    plan = {
        "ts_ns": time.time_ns(),
        "ts_ist": datetime.now(IST).isoformat(),
        "manifest_root": str(manifest_root),
        "batch_root": str(batch_root),
        "retry_scope": "retry",
        "retry_dir": str(retry_dir),
        "min_lines": min_lines,
        "min_unique_symbols": min_unique_symbols,
        "retry_count": len(retry_entries),
        "retry_entries": retry_entries,
        "run_command": (
            "python3 -m data.research.full_universe_batch_recorder "
            f"--scope=retry --batch-root={output_root} --duration-sec=60 --no-resume"
        ),
        "safety": {
            "auto_started": False,
            "does_not_touch_active_recorder": True,
            "intended_use": "Run after active all-scope rotation or during EOD cleanup.",
        },
    }
    plan_path.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    run_script.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "cd \"$(dirname \"$0\")/../../../..\"\n"
        f"python3 -m data.research.full_universe_batch_recorder --scope=retry --batch-root={output_root} --duration-sec=60 --no-resume\n",
        encoding="utf-8",
    )
    run_script.chmod(0o755)

    signal_path = Path("intelligence/agents/signals/full_universe_retry_plan.json")
    signal_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = signal_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    shutil.move(str(tmp), str(signal_path))
    return {**plan, "plan_path": str(plan_path), "signal_path": str(signal_path), "run_script": str(run_script)}


def main(argv: list[str] | None = None) -> int:
    session_date = datetime.now(IST).strftime("%Y%m%d")
    parser = argparse.ArgumentParser(description="Generate a retry scope for weak full-universe recording batches.")
    parser.add_argument("--manifest-root", type=Path, default=Path("runtime/full_universe_batch_recorder"))
    parser.add_argument("--batch-root", type=Path, default=Path("research/data/market_data/recording_batches") / session_date)
    parser.add_argument("--output-root", type=Path, default=Path("research/data/market_data/recording_batches") / session_date)
    parser.add_argument("--min-lines", type=int, default=10)
    parser.add_argument("--min-unique-symbols", type=int, default=2)
    args = parser.parse_args(argv)
    plan = build_retry_plan(
        manifest_root=args.manifest_root,
        batch_root=args.batch_root,
        output_root=args.output_root,
        min_lines=max(1, args.min_lines),
        min_unique_symbols=max(1, args.min_unique_symbols),
    )
    print(json.dumps({"status": "OK", "retry_count": plan["retry_count"], "plan_path": plan["plan_path"], "signal_path": plan["signal_path"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
