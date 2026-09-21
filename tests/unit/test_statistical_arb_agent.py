from __future__ import annotations

import asyncio
from pathlib import Path

from agents.layer6_strategy.statistical_arb_agent import StatisticalArbAgent
from agents.shared.utils import read_json, write_json


def _write_signals(prices: dict[str, float]) -> None:
    write_json("void-systems/intelligence/agents/signals/signals.json", {"signals": {sym: {"price": px} for sym, px in prices.items()}})


def test_a_real_pairs_research_agent_row_produces_a_non_empty_signal(monkeypatch, tmp_path: Path) -> None:
    """MFT-108's own DoD, verbatim: a real cointegrated pair reaching
    void-systems/research/data/analytics/cointegrated_pairs.json must produce a non-empty
    stat_arb_signals.json entry when its z-score crosses a threshold.

    The row shape here is pairs_research_agent.py's actual output --
    {"pair": [a, b], ...} written as a top-level JSON list, exactly what
    both _analyze_pair() and _structural_fallback() emit and what
    write_report() persists -- not the {"a":..., "b":...} shape the old
    (broken) read expected.
    """
    monkeypatch.chdir(tmp_path)
    write_json(
        "void-systems/research/data/analytics/cointegrated_pairs.json",
        [
            {
                "pair": ["HDFCBANK", "ICICIBANK"],
                "hedge_ratio": 1.0,
                "spread_mean": 0.0,
                "spread_std": 1.0,
                "status": "ACTIVE",
            }
        ],
    )
    # spread = 102.5 - 1.0*100.0 = 2.5; z = (2.5 - 0.0) / 1.0 = 2.5 -- in
    # the ENTER_SHORT_SPREAD band (2.0, 3.5], not the STOP band, so no
    # alert() side effect complicates this test.
    _write_signals({"HDFCBANK": 102.5, "ICICIBANK": 100.0})

    agent = StatisticalArbAgent()
    asyncio.run(agent.run_once())

    result = read_json("void-systems/intelligence/agents/signals/stat_arb_signals.json", None)
    assert result is not None
    assert result["signals"] != []
    signal = result["signals"][0]
    assert signal["pair"] == ["HDFCBANK", "ICICIBANK"]
    assert signal["action"] == "ENTER_SHORT_SPREAD"
    assert signal["z_score"] == 2.5


def test_enter_long_spread_on_a_negative_z_score(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(
        "void-systems/research/data/analytics/cointegrated_pairs.json",
        [{"pair": ["INFY", "TCS"], "hedge_ratio": 1.0, "spread_mean": 0.0, "spread_std": 1.0}],
    )
    # spread = 97.5 - 1.0*100.0 = -2.5; z = -2.5 -- ENTER_LONG_SPREAD band.
    _write_signals({"INFY": 97.5, "TCS": 100.0})

    agent = StatisticalArbAgent()
    asyncio.run(agent.run_once())

    result = read_json("void-systems/intelligence/agents/signals/stat_arb_signals.json", None)
    assert result["signals"][0]["action"] == "ENTER_LONG_SPREAD"


def test_a_pair_missing_from_prices_is_skipped_not_crashed(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    write_json(
        "void-systems/research/data/analytics/cointegrated_pairs.json",
        [{"pair": ["UNKNOWN_A", "UNKNOWN_B"], "hedge_ratio": 1.0}],
    )
    _write_signals({})

    agent = StatisticalArbAgent()
    asyncio.run(agent.run_once())

    result = read_json("void-systems/intelligence/agents/signals/stat_arb_signals.json", None)
    assert result["signals"] == []


def test_the_defensive_a_b_fallback_still_works_for_a_row_with_no_pair_key(monkeypatch, tmp_path: Path) -> None:
    """The old {"a": ..., "b": ...} read stays as a fallback for a row
    shape no producer in this repo writes today -- pinned so it is not
    silently deleted as apparently-dead code."""
    monkeypatch.chdir(tmp_path)
    write_json(
        "void-systems/research/data/analytics/cointegrated_pairs.json",
        [{"a": "SBIN", "b": "AXISBANK", "hedge_ratio": 1.0, "spread_mean": 0.0, "spread_std": 1.0}],
    )
    _write_signals({"SBIN": 102.5, "AXISBANK": 100.0})

    agent = StatisticalArbAgent()
    asyncio.run(agent.run_once())

    result = read_json("void-systems/intelligence/agents/signals/stat_arb_signals.json", None)
    assert result["signals"][0]["pair"] == ["SBIN", "AXISBANK"]
    assert result["signals"][0]["action"] == "ENTER_SHORT_SPREAD"
