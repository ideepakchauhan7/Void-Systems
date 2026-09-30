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


def test_every_cell_manifest_names_a_cell_in_its_own_pool_and_a_known_data_quality_route() -> None:
    from strategies import DATA_QUALITY_ROUTES, cell_manifests

    evidence, _ = ranker.load_deduped_evidence_corpus()
    pool_of = {e.name: e.strategy for e in evidence}
    for name, manifest in cell_manifests().items():
        assert pool_of.get(name) in pools_for(manifest["slug"]), name
        assert manifest["data_quality"]["route"] in DATA_QUALITY_ROUTES, name


def _evidence(name: str = "x") -> "ranker.CandidateEvidence":
    return ranker.CandidateEvidence(name=name, source="nowhere.json", sharpe=1.0, net_edge_bps=50.0,
                                    n_observations=100)


def test_a_cell_is_judged_on_its_own_data_quality_route_and_fails_closed(tmp_path) -> None:
    """MFT-185: a platform-wide PARTIAL does not block a cell whose own scoped audit
    is clean; a hold, a missing report or a report for other instruments does."""
    report = tmp_path / "x.dq.json"
    dq = {"route": "historical_lake", "report": str(report), "instruments_file": "u.json"}
    assert ranker.cell_data_quality(_evidence(), {"data_quality": dq}, {})[0] is False  # no report
    report.write_text(json.dumps({"scope": "cell", "classification": "RESEARCH_CLEAN",
                                  "alpha_allowed": True, "instruments_file": "u.json"}))
    assert ranker.cell_data_quality(_evidence(), {"data_quality": dq}, {})[0] is True
    held = {"data_quality": dq, "data_quality_hold": "MFT-179"}
    assert ranker.cell_data_quality(_evidence(), held, {})[0] is False
    other = {"data_quality": {**dq, "instruments_file": "other.json"}}
    assert ranker.cell_data_quality(_evidence(), other, {})[0] is False
    assert ranker.cell_data_quality(_evidence(), {"data_quality": {"route": "?"}}, {})[0] is False


def test_ranking_one_cell_gives_its_row_from_the_full_ranking(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ranker, "alpha_promotion_allowed", lambda _quality: True)
    monkeypatch.setattr(ranker, "cell_data_quality", lambda *_: (True, {"route": "test"}))
    name = "a2mom_12m1_quintile_longonly"
    full = {r["alpha_name"]: r for r in ranker.rank_candidates(report_path=tmp_path / "f.json", emit_log=False)}
    one = ranker.rank_candidates(report_path=tmp_path / "c.json", emit_log=False, strategy="a2_momentum", cell=name)
    assert [r["alpha_name"] for r in one] == [name]
    assert one[0]["deflated_sharpe"]["deflated_probability"] == full[name]["deflated_sharpe"]["deflated_probability"]
    assert one[0]["recommendation"] == full[name]["recommendation"]
