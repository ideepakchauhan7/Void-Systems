#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import signal
import shutil
import subprocess
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


IST = ZoneInfo("Asia/Kolkata")
REPO_ROOT = Path(__file__).resolve().parents[4]


def append_log(path: Path, message: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"[{datetime.now(IST).isoformat()}] {message}\n")
        handle.flush()


def update_manifest(path: Path, **updates: object) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    data.update(updates)
    data["updated_ns"] = time.time_ns()
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        publish_signal = path.resolve().is_relative_to((REPO_ROOT / "runtime/stat_arb_paper").resolve())
    except Exception:
        publish_signal = False
    if not publish_signal:
        return
    Path("void-systems/intelligence/agents/signals/stat_arb_paper_session.json").write_text(
        json.dumps(data, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def load_metrics_path(config_path: Path) -> Path | None:
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    raw_path = str(config.get("metrics_path") or "").strip()
    if not raw_path:
        return None
    path = Path(raw_path)
    return path if path.is_absolute() else REPO_ROOT / path


def read_metrics(path: Path) -> dict[str, str]:
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
    except Exception:
        return {}
    out: dict[str, str] = {}
    for row in rows:
        if len(row) < 2 or row[0] == "metric":
            continue
        out[str(row[0])] = str(row[1])
    return out


def as_float(value: object, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def write_metric_aggregate(manifest_path: Path, log_path: Path) -> None:
    run_dir = manifest_path.parent
    runs_path = run_dir / "metrics_runs.jsonl"
    runs: list[dict[str, object]] = []
    if runs_path.exists():
        for line in runs_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                payload = json.loads(line)
            except Exception:
                continue
            if isinstance(payload, dict):
                runs.append(payload)
    additive = {
        "feed_to_signal_us",
        "signal_us",
        "risk_us",
        "oms_us",
        "paper_fill_us",
        "end_to_end_us",
        "messages",
        "orders",
        "fills",
        "cancels",
        "amends",
        "dropped_messages",
        "reconnects",
        "book_gaps",
        "stale_feed_events",
        "malformed_messages",
        "heartbeats",
    }
    totals: dict[str, float] = {}
    worst: dict[str, float] = {}
    weighted_sum: dict[str, float] = {}
    weighted_count: dict[str, float] = {}
    for run in runs:
        metrics = run.get("metrics", {})
        if not isinstance(metrics, dict):
            continue
        for metric, raw_value in metrics.items():
            value = as_float(raw_value)
            if metric in additive or metric.endswith("_count") or metric.startswith("reject_"):
                totals[metric] = totals.get(metric, 0.0) + value
            elif metric.endswith(("_p50_us", "_p95_us", "_p99_us", "_p999_us")):
                worst[metric] = max(worst.get(metric, 0.0), value)
            elif metric.endswith("_avg_us"):
                count_metric = metric.removesuffix("_avg_us") + "_count"
                count = as_float(metrics.get(count_metric))
                weighted_sum[metric] = weighted_sum.get(metric, 0.0) + value * count
                weighted_count[metric] = weighted_count.get(metric, 0.0) + count

    if totals.get("orders", 0.0) > 0:
        totals["fill_rate"] = totals.get("fills", 0.0) / totals["orders"]
        totals["cancel_rate"] = totals.get("cancels", 0.0) / totals["orders"]
    else:
        totals["fill_rate"] = 0.0
        totals["cancel_rate"] = 0.0

    weighted_avg = {
        metric: (weighted_sum[metric] / weighted_count[metric])
        for metric in sorted(weighted_sum)
        if weighted_count.get(metric, 0.0) > 0
    }
    aggregate = {
        "generated_at": datetime.now(IST).isoformat(),
        "ts_ns": time.time_ns(),
        "run_count": len(runs),
        "totals": totals,
        "weighted_latency_avg_us": weighted_avg,
        "worst_latency_percentiles_us": worst,
        "runs": runs,
    }
    json_path = run_dir / "metrics_aggregate.json"
    json_path.write_text(json.dumps(aggregate, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    csv_path = run_dir / "metrics_aggregate.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["metric", "value"])
        writer.writerow(["run_count", len(runs)])
        for namespace, values in (
            ("total", totals),
            ("weighted_avg", weighted_avg),
            ("worst", worst),
        ):
            for metric, value in sorted(values.items()):
                writer.writerow([f"{namespace}_{metric}", value])
    update_manifest(
        manifest_path,
        metrics_aggregate_path=str(json_path),
        metrics_aggregate_csv_path=str(csv_path),
        metrics_run_count=len(runs),
    )
    append_log(log_path, f"metrics_aggregate path={json_path} runs={len(runs)}")


def snapshot_child_metrics(
    *,
    config_path: Path,
    manifest_path: Path,
    log_path: Path,
    child_index: int,
    returncode: int | None,
    elapsed_sec: int,
) -> None:
    metrics_path = load_metrics_path(config_path)
    if metrics_path is None or not metrics_path.exists():
        append_log(log_path, f"metrics_snapshot_missing child_index={child_index}")
        return
    run_dir = manifest_path.parent
    child_dir = run_dir / "metrics_runs"
    child_dir.mkdir(parents=True, exist_ok=True)
    child_metrics_path = child_dir / f"child_{child_index:03d}.csv"
    shutil.copy2(metrics_path, child_metrics_path)
    run_payload = {
        "child_index": child_index,
        "returncode": returncode,
        "elapsed_sec": elapsed_sec,
        "captured_at": datetime.now(IST).isoformat(),
        "ts_ns": time.time_ns(),
        "source_metrics_path": str(metrics_path),
        "child_metrics_path": str(child_metrics_path),
        "metrics": read_metrics(child_metrics_path),
    }
    with (run_dir / "metrics_runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(run_payload, sort_keys=True) + "\n")
    write_metric_aggregate(manifest_path, log_path)


def fetch_internal_json(base_url: str, endpoint: str, timeout_sec: float = 0.4) -> dict[str, object]:
    url = base_url.rstrip("/") + endpoint
    started = time.time_ns()
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout_sec) as response:
            status = int(getattr(response, "status", 0) or 0)
            body = response.read(1_000_000)
        payload = json.loads(body.decode("utf-8")) if body else {}
        return {
            "ok": True,
            "status": status,
            "elapsed_ms": (time.time_ns() - started) / 1_000_000.0,
            "data": payload if isinstance(payload, (dict, list)) else {"value": payload},
        }
    except Exception as exc:
        return {
            "ok": False,
            "status": 0,
            "elapsed_ms": (time.time_ns() - started) / 1_000_000.0,
            "error": f"{type(exc).__name__}: {exc}",
        }


def write_shutdown_snapshot(manifest_path: Path, health_port: int, phase: str, log_path: Path) -> Path:
    run_dir = manifest_path.parent
    base_url = f"http://127.0.0.1:{health_port}"
    endpoints = {
        "health": "/internal/health",
        "pnl": "/internal/pnl",
        "orders": "/internal/orders",
        "positions": "/internal/positions",
    }
    snapshot = {
        "generated_at": datetime.now(IST).isoformat(),
        "ts_ns": time.time_ns(),
        "phase": phase,
        "source": "stat_arb_paper_supervisor",
        "health_port": health_port,
        "base_url": base_url,
        "endpoints": {name: fetch_internal_json(base_url, endpoint) for name, endpoint in endpoints.items()},
    }
    path = run_dir / "shutdown_snapshot.json"
    path.write_text(json.dumps(snapshot, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    append_log(log_path, f"shutdown_snapshot phase={phase} path={path}")
    update_manifest(
        manifest_path,
        shutdown_snapshot_path=str(path),
        shutdown_snapshot_phase=phase,
        shutdown_snapshot_ts_ns=snapshot["ts_ns"],
    )
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Restarting supervisor for isolated stat-arb paper validation.")
    parser.add_argument("--binary", default="build/trading_firm")
    parser.add_argument("--config", required=True)
    parser.add_argument("--duration-sec", type=int, required=True)
    parser.add_argument("--health-port", type=int, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--restart-delay-sec", type=int, default=3)
    args = parser.parse_args()

    started = time.monotonic()
    deadline = started + max(1, args.duration_sec)
    restarts = 0
    last_rc: int | None = None
    stop_requested = False
    snapshot_written = False
    completed_by_success = False
    current_process: subprocess.Popen[str] | None = None
    config_path = Path(args.config)

    def request_stop(signum: int, _frame: object) -> None:
        nonlocal stop_requested, snapshot_written, current_process
        stop_requested = True
        append_log(args.log, f"supervisor_signal signum={signum}")
        if not snapshot_written:
            write_shutdown_snapshot(args.manifest, args.health_port, "pre_terminate_signal", args.log)
            snapshot_written = True
        update_manifest(args.manifest, status="STOPPING", child_pid=None, restarts=restarts, last_returncode=last_rc)
        if current_process is not None and current_process.poll() is None:
            current_process.terminate()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGHUP, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    append_log(args.log, f"supervisor_start config={args.config} duration_sec={args.duration_sec} health_port={args.health_port}")
    update_manifest(args.manifest, status="RUNNING", supervisor_pid=None, restarts=0)

    while time.monotonic() < deadline and not stop_requested:
        remaining = max(1, int(deadline - time.monotonic()))
        command = [
            args.binary,
            "--mode=paper",
            f"--config={args.config}",
            f"--duration-sec={remaining}",
            f"--health-port={args.health_port}",
        ]
        append_log(args.log, "child_start " + " ".join(command))
        with args.log.open("a", encoding="utf-8") as handle:
            process = subprocess.Popen(command, stdout=handle, stderr=subprocess.STDOUT, text=True)
            current_process = process
            update_manifest(
                args.manifest,
                status="RUNNING",
                child_pid=process.pid,
                restarts=restarts,
                health_url=f"http://127.0.0.1:{args.health_port}/internal/health",
            )
            last_rc = process.wait()
            current_process = None
        append_log(args.log, f"child_exit rc={last_rc} elapsed_sec={int(time.monotonic() - started)}")
        snapshot_child_metrics(
            config_path=config_path,
            manifest_path=args.manifest,
            log_path=args.log,
            child_index=restarts,
            returncode=last_rc,
            elapsed_sec=int(time.monotonic() - started),
        )
        if last_rc == 0:
            completed_by_success = True
            break
        if stop_requested or time.monotonic() >= deadline:
            break
        restarts += 1
        update_manifest(args.manifest, status="RESTARTING", child_pid=None, restarts=restarts, last_returncode=last_rc)
        time.sleep(max(1, args.restart_delay_sec))

    final_status = "STOPPED" if stop_requested else "COMPLETED" if completed_by_success or time.monotonic() >= deadline else "STOPPED"
    if not snapshot_written:
        write_shutdown_snapshot(args.manifest, args.health_port, f"final_{final_status.lower()}", args.log)
        snapshot_written = True
    update_manifest(args.manifest, status=final_status, child_pid=None, restarts=restarts, last_returncode=last_rc)
    append_log(args.log, f"supervisor_exit status={final_status} restarts={restarts} last_rc={last_rc}")
    return 0 if last_rc in (0, None) else 0


if __name__ == "__main__":
    raise SystemExit(main())
