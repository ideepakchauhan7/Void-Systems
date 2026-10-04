from __future__ import annotations

import argparse
import json
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from data.research.backfill import write_atomic_json
from data.research.data_lake import DataLakeWriter, LakeWriteResult
from intelligence.agents.shared.strategy_capability import DIAGNOSTIC_STRATEGIES, NON_TRADING_STRATEGIES, is_constructible


IST = ZoneInfo("Asia/Kolkata")
STRATEGY_ALIASES = {
    "statistical_arbitrage_pairs": "stat_arb_pairs",
    "nifty_banknifty_options_market_making": "options_market_making",
}


@dataclass(frozen=True)
class ScorecardWriteResult:
    scorecard_path: Path
    proposal_path: Path
    signal_path: Path
    lake_write: LakeWriteResult


def load_latest_experiment_plan(root: Path = Path("research/data/analytics/research")) -> dict[str, Any]:
    files = sorted(root.glob("alpha_experiment_plan_*.json"))
    if not files:
        return {}
    latest = max(files, key=lambda path: path.stat().st_mtime_ns)
    try:
        payload = json.loads(latest.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if isinstance(payload, dict):
        payload["_source_path"] = str(latest)
        return payload
    return {}


def run_scorecard(
    plan: dict[str, Any],
    *,
    timeout_sec: int = 60,
    max_experiments: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    experiments = [row for row in plan.get("experiment_plan", []) if isinstance(row, dict)]
    if max_experiments is not None:
        experiments = experiments[: max(0, max_experiments)]
    results = []
    for experiment in experiments:
        results.append(run_one_experiment(experiment, timeout_sec=timeout_sec, dry_run=dry_run))
    counts: dict[str, int] = {}
    for row in results:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return {
        "asof_date": str(plan.get("asof_date") or datetime.now(IST).date().isoformat()),
        "ts_ns": time.time_ns(),
        "source_plan_path": plan.get("_source_path", ""),
        "dry_run": dry_run,
        "summary": {
            "total": len(results),
            "status_counts": dict(sorted(counts.items())),
            "passed": counts.get("PASS", 0),
            "rejected": counts.get("REJECT", 0),
            "blocked": counts.get("BLOCKED", 0),
            "failed": counts.get("FAIL", 0),
        },
        "results": results,
        "promotion_decision": build_promotion_decision(results),
    }


def run_one_experiment(experiment: dict[str, Any], *, timeout_sec: int, dry_run: bool) -> dict[str, Any]:
    command = normalize_command(experiment)
    preflight = preflight_command(command)
    base = {
        "experiment_id": experiment.get("experiment_id", ""),
        "basket_id": experiment.get("basket_id", ""),
        "strategy": experiment.get("strategy", ""),
        "runner_strategy": experiment.get("runner_strategy") or strategy_arg(command),
        "acceptance": experiment.get("acceptance", {}),
        "command": command,
        "symbols": experiment.get("symbols", [])[:25] if isinstance(experiment.get("symbols"), list) else [],
        "out_dir": out_dir_arg(command),
    }
    if preflight:
        return {**base, "status": "BLOCKED", "reason": preflight}
    if dry_run:
        return {**base, "status": "BLOCKED", "reason": "dry_run"}
    started_ns = time.time_ns()
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=timeout_sec, check=False)
    except subprocess.TimeoutExpired:
        return {**base, "status": "FAIL", "reason": f"timeout_after_{timeout_sec}s", "runtime_ms": (time.time_ns() - started_ns) // 1_000_000}
    runtime_ms = (time.time_ns() - started_ns) // 1_000_000
    summary_path = Path(base["out_dir"]) / "summary.json" if base["out_dir"] else Path()
    summary = load_json(summary_path) if summary_path else {}
    if completed.returncode != 0:
        return {
            **base,
            "status": "FAIL",
            "reason": "backtest_runner_nonzero",
            "returncode": completed.returncode,
            "runtime_ms": runtime_ms,
            "stdout_tail": completed.stdout[-500:],
            "stderr_tail": completed.stderr[-500:],
        }
    if not summary:
        return {**base, "status": "FAIL", "reason": "summary_missing", "returncode": completed.returncode, "runtime_ms": runtime_ms}
    decision = evaluate_summary(experiment, summary)
    return {
        **base,
        **decision,
        "returncode": completed.returncode,
        "runtime_ms": runtime_ms,
        "summary_path": str(summary_path),
        "metrics": summary,
    }


def normalize_command(experiment: dict[str, Any]) -> list[str]:
    raw = experiment.get("command", [])
    command = [str(item) for item in raw] if isinstance(raw, list) else []
    if not command:
        return []
    runner_strategy = str(experiment.get("runner_strategy") or "").strip()
    display_strategy = str(experiment.get("strategy") or "").strip()
    if not runner_strategy and display_strategy in STRATEGY_ALIASES:
        runner_strategy = STRATEGY_ALIASES[display_strategy]
    if runner_strategy:
        replaced = False
        for index, part in enumerate(command):
            if part == "--strategy" and index + 1 < len(command):
                command[index + 1] = runner_strategy
                replaced = True
            elif part.startswith("--strategy="):
                command[index] = f"--strategy={runner_strategy}"
                replaced = True
        if not replaced:
            command.append(f"--strategy={runner_strategy}")
    return command


def preflight_command(command: list[str]) -> str:
    if not command:
        return "empty_command"
    if command[0] not in {"./build/backtest_runner", "build/backtest_runner"}:
        return "unsupported_runner"
    strategy = strategy_arg(command)
    if not strategy or not is_constructible(strategy, paper_trade=True):
        return "unsupported_alpha_strategy"
    if strategy in NON_TRADING_STRATEGIES or strategy in DIAGNOSTIC_STRATEGIES:
        return "diagnostic_not_alpha"
    runner = Path(command[0].removeprefix("./"))
    if not runner.exists():
        return "backtest_runner_missing"
    replay = replay_arg(command)
    if not replay:
        return "replay_missing_from_command"
    if not Path(replay).exists():
        return f"replay_not_found:{replay}"
    config = config_arg(command) or "config.yaml"
    if not Path(config).exists():
        return f"config_not_found:{config}"
    if any(part in {"--mode=live", "--live"} for part in command):
        return "live_mode_forbidden"
    return ""


def evaluate_summary(experiment: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any]:
    acceptance = experiment.get("acceptance", {}) if isinstance(experiment.get("acceptance"), dict) else {}
    pnl = _as_float(summary.get("total_pnl_paise")) or 0.0
    sharpe = _as_float(summary.get("sharpe")) or 0.0
    win_rate = _as_float(summary.get("win_rate")) or 0.0
    drawdown = abs(_as_float(summary.get("max_drawdown_paise")) or 0.0)
    trades = int(_as_float(summary.get("trades")) or 0)
    failures = []
    if trades <= 0:
        failures.append("no_closed_trades")
    if pnl <= 0:
        failures.append("non_positive_net_pnl")
    if sharpe < float(acceptance.get("sharpe_min", 0.0)):
        failures.append("sharpe_below_threshold")
    if win_rate < float(acceptance.get("win_rate_min", 0.0)):
        failures.append("win_rate_below_threshold")
    if drawdown > float(acceptance.get("max_drawdown_paise_max", float("inf"))):
        failures.append("drawdown_above_threshold")
    if failures:
        return {"status": "REJECT", "reason": ",".join(failures)}
    return {"status": "PASS", "reason": "acceptance_met"}


def build_promotion_decision(results: list[dict[str, Any]]) -> dict[str, Any]:
    passed = [row for row in results if row.get("status") == "PASS"]
    return {
        "status": "HOLD_RESEARCH" if not passed else "REVIEW_PASSED_EXPERIMENTS",
        "paper_enable_allowed": False,
        "passed_experiment_ids": [str(row.get("experiment_id", "")) for row in passed],
        "next_step": "Collect more replay windows and repeat the scorecard before any paper-mode promotion.",
    }


def write_scorecard(
    payload: dict[str, Any],
    *,
    lake: DataLakeWriter | None = None,
    analytics_root: Path = Path("research/data/analytics/research"),
    proposal_root: Path = Path("intelligence/agents/proposals/alpha_candidates"),
    signal_path: Path = Path("intelligence/agents/signals/research_alpha_backtest_scorecard.json"),
) -> ScorecardWriteResult:
    lake = lake or DataLakeWriter()
    date_key = str(payload.get("asof_date", "")).replace("-", "") or datetime.now(IST).strftime("%Y%m%d")
    scorecard_path = analytics_root / f"alpha_backtest_scorecard_{date_key}.json"
    proposal_path = proposal_root / f"backtest_scorecard_{date_key}.json"
    write_atomic_json(scorecard_path, payload)
    write_atomic_json(proposal_path, payload["promotion_decision"])
    write_atomic_json(signal_path, payload)
    lake_write = lake.write_json("features/alpha_backtest_scorecard", payload, name=f"snapshot_{date_key}")
    return ScorecardWriteResult(scorecard_path, proposal_path, signal_path, lake_write)


def load_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def replay_arg(command: list[str]) -> str:
    return flag_value(command, "--replay")


def config_arg(command: list[str]) -> str:
    return flag_value(command, "--config")


def out_dir_arg(command: list[str]) -> str:
    return flag_value(command, "--out-dir")


def strategy_arg(command: list[str]) -> str:
    return flag_value(command, "--strategy")


def flag_value(command: list[str], flag: str) -> str:
    for index, part in enumerate(command):
        if part == flag and index + 1 < len(command):
            return command[index + 1]
        if part.startswith(flag + "="):
            return part.split("=", 1)[1]
    return ""


def _as_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).strip().replace(",", ""))
    except ValueError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run generated alpha backtest experiments and build a review-only scorecard.")
    parser.add_argument("--plan", type=Path, help="Experiment plan path. Defaults to latest alpha_experiment_plan_*.json.")
    parser.add_argument("--timeout-sec", type=int, default=60)
    parser.add_argument("--max-experiments", type=int)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    plan = load_json(args.plan) if args.plan else load_latest_experiment_plan()
    if args.plan:
        plan["_source_path"] = str(args.plan)
    if not plan:
        raise FileNotFoundError("No alpha experiment plan found.")
    payload = run_scorecard(
        plan,
        timeout_sec=max(1, args.timeout_sec),
        max_experiments=args.max_experiments,
        dry_run=args.dry_run,
    )
    writes = write_scorecard(payload)
    print(
        json.dumps(
            {
                "status": "OK",
                "asof_date": payload["asof_date"],
                "summary": payload["summary"],
                "scorecard_path": str(writes.scorecard_path),
                "proposal_path": str(writes.proposal_path),
                "signal_path": str(writes.signal_path),
                "lake_path": str(writes.lake_write.path),
            },
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
