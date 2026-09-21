from __future__ import annotations

import json
from pathlib import Path

from data.research.all_market_universe import (
    apply_config_scope,
    batch_count,
    build_all_market_plan,
    chunks,
    enabled_market_segments,
    write_all_market_plan,
)


def sample_records() -> list[dict]:
    return [
        {"instrument_key": "NSE_EQ|A", "segment": "NSE_EQ", "research_category": "nse_cash", "research_tier": "A", "research_score": 90},
        {"instrument_key": "NSE_FO|B", "segment": "NSE_FO", "research_category": "index_options", "research_tier": "A", "research_score": 88},
        {"instrument_key": "BSE_EQ|C", "segment": "BSE_EQ", "research_category": "bse_cash", "research_tier": "B", "research_score": 60},
        {"instrument_key": "MCX_FO|D", "segment": "MCX_FO", "research_category": "commodity_derivatives", "research_tier": "C", "research_score": 30},
    ]


def test_build_all_market_plan_counts_and_batches() -> None:
    plan = build_all_market_plan(sample_records(), batch_size=2)
    assert plan["total_instruments"] == 4
    assert plan["tier_counts"]["A"] == 2
    assert plan["category_counts"]["index_options"] == 1
    assert plan["batch_counts"]["all"] == 2
    assert plan["batch_counts"]["tier_a"] == 1
    assert plan["instrument_index"]["NSE_EQ|A"]["category"] == "nse_cash"
    assert plan["live_recording_policy"]["direct_all_subscription"] is False
    assert "NSE_EQ" in enabled_market_segments(plan, {"NSE_EQ|A"})
    assert "NSE_FO_INDEX_OPTIONS" in enabled_market_segments(plan, {"NSE_FO|B"})


def test_write_plan_and_apply_config_scope(tmp_path: Path) -> None:
    plan = build_all_market_plan(sample_records(), batch_size=2)
    result = write_all_market_plan(
        plan,
        output_dir=tmp_path / "universe",
        signal_path=tmp_path / "signals" / "all.json",
        batch_root=tmp_path / "batches",
    )
    assert result.full_path.exists()
    assert result.signal_path.exists()
    assert (result.batch_dir / "all" / "batch_0001.json").exists()

    config = tmp_path / "config.yaml"
    config.write_text(json.dumps({"mode": "paper", "instrument_keys": ["OLD"]}), encoding="utf-8")
    _, count = apply_config_scope(plan, config_path=config, scope="tier_a")
    updated = json.loads(config.read_text(encoding="utf-8"))
    assert count == 2
    assert updated["instrument_keys"] == ["NSE_EQ|A", "NSE_FO|B"]
    assert "NSE_EQ" in updated["enabled_market_segments"]
    assert "NSE_FO_INDEX_OPTIONS" in updated["enabled_market_segments"]
    assert updated["recording_universe_policy"]["direct_all_subscription"] is False


def test_batch_helpers() -> None:
    assert batch_count(0, 500) == 0
    assert batch_count(501, 500) == 2
    assert chunks(["a", "b", "c"], 2) == [["a", "b"], ["c"]]
