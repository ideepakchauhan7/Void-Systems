from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

sys.path.append(str(Path(__file__).resolve().parents[4]))

from agents.shared.firm_management import log_agent, write_report
from agents.shared.utils import read_json, write_json


IST = ZoneInfo("Asia/Kolkata")
AGENT = "stat_arb_validation_report"
REPO_ROOT = Path(__file__).resolve().parents[4]
# MFT-116: unlike orchestrator.py/session_manager.py, this report is a
# standalone tool an operator runs directly from a shell -- there is no
# guarantee the launching interpreter is itself the venv one (that is
# exactly the bare-python3 violation elsewhere in this task), so
# sys.executable is not safe here. Resolve the venv interpreter
# explicitly instead, matching MFT-111's identical fix to
# pre_market_readiness.py (another standalone-launched script).
VENV_PYTHON = str(REPO_ROOT / ".venv" / "bin" / "python")

UNIT_TESTS = [
    "./build/test_kalman_filter",
    "./build/test_ou_process",
    "./build/test_fair_value_calc",
    "./build/test_regime_filter",
    "./build/test_slippage_model",
]

PYTHON_AGENT_TESTS = [
    "void-systems/intelligence/agents/layer6_strategy/basis_arb_monitor_agent.py",
    "void-systems/intelligence/agents/layer6_strategy/pairs_research_agent.py",
    "void-systems/intelligence/agents/layer6_strategy/intraday_mr_agent.py",
]

LATENCY_LIMITS = {
    "kalman_p99_ns": 1_000.0,
    "ou_fit_p99_ns": 5_000.0,
    "regime_p99_ns": 2_000.0,
    "fair_value_p99_ns": 1_000.0,
    "signal_pipeline_p99_ns": 20_000.0,
}


def now_ist() -> datetime:
    return datetime.now(IST)


def compact_date(value: str) -> str:
    cleaned = str(value).strip()
    return cleaned.replace("-", "") if len(cleaned) == 10 else cleaned


def redact(text: str) -> str:
    text = re.sub(r"Bearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", text)
    text = re.sub(r"(?i)(token|secret|api[_-]?key|password)[=:]\s*['\"]?[^\\s,'\"]+", r"\1=[REDACTED]", text)
    return text[-4000:]


def run_cmd(cmd: list[str], timeout: int = 60) -> dict[str, Any]:
    try:
        proc = subprocess.run(cmd, cwd=REPO_ROOT, text=True, capture_output=True, timeout=timeout, check=False)
        return {
            "command": cmd,
            "returncode": proc.returncode,
            "stdout": redact(proc.stdout),
            "stderr": redact(proc.stderr),
            "status": "PASS" if proc.returncode == 0 else "FAIL",
        }
    except Exception as exc:
        return {"command": cmd, "returncode": 127, "stdout": "", "stderr": redact(str(exc)), "status": "FAIL"}


def parse_latency(output: str) -> dict[str, float]:
    metrics: dict[str, float] = {}
    for line in output.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        try:
            metrics[key.strip()] = float(value.strip())
        except ValueError:
            continue
    return metrics


def gate(status: str, reason: str, evidence: Any = None) -> dict[str, Any]:
    return {"status": status, "reason": reason, "evidence": evidence}


def load_config_gate() -> dict[str, Any]:
    path = REPO_ROOT / "config.yaml"
    try:
        cfg = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        return gate("FAIL", f"config.yaml could not be parsed: {exc}", {})
    stat = cfg.get("stat_arb", {}) if isinstance(cfg, dict) else {}
    sub = {
        name: bool((stat.get(name, {}) or {}).get("enabled"))
        for name in ("basis_arb", "pairs", "intraday_mr", "etf_arb")
    }
    activation_allowed = bool(stat.get("activation_allowed"))
    safe_blocked = not activation_allowed and not any(sub.values())
    return gate(
        "PASS" if safe_blocked else "FAIL",
        "Stat-arb activation is safely blocked." if safe_blocked else "Stat-arb is not fully blocked in config.",
        {
            "activation_allowed": activation_allowed,
            "sub_strategy_enabled": sub,
            "activation_block_reason": stat.get("activation_block_reason"),
        },
    )


def collect_data_quality(dates: list[str]) -> dict[str, Any]:
    reports: list[dict[str, Any]] = []
    report_root = REPO_ROOT / "void-systems/research/data/analytics/research"
    if dates:
        paths = [report_root / f"data_quality_{compact_date(date)}.json" for date in dates]
    else:
        paths = sorted(report_root.glob("data_quality_*.json"))
    for path in paths:
        if path.name == "data_quality_latest.json":
            continue
        payload = read_json(path, None)
        if not isinstance(payload, dict):
            reports.append({"path": str(path), "status": "MISSING"})
            continue
        metrics = payload.get("metrics", {}) if isinstance(payload.get("metrics"), dict) else {}
        reports.append(
            {
                "path": str(path),
                "date_key": payload.get("date_key"),
                "classification": payload.get("classification"),
                "alpha_allowed": bool(payload.get("alpha_allowed")),
                "reason": payload.get("reason"),
                "coverage_ratio": metrics.get("coverage_ratio"),
                "unique_instruments": metrics.get("unique_instruments"),
                "disconnect_events": metrics.get("disconnect_events"),
                "max_global_gap_seconds": metrics.get("max_global_gap_seconds"),
            }
        )
    clean = [row for row in reports if row.get("classification") == "RESEARCH_CLEAN" and row.get("alpha_allowed")]
    partial = [row for row in reports if row.get("classification") == "PARTIAL"]
    return {
        "gate": gate(
            "PASS" if clean else "BLOCKED",
            f"{len(clean)} RESEARCH_CLEAN session(s) available." if clean else "No RESEARCH_CLEAN session found; alpha and stat-arb activation remain blocked.",
            {"clean_count": len(clean), "partial_count": len(partial), "reports": reports},
        ),
        "reports": reports,
        "clean_count": len(clean),
    }


def collect_sandbox_order_ack() -> dict[str, Any]:
    probes = sorted((REPO_ROOT / "void-systems/research/data/analytics/session_tests").glob("*/upstox_order_latency_probe.json"))
    if not probes:
        return gate("BLOCKED", "No sandbox order-ack probe artifact found.", {})
    path = probes[-1]
    payload = read_json(path, {})
    status = payload.get("status")
    summary = payload.get("summary", {}) if isinstance(payload, dict) else {}
    return gate(
        "PASS" if status == "PASS" else "BLOCKED",
        "Latest sandbox order-ack probe passed." if status == "PASS" else "Latest sandbox order-ack probe did not pass.",
        {
            "path": str(path),
            "status": status,
            "place_ack_p99_ms": (summary.get("place_ack_ms") or {}).get("p99") if isinstance(summary, dict) else None,
            "combined_internal_plus_place_ack_p99_ms": summary.get("combined_internal_plus_place_ack_p99_ms") if isinstance(summary, dict) else None,
        },
    )


def collect_pair_research() -> dict[str, Any]:
    pairs = read_json(REPO_ROOT / "void-systems/research/data/analytics/cointegrated_pairs.json", [])
    if not isinstance(pairs, list):
        return gate("FAIL", "cointegrated_pairs.json is not a list.", {})
    active = [row for row in pairs if isinstance(row, dict) and row.get("status") == "ACTIVE"]
    fallback = [row for row in active if "fallback" in str(row.get("notes", "")).lower()]
    status = "BLOCKED" if fallback or not active else "PASS"
    reason = (
        "Pairs universe exists but depends on structural fallback, not clean historical price evidence."
        if fallback
        else "No active pairs are available."
        if not active
        else "Pairs universe contains active candidates."
    )
    return gate(status, reason, {"total_pairs": len(pairs), "active_pairs": len(active), "fallback_active_pairs": len(fallback)})


def collect_backtest_gate(backtester_result: dict[str, Any]) -> dict[str, Any]:
    historical = sorted((REPO_ROOT / "void-systems/research/data/analytics").glob("stat_arb_backtest_*.json"))
    synthetic_ok = backtester_result.get("returncode") == 0
    if historical:
        return gate("PASS", "Historical stat-arb backtest artifacts found.", {"artifacts": [str(p) for p in historical[-5:]]})
    return gate(
        "BLOCKED",
        "Only synthetic stat-arb backtester smoke is available; real 2-year walk-forward validation is still required.",
        {"synthetic_smoke_passed": synthetic_ok, "stdout": backtester_result.get("stdout", "")},
    )


def collect_paper_sessions() -> dict[str, Any]:
    # Stat-arb was intentionally introduced with activation blocked, so existing paper sessions are not stat-arb clean sessions.
    manifests = sorted((REPO_ROOT / "void-systems/research/data/analytics/session_tests").glob("*/full_stack_eod_*.md"))
    return gate(
        "BLOCKED",
        "Need five clean stat-arb paper sessions after activation is explicitly approved for paper.",
        {"available_full_stack_eod_reports": len(manifests), "stat_arb_clean_sessions": 0, "required": 5},
    )


def write_markdown(payload: dict[str, Any], path: Path) -> None:
    gates = payload["gates"]
    lines = [
        "# Stat-Arb Validation Report",
        "",
        f"Generated: {payload['generated_at']}",
        f"Activation recommendation: **{payload['activation_recommendation']}**",
        "",
        "## Gates",
        "",
        "| Gate | Status | Reason |",
        "| --- | --- | --- |",
    ]
    for name, row in gates.items():
        lines.append(f"| {name} | {row['status']} | {row['reason']} |")
    lines.extend(
        [
            "",
            "## Latency Evidence",
            "",
            "```json",
            json.dumps(payload.get("latency_metrics", {}), indent=2, sort_keys=True),
            "```",
            "",
            "## Data Quality Evidence",
            "",
            "```json",
            json.dumps(gates["data_quality"]["evidence"], indent=2, sort_keys=True),
            "```",
            "",
            "## Required Next Actions",
            "",
        ]
    )
    for action in payload["required_next_actions"]:
        lines.append(f"- {action}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(dates: list[str], skip_tests: bool = False) -> dict[str, Any]:
    commands: dict[str, Any] = {}
    if skip_tests:
        unit_results = []
        latency_result = {"status": "SKIPPED", "stdout": ""}
        backtester_result = {"status": "SKIPPED", "returncode": None, "stdout": ""}
        py_compile = {"status": "SKIPPED"}
        py_agent_results = []
    else:
        unit_results = [run_cmd([cmd], timeout=30) for cmd in UNIT_TESTS]
        latency_result = run_cmd(["./build/stat_arb_latency_bench"], timeout=30)
        backtester_result = run_cmd(["./build/stat_arb_backtester"], timeout=30)
        py_compile = run_cmd([VENV_PYTHON, "-m", "py_compile", *PYTHON_AGENT_TESTS], timeout=30)
        py_agent_results = [run_cmd([VENV_PYTHON, path, "--test"], timeout=60) for path in PYTHON_AGENT_TESTS]
    commands["unit_tests"] = unit_results
    commands["latency_bench"] = latency_result
    commands["backtester_smoke"] = backtester_result
    commands["python_compile"] = py_compile
    commands["python_agent_tests"] = py_agent_results

    latency_metrics = parse_latency(latency_result.get("stdout", ""))
    latency_failures = {
        key: {"actual": latency_metrics.get(key), "limit": limit}
        for key, limit in LATENCY_LIMITS.items()
        if latency_metrics.get(key, float("inf")) > limit
    }
    code_ok = all(row.get("returncode") == 0 for row in unit_results) and py_compile.get("returncode") == 0 and all(
        row.get("returncode") == 0 for row in py_agent_results
    )
    data_quality = collect_data_quality(dates)
    gates = {
        "config_block": load_config_gate(),
        "unit_and_agent_tests": gate("PASS" if code_ok else "FAIL", "All stat-arb unit and Python agent smoke tests passed." if code_ok else "One or more stat-arb tests failed.", commands),
        "latency_benchmark": gate("PASS" if not latency_failures and latency_result.get("returncode") == 0 else "FAIL", "Latency benchmark is inside configured limits." if not latency_failures and latency_result.get("returncode") == 0 else "Latency benchmark failed or exceeded limits.", {"metrics": latency_metrics, "limits": LATENCY_LIMITS, "failures": latency_failures}),
        "data_quality": data_quality["gate"],
        "pairs_research": collect_pair_research(),
        "historical_backtest": collect_backtest_gate(backtester_result),
        "sandbox_order_ack": collect_sandbox_order_ack(),
        "paper_sessions": collect_paper_sessions(),
    }
    blocking = [name for name, row in gates.items() if row["status"] in {"FAIL", "BLOCKED"} and name != "config_block"]
    activation_recommendation = "KEEP_BLOCKED" if blocking or gates["config_block"]["status"] != "PASS" else "READY_FOR_PAPER_REVIEW"
    required_next_actions = []
    if gates["data_quality"]["status"] != "PASS":
        required_next_actions.append("Collect at least one RESEARCH_CLEAN full-session dataset; dirty/interrupted sessions remain diagnostics-only.")
    if gates["historical_backtest"]["status"] != "PASS":
        required_next_actions.append("Run real 2-year stat-arb walk-forward backtests for basis, pairs, intraday MR, and ETF arb.")
    if gates["pairs_research"]["status"] != "PASS":
        required_next_actions.append("Rebuild pairs universe from clean F&O price history; do not activate structural fallback pairs.")
    if gates["paper_sessions"]["status"] != "PASS":
        required_next_actions.append("After explicit paper approval, run five clean stat-arb paper sessions one strategy at a time.")
    payload = {
        "generated_at": now_ist().isoformat(),
        "agent": AGENT,
        "activation_recommendation": activation_recommendation,
        "gates": gates,
        "latency_metrics": latency_metrics,
        "blocking_gates": blocking,
        "required_next_actions": required_next_actions,
    }
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a conservative stat-arb validation report.")
    parser.add_argument("--dates", nargs="*", default=["20260513", "20260514", "20260515", "20260518", "20260519", "20260520"])
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args(argv)
    payload = build_report(args.dates, skip_tests=args.skip_tests)
    stamp = now_ist().strftime("%Y%m%d_%H%M%S")
    json_path = write_report(f"void-systems/intelligence/agents/reports/stat_arb_validation_{stamp}.json", payload)
    md_path = REPO_ROOT / "void-systems/intelligence/agents/reports" / f"stat_arb_validation_{stamp}.md"
    write_markdown(payload, md_path)
    latest_signal = REPO_ROOT / "void-systems/intelligence/agents/signals/stat_arb_validation_latest.json"
    write_json(latest_signal, {"generated_at": payload["generated_at"], "activation_recommendation": payload["activation_recommendation"], "blocking_gates": payload["blocking_gates"], "report": str(json_path), "markdown": str(md_path)})
    log_agent(AGENT, "INFO", "stat_arb_validation_complete", recommendation=payload["activation_recommendation"], report=str(json_path), markdown=str(md_path), blocking_gates=payload["blocking_gates"])
    print(json.dumps({"status": "OK", "recommendation": payload["activation_recommendation"], "report": str(json_path), "markdown": str(md_path), "blocking_gates": payload["blocking_gates"]}, separators=(",", ":")))
    if args.test:
        return 0 if payload["gates"]["unit_and_agent_tests"]["status"] == "PASS" else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
