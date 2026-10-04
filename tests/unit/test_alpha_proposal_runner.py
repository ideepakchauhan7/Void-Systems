import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from research.data.research.alpha_proposal_batch import freeze_proposal_batch
from research.data.research.alpha_proposal_runner import (
    evaluate_expression,
    run_frozen_proposal_batch,
)


def _proposal(proposal_id="alpha-run-01", expression="rank(close / rolling_mean(close, 3))"):
    return {
        "proposal_id": proposal_id,
        "expression": expression,
        "rationale": "Short-term relative strength may persist.",
        "data_dependencies": ["close"],
        "horizon": "daily",
        "expected_decay": "weeks",
        "cost_class": "cash_equity_daily",
        "falsifying_test": "Net out-of-sample return must be positive.",
    }


def _panels(n=180):
    index = pd.date_range("2024-01-01", periods=n, freq="D", tz="Asia/Kolkata")
    x = np.arange(n, dtype=float)
    aaa = 100 + x * 0.2 + np.sin(x / 7)
    bbb = 120 - x * 0.1 + np.cos(x / 9)
    return {
        "AAA": pd.DataFrame({"open": aaa, "high": aaa + 0.5, "low": aaa - 0.5,
                             "close": aaa, "volume": 100_000}, index=index),
        "BBB": pd.DataFrame({"open": bbb, "high": bbb + 0.5, "low": bbb - 0.5,
                             "close": bbb, "volume": 100_000}, index=index),
    }


def _frozen_batch(path, proposals=None):
    digest = hashlib.sha256(b"source").hexdigest()
    return freeze_proposal_batch(
        family="momentum", batch_id="batch-run-20261003", approved_families={"momentum"},
        allowed_columns={"close"}, proposals=proposals or [_proposal()],
        source_hash=digest, model_hash=digest, prompt_hash=digest, output_path=path,
    )


def _ranker_stub(report_path, *, emit_log, cell):
    assert emit_log is False
    evidence_path = next(report_path.parent.glob(f"backtest_{cell}_*.json"))
    evidence = json.loads(evidence_path.read_text())
    row = {
        "alpha_name": cell,
        "source": str(evidence_path),
        "recommendation": "MORE_RESEARCH",
        "failed_gates": ["forward_confirmation"],
        "requires_your_approval": True,
        "data_quality": {"global_platform": {"classification": "RESEARCH_CLEAN", "alpha_allowed": True}},
    }
    report_path.write_text(json.dumps([row]))
    return [row]


def test_expression_runner_is_deterministic_and_never_executes_python():
    panels = _panels(12)
    result = evaluate_expression("rank(close / rolling_mean(close, 3))",
                                 {"close": pd.DataFrame({k: v.close for k, v in panels.items()})},
                                 allowed_columns={"close"})
    assert result.equals(evaluate_expression(
        "rank(close / rolling_mean(close, 3))",
        {"close": pd.DataFrame({k: v.close for k, v in panels.items()})},
        allowed_columns={"close"},
    ))
    with pytest.raises(ValueError):
        evaluate_expression("__import__('os')", {"close": pd.DataFrame({"A": [1.0]})},
                            allowed_columns={"close"})


def test_frozen_proposal_runs_costed_backtest_and_binds_ranker_evidence(tmp_path):
    batch_path = tmp_path / "batch.json"
    _frozen_batch(batch_path)
    analytics = tmp_path / "analytics"
    analytics.mkdir()
    dq_path = tmp_path / "dq.json"
    dq_path.write_text(json.dumps({"classification": "RESEARCH_CLEAN", "alpha_allowed": True}))

    result = run_frozen_proposal_batch(
        batch_path=batch_path, data_quality_path=dq_path, instrument_frames=_panels(),
        allowed_columns={"close"}, output_path=tmp_path / "assessment.json",
        analytics_root=analytics, capital=100_000, n_splits=3,
        holding_bars=1, embargo_bars=1, ranker=_ranker_stub,
    )

    assert result["status"] == "ASSESSMENT_RECORDED"
    assert result["promotion_allowed"] is False
    row = result["results"][0]
    assert row["status"] == "MORE_RESEARCH"
    evidence = json.loads((analytics / Path(row["evidence_path"]).name).read_text())
    assert evidence["engine"] == "data.research.bar_backtester"
    assert evidence["proposal_provenance"]["batch_hash"] == result["batch_hash"]
    assert evidence["proposal_provenance"]["input_panel_sha256"]
    assert evidence["costed_backtest"]["slippage_bps_per_side"] == 2.0
    assert evidence["costed_backtest"]["test_total_costs_inr"] > 0
    assert row["evidence_sha256"] == hashlib.sha256(Path(row["evidence_path"]).read_bytes()).hexdigest()

    second_analytics = tmp_path / "analytics-replay"
    second_analytics.mkdir()
    replay = run_frozen_proposal_batch(
        batch_path=batch_path, data_quality_path=dq_path, instrument_frames=_panels(),
        allowed_columns={"close"}, output_path=tmp_path / "assessment-replay.json",
        analytics_root=second_analytics, capital=100_000, n_splits=3,
        holding_bars=1, embargo_bars=1, ranker=_ranker_stub,
    )
    replay_evidence = json.loads(Path(replay["results"][0]["evidence_path"]).read_text())
    assert replay_evidence["proposal_provenance"]["input_panel_sha256"] == evidence["proposal_provenance"]["input_panel_sha256"]
    assert replay_evidence["costed_backtest"] == evidence["costed_backtest"]


def test_partial_quality_blocks_without_running_backtest_or_ranker(tmp_path):
    batch_path = tmp_path / "batch.json"
    _frozen_batch(batch_path)
    dq_path = tmp_path / "dq.json"
    dq_path.write_text(json.dumps({"classification": "PARTIAL", "alpha_allowed": False}))

    def forbidden_ranker(**_kwargs):
        raise AssertionError("ranker must not run under PARTIAL quality")

    result = run_frozen_proposal_batch(
        batch_path=batch_path, data_quality_path=dq_path, instrument_frames={},
        allowed_columns={"close"}, output_path=tmp_path / "assessment.json",
        analytics_root=tmp_path / "analytics", ranker=forbidden_ranker,
    )
    assert result["results"][0]["status"] == "BLOCKED_DATA_QUALITY"
    assert not (tmp_path / "analytics").exists()


def test_runner_rejects_forged_batch_above_ten_trial_cap(tmp_path):
    batch_path = tmp_path / "batch.json"
    batch = _frozen_batch(batch_path)
    batch["proposals"] = [dict(_proposal(f"alpha-run-{i:02}"), expression=f"close + {i}")
                          for i in range(11)]
    batch["proposal_count"] = len(batch["proposals"])
    payload = {key: value for key, value in batch.items() if key != "batch_hash"}
    batch["batch_hash"] = hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    batch_path.write_text(json.dumps(batch))
    dq_path = tmp_path / "dq.json"
    dq_path.write_text(json.dumps({"classification": "PARTIAL", "alpha_allowed": False}))
    with pytest.raises(ValueError, match="frozen hash"):
        run_frozen_proposal_batch(
            batch_path=batch_path, data_quality_path=dq_path, instrument_frames={},
            allowed_columns={"close"}, output_path=tmp_path / "assessment.json",
            analytics_root=tmp_path / "analytics",
        )
