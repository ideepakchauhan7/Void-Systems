"""MFT-185: strategies are independent, each with its own pipeline folder."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import agents.research.alpha_candidate_ranker as ranker
from strategies import ROOT, load, pools_for, slug_for_pool

REPO = Path(__file__).resolve().parents[2]


def test_every_corpus_document_belongs_to_exactly_one_registered_strategy() -> None:
    """Replaces MFT-016's frozen family count. A new study label lands in no
    strategy until someone adds `research/strategies/<slug>/strategy.json`."""
    evidence, _ = ranker.load_deduped_evidence_corpus()
    unclaimed = sorted({e.strategy for e in evidence if slug_for_pool(e.strategy) is None})
    assert not unclaimed, f"no strategy claims these pools: {unclaimed}"
    claims = [pool for m in load().values() for pool in m["pools"]]
    assert len(claims) == len(set(claims)), "a pool is claimed by two strategies"


def test_every_manifest_names_studies_that_exist() -> None:
    for slug, manifest in load().items():
        assert manifest["slug"] == slug and manifest["pools"] and manifest["studies"], slug
        for study in manifest["studies"]:
            assert (REPO / study).is_file(), f"{slug}: {study}"


def test_required_probability_does_not_depend_on_how_many_strategies_exist() -> None:
    assert ranker.MIN_DEFLATED_PROBABILITY == 0.95
    assert not hasattr(ranker, "FROZEN_HYPOTHESIS_FAMILY_COUNT")


@pytest.mark.parametrize("slug", ["a2_momentum", "a8_pead"])
def test_ranking_one_strategy_gives_the_same_rows_as_the_full_ranking(slug, tmp_path, monkeypatch) -> None:
    """The independence claim itself: nothing outside a strategy's own documents
    moves its score, gates or recommendation."""
    monkeypatch.setattr(ranker, "alpha_promotion_allowed", lambda _quality: True)
    full = ranker.rank_candidates(report_path=tmp_path / "full.json", emit_log=False)
    one = ranker.rank_candidates(report_path=tmp_path / "one.json", emit_log=False, strategy=slug)
    pools = pools_for(slug)
    expected = {r["alpha_name"]: r for r in full
                if r["deflated_sharpe"]["strategy"] in pools}
    assert expected and {r["alpha_name"] for r in one} == set(expected)
    for row in one:
        other = expected[row["alpha_name"]]
        for key in ("recommendation", "gates_passed", "failed_gates"):
            assert row[key] == other[key], (row["alpha_name"], key)
        assert row["deflated_sharpe"]["deflated_probability"] == other["deflated_sharpe"]["deflated_probability"]
