#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[2]))

from agents.research.alpha_statistics import sample_kurtosis, sample_skewness  # noqa: E402
from agents.shared.firm_management import log_agent, read_json, safe_float, write_report  # noqa: E402


IST = ZoneInfo("Asia/Kolkata")
AGENT = "backtest_runner"


def _proposal_paths() -> list[Path]:
    return sorted(Path("intelligence/agents/proposals").glob("alpha_*.json"))


def _metrics_from_trades(trades: list[dict]) -> dict:
    pnls = [safe_float(t.get("pnl") or t.get("net_pnl")) for t in trades]
    gross_profit = sum(x for x in pnls if x > 0)
    gross_loss = abs(sum(x for x in pnls if x < 0))
    mean = sum(pnls) / len(pnls) if pnls else 0.0
    var = sum((x - mean) ** 2 for x in pnls) / len(pnls) if pnls else 0.0
    sharpe = mean / math.sqrt(var) * math.sqrt(252) if var > 0 else 0.0
    equity = []
    total = 0.0
    peak = 0.0
    max_dd = 0.0
    for pnl in pnls:
        total += pnl
        peak = max(peak, total)
        max_dd = max(max_dd, peak - total)
        equity.append(total)

    # Per-trade return in bps, needed for the ranker's net-of-cost edge gate.
    # Only computable when trades carry the notional they were sized against;
    # when they do not, the field stays absent so the gate fails closed rather
    # than silently assuming an edge nobody measured.
    edge_bps: float | None = None
    notionals = [safe_float(t.get("notional")) for t in trades]
    if notionals and all(n > 0 for n in notionals) and len(notionals) == len(pnls):
        per_trade_bps = [p / n * 10000.0 for p, n in zip(pnls, notionals)]
        edge_bps = sum(per_trade_bps) / len(per_trade_bps)

    metrics = {
        "sharpe_ratio": sharpe,
        "calmar_ratio": (total * 252 / max(1, len(pnls))) / max(1.0, max_dd),
        "profit_factor": gross_profit / max(1.0, gross_loss),
        "avg_win_loss_ratio": (gross_profit / max(1, len([x for x in pnls if x > 0]))) / max(1.0, gross_loss / max(1, len([x for x in pnls if x < 0]))),
        "max_drawdown": max_dd,
        "total_pnl": total,
        # Consumed by alpha_candidate_ranker for the deflated Sharpe: sample
        # length sets the confidence interval, skew/kurtosis penalise the
        # non-normal return shapes that inflate a naive Sharpe.
        "n_observations": len(pnls),
        "return_skewness": sample_skewness(pnls),
        "return_kurtosis": sample_kurtosis(pnls),
    }
    if edge_bps is not None:
        metrics["net_edge_bps"] = edge_bps
    return metrics


def run_backtests() -> list[dict]:
    results = []
    date = datetime.now(IST).strftime("%Y%m%d")
    out_dir = Path("research/data/analytics")
    out_dir.mkdir(parents=True, exist_ok=True)
    for proposal_path in _proposal_paths():
        proposal = read_json(proposal_path, {})
        name = str(proposal.get("name") or proposal_path.stem).replace(" ", "_")
        cfg_path = Path("research/backtesting/backtester/configs/temp_config.yaml")
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps({"proposal": proposal, "costs": True, "slippage": 0.05}, indent=2) + "\n", encoding="utf-8")
        result = {"alpha_name": name, "proposal": str(proposal_path), "ran_binary": False}
        if Path("./build/backtest_runner").exists() and os.getenv("AGENT_TEST_MODE") != "true":
            proc = subprocess.run(["./build/backtest_runner", "--config", str(cfg_path), "--from", "2023-01-01", "--to", "2025-12-31", "--costs", "true", "--slippage", "0.05"], text=True, capture_output=True, timeout=600, check=False)
            result.update({"ran_binary": True, "returncode": proc.returncode, "stdout_tail": proc.stdout[-2000:], "stderr_tail": proc.stderr[-2000:]})
        trades = proposal.get("sample_trades", []) if isinstance(proposal.get("sample_trades"), list) else []
        metrics = _metrics_from_trades(trades)
        train_sharpe = safe_float(proposal.get("train_sharpe") or metrics["sharpe_ratio"])
        test_sharpe = safe_float(proposal.get("test_sharpe") or metrics["sharpe_ratio"])
        result.update(metrics)
        # purged/embargo are passed through from the proposal, defaulting to
        # absent. This runner does NOT perform purged walk-forward CV, so it must
        # never assert that it did -- the ranker's gate is meant to stay closed
        # until a backtest genuinely does purging with an embargo.
        walk_forward = proposal.get("walk_forward") if isinstance(proposal.get("walk_forward"), dict) else {}
        result.update({"walk_forward": {
            "train_sharpe": train_sharpe,
            "test_sharpe": test_sharpe,
            "overfit": bool(train_sharpe and test_sharpe < 0.7 * train_sharpe),
            "purged": bool(walk_forward.get("purged", False)),
            "embargo_bars": walk_forward.get("embargo_bars"),
        }})
        # Remaining research-gate evidence, declared by the proposal author.
        # Absent fields fail their gate rather than defaulting to permissive.
        for evidence_key in ("signal_half_life_minutes", "holding_period_minutes", "capacity_inr", "point_in_time_data"):
            if evidence_key in proposal:
                result[evidence_key] = proposal[evidence_key]
        path = out_dir / f"backtest_{name}_{date}.json"
        write_report(path, result)
        results.append(result)
    log_agent(AGENT, "INFO", "backtest_runner_complete", results=len(results))
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
        if not _proposal_paths():
            Path("intelligence/agents/proposals/alpha_test.json").write_text(json.dumps({"name": "alpha_test", "sample_trades": [{"pnl": 10}, {"pnl": -3}, {"pnl": 5}]}) + "\n", encoding="utf-8")
    results = run_backtests()
    print(json.dumps({"ok": True, "results": len(results)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
