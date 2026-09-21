from __future__ import annotations

from pathlib import Path

from data.research.backtest_scorecard import (
    evaluate_summary,
    normalize_command,
    run_scorecard,
    write_scorecard,
)
from data.research.data_lake import DataLakeWriter


def test_evaluate_summary_applies_acceptance_gate() -> None:
    experiment = {"acceptance": {"sharpe_min": 1.0, "win_rate_min": 0.5, "max_drawdown_paise_max": 1000}}
    passed = evaluate_summary(
        experiment,
        {"total_pnl_paise": 100, "sharpe": 1.2, "win_rate": 0.6, "max_drawdown_paise": 500, "trades": 4},
    )
    assert passed["status"] == "PASS"
    rejected = evaluate_summary(
        experiment,
        {"total_pnl_paise": 0, "sharpe": 0.2, "win_rate": 0.1, "max_drawdown_paise": 2000, "trades": 0},
    )
    assert rejected["status"] == "REJECT"
    assert "no_closed_trades" in rejected["reason"]
    assert "sharpe_below_threshold" in rejected["reason"]


def test_normalize_command_maps_display_strategy_aliases() -> None:
    command = normalize_command(
        {
            "strategy": "nifty_banknifty_options_market_making",
            "command": ["./build/backtest_runner", "--config=config.yaml", "--strategy=nifty_banknifty_options_market_making"],
        }
    )
    assert "--strategy=options_market_making" in command


def test_run_scorecard_blocks_missing_replay_without_execution() -> None:
    payload = run_scorecard(
        {
            "asof_date": "2026-05-13",
            "experiment_plan": [
                {
                    "experiment_id": "missing",
                    "strategy": "momentum_intraday",
                    "acceptance": {},
                    "command": [
                        "./build/backtest_runner",
                        "--config=config.yaml",
                        "--strategy=momentum_intraday",
                        "--replay=data/market_data/does_not_exist.jsonl",
                        "--out-dir=data/analytics/backtests/missing",
                    ],
                }
            ],
        },
        timeout_sec=1,
    )
    assert payload["summary"]["blocked"] == 1
    assert payload["results"][0]["status"] == "BLOCKED"


def test_write_scorecard_outputs_review_artifacts(tmp_path: Path) -> None:
    payload = {
        "asof_date": "2026-05-13",
        "summary": {"total": 0},
        "results": [],
        "promotion_decision": {"status": "HOLD_RESEARCH", "paper_enable_allowed": False},
    }
    writes = write_scorecard(
        payload,
        lake=DataLakeWriter(tmp_path / "lake"),
        analytics_root=tmp_path / "analytics",
        proposal_root=tmp_path / "proposals",
        signal_path=tmp_path / "signals" / "scorecard.json",
    )
    assert writes.scorecard_path.exists()
    assert writes.proposal_path.exists()
    assert writes.signal_path.exists()
    assert writes.lake_write.rows == 1
