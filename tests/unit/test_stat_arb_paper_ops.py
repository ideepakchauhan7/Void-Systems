from __future__ import annotations

import csv
import json
import subprocess
from pathlib import Path

from ops.scripts.prepare_stat_arb_paper_config import build_strategy_instrument_keys
from ops.scripts.stat_arb_paper_supervisor import snapshot_child_metrics
from agents.research.stat_arb_paper_eod import read_metrics_aggregate


def test_stat_arb_strategy_instrument_scope_is_specific() -> None:
    pairs = [
        {"lhs": "HDFCBANK_EQ", "rhs": "ICICIBANK_EQ"},
        {"lhs": "INFY_EQ", "rhs": "TCS_EQ"},
    ]
    future_to_meta = {
        "HDFCBANK": {"instrument_key": "HDFCBANK_FUT"},
        "NIFTY": {"instrument_key": "NIFTY_FUT"},
        "BANKNIFTY": {"instrument_key": "BANKNIFTY_FUT"},
    }

    assert build_strategy_instrument_keys(
        strategy="stat_arb_basis",
        pairs=pairs,
        basis_cash_key="HDFCBANK_EQ",
        basis_future_key="HDFCBANK_FUT",
        etf_key="NIFTYBEES",
        etf_future_key="NIFTY_FUT",
        future_to_meta=future_to_meta,
    ) == ["HDFCBANK_EQ", "HDFCBANK_FUT"]
    assert build_strategy_instrument_keys(
        strategy="stat_arb_pairs",
        pairs=pairs,
        basis_cash_key="HDFCBANK_EQ",
        basis_future_key="HDFCBANK_FUT",
        etf_key="NIFTYBEES",
        etf_future_key="NIFTY_FUT",
        future_to_meta=future_to_meta,
    ) == ["HDFCBANK_EQ", "ICICIBANK_EQ", "INFY_EQ", "TCS_EQ"]
    assert build_strategy_instrument_keys(
        strategy="stat_arb_intraday_mr",
        pairs=pairs,
        basis_cash_key="HDFCBANK_EQ",
        basis_future_key="HDFCBANK_FUT",
        etf_key="NIFTYBEES",
        etf_future_key="NIFTY_FUT",
        future_to_meta=future_to_meta,
    ) == ["NIFTY_FUT", "BANKNIFTY_FUT"]
    assert build_strategy_instrument_keys(
        strategy="stat_arb_etf",
        pairs=pairs,
        basis_cash_key="HDFCBANK_EQ",
        basis_future_key="HDFCBANK_FUT",
        etf_key="NIFTYBEES",
        etf_future_key="NIFTY_FUT",
        future_to_meta=future_to_meta,
    ) == ["NIFTYBEES", "NIFTY_FUT"]


def write_metrics(path: Path, rows: dict[str, object]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["metric", "value"])
        for key, value in rows.items():
            writer.writerow([key, value])


def test_supervisor_metrics_aggregate_preserves_child_runs(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    metrics = tmp_path / "metrics.csv"
    config = tmp_path / "config.json"
    manifest = run_dir / "manifest.json"
    log = run_dir / "supervisor.log"
    config.write_text(json.dumps({"metrics_path": str(metrics)}), encoding="utf-8")
    manifest.write_text(json.dumps({"status": "RUNNING"}), encoding="utf-8")

    write_metrics(metrics, {"messages": 10, "orders": 2, "fills": 1, "latency_end_to_end_count": 10, "latency_end_to_end_avg_us": 20, "latency_end_to_end_p99_us": 50})
    snapshot_child_metrics(config_path=config, manifest_path=manifest, log_path=log, child_index=0, returncode=4, elapsed_sec=7)
    write_metrics(metrics, {"messages": 5, "orders": 1, "fills": 1, "latency_end_to_end_count": 5, "latency_end_to_end_avg_us": 40, "latency_end_to_end_p99_us": 75})
    snapshot_child_metrics(config_path=config, manifest_path=manifest, log_path=log, child_index=1, returncode=0, elapsed_sec=10)

    aggregate = json.loads((run_dir / "metrics_aggregate.json").read_text(encoding="utf-8"))
    assert aggregate["run_count"] == 2
    assert aggregate["totals"]["messages"] == 15
    assert aggregate["totals"]["orders"] == 3
    assert aggregate["totals"]["fills"] == 2
    assert aggregate["totals"]["fill_rate"] == 2 / 3
    assert aggregate["weighted_latency_avg_us"]["latency_end_to_end_avg_us"] == (10 * 20 + 5 * 40) / 15
    assert aggregate["worst_latency_percentiles_us"]["latency_end_to_end_p99_us"] == 75
    assert (run_dir / "metrics_runs" / "child_000.csv").exists()
    assert (run_dir / "metrics_runs" / "child_001.csv").exists()

    eod_metrics = read_metrics_aggregate(run_dir)
    assert eod_metrics["source"] == "metrics_aggregate"
    assert eod_metrics["aggregate_run_count"] == 2
    assert eod_metrics["messages"] == 15
    assert eod_metrics["latency_end_to_end_avg_us"] == (10 * 20 + 5 * 40) / 15
    assert eod_metrics["latency_end_to_end_p99_us"] == 75


def test_supervisor_does_not_restart_after_successful_child_exit(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    manifest = tmp_path / "manifest.json"
    log = tmp_path / "supervisor.log"
    config.write_text(json.dumps({"metrics_path": str(tmp_path / "missing_metrics.csv")}), encoding="utf-8")
    manifest.write_text(json.dumps({"status": "READY"}), encoding="utf-8")

    result = subprocess.run(
        [
            "python3",
            "void-systems/infrastructure/ops/scripts/stat_arb_paper_supervisor.py",
            "--binary",
            "/bin/true",
            "--config",
            str(config),
            "--duration-sec",
            "5",
            "--health-port",
            "19999",
            "--manifest",
            str(manifest),
            "--log",
            str(log),
        ],
        check=False,
        cwd=Path(__file__).resolve().parents[3],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert payload["status"] == "COMPLETED"
    assert payload["restarts"] == 0
    assert payload["last_returncode"] == 0
