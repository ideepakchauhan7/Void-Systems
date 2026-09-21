from __future__ import annotations

from pathlib import Path

from data.research.candidate_pipeline import (
    build_quality_blocked_payload,
    build_candidate_baskets,
    build_candidate_pipeline,
    build_experiment_plan,
    build_promotion_gate,
    rank_candidates,
    write_candidate_pipeline,
)
from data.research.data_lake import DataLakeWriter


def sample_symbol_rows() -> list[dict]:
    return [
        {
            "symbol": "ABC",
            "event_score": 12.0,
            "theme_score": 6.0,
            "theme_counts": {"deal_activity": 2, "earnings": 1},
            "research_tags": ["deal_activity", "earnings"],
            "latest_headline": "ABC wins major order",
        },
        {
            "symbol": "XYZ",
            "event_score": 10.0,
            "theme_score": 4.0,
            "theme_counts": {"investor_event": 3},
            "research_tags": ["investor_event"],
            "latest_headline": "XYZ investor presentation",
        },
    ]


def test_rank_candidates_prefers_matching_themes() -> None:
    ranked = rank_candidates(sample_symbol_rows(), theme_keys=("deal_activity", "capital_action"))
    assert len(ranked) == 1
    assert ranked[0]["symbol"] == "ABC"
    assert ranked[0]["themes"]["deal_activity"] == 2


def test_candidate_pipeline_builds_baskets_and_experiments() -> None:
    market = {"flow_bias": "ACCUMULATION", "macro_bias": "WATCH"}
    baskets = build_candidate_baskets(sample_symbol_rows(), market, max_per_bucket=5)
    assert len(baskets) == 3
    assert baskets[0]["basket_id"] == "event_driven"
    assert baskets[0]["symbols"][0]["symbol"] == "ABC"
    experiments = build_experiment_plan(baskets, market, asof="2026-05-13")
    assert experiments
    assert any(experiment["strategy"] == "cash_futures_arbitrage" for experiment in experiments)
    assert any(experiment["strategy"] == "nifty_banknifty_options_market_making" for experiment in experiments)
    gate = build_promotion_gate(baskets, experiments, market, asof="2026-05-13")
    assert gate["status"] == "RESEARCH_ONLY"
    assert gate["paper_enable_allowed"] is False


def test_full_candidate_pipeline_writes_review_only_outputs(tmp_path: Path) -> None:
    payload = build_candidate_pipeline(
        {
            "asof_date": "2026-05-13",
            "market_features": {"flow_bias": "MIXED", "macro_bias": "WATCH"},
            "symbol_features": sample_symbol_rows(),
        },
        max_per_bucket=3,
    )
    writes = write_candidate_pipeline(
        payload,
        lake=DataLakeWriter(tmp_path / "lake"),
        analytics_root=tmp_path / "analytics",
        proposal_root=tmp_path / "proposals",
        signal_path=tmp_path / "signals" / "research_alpha_candidates.json",
    )
    assert writes.candidates_path.exists()
    assert writes.experiments_path.exists()
    assert writes.promotion_gate_path.exists()
    assert writes.signal_path.exists()
    assert writes.candidates_write.rows == len(payload["candidate_baskets"])
    assert writes.experiments_write.rows == len(payload["experiment_plan"])
    assert writes.promotion_write.rows == 1


def test_data_quality_block_creates_no_candidates() -> None:
    payload = build_quality_blocked_payload(
        {
            "asof_date": "2026-05-15",
            "market_features": {"flow_bias": "MIXED", "macro_bias": "WATCH"},
            "symbol_features": sample_symbol_rows(),
        },
        {
            "classification": "OPS_ONLY",
            "alpha_allowed": False,
            "reason": "interruptions detected",
            "notes": ["disconnect_events=4"],
        },
    )
    assert payload["candidate_baskets"] == []
    assert payload["experiment_plan"] == []
    assert payload["promotion_gate"]["status"] == "BLOCKED_DATA_QUALITY"
    assert payload["promotion_gate"]["paper_enable_allowed"] is False
