"""Archive the evidence produced by one paper session (MFT-083)."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[3]
PACK_ROOT = REPO_ROOT / "runtime" / "evidence_packs"
SECRET_LINE = re.compile(rb"(?i)authorization|bearer|access[_-]?token|api[_-]?key|password|secret")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _record_file(name: str, source: Path | None, pack: Path, start: float, end: float, *, log: bool = False,
                 freshness: bool = True, scope_jsonl: bool = False) -> dict:
    record = {"source": str(source) if source else None, "status": "missing", "path": None, "sha256": None}
    if source is None or not source.is_file() or source.is_symlink():
        return record
    if freshness and not start <= source.stat().st_mtime <= datetime.now(timezone.utc).timestamp() + 5:
        record["status"] = "outside_session_window"
        return record
    data = source.read_bytes()
    if scope_jsonl:
        selected = []
        for line in data.splitlines(keepends=True):
            try:
                stamp = int(json.loads(line)["ts_wall_ns"])
            except (ValueError, KeyError, TypeError):
                continue
            if int(start * 1_000_000_000) <= stamp <= int(end * 1_000_000_000):
                selected.append(line)
        data = b"".join(selected)
    if not data:
        record["status"] = "no_session_rows" if scope_jsonl else "empty"
        return record
    if log:
        data = b"".join(b"[REDACTED]\n" if SECRET_LINE.search(line) else line for line in data.splitlines(keepends=True))
    dest = pack / ("logs" if log else "artifacts") / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    record.update(status="present", path=str(dest.relative_to(pack)), sha256=_digest(data), bytes=len(data))
    return record


def _check_clock(record: dict, source: Path | None, start: float, end: float) -> None:
    if record["status"] != "present" or source is None:
        return
    try:
        clock = json.loads(source.read_text(encoding="utf-8"))
        captured_at = datetime.fromisoformat(clock["captured_at_utc"].replace("Z", "+00:00"))
        if captured_at.tzinfo is None:
            raise ValueError("clock capture lacks timezone")
        captured = captured_at.timestamp()
        offset = clock["offset_ms"]
        if clock["status"] != "measured" or type(offset) not in (int, float) or not math.isfinite(offset):
            record["status"] = "unmeasured"
        elif not start <= captured < end + 1:
            record["status"] = "outside_session_window"
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        record["status"] = "invalid"


def build_evidence(source: Path | None, pack: Path, start: float, end: float) -> dict:
    """Archive the session-start output of get_build_provenance()."""
    record = _record_file("build_provenance.json", source, pack, start, end)
    if record["status"] != "present":
        return record
    try:
        data = json.loads((pack / record["path"]).read_text(encoding="utf-8"))
        if (not isinstance(data["git_sha"], str) or not data["git_sha"]
                or not isinstance(data["git_describe"], str) or not data["git_describe"]
                or type(data["dirty"]) is not bool
                or not isinstance(data["cmake_project_version"], str)):
            raise ValueError("incomplete build provenance")
    except (KeyError, TypeError, ValueError):
        record["status"] = "invalid"
        return record
    record.update({key: data[key] for key in ("git_sha", "git_describe", "dirty", "cmake_project_version")})
    return record


def write_pack(
    *, session_id: str, start: float, end: float, sources: dict[str, Path | None],
    logs: list[Path], pack_root: Path = PACK_ROOT, build_provenance: Path | None = None,
    scope_jsonl_logs: bool = False,
) -> tuple[Path, dict]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", session_id) or session_id in {".", ".."}:
        raise ValueError("session_id must be a simple filename")
    if start <= 0 or end < start:
        raise ValueError("invalid session window")
    pack = pack_root / session_id
    if pack.exists():
        try:
            existing = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise FileExistsError(f"existing evidence pack is unreadable: {pack}") from None
        expected_start = datetime.fromtimestamp(start, timezone.utc).isoformat()
        if existing.get("session_id") != session_id or existing.get("session_started_at_utc") != expected_start:
            raise FileExistsError(f"existing evidence pack belongs to another session: {pack}")
        return pack, existing
    pack.mkdir(parents=True, exist_ok=False)
    evidence = {}
    for name in ("session_manifest", "metrics", "data_quality", "reconciliation", "clock_sync"):
        path = sources.get(name)
        evidence[name] = _record_file(name + path.suffix if path else name, path, pack, start, end,
                                      freshness=name != "session_manifest")
    _check_clock(evidence["clock_sync"], sources.get("clock_sync"), start, end)
    evidence["logs"] = [_record_file(f"{i}_{path.name}", path, pack, start, end, log=True,
                                     scope_jsonl=scope_jsonl_logs)
                        for i, path in enumerate(logs)]
    if not evidence["logs"]:
        evidence["logs"] = [{"source": None, "status": "missing", "path": None, "sha256": None}]
    evidence["build_provenance"] = build_evidence(build_provenance, pack, start, end)
    session_manifest = sources.get("session_manifest")
    if session_manifest and evidence["build_provenance"]["status"] == "present":
        try:
            expected_sha = json.loads(session_manifest.read_text(encoding="utf-8")).get("engine_commit")
        except (OSError, ValueError, AttributeError):
            expected_sha = None
        if expected_sha and expected_sha != evidence["build_provenance"]["git_sha"]:
            evidence["build_provenance"]["status"] = "engine_commit_mismatch"
    complete = all(item["status"] == "present" for name, item in evidence.items() if name != "logs")
    complete &= all(item["status"] == "present" for item in evidence["logs"])
    manifest = {
        "session_id": session_id,
        "session_started_at_utc": datetime.fromtimestamp(start, timezone.utc).isoformat(),
        "session_ended_at_utc": datetime.fromtimestamp(end, timezone.utc).isoformat(),
        "archived_at_utc": datetime.now(timezone.utc).isoformat(),
        "complete": bool(complete),
        "evidence": evidence,
    }
    (pack / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return pack, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-id")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--session-start", type=float, required=True)
    parser.add_argument("--session-end", type=float, required=True)
    parser.add_argument("--session-manifest", type=Path)
    parser.add_argument("--metrics", type=Path)
    parser.add_argument("--dq", type=Path)
    parser.add_argument("--reconciliation", type=Path)
    parser.add_argument("--clock", type=Path)
    parser.add_argument("--build-provenance", type=Path)
    parser.add_argument("--log", action="append", type=Path, default=[])
    parser.add_argument("--scope-jsonl-logs", action="store_true")
    args = parser.parse_args()
    if not args.session_id and not args.run_dir:
        parser.error("--session-id or --run-dir is required")
    session_id = args.session_id or args.run_dir.name
    run_dir = args.run_dir
    sources = {
        "session_manifest": args.session_manifest or (run_dir / "session_context.txt" if run_dir else None),
        "metrics": args.metrics or (run_dir / "metrics.csv" if run_dir else None),
        "data_quality": args.dq,
        "reconciliation": args.reconciliation,
        "clock_sync": args.clock or (run_dir / "clock_sync.json" if run_dir else None),
    }
    logs = args.log or ([run_dir / "logs" / "trades.log", run_dir / "engine.out"] if run_dir else [])
    try:
        pack, manifest = write_pack(session_id=session_id, start=args.session_start, end=args.session_end,
                                    sources=sources, logs=logs, build_provenance=args.build_provenance,
                                    scope_jsonl_logs=args.scope_jsonl_logs)
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))
    print(json.dumps({"path": str(pack / "manifest.json"), "complete": manifest["complete"]}))
    return 0 if manifest["complete"] else 12


if __name__ == "__main__":
    raise SystemExit(main())
