from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from data.research.backfill import write_atomic_json


IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class BatchRecordResult:
    batch_path: Path
    batch_index: int
    instrument_count: int
    status: str
    reason: str
    config_path: Path
    recording_root: Path
    ticks_path: Path
    log_path: Path
    returncode: int | None
    runtime_ms: int
    lines: int
    unique_symbols: int


def list_batch_files(batch_root: Path, scope: str) -> list[Path]:
    scope_dir = batch_root / scope
    if not scope_dir.exists():
        return []
    return sorted(scope_dir.glob("batch_*.json"))


def load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def make_batch_config(
    base_config: dict[str, Any],
    batch: dict[str, Any],
    *,
    recording_root: Path,
    duration_sec: int,
    health_port: int,
    observe_only: bool = True,
) -> dict[str, Any]:
    keys = [str(key) for key in batch.get("instrument_keys", []) if str(key)]
    cfg = dict(base_config)
    cfg["mode"] = "paper"
    cfg["paper_trade"] = True
    cfg["use_live_feed"] = True
    cfg["upstox_market_data_mode"] = "full"
    cfg["enable_live_execution"] = False
    cfg["execution_reports_enabled"] = False
    cfg["market_data_recording_enabled"] = True
    cfg["market_data_recording_dir"] = str(recording_root)
    cfg["instrument_keys"] = keys
    cfg["symbol"] = keys[0] if keys else cfg.get("symbol", "")
    cfg["duration_sec"] = duration_sec
    cfg["health_port"] = health_port
    cfg["observe_only"] = observe_only
    if observe_only:
        cfg["active_strategy"] = "observe_only"
    cfg["recording_batch"] = {
        "scope": batch.get("scope", ""),
        "batch_index": batch.get("batch_index"),
        "batch_count": batch.get("batch_count"),
        "instrument_count": len(keys),
        "source_batch_path": str(batch.get("_source_path", "")),
        "updated_ns": time.time_ns(),
    }
    return cfg


def run_batch(
    batch_path: Path,
    *,
    base_config: dict[str, Any],
    build_dir: Path,
    session_dir: Path,
    recording_dir: Path,
    duration_sec: int,
    health_port: int,
    dry_run: bool,
    timeout_padding_sec: int = 45,
) -> BatchRecordResult:
    started = time.time_ns()
    batch = load_json(batch_path)
    batch["_source_path"] = str(batch_path)
    batch_index = int(batch.get("batch_index") or parse_batch_index(batch_path))
    instrument_count = len([key for key in batch.get("instrument_keys", []) if str(key)])
    label = f"batch_{batch_index:04d}"
    config_path = session_dir / "configs" / f"{label}.json"
    log_path = session_dir / "logs" / f"{label}.log"
    root = recording_dir / label
    ticks_path = root / datetime.now(IST).strftime("%Y%m%d") / "ticks.jsonl"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    cfg = make_batch_config(
        base_config,
        batch,
        recording_root=root,
        duration_sec=duration_sec,
        health_port=health_port,
        observe_only=True,
    )
    write_atomic_json(config_path, cfg)
    if not batch.get("instrument_keys"):
        return batch_result(batch_path, batch_index, instrument_count, "BLOCKED", "empty_batch", config_path, root, ticks_path, log_path, None, started)
    binary = build_dir / "trading_firm"
    if dry_run:
        return batch_result(batch_path, batch_index, instrument_count, "DRY_RUN", "not_executed", config_path, root, ticks_path, log_path, None, started)
    if not binary.exists():
        return batch_result(batch_path, batch_index, instrument_count, "BLOCKED", "trading_firm_missing", config_path, root, ticks_path, log_path, None, started)
    command = [
        str(binary),
        "--mode=paper",
        f"--config={config_path}",
        f"--duration-sec={duration_sec}",
        f"--health-port={health_port}",
    ]
    timeout_sec = max(duration_sec + timeout_padding_sec, 30)
    with log_path.open("w", encoding="utf-8") as handle:
        handle.write("command=" + " ".join(command) + "\n")
        handle.flush()
        process: subprocess.Popen[str] | None = None
        try:
            process = subprocess.Popen(
                command,
                stdout=handle,
                stderr=subprocess.STDOUT,
                text=True,
                env=os.environ.copy(),
                start_new_session=True,
            )
            returncode = process.wait(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            handle.write(f"\ntimeout_after={timeout_sec}s action=terminate_process_group\n")
            handle.flush()
            if process is not None:
                terminate_process_tree(process, handle)
            lines, unique = count_tick_file(ticks_path)
            status = "PARTIAL" if lines > 0 else "FAIL"
            reason = "timeout_partial_ticks" if lines > 0 else "timeout"
            return batch_result(
                batch_path,
                batch_index,
                instrument_count,
                status,
                reason,
                config_path,
                root,
                ticks_path,
                log_path,
                process.returncode if process is not None else None,
                started,
                lines,
                unique,
            )
    lines, unique = count_tick_file(ticks_path)
    if returncode != 0:
        reason = f"runner_exit_{returncode}"
        status = "BLOCKED" if lines == 0 else "PARTIAL"
        return batch_result(batch_path, batch_index, instrument_count, status, reason, config_path, root, ticks_path, log_path, returncode, started, lines, unique)
    status = "OK" if lines > 0 else "EMPTY"
    reason = "ticks_recorded" if lines > 0 else "no_ticks_recorded"
    return batch_result(batch_path, batch_index, instrument_count, status, reason, config_path, root, ticks_path, log_path, returncode, started, lines, unique)


def terminate_process_tree(process: subprocess.Popen[str], handle: Any) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except Exception as exc:
        handle.write(f"terminate_error={type(exc).__name__}:{exc}\n")
        handle.flush()
    try:
        process.wait(timeout=5)
        return
    except subprocess.TimeoutExpired:
        handle.write("terminate_wait_timeout action=kill_process_group\n")
        handle.flush()
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except Exception as exc:
        handle.write(f"kill_error={type(exc).__name__}:{exc}\n")
        handle.flush()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        handle.write("kill_wait_timeout=true\n")
        handle.flush()


def batch_result(
    batch_path: Path,
    batch_index: int,
    instrument_count: int,
    status: str,
    reason: str,
    config_path: Path,
    recording_root: Path,
    ticks_path: Path,
    log_path: Path,
    returncode: int | None,
    started_ns: int,
    lines: int = 0,
    unique_symbols: int = 0,
) -> BatchRecordResult:
    return BatchRecordResult(
        batch_path=batch_path,
        batch_index=batch_index,
        instrument_count=instrument_count,
        status=status,
        reason=reason,
        config_path=config_path,
        recording_root=recording_root,
        ticks_path=ticks_path,
        log_path=log_path,
        returncode=returncode,
        runtime_ms=(time.time_ns() - started_ns) // 1_000_000,
        lines=lines,
        unique_symbols=unique_symbols,
    )


def result_to_dict(result: BatchRecordResult) -> dict[str, Any]:
    return {
        "batch_path": str(result.batch_path),
        "batch_index": result.batch_index,
        "instrument_count": result.instrument_count,
        "status": result.status,
        "reason": result.reason,
        "config_path": str(result.config_path),
        "recording_root": str(result.recording_root),
        "ticks_path": str(result.ticks_path),
        "log_path": str(result.log_path),
        "returncode": result.returncode,
        "runtime_ms": result.runtime_ms,
        "lines": result.lines,
        "unique_symbols": result.unique_symbols,
    }


def run_recorder(
    *,
    scope: str,
    batch_root: Path,
    config_path: Path,
    build_dir: Path,
    duration_sec: int,
    max_batches: int | None,
    start_batch: int,
    dry_run: bool,
    resume: bool,
    health_port_base: int,
    stop_on_fail: bool = False,
    signal_path: Path | None = None,
) -> dict[str, Any]:
    files = [path for path in list_batch_files(batch_root, scope) if parse_batch_index(path) >= start_batch]
    if max_batches is not None:
        files = files[: max(0, max_batches)]
    if not files:
        raise FileNotFoundError(f"No batch files found for scope={scope} under {batch_root}")
    base_config = load_json(config_path)
    if not base_config:
        raise FileNotFoundError(f"Could not load base config: {config_path}")
    session_id = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    session_dir = Path("runtime/full_universe_batch_recorder") / session_id
    recording_dir = Path("research/data/market_data/full_universe_live_ticks") / datetime.now(IST).strftime("%Y%m%d") / scope
    manifest_path = session_dir / "manifest.json"
    jsonl_path = session_dir / "manifest.jsonl"
    session_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for offset, path in enumerate(files):
        index = parse_batch_index(path)
        expected_ticks = recording_dir / f"batch_{index:04d}" / datetime.now(IST).strftime("%Y%m%d") / "ticks.jsonl"
        if resume and expected_ticks.exists() and expected_ticks.stat().st_size > 0:
            result = batch_result(path, index, 0, "SKIPPED", "resume_existing_ticks", Path(), expected_ticks.parent.parent, expected_ticks, Path(), None, time.time_ns(), *count_tick_file(expected_ticks))
        else:
            result = run_batch(
                path,
                base_config=base_config,
                build_dir=build_dir,
                session_dir=session_dir,
                recording_dir=recording_dir,
                duration_sec=duration_sec,
                health_port=health_port_base + offset,
                dry_run=dry_run,
            )
        row = result_to_dict(result)
        results.append(row)
        with jsonl_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, separators=(",", ":")) + "\n")
        if stop_on_fail and result.status == "FAIL":
            break
    counts = Counter(row["status"] for row in results)
    manifest = {
        "ts_ns": time.time_ns(),
        "ts_ist": datetime.now(IST).isoformat(),
        "scope": scope,
        "batch_root": str(batch_root),
        "duration_sec": duration_sec,
        "dry_run": dry_run,
        "resume": resume,
        "stop_on_fail": stop_on_fail,
        "summary": {
            "batches_requested": len(files),
            "batches_processed": len(results),
            "status_counts": dict(sorted(counts.items())),
            "total_lines": sum(int(row.get("lines", 0)) for row in results),
            "total_unique_symbol_observations": sum(int(row.get("unique_symbols", 0)) for row in results),
        },
        "results": results,
    }
    write_atomic_json(manifest_path, manifest)
    write_atomic_json(signal_path or Path("intelligence/agents/signals/full_universe_batch_recorder.json"), manifest)
    return {"manifest_path": str(manifest_path), "jsonl_path": str(jsonl_path), **manifest}


def count_tick_file(path: Path) -> tuple[int, int]:
    if not path.exists():
        return 0, 0
    symbols = set()
    lines = 0
    with path.open(encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if not line.strip():
                continue
            lines += 1
            try:
                row = json.loads(line)
            except Exception:
                continue
            symbol = row.get("symbol") or row.get("instrument_key")
            if symbol:
                symbols.add(str(symbol))
    return lines, len(symbols)


def parse_batch_index(path: Path) -> int:
    stem = path.stem
    try:
        return int(stem.rsplit("_", 1)[1])
    except Exception:
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rotate full-market recording batches through paper-mode live feed recording.")
    parser.add_argument("--scope", default="all", choices=["all", "tier_a", "tier_b", "tier_a_b", "retry", "stat_arb_clean"])
    parser.add_argument("--batch-root", type=Path, default=Path("research/data/market_data/recording_batches") / datetime.now(IST).strftime("%Y%m%d"))
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--build-dir", type=Path, default=Path("build"))
    parser.add_argument("--duration-sec", type=int, default=60)
    parser.add_argument("--max-batches", type=int)
    parser.add_argument("--start-batch", type=int, default=1)
    parser.add_argument("--health-port-base", type=int, default=18100)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--stop-on-fail", action="store_true")
    args = parser.parse_args(argv)
    payload = run_recorder(
        scope=args.scope,
        batch_root=args.batch_root,
        config_path=args.config,
        build_dir=args.build_dir,
        duration_sec=max(1, args.duration_sec),
        max_batches=args.max_batches,
        start_batch=max(1, args.start_batch),
        dry_run=args.dry_run,
        resume=not args.no_resume,
        health_port_base=args.health_port_base,
        stop_on_fail=args.stop_on_fail,
    )
    print(
        json.dumps(
            {
                "status": "OK",
                "scope": payload["scope"],
                "dry_run": payload["dry_run"],
                "summary": payload["summary"],
                "manifest_path": payload["manifest_path"],
                "jsonl_path": payload["jsonl_path"],
            },
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
