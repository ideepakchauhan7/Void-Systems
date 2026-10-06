from __future__ import annotations

from agents.research.alpha_candidate_ranker import (
    MIN_NET_EDGE_BPS,
    CandidateEvidence,
    alpha_promotion_allowed,
    candidate_scoped_promotion_allowed,
    evaluate_gates,
    load_deduped_evidence_corpus,
    load_evidence,
    recommend,
    _resolve_trial_pool,
)
from agents.research.risk_cost_gates import evaluate_risk_cost_gates


def passing_evidence(**overrides) -> CandidateEvidence:
    """A candidate that clears every gate; tests override one field at a time to
    prove each gate is independently binding."""
    defaults = dict(
        name="alpha_good",
        source="void-systems/research/data/analytics/backtest_alpha_good_20260830.json",
        sharpe=2.0,
        net_edge_bps=18.0,
        n_observations=500,
        skewness=0.0,
        kurtosis=3.0,
        train_sharpe=2.0,
        test_sharpe=1.9,
        purged=True,
        embargo_bars=5,
        signal_half_life_minutes=30.0,
        holding_period_minutes=45.0,
        capacity_inr=5_000_000.0,
        # Capacity is judged against the book it was tested at, per leg where the
        # book reports its breadth. A bare capacity figure is no longer evidence
        # of tradability.
        gross_notional=50_000_000.0,
        instruments_held=50,
        # And a long-only book must beat a passive hold of its own universe --
        # silence here is what let A2b report an inherited breadth premium as
        # selection alpha.
        universe_benchmark={"applicable": True, "excess_annual_bps": 900.0, "t_stat": 3.1},
        era_stability={"applicable": True, "statistic": "spread",
                       "early": {"t_stat": 3.4}, "late": {"t_stat": 3.9}},
        point_in_time=True,
    )
    defaults.update(overrides)
    return CandidateEvidence(**defaults)


def strong_deflated(probability: float = 0.99) -> dict:
    return {
        "deflated_probability": probability,
        "benchmark_sharpe_from_selection_bias": 0.4,
        "n_trials_screened": 12,
    }


def gate_by_name(gates, name):
    return next(gate for gate in gates if gate.name == name)


def test_all_gates_pass_for_complete_evidence() -> None:
    gates = evaluate_gates(passing_evidence(), strong_deflated())
    assert all(gate.passed for gate in gates), [g.as_dict() for g in gates if not g.passed]
    assert recommend(gates) == "PAPER_TRADE"


def test_current_documents_fail_closed_without_drawdown_and_cost_stress_evidence() -> None:
    evidence = passing_evidence(
        generated_at="2026-10-01T12:00:00+05:30",
        deflation_series={"basis": "absolute returns", "sharpe": 0.2, "n": 50,
                          "skewness": 0., "kurtosis": 3., "std_per_observation": 0.02},
    )
    gates = evaluate_risk_cost_gates(evidence, {
        "deflated_probability": 0.99,
        "benchmark_sharpe_from_selection_bias": 0.1,
        "required_probability": 0.95,
    })
    assert [gate.name for gate in gates] == ["drawdown", "cost_stress"]
    assert not any(gate.passed for gate in gates)


def test_net_edge_below_threshold_blocks_promotion() -> None:
    # The desk's design rule: below ~10bps the edge is noise after costs.
    gates = evaluate_gates(passing_evidence(net_edge_bps=MIN_NET_EDGE_BPS - 0.1), strong_deflated())
    assert not gate_by_name(gates, "net_edge_bps").passed
    assert recommend(gates) != "PAPER_TRADE"


def test_missing_net_edge_fails_closed() -> None:
    # Absence of evidence must fail, not default to permissive.
    gates = evaluate_gates(passing_evidence(net_edge_bps=None), strong_deflated())
    assert not gate_by_name(gates, "net_edge_bps").passed


def test_high_raw_sharpe_cannot_buy_past_a_weak_deflated_sharpe() -> None:
    # The central fix: a spectacular raw Sharpe found by screening many
    # candidates is not promotable on its own.
    gates = evaluate_gates(passing_evidence(sharpe=4.0), strong_deflated(probability=0.42))
    assert not gate_by_name(gates, "deflated_sharpe").passed
    assert recommend(gates) != "PAPER_TRADE"


def test_unpurged_walk_forward_is_rejected() -> None:
    gates = evaluate_gates(passing_evidence(purged=False), strong_deflated())
    assert not gate_by_name(gates, "purged_walk_forward").passed


def test_purged_without_embargo_is_rejected() -> None:
    # Purging alone still leaks across the train/test boundary.
    gates = evaluate_gates(passing_evidence(embargo_bars=0), strong_deflated())
    assert not gate_by_name(gates, "purged_walk_forward").passed
    gates_missing = evaluate_gates(passing_evidence(embargo_bars=None), strong_deflated())
    assert not gate_by_name(gates_missing, "purged_walk_forward").passed


def test_walk_forward_decay_is_rejected() -> None:
    # Test Sharpe collapsing versus train is the classic overfit signature.
    gates = evaluate_gates(passing_evidence(train_sharpe=2.0, test_sharpe=0.5), strong_deflated())
    assert not gate_by_name(gates, "purged_walk_forward").passed
    # A mild decay inside tolerance still passes.
    gates_ok = evaluate_gates(passing_evidence(train_sharpe=2.0, test_sharpe=1.5), strong_deflated())
    assert gate_by_name(gates_ok, "purged_walk_forward").passed


def test_small_sample_is_rejected() -> None:
    gates = evaluate_gates(passing_evidence(n_observations=20), strong_deflated())
    assert not gate_by_name(gates, "sample_size").passed


def test_holding_period_far_beyond_half_life_is_rejected() -> None:
    # Holding 8 hours on a signal that half-lives in 5 minutes is trading noise.
    gates = evaluate_gates(
        passing_evidence(signal_half_life_minutes=5.0, holding_period_minutes=480.0), strong_deflated()
    )
    assert not gate_by_name(gates, "signal_half_life").passed


def test_missing_capacity_and_point_in_time_are_rejected() -> None:
    assert not gate_by_name(evaluate_gates(passing_evidence(capacity_inr=None), strong_deflated()), "capacity").passed
    assert not gate_by_name(evaluate_gates(passing_evidence(capacity_inr=0.0), strong_deflated()), "capacity").passed
    assert not gate_by_name(evaluate_gates(passing_evidence(point_in_time=False), strong_deflated()), "point_in_time").passed


def test_recommendation_tiers() -> None:
    # One or two failures is MORE_RESEARCH; wholesale failure is REJECT.
    one_failure = evaluate_gates(passing_evidence(capacity_inr=None), strong_deflated())
    assert recommend(one_failure) == "MORE_RESEARCH"

    empty = CandidateEvidence(name="bare", source="x")
    assert recommend(evaluate_gates(empty, strong_deflated(probability=0.1))) == "REJECT"


def test_load_evidence_defaults_are_not_permissive() -> None:
    # A backtest document carrying none of the required evidence must produce a
    # candidate that fails every evidence gate rather than one that looks clean.
    evidence = load_evidence({"alpha_name": "sparse", "sharpe_ratio": 3.0}, "void-systems/research/data/analytics/backtest_sparse.json")
    assert evidence.net_edge_bps is None
    assert evidence.n_observations is None
    assert evidence.purged is False
    assert evidence.embargo_bars is None
    assert evidence.capacity_inr is None
    assert evidence.point_in_time is False

    gates = evaluate_gates(evidence, strong_deflated())
    failed = {gate.name for gate in gates if not gate.passed}
    assert {"net_edge_bps", "sample_size", "purged_walk_forward", "capacity", "point_in_time"} <= failed
    assert recommend(gates) == "REJECT"


def test_load_evidence_reads_full_document() -> None:
    evidence = load_evidence(
        {
            "alpha_name": "pairs_banks",
            "sharpe_ratio": 1.8,
            "net_edge_bps": 14.2,
            "n_observations": 640,
            "return_skewness": -0.3,
            "return_kurtosis": 4.1,
            "walk_forward": {"train_sharpe": 1.9, "test_sharpe": 1.7, "purged": True, "embargo_bars": 10},
            "signal_half_life_minutes": 25.0,
            "holding_period_minutes": 40.0,
            "capacity_inr": 12_000_000.0,
            "gross_notional": 50_000_000.0,
            "instruments_held": 20,
            "universe_benchmark": {"applicable": True, "excess_annual_bps": 900.0, "t_stat": 3.1},
            "era_stability": {"applicable": True, "statistic": "spread",
                              "early": {"t_stat": 3.4}, "late": {"t_stat": 3.9}},
            "point_in_time_data": True,
        },
        "void-systems/research/data/analytics/backtest_pairs_banks.json",
    )
    assert evidence.name == "pairs_banks"
    assert evidence.net_edge_bps == 14.2
    assert evidence.embargo_bars == 10
    assert evidence.purged is True
    assert evidence.point_in_time is True
    assert all(gate.passed for gate in evaluate_gates(evidence, strong_deflated()))


def test_data_quality_gate_still_governs() -> None:
    assert alpha_promotion_allowed({"classification": "RESEARCH_CLEAN", "alpha_allowed": True})
    assert not alpha_promotion_allowed({"classification": "RESEARCH_CLEAN", "alpha_allowed": False})
    assert not alpha_promotion_allowed({"classification": "PARTIAL", "alpha_allowed": True})
    assert not alpha_promotion_allowed({})


def test_candidate_scope_requires_unchanged_protocol_and_evidence(tmp_path) -> None:
    import hashlib

    protocol = tmp_path / "protocol.json"
    evidence_path = tmp_path / "backtest_x.json"
    protocol.write_text("{}", encoding="utf-8")
    evidence_path.write_text("{}", encoding="utf-8")
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    evidence = CandidateEvidence(name="x", source=str(evidence_path))
    report = {
        "global_platform_quality_remains_binding": True,
        "protocol_path": str(protocol),
        "protocol_sha256": digest(protocol),
        "candidates": {"x": {
            "classification": "RESEARCH_CLEAN",
            "alpha_allowed": True,
            "evidence_path": str(evidence_path),
            "evidence_sha256": digest(evidence_path),
        }},
    }

    assert candidate_scoped_promotion_allowed(evidence, report)[0]
    evidence_path.write_text('{"changed": true}', encoding="utf-8")
    assert not candidate_scoped_promotion_allowed(evidence, report)[0]


def test_ranker_prefers_the_historical_gate_over_the_live_session_gate() -> None:
    # Backtests consume historical candles, so the historical lake's gate is the
    # one that governs them. The live tick gate audits today's capture and cannot
    # vouch for a backtest, so it must sit strictly lower in precedence.
    from agents.research.alpha_candidate_ranker import DATA_QUALITY_PATHS

    paths = [str(p) for p in DATA_QUALITY_PATHS]
    historical = [i for i, p in enumerate(paths) if "historical" in p]
    live = [i for i, p in enumerate(paths) if "historical" not in p]
    assert historical and live
    assert max(historical) < min(live)


# ---------------------------------------------------------------------------
# Hypothesis families and the two-part multiplicity correction (Move 3)
# ---------------------------------------------------------------------------


def test_the_family_comes_from_the_declared_study_name() -> None:
    from agents.research.alpha_candidate_ranker import strategy_key

    data = {"study": {"study": "A4 same-sector pairs, NIFTY 50 daily panel"}}
    assert strategy_key(data, "a4pairs_screen5_lb20_z25") == "A4 same-sector pairs, NIFTY 50 daily panel"


def test_an_explicit_strategy_field_wins_over_the_legacy_label_and_the_study_name() -> None:
    from agents.research.alpha_candidate_ranker import strategy_key

    legacy = {"study": {"study": "A4 pairs", "hypothesis_family": "pairs-mean-reversion"}}
    assert strategy_key(legacy, "a4pairs_x") == "pairs-mean-reversion"
    assert strategy_key({"study": {**legacy["study"], "strategy": "a4_pairs"}}, "a4pairs_x") == "a4_pairs"


def test_documents_predating_the_study_block_fall_back_to_the_name_prefix() -> None:
    """Eighteen A1/A1b documents have no study block. They must still land in a
    family rather than all sharing one bucket, which would recreate the pooled
    dispersion this change exists to remove."""
    from agents.research.alpha_candidate_ranker import strategy_key

    assert strategy_key({}, "cash50_overnight_uncond") == "cash50"
    assert strategy_key({}, "indexfut_overnight_momo") == "indexfut"
    assert strategy_key({"study": "not a dict"}, "indexproxy_intraday_revert") == "indexproxy"


def test_a_blank_declared_family_falls_back_rather_than_grouping_everything() -> None:
    from agents.research.alpha_candidate_ranker import strategy_key

    assert strategy_key({"study": {"study": "   "}}, "a3rev_ret1d_zscore") == "a3rev"


def test_the_gate_judges_against_the_required_probability_it_is_given() -> None:
    from agents.research.alpha_candidate_ranker import CandidateEvidence, evaluate_gates

    evidence = CandidateEvidence(name="x", source="s", strategy="f", sharpe=1.0)
    deflated = {
        "deflated_probability": 0.97,
        "benchmark_sharpe_from_selection_bias": 0.3,
        "required_probability": 0.995,
        "n_trials_screened": 12,
        "strategy": "f",
    }
    gate = next(g for g in evaluate_gates(evidence, deflated) if g.name == "deflated_sharpe")

    assert not gate.passed
    assert "12 trials of strategy 'f'" in gate.detail


def test_a_missing_required_probability_falls_back_to_the_base_not_to_zero() -> None:
    """A document written before this change must not become trivially passable."""
    from agents.research.alpha_candidate_ranker import (
        MIN_DEFLATED_PROBABILITY,
        CandidateEvidence,
        evaluate_gates,
    )

    evidence = CandidateEvidence(name="x", source="s", strategy="f", sharpe=1.0)
    below = next(g for g in evaluate_gates(
        evidence, {"deflated_probability": MIN_DEFLATED_PROBABILITY - 0.01}) if g.name == "deflated_sharpe")
    at = next(g for g in evaluate_gates(
        evidence, {"deflated_probability": MIN_DEFLATED_PROBABILITY}) if g.name == "deflated_sharpe")

    assert not below.passed
    assert at.passed


# ---------------------------------------------------------------------------
# Capacity must be survivable, not merely reported (gate defect #2)
# ---------------------------------------------------------------------------


def _ev(**kw):
    from agents.research.alpha_candidate_ranker import CandidateEvidence
    base = dict(name="x", source="s", strategy="f", sharpe=1.0)
    base.update(kw)
    return CandidateEvidence(**base)


def _gate(evidence, name, deflated=None):
    from agents.research.alpha_candidate_ranker import evaluate_gates
    return next(g for g in evaluate_gates(evidence, deflated or {}) if g.name == name)


def test_capacity_far_below_the_book_now_fails() -> None:
    """The A2b case. INR 7,242 of capacity against a INR 50M book used to PASS on
    `capacity_inr > 0` -- a strategy that cannot absorb one order was being called
    tradable."""
    gate = _gate(_ev(capacity_inr=7_242.0, gross_notional=50_000_000.0), "capacity")
    assert not gate.passed


def test_capacity_is_judged_per_leg_when_the_book_reports_its_breadth() -> None:
    """A 500-name book never puts the whole gross through one name, so the exact
    test is gross/K -- and for a one-name book that is the whole gross."""
    wide = _gate(_ev(capacity_inr=1_000_000.0, gross_notional=50_000_000.0,
                     instruments_held=100), "capacity")
    narrow = _gate(_ev(capacity_inr=1_000_000.0, gross_notional=50_000_000.0,
                       instruments_held=1), "capacity")
    assert wide.passed and not narrow.passed


def test_the_exact_test_can_be_stricter_than_the_fallback() -> None:
    """Move 1c in miniature: a single-instrument book passes the 2%-of-book
    fallback and fails the per-leg truth. The fallback must never be treated as
    the answer when the exact one is available."""
    evidence = dict(capacity_inr=755_507.0, gross_notional=10_000_000.0)
    assert _gate(_ev(**evidence), "capacity").passed
    assert not _gate(_ev(**evidence, instruments_held=1), "capacity").passed


# --- the breadth-aware capacity figure (2026-09-04) ---------------------------


def test_a_broad_book_is_judged_after_trimming_its_thinnest_legs() -> None:
    """The minimum over every leg describes a book's single worst name, not the
    book, and it penalises breadth: a 300-name book is likelier to contain one
    thin name than a 30-name one, so diversifying scored worse. A2c's momentum and
    A8's drift both failed on one name out of several hundred."""
    gate = _gate(_ev(capacity_inr=39_104.0, capacity_trimmed_inr=450_000.0,
                     capacity_legs_measured=356, capacity_untradable_fraction=0.10,
                     gross_notional=50_000_000.0, instruments_held=357), "capacity")
    assert gate.passed
    # The strict figure stays visible so the loosening is never invisible.
    assert "39,104" in gate.detail


def test_a_narrow_book_keeps_the_strict_minimum() -> None:
    """With ten legs a decile is one leg, and dropping it is a change to the
    strategy rather than a trim of its tail. A pair especially is only as tradable
    as its least liquid side."""
    gate = _gate(_ev(capacity_inr=100_000.0, capacity_trimmed_inr=9_000_000.0,
                     capacity_legs_measured=2, capacity_untradable_fraction=0.10,
                     gross_notional=10_000_000.0, instruments_held=2), "capacity")
    assert not gate.passed


def test_a_document_without_the_trimmed_field_is_judged_as_before() -> None:
    """Every result recorded before this change must keep its verdict; rescoring
    history silently is how a trial record stops meaning anything."""
    gate = _gate(_ev(capacity_inr=7_242.0, gross_notional=50_000_000.0,
                     instruments_held=100), "capacity")
    assert not gate.passed


def test_trimming_cannot_rescue_a_book_that_is_untradable_throughout() -> None:
    """The loosening is bounded: allowing a decile to be undeliverable does not
    help when the whole book is thin."""
    gate = _gate(_ev(capacity_inr=400.0, capacity_trimmed_inr=616.0,
                     capacity_legs_measured=556, capacity_untradable_fraction=0.10,
                     gross_notional=50_000_000.0, instruments_held=300), "capacity")
    assert not gate.passed


def test_capacity_without_a_book_size_cannot_be_judged() -> None:
    """A number with nothing to compare it against is not evidence of tradability."""
    assert not _gate(_ev(capacity_inr=5_000_000.0), "capacity").passed


def test_a_missing_capacity_still_fails() -> None:
    assert not _gate(_ev(gross_notional=50_000_000.0), "capacity").passed


# ---------------------------------------------------------------------------
# Own-universe benchmark (gate defect #5)
# ---------------------------------------------------------------------------


def test_silence_about_the_universe_benchmark_fails() -> None:
    """Silence is what produced A2b: a 500-name equal-weighted book scored
    against NIFTY 50, with ~860 bps/yr of inherited breadth premium reported as
    selection alpha."""
    gate = _gate(_ev(), "universe_benchmark")
    assert not gate.passed
    assert "did not state" in gate.detail


def test_a_neutral_book_may_declare_the_benchmark_inapplicable() -> None:
    """A dollar-neutral book has no meaningful passive-hold comparison. That is a
    declaration the author makes, not something the gate infers."""
    gate = _gate(_ev(universe_benchmark={"applicable": False, "reason": "dollar-neutral"}),
                 "universe_benchmark")
    assert gate.passed and "dollar-neutral" in gate.detail


def test_declaring_it_applicable_without_the_numbers_fails() -> None:
    assert not _gate(_ev(universe_benchmark={"applicable": True}), "universe_benchmark").passed


def test_beating_the_universe_significantly_passes() -> None:
    gate = _gate(_ev(universe_benchmark={"applicable": True, "excess_annual_bps": 1009.0,
                                         "t_stat": 2.74}), "universe_benchmark")
    assert gate.passed


def test_beating_the_universe_insignificantly_fails() -> None:
    """A2c's actual finding at tradable size: +547 bps/yr at t = 1.36 is not
    distinguishable from holding the universe."""
    gate = _gate(_ev(universe_benchmark={"applicable": True, "excess_annual_bps": 547.0,
                                         "t_stat": 1.36}), "universe_benchmark")
    assert not gate.passed


def test_losing_to_the_universe_fails_however_significant() -> None:
    """Move 1c: overnight-only gives up the intraday segment, so it trails
    buy-and-hold. A large negative excess must not pass on magnitude."""
    gate = _gate(_ev(universe_benchmark={"applicable": True, "excess_annual_bps": -413.3,
                                         "t_stat": -3.0}), "universe_benchmark")
    assert not gate.passed


# ---------------------------------------------------------------------------
# Gate defects #3, #4, #6, #7 (2026-09-04)
# ---------------------------------------------------------------------------


def test_a_one_session_hold_still_faces_the_ten_bps_design_rule() -> None:
    """Nothing about short-horizon judgement changes: 6.5%/252 is 2.6 bps, so the
    design rule binds and A3's +9.14 still fails exactly as it did."""
    from agents.research.alpha_candidate_ranker import required_net_edge_bps

    required, _ = required_net_edge_bps(375.0)
    assert required == 10.0
    assert not _gate(_ev(net_edge_bps=9.14, holding_period_minutes=375.0), "net_edge_bps").passed
    assert _gate(_ev(net_edge_bps=10.5, holding_period_minutes=375.0), "net_edge_bps").passed


def test_a_quarter_long_hold_must_beat_a_quarter_of_the_risk_free_rate() -> None:
    """The defect: a round trip held for months clears 10 bps by accident. A2
    reported +879 bps and A3 +9.14 and they sat side by side as though they were
    the same kind of number."""
    from agents.research.alpha_candidate_ranker import required_net_edge_bps

    required, _ = required_net_edge_bps(60 * 375.0)
    assert 150.0 < required < 160.0
    # A8's h60_graded_neutral: +110.61 bps over a 60-session hold.
    assert not _gate(_ev(net_edge_bps=110.61, holding_period_minutes=60 * 375.0),
                     "net_edge_bps").passed


def test_the_hurdle_rises_monotonically_with_the_holding_period() -> None:
    from agents.research.alpha_candidate_ranker import required_net_edge_bps

    hurdles = [required_net_edge_bps(n * 375.0)[0] for n in (1, 5, 21, 60, 252)]
    assert hurdles == sorted(hurdles)


def test_a_document_without_a_holding_period_keeps_the_flat_rule() -> None:
    assert _gate(_ev(net_edge_bps=11.0), "net_edge_bps").passed


def test_a_monthly_strategy_is_no_longer_failed_for_being_monthly() -> None:
    """The defect: MIN_OBSERVATIONS = 100 needed ~17 years at monthly cadence, so
    every monthly strategy failed automatically whatever its merit. A2's 70
    rebalances over five out-of-sample years is real evidence."""
    assert _gate(_ev(n_observations=70, test_span_years=5.4), "sample_size").passed


def test_many_trades_crammed_into_a_short_window_now_fail() -> None:
    """The other half, and the reason this is not simply a loosening: the old rule
    passed 5,000 trades inside one month."""
    assert not _gate(_ev(n_observations=5000, test_span_years=0.1), "sample_size").passed


def test_a_handful_of_trades_still_fails() -> None:
    """A three-trade backtest can post a Sharpe of 11; the floor still exists."""
    assert not _gate(_ev(n_observations=3, test_span_years=9.0), "sample_size").passed


def test_a_dense_short_sample_can_pass_on_decision_dates() -> None:
    """Gate defect #10. The expired-options record is 23 months, so walk-forward
    leaves ~11 out-of-sample months and NO F&O study could ever reach 3.0 years.
    A strategy deciding on nearly every session of a year-plus is evidence of a
    different shape, not less evidence."""
    assert _gate(_ev(n_observations=900, test_span_years=1.3,
                     independent_observations=240), "sample_size").passed


def test_the_one_year_floor_cannot_be_bought_with_decisions() -> None:
    """The half that keeps this from being a plain loosening. 5,000 trades inside
    one month still fails, and now it fails even if every one of them was a
    distinct decision -- the floor has no appeal route."""
    assert not _gate(_ev(n_observations=5000, test_span_years=0.1,
                         independent_observations=5000), "sample_size").passed


def test_a_sparse_short_sample_still_fails() -> None:
    """A monthly book over 18 months has 18 decisions. Span is the right question
    to ask of it, and the decision-date route must not answer a different one."""
    assert not _gate(_ev(n_observations=60, test_span_years=1.5,
                         independent_observations=18), "sample_size").passed


def test_pooled_trips_cannot_open_the_short_span_route() -> None:
    """A8's 6,975 per-name round trips cluster into a few dozen reporting seasons.
    The route is keyed to independent_observations for exactly this reason, so a
    large n_observations with a small decision count must not pass."""
    assert not _gate(_ev(n_observations=6975, test_span_years=1.5,
                         independent_observations=40), "sample_size").passed


def test_a_short_span_document_that_is_silent_on_decision_dates_fails() -> None:
    """Silence fails, as it does for point_in_time, universe_benchmark and
    era_stability. A study must state its decision count to use the route."""
    assert not _gate(_ev(n_observations=900, test_span_years=1.3), "sample_size").passed


def test_a_document_without_a_span_keeps_the_rule_it_was_written_under() -> None:
    """Re-ranking history must not silently move a recorded verdict."""
    assert not _gate(_ev(n_observations=70), "sample_size").passed
    assert _gate(_ev(n_observations=140), "sample_size").passed


def test_the_deflated_sharpe_is_given_independent_periods_when_reported() -> None:
    """A8 handed it 6,975 pooled per-name trips clustered into a few dozen
    reporting seasons and got P = 1.0000. The confidence was the count."""
    from agents.research.alpha_candidate_ranker import deflation_observations

    assert deflation_observations(_ev(n_observations=6975, independent_observations=39)) == 39


def test_the_raw_count_stands_when_no_cluster_count_is_reported() -> None:
    """Inventing a smaller number would be as unfounded as trusting the larger."""
    from agents.research.alpha_candidate_ranker import deflation_observations

    assert deflation_observations(_ev(n_observations=6975)) == 6975


def test_clustering_makes_the_correction_harder_not_easier() -> None:
    """The whole point of #6: fewer independent periods must lower the
    probability, never raise it."""
    from agents.research.alpha_statistics import evaluate_deflated_sharpe

    trials = [0.8, 0.9, 2.2, 1.3, 0.2, 1.5, 1.6, 1.6, -0.2, 1.8, 1.2, 2.0]
    pooled = evaluate_deflated_sharpe(1.59, trials, 6975, 0.8, 7.1).deflated_probability
    clustered = evaluate_deflated_sharpe(1.59, trials, 39, 0.8, 7.1).deflated_probability
    assert clustered < pooled


def test_an_event_book_is_benchmarked_over_the_sessions_it_was_invested() -> None:
    """A8's long-only cells "lost" by 1,584-2,969 bps/yr, most of which was the
    days they were in cash while the benchmark was fully invested."""
    gate = _gate(_ev(universe_benchmark={
        "applicable": True, "excess_annual_bps": -2148.0, "t_stat": -2.9,
        "book_exposed_fraction": 0.31,
        "excess_annual_bps_while_exposed": 640.0, "t_stat_while_exposed": 2.4,
    }), "universe_benchmark")
    assert gate.passed
    # The unadjusted figure stays visible, so poor deployment cannot hide.
    assert "-2148" in gate.detail.replace("\u2212", "-") or "2148" in gate.detail


def test_a_book_that_loses_while_invested_still_fails() -> None:
    """Exposure-matching is not an excuse; it is a like-for-like comparison."""
    assert not _gate(_ev(universe_benchmark={
        "applicable": True, "excess_annual_bps": -2000.0, "t_stat": -3.0,
        "book_exposed_fraction": 0.31,
        "excess_annual_bps_while_exposed": -400.0, "t_stat_while_exposed": -2.2,
    }), "universe_benchmark").passed


def test_an_always_invested_book_is_judged_exactly_as_before() -> None:
    """A2b's case: fully deployed, so there is nothing to exposure-match and the
    original comparison is the right one."""
    assert not _gate(_ev(universe_benchmark={
        "applicable": True, "excess_annual_bps": 547.0, "t_stat": 1.36,
    }), "universe_benchmark").passed


# ---------------------------------------------------------------------------
# Gate defect #9: era stability (2026-09-04)
# ---------------------------------------------------------------------------


def test_silence_about_era_stability_fails() -> None:
    """A8 reached 7/8 failing only point_in_time, so fixing survivorship would
    have promoted it -- while A8b had already shown its drift lives almost
    entirely after 2020. No gate asked. Silence has to fail, or this one is
    decorative."""
    assert not _gate(_ev(), "era_stability").passed


def test_an_effect_confined_to_one_era_fails() -> None:
    """A8's actual numbers: the pre-2020 half carries t = 0.95 at the horizon it
    trades, against 7.04 after."""
    gate = _gate(_ev(era_stability={
        "applicable": True, "statistic": "drift spread",
        "early": {"t_stat": 0.95}, "late": {"t_stat": 7.04},
    }), "era_stability")
    assert not gate.passed
    assert "0.95" in gate.detail


def test_an_effect_present_in_both_halves_passes() -> None:
    """A t-statistic scales with the square root of the sample, so an effect
    genuinely significant overall should read well above 2 in each half."""
    assert _gate(_ev(era_stability={
        "applicable": True, "statistic": "drift spread",
        "early": {"t_stat": 4.1}, "late": {"t_stat": 3.6},
    }), "era_stability").passed


def test_the_weaker_era_is_what_is_judged_not_the_average() -> None:
    """Averaging is exactly how A8's 1.736 walk-forward retention coexisted with a
    null early era."""
    assert not _gate(_ev(era_stability={
        "applicable": True, "early": {"t_stat": -1.0}, "late": {"t_stat": 9.0},
    }), "era_stability").passed


def test_a_study_may_declare_the_test_inapplicable_with_a_reason() -> None:
    gate = _gate(_ev(era_stability={"applicable": False, "reason": "23 months of history"}),
                 "era_stability")
    assert gate.passed and "23 months" in gate.detail


def test_declaring_it_applicable_without_reporting_it_fails() -> None:
    assert not _gate(_ev(era_stability={"applicable": True}), "era_stability").passed


def test_a_candidate_failing_only_survivorship_is_no_longer_one_gate_from_promotion() -> None:
    """The concrete reason this gate exists. Before it, A8 sat at 7/8 with
    point_in_time as the sole blocker."""
    from agents.research.alpha_candidate_ranker import evaluate_gates

    gates = evaluate_gates(_ev(net_edge_bps=1000.0, n_observations=500, test_span_years=5.0,
                               purged=True, embargo_bars=5, train_sharpe=1.0, test_sharpe=1.5,
                               signal_half_life_minutes=8000.0, holding_period_minutes=7500.0,
                               capacity_inr=5e6, gross_notional=5e7, instruments_held=10,
                               universe_benchmark={"applicable": False, "reason": "long/short"},
                               point_in_time=True), {"deflated_probability": 1.0,
                                                     "required_probability": 0.99})
    failed = [g.name for g in gates if not g.passed]
    assert failed == ["era_stability"]


def test_stable_positive_eras_pass_when_pooled_effect_exists_and_they_do_not_differ() -> None:
    gate = _gate(_ev(era_stability={
        "applicable": True, "statistic": "selection excess",
        "early": {"mean_bps": 77.0, "t_stat": 2.12, "n_periods": 61},
        "late": {"mean_bps": 67.3, "t_stat": 2.59, "n_periods": 61},
    }), "era_stability")
    assert gate.passed
    assert "pooled effect" in gate.detail


def test_same_sign_but_weak_pooled_effect_still_fails_corrected_era_gate() -> None:
    gate = _gate(_ev(era_stability={
        "applicable": True, "statistic": "selection excess",
        "early": {"mean_bps": 10.0, "t_stat": 0.5, "n_periods": 61},
        "late": {"mean_bps": 10.0, "t_stat": 0.5, "n_periods": 61},
    }), "era_stability")
    assert not gate.passed
    assert "pooled effect" in gate.detail


def test_sign_flip_fails_corrected_era_gate_even_when_eras_do_not_differ() -> None:
    gate = _gate(_ev(era_stability={
        "applicable": True, "statistic": "selection excess",
        "early": {"mean_bps": 50.0, "t_stat": 2.5, "n_periods": 61},
        "late": {"mean_bps": -50.0, "t_stat": -2.5, "n_periods": 61},
    }), "era_stability")
    assert not gate.passed


def test_old_era_documents_without_means_keep_the_legacy_rule() -> None:
    gate = _gate(_ev(era_stability={
        "applicable": True, "early": {"t_stat": 2.1}, "late": {"t_stat": 2.2},
    }), "era_stability")
    assert gate.passed
    assert "weaker era" in gate.detail


# ---------------------------------------------------------------------------
# GATE DEFECT #11 -- a one-trial family has a benchmark of zero, so relabelling
# a document was a mechanical way past the deflated Sharpe.
# ---------------------------------------------------------------------------


def test_a_confirmation_naming_an_absent_parent_fails_rather_than_pooling_alone() -> None:
    """Silence about lineage means "independent hypothesis". NAMING a parent that
    is not in the corpus is different: the pool it asks to be judged against
    cannot be built, and falling back to its own one-trial family is exactly the
    permissive default this gate set refuses."""
    evidence = passing_evidence(confirms="a8pead_h5_graded_neutral")
    deflated = dict(strong_deflated(0.9999))
    deflated["lineage_error"] = (
        "declares confirms='a8pead_h5_graded_neutral', but no document with that "
        "alpha_name is in the corpus")
    gate = gate_by_name(evaluate_gates(evidence, deflated), "deflated_sharpe")
    assert not gate.passed
    assert "confirms" in gate.detail


def test_a_lineage_failure_does_not_suppress_the_other_gates() -> None:
    """The gates are independently mandatory; a lineage failure must fail ONE of
    them, not short-circuit the rest."""
    evidence = passing_evidence(confirms="missing_parent")
    deflated = dict(strong_deflated(0.9999))
    deflated["lineage_error"] = "parent absent"
    gates = evaluate_gates(evidence, deflated)
    names = [g.name for g in gates]
    for required in ("net_edge_bps", "purged_walk_forward", "sample_size",
                     "capacity", "point_in_time", "universe_benchmark",
                     "era_stability"):
        assert required in names
    assert sum(not g.passed for g in gates) == 1


def test_the_detail_says_when_a_document_was_pooled_with_its_parent() -> None:
    """A reader must be able to see that this candidate was NOT judged against
    its own small family, because that is the whole difference between an earned
    pass and a relabelled one."""
    evidence = passing_evidence(confirms="a8pead_h5_graded_neutral")
    deflated = dict(strong_deflated(0.999))
    deflated["pooled_with_parent"] = "a8pead_h5_graded_neutral"
    gate = gate_by_name(evaluate_gates(evidence, deflated), "deflated_sharpe")
    assert gate.passed
    assert "a8pead_h5_graded_neutral" in gate.detail


# ---------------------------------------------------------------------------
# _resolve_trial_pool -- Copilot review on PR #2: a confirmation that shares
# its parent's family label was being pooled twice against its own trial
# (once from the per-family grouping loop, once from the parent-pool append).
# ---------------------------------------------------------------------------


def test_a_confirmation_in_a_different_family_from_its_parent_is_appended_once() -> None:
    """The ordinary case: `families` already excludes the confirming document
    (it lives under its own family), so its Sharpe is appended exactly once."""
    child = CandidateEvidence(name="child", source="s", strategy="child_family",
                               sharpe=1.5, confirms="parent")
    families = {"parent_family": [2.0, 1.9], "child_family": [1.5]}
    family_of = {"parent": "parent_family", "child": "child_family"}

    pool = _resolve_trial_pool(child, families, family_of)

    assert pool.pool_sharpes == [2.0, 1.9, 1.5]
    assert pool.pooled_with_parent == "parent"
    assert pool.lineage_error is None


def test_a_confirmation_sharing_its_parents_family_label_is_not_double_counted() -> None:
    """The defect: if a confirming document was assigned the SAME family label
    as its parent (so the per-family grouping loop already added its Sharpe to
    `families[parent_family]` once), appending it again inflates the pool --
    the same trial counted twice, overstating how many trials this candidate
    was screened against."""
    child = CandidateEvidence(name="child", source="s", strategy="shared_family",
                               sharpe=1.5, confirms="parent")
    # families["shared_family"] already contains child's own 1.5, exactly as
    # the grouping loop in rank_candidates would have put it there.
    families = {"shared_family": [2.0, 1.9, 1.5]}
    family_of = {"parent": "shared_family", "child": "shared_family"}

    pool = _resolve_trial_pool(child, families, family_of)

    # NOT [2.0, 1.9, 1.5, 1.5] -- that would count child's own trial twice.
    assert pool.pool_sharpes == [2.0, 1.9, 1.5]
    assert pool.pooled_with_parent == "parent"


def test_a_confirmation_naming_a_missing_parent_falls_back_to_its_own_family() -> None:
    child = CandidateEvidence(name="child", source="s", strategy="child_family",
                               sharpe=1.5, confirms="ghost_parent")
    families = {"child_family": [1.5]}
    family_of = {"child": "child_family"}

    pool = _resolve_trial_pool(child, families, family_of)

    assert pool.pool_sharpes == [1.5]
    assert pool.pooled_with_parent is None
    assert pool.lineage_error is not None
    assert "ghost_parent" in pool.lineage_error


def test_a_document_with_no_confirms_is_pooled_within_its_own_strategy_only() -> None:
    solo = CandidateEvidence(name="solo", source="s", strategy="solo_family", sharpe=1.2)
    families = {"solo_family": [1.2, 0.9]}

    pool = _resolve_trial_pool(solo, families, strategy_of={})

    assert pool.pool_sharpes == [1.2, 0.9]
    assert pool.pooled_with_parent is None
    assert pool.lineage_error is None


def test_confirms_is_read_from_the_document_and_defaults_to_none() -> None:
    assert load_evidence({"alpha_name": "x"}, "s").confirms is None
    assert load_evidence({"alpha_name": "x", "confirms": "  "}, "s").confirms is None
    assert load_evidence({"alpha_name": "x", "confirms": 17}, "s").confirms is None
    assert load_evidence(
        {"alpha_name": "x", "confirms": " parent "}, "s").confirms == "parent"


def test_a_one_trial_family_really_does_have_a_zero_benchmark() -> None:
    """Pins the defect this fix exists for, so nobody 'simplifies' the lineage
    pooling away later believing the benchmark would hold up on its own."""
    from agents.research.alpha_statistics import evaluate_deflated_sharpe
    alone = evaluate_deflated_sharpe(
        observed_sharpe=1.5, all_trial_sharpes=[1.5],
        n_observations=750, skewness=0.0, kurtosis=3.0).as_dict()
    assert alone["benchmark_sharpe_from_selection_bias"] == 0.0
    assert alone["deflated_probability"] == 1.0

    pooled = evaluate_deflated_sharpe(
        observed_sharpe=1.5,
        all_trial_sharpes=[2.0, 1.9, 1.8, 1.6, 1.5, 1.2, 1.1, 0.8, 0.5, 0.1, -0.3],
        n_observations=750, skewness=0.0, kurtosis=3.0).as_dict()
    assert pooled["benchmark_sharpe_from_selection_bias"] > 1.0

    # The BENCHMARK collapsing to zero is the defect; whether that flips the
    # verdict also depends on the observed Sharpe and the higher moments, and at
    # Gaussian moments the DSR saturates at 1.0 either way (the n >= ~700
    # saturation CLAUDE.md already records). A8's real document carries enough
    # negative skew to land at P = 0.8198 on this same benchmark -- so the fix is
    # pinned on the mechanism, which is always present, rather than on one
    # candidate's probability, which is not.
    skewed = evaluate_deflated_sharpe(
        observed_sharpe=1.5,
        all_trial_sharpes=[2.0, 1.9, 1.8, 1.6, 1.5, 1.2, 1.1, 0.8, 0.5, 0.1, -0.3],
        n_observations=750, skewness=-1.5, kurtosis=12.0).as_dict()
    assert skewed["deflated_probability"] < alone["deflated_probability"]


def test_lineage_is_read_from_study_confirms_where_the_studies_already_put_it() -> None:
    """`earnings_confirmation_study` and `pairs_confirmation_study` have recorded
    `study.confirms` since they were written. Reading only a root-level key would
    leave every derivative document in the corpus scored as an independent
    hypothesis against its own two-trial family."""
    assert load_evidence(
        {"alpha_name": "a8b_era_late_h5",
         "study": {"confirms": "a8pead_h5_graded_neutral"}}, "s"
    ).confirms == "a8pead_h5_graded_neutral"


def test_a_root_level_confirms_overrides_the_nested_one() -> None:
    assert load_evidence(
        {"alpha_name": "x", "confirms": "root_parent",
         "study": {"confirms": "study_parent"}}, "s").confirms == "root_parent"


def test_a_blank_or_non_string_confirms_reads_as_silence_at_either_level() -> None:
    """Silence means "independent hypothesis" -- a claim, not a default -- so a
    blank must not be mistaken for a declared parent named ""."""
    for document in (
        {"alpha_name": "x", "study": {"confirms": "   "}},
        {"alpha_name": "x", "study": {"confirms": None}},
        {"alpha_name": "x", "study": {"confirms": 42}},
        {"alpha_name": "x", "confirms": "", "study": {}},
        {"alpha_name": "x", "study": "not a dict"},
        {"alpha_name": "x"},
    ):
        assert load_evidence(document, "s").confirms is None


# --- gate defect #12: position granularity ------------------------------------


def test_a_lot_based_book_that_cannot_buy_one_unit_per_leg_is_rejected() -> None:
    """The A8e case: INR 5M over 135 legs is INR 37,037 a leg, and the cheapest
    NSE single-stock-futures lot is INR 303,140. Capacity PASSES -- the market
    absorbs INR 37,037 easily -- and the book still cannot exist."""
    evidence = passing_evidence(
        gross_notional=5_000_000.0,
        instruments_held=135,
        capacity_inr=449_575.0,
        min_position_inr=303_140.0,
        min_position_basis="caller-declared (lot-based instrument)",
    )
    gates = evaluate_gates(evidence, strong_deflated())
    assert gate_by_name(gates, "capacity").passed, "capacity must still pass; that is the point"
    assert not gate_by_name(gates, "position_granularity").passed
    assert recommend(gates) != "PAPER_TRADE"


def test_a_cash_equity_book_at_the_desks_size_is_not_penalised() -> None:
    """One share at a median INR 629 against INR 37,037 a leg is 59 units. The
    gate must not fire here, or it would be manufacturing a failure rather than
    catching one."""
    gates = evaluate_gates(
        passing_evidence(gross_notional=5_000_000.0, instruments_held=135,
                         capacity_inr=449_575.0, min_position_inr=629.0),
        strong_deflated())
    assert gate_by_name(gates, "position_granularity").passed
    assert recommend(gates) == "PAPER_TRADE"


def test_a_document_predating_the_field_keeps_the_nine_gates_it_was_judged_under() -> None:
    """No silent rescoring. Adding a tenth gate that everything fails would move
    `a8b_era_late_h5_graded_neutral` from 7/9 MORE_RESEARCH to 7/10 REJECT with
    nothing re-measured, which this repo's rule forbids."""
    legacy = [g.name for g in evaluate_gates(passing_evidence(), strong_deflated())]
    current = [g.name for g in evaluate_gates(
        passing_evidence(min_position_inr=629.0), strong_deflated())]
    assert "position_granularity" not in legacy
    assert "position_granularity" in current
    assert len(current) == len(legacy) + 1


def test_whole_unit_rounding_error_is_what_sets_the_threshold() -> None:
    """A leg affording 1.4 lots trades 1 -- a 29% mis-weighting the backtester
    does not model. Ten units caps that at 10%, so just under ten must fail."""
    def units(n: float):
        return gate_by_name(evaluate_gates(
            passing_evidence(gross_notional=1_000_000.0, instruments_held=1,
                             capacity_inr=5_000_000.0, min_position_inr=1_000_000.0 / n),
            strong_deflated()), "position_granularity").passed
    assert not units(9.0)
    assert units(10.0)
    assert units(58.0)


# --- gate defect #13: a failed confirmation must demote its parent -------------


def _gates(**named) -> list:
    from agents.research.alpha_candidate_ranker import Gate
    return [Gate(name, passed, "") for name, passed in named.items()]


def _check(parent_gates, child_gates, *, confirms="parent"):
    from agents.research.alpha_candidate_ranker import contradicting_confirmations
    parent = passing_evidence(name="parent")
    return contradicting_confirmations(
        parent, parent_gates, {"child": child_gates}, {confirms: ["child"]})


def test_a_confirmation_that_fails_a_gate_its_parent_passed_demotes_the_parent() -> None:
    """A2d's case: the parent passes era_stability by 0.12 and its disjoint-universe
    confirmation fails it. The parent must stop reading PAPER_TRADE."""
    gate = _check(_gates(era_stability=True, capacity=True),
                  _gates(era_stability=False, capacity=True))
    assert gate is not None and gate.name == "confirmation" and not gate.passed
    assert "era_stability" in gate.detail


def test_a_confirmation_that_replicates_adds_no_gate() -> None:
    """Deliberately asymmetric. Replicating once is not evidence of promotability,
    so a clean confirmation must not manufacture an extra PASS the parent can
    bank."""
    assert _check(_gates(era_stability=True), _gates(era_stability=True)) is None


def test_an_unconfirmed_candidate_is_not_failed_by_silence() -> None:
    """Silence must not fail here, or every recorded verdict moves in a corpus
    holding two confirmations. Unconfirmed is a lesser problem than contradicted."""
    from agents.research.alpha_candidate_ranker import contradicting_confirmations
    assert contradicting_confirmations(
        passing_evidence(name="parent"), _gates(era_stability=True), {}, {}) is None


def test_a_gate_the_parent_already_fails_is_not_counted_as_a_contradiction() -> None:
    """If both fail the same gate the confirmation has contradicted nothing --
    the parent was already being judged on it."""
    assert _check(_gates(era_stability=False, capacity=True),
                  _gates(era_stability=False, capacity=True)) is None


def test_an_ineligible_confirmation_is_still_scored_and_still_demotes() -> None:
    """GATE DEFECT #13 WAS INERT UNDER THE SCOPED-PIT ROUTE (2026-09-21).

    `rank_candidates` used to `continue` past a document the data-quality gate
    had not admitted, so it never reached `evaluate_gates` and `scored_gates`
    held no entry for it. `contradicting_confirmations` then read
    `scored.get(child) -> []`, found nothing broken, and could not fire.

    That is exactly the corpus's real shape: the candidate-scoped PIT gate
    admits `a2mom_12m1_quintile_longonly` and NOT its confirmation, which has no
    executable replay of its own. The one gate built to stop promoting a
    contradicted candidate was silently doing nothing for the only promotable
    candidate there is.

    Eligibility must decide what may be RECOMMENDED, never what may be OBSERVED
    about a pair. This pins that an unscored child is a bug, not a pass.
    """
    from agents.research.alpha_candidate_ranker import contradicting_confirmations
    parent = passing_evidence(name="parent")
    parent_gates = _gates(era_stability=True, capacity=True)

    # The pre-fix behaviour: child absent from `scored` -> no contradiction.
    assert contradicting_confirmations(
        parent, parent_gates, {}, {"parent": ["child"]}) is None, (
        "a child that was never scored cannot contradict -- this is the defect")

    # Post-fix: the child IS scored even though it is ineligible, so it demotes.
    gate = contradicting_confirmations(
        parent, parent_gates, {"child": _gates(era_stability=False, capacity=True)},
        {"parent": ["child"]}, ineligible={"child"})
    assert gate is not None and gate.name == "confirmation" and not gate.passed
    assert "era_stability" in gate.detail
    # and the approver must be able to see the contradicting document was
    # itself never cleared by the data-quality gate.
    assert "data-quality blocked" in gate.detail


def test_an_eligible_contradiction_is_not_labelled_data_quality_blocked() -> None:
    """The annotation must mark only genuinely blocked documents, or it is noise
    on every demotion."""
    from agents.research.alpha_candidate_ranker import contradicting_confirmations
    gate = contradicting_confirmations(
        passing_evidence(name="parent"), _gates(era_stability=True),
        {"child": _gates(era_stability=False)}, {"parent": ["child"]},
        ineligible=set())
    assert gate is not None and "data-quality blocked" not in gate.detail


def test_deflated_sharpe_is_scored_per_observation_gate_defect_15() -> None:
    """Gate defect #15 (MFT-148): an annualised Sharpe with n counted in months
    inflated z by sqrt(12). a2mom's own numbers read 0.9995 under the old basis
    and 0.941 under the consistent one, against 0.99722 required."""
    import math

    from agents.research.alpha_candidate_ranker import per_observation_scale
    from agents.research.alpha_statistics import deflated_sharpe_ratio

    monthly = _ev(sharpe=1.2901, n_observations=71, independent_observations=71, test_span_years=5.63)
    k = per_observation_scale(monthly)
    assert abs(k - math.sqrt(71 / 5.63)) < 1e-12
    old = deflated_sharpe_ratio(1.2901, 0.7649, 71, 1.6614, 7.9826)
    new = deflated_sharpe_ratio(1.2901 / k, 0.7649 / k, 71, 1.6614, 7.9826)
    assert old > 0.999 and 0.93 < new < 0.95


def test_a_document_without_test_span_keeps_its_rule_until_rerun() -> None:
    """The basis cannot be recovered without a re-run, so nothing is invented."""
    from agents.research.alpha_candidate_ranker import per_observation_scale

    assert per_observation_scale(_ev(n_observations=68)) is None


# MFT-153 (approved 2026-09-26, option A): the pilot tier, computed beside the recommendation.
def _pilot_setup(tmp_path, *, stop: dict | None = None, generated_at: str = "2026-09-26T02:00:00+05:30",
                 leg: str = "longonly"):
    import json as _json

    from agents.research.alpha_candidate_ranker import load_evidence

    holdout = tmp_path / "x_forward_holdout_20260918"
    holdout.mkdir()
    (holdout / "protocol.json").write_text(_json.dumps({"alpha_name": "cand", "status": "FROZEN_FORWARD_HOLDOUT"}))
    (holdout / "status.json").write_text(_json.dumps({"source_hashes_verified": True, "generated_at": generated_at}))
    if stop is not None:
        (holdout / "relative_stop.json").write_text(_json.dumps(stop))
    evidence = load_evidence({"alpha_name": "cand", "sharpe_ratio": 1.2, "study": {"study": "a2", "leg": leg}},
                             "cand.json")
    return evidence


def _deflated(p: float) -> dict:
    return {"deflated_probability": p, "required_probability": 0.997222,
            "sharpe_basis": "per observation (annualised / 3.464, gate defect #15)"}


def test_pilot_is_eligible_only_when_every_measured_condition_holds(tmp_path) -> None:
    from datetime import datetime, timezone

    from agents.research.alpha_candidate_ranker import pilot_assessment

    now = datetime(2026, 9, 27, tzinfo=timezone.utc)
    ev = _pilot_setup(tmp_path, stop={"status": "WITHIN_LIMIT", "decisions_used": 3})
    ok = pilot_assessment(ev, _deflated(0.941), ["deflated_sharpe"], root=tmp_path, now=now)
    assert ok["status"] == "PILOT_ELIGIBLE" and ok["stage_eligible"] == "pilot"
    assert pilot_assessment(ev, _deflated(0.89), ["deflated_sharpe"], root=tmp_path, now=now)["status"] == "NOT_ELIGIBLE"
    assert pilot_assessment(ev, _deflated(0.95), ["deflated_sharpe", "capacity"], root=tmp_path,
                            now=now)["status"] == "NOT_ELIGIBLE"
    annualised = dict(_deflated(0.95), sharpe_basis="annualised: test_span_years not reported")
    assert pilot_assessment(ev, annualised, ["deflated_sharpe"], root=tmp_path, now=now)["status"] == "NOT_ELIGIBLE"
    stale = datetime(2026, 10, 10, tzinfo=timezone.utc)  # the holdout stopped refreshing
    assert pilot_assessment(ev, _deflated(0.95), ["deflated_sharpe"], root=tmp_path,
                            now=stale)["checks"]["frozen_forward_holdout_running"] is False


def test_a_dollar_neutral_book_does_not_qualify(tmp_path) -> None:
    from datetime import datetime, timezone

    from agents.research.alpha_candidate_ranker import pilot_assessment

    ev = _pilot_setup(tmp_path, leg="neutral")
    result = pilot_assessment(ev, _deflated(0.95), ["deflated_sharpe"], root=tmp_path,
                              now=datetime(2026, 9, 27, tzinfo=timezone.utc))
    assert result["status"] == "NOT_ELIGIBLE" and result["checks"]["bounded_failure_mode_long_only"] is False


def test_a_relative_stop_breach_freezes_and_recommends_exit(tmp_path) -> None:
    from datetime import datetime, timezone

    from agents.research.alpha_candidate_ranker import pilot_assessment

    ev = _pilot_setup(tmp_path, stop={"status": "BREACHED", "decisions_used": 14})
    result = pilot_assessment(ev, _deflated(0.95), ["deflated_sharpe"], root=tmp_path,
                              now=datetime(2026, 9, 27, tzinfo=timezone.utc))
    assert result["status"] == "FROZEN_RECOMMEND_EXIT" and result["stage_eligible"] is None


def test_stage_two_needs_probability_months_and_positive_forward_excess(tmp_path) -> None:
    from datetime import datetime, timezone

    from agents.research.alpha_candidate_ranker import pilot_assessment

    now = datetime(2026, 9, 27, tzinfo=timezone.utc)
    stop = {"status": "WITHIN_LIMIT", "decisions_used": 24, "cumulative_book_net": 0.40, "cumulative_universe": 0.25}
    ev = _pilot_setup(tmp_path, stop=stop)
    assert pilot_assessment(ev, _deflated(0.985), ["deflated_sharpe"], root=tmp_path, now=now)["stage_eligible"] == "stage2"
    assert pilot_assessment(ev, _deflated(0.975), ["deflated_sharpe"], root=tmp_path, now=now)["stage_eligible"] == "pilot"
    result = pilot_assessment(ev, _deflated(0.985), ["deflated_sharpe"], root=tmp_path, now=now)
    assert "sign-off" in result["stage_change_requires"]  # eligibility only; the book changes by approval


# ---------------------------------------------------------------------------
# Gate defects #16/#17 (MFT-165): the deflated Sharpe is scored on the one
# per-observation series the document declares -- Sharpe, count and moments.
# ---------------------------------------------------------------------------

def test_a_partial_deflation_block_is_ignored_rather_than_half_used() -> None:
    full = {"basis": "b", "sharpe_per_observation": 0.3, "n": 70, "skewness": -0.4, "kurtosis": 2.9}
    assert load_evidence({"deflation_series": full}, "x.json").deflation_series["n"] == 70
    partial = dict(full)
    del partial["kurtosis"]
    assert load_evidence({"deflation_series": partial}, "x.json").deflation_series is None


def test_the_ranker_scores_the_declared_series_not_the_annualised_sharpe(tmp_path, monkeypatch) -> None:
    import json
    from agents.research.alpha_candidate_ranker import rank_candidates
    from agents.research.alpha_statistics import evaluate_deflated_sharpe

    monkeypatch.chdir(tmp_path)
    (tmp_path / "intelligence/agents/signals").mkdir(parents=True)
    (tmp_path / "intelligence/agents/signals/research_historical_data_quality.json").write_text(
        json.dumps({"classification": "RESEARCH_CLEAN", "alpha_allowed": True}))
    analytics = tmp_path / "research/data/analytics"
    analytics.mkdir(parents=True)
    block = {"basis": "excess", "sharpe_per_observation": 0.34, "n": 69,
             "skewness": 0.9, "kurtosis": 4.0}
    docs = {
        "fam_a": {"sharpe_ratio": 1.29, "test_span_years": 5.63, "independent_observations": 71,
                  "n_observations": 71, "return_skewness": 1.66, "return_kurtosis": 7.98,
                  "deflation_series": block},
        "fam_b": {"sharpe_ratio": 0.5, "test_span_years": 5.63, "independent_observations": 71,
                  "n_observations": 71,
                  "deflation_series": dict(block, sharpe_per_observation=0.1)},
    }
    for name, body in docs.items():
        body.update(alpha_name=name, study={"study": "one family"})
        (analytics / f"backtest_{name}_20260927.json").write_text(json.dumps(body))

    rows = {row["alpha_name"]: row for row in rank_candidates(report_path=tmp_path / "r.json", emit_log=False)}
    deflated = rows["fam_a"]["deflated_sharpe"]
    expected = evaluate_deflated_sharpe(0.34, [0.34, 0.1], 69, 0.9, 4.0).as_dict()
    assert deflated["observed_sharpe"] == expected["observed_sharpe"]
    assert deflated["deflated_probability"] == expected["deflated_probability"]
    assert deflated["n_observations"] == 69 and deflated["skewness"] == 0.9
    assert deflated["sharpe_basis"].startswith("per observation, measured directly on excess")


# ---------------------------------------------------------------------------
# MFT-221 P4: margined derivative books (Head of Trading, 2026-10-05)
# ---------------------------------------------------------------------------

MONTH = 21 * 375.0


def _margined(**kw):
    block = dict(instrument_class="equity_options", short_premium=True,
                 margin_per_lot_inr=200_000.0, notional_per_lot_inr=1_700_000.0,
                 lots_per_leg=20, sample_start="2019-01-01", sample_end="2025-12-31")
    block.update(kw)
    return block


def test_a_margined_book_pays_the_time_term_on_margin_only() -> None:
    from agents.research.alpha_candidate_ranker import required_net_edge_bps

    assert 54.0 < required_net_edge_bps(MONTH)[0] < 55.0
    assert required_net_edge_bps(MONTH, 0.5)[0] == required_net_edge_bps(MONTH)[0] / 2
    assert required_net_edge_bps(MONTH, 200_000 / 1_700_000)[0] == 10.0   # design floor binds
    assert _gate(_ev(net_edge_bps=21.4, holding_period_minutes=MONTH,
                     margined_book=_margined()), "net_edge_bps").passed
    assert not _gate(_ev(net_edge_bps=21.4, holding_period_minutes=MONTH), "net_edge_bps").passed


def test_long_premium_and_malformed_blocks_keep_the_notional_hurdle() -> None:
    for block in (_margined(short_premium=False), _margined(instrument_class="equity_delivery"),
                  _margined(margin_per_lot_inr=2_000_000.0), _margined(margin_per_lot_inr=None)):
        assert not _gate(_ev(net_edge_bps=21.4, holding_period_minutes=MONTH,
                             margined_book=block), "net_edge_bps").passed


def _granularity(block, risk=None):
    return _gate(_ev(gross_notional=5_000_000.0, instruments_held=1, margined_book=block,
                     risk={"capital_basis": "margin"} if risk is None else risk),
                 "position_granularity")


def test_lots_count_against_margin_only_with_every_guard() -> None:
    gate = _granularity(_margined())
    assert gate.passed and "margined book" in gate.detail          # 25 lots a leg on margin
    futures = _granularity(_margined(instrument_class="equity_futures", short_premium=None))
    assert futures.passed


def test_a_failed_guard_falls_back_to_the_notional_rule() -> None:
    cases = {
        "crash": _granularity(_margined(sample_start="2021-01-01")),
        "capital": _granularity(_margined(), risk={"capital_basis": "notional"}),
        "overlevered": _granularity(_margined(lots_per_leg=30)),       # 30 x 2L > 5M
        "too few": _granularity(_margined(lots_per_leg=5)),
    }
    for why, gate in cases.items():
        assert not gate.passed, why                                  # 5M / 17L = 2.9 lots
        assert "margined-book rule not applied" in gate.detail, why


# MFT-232: reporting hygiene.
def test_a_malformed_or_future_holdout_stamp_fails_the_check_not_the_ranking(tmp_path) -> None:
    from datetime import datetime, timezone

    from agents.research.alpha_candidate_ranker import pilot_assessment

    now = datetime(2026, 9, 27, tzinfo=timezone.utc)
    for stamp in ("not-a-date", "2026-09-29T00:00:00+00:00"):
        root = tmp_path / stamp.replace(":", "")
        root.mkdir()
        ev = _pilot_setup(root, stop={"status": "WITHIN_LIMIT"}, generated_at=stamp)
        result = pilot_assessment(ev, _deflated(0.95), ["deflated_sharpe"], root=root, now=now)
        assert result["checks"]["frozen_forward_holdout_running"] is False
        assert result["status"] == "NOT_ELIGIBLE"


def test_a_blocked_report_names_each_manifest_cells_own_reason(tmp_path, monkeypatch) -> None:
    import json as _json

    from agents.research import alpha_candidate_ranker as ranker
    from strategies import cell_manifests

    monkeypatch.setattr(ranker, "current_data_quality",
                        lambda: {"classification": "PARTIAL", "alpha_allowed": False})
    monkeypatch.setattr(ranker, "current_candidate_data_quality", lambda: {})
    report = tmp_path / "ranked.json"
    assert ranker.rank_candidates(report_path=report, emit_log=False) == []
    payload = _json.loads(report.read_text())
    assert payload["status"] == "BLOCKED_DATA_QUALITY"
    corpus = {e.name for e in load_deduped_evidence_corpus()[0]}
    expected = {name for name in cell_manifests() if name in corpus}
    assert expected and set(payload["cell_routes"]) == expected
    assert all(row.get("reason") for row in payload["cell_routes"].values())


def test_the_document_kept_per_alpha_is_the_newest_and_dated_in_its_name() -> None:
    import json as _json
    import re
    from pathlib import Path

    kept, _ = load_deduped_evidence_corpus()
    stamps: dict[str, list[tuple[str, str]]] = {}
    for path in sorted(Path("research/data/analytics").glob("backtest_*.json")):
        data = _json.loads(path.read_text())
        name = data.get("alpha_name") or path.stem
        stamps.setdefault(name, []).append((str(data.get("generated_at") or ""), str(path)))
    for evidence in kept:
        source = Path(evidence.source)
        assert re.fullmatch(rf"backtest_{re.escape(evidence.name)}_\d{{8}}\.json", source.name), source
        dated = [stamp for stamp in stamps[evidence.name] if stamp[0]]
        if dated:  # four legacy winners carry no generated_at
            assert max(dated)[1] == str(source), (evidence.name, max(dated)[1], source)
