from __future__ import annotations

from datetime import date, timedelta
from statistics import mean, stdev

from agents.research.alpha_candidate_ranker import (
    CandidateEvidence, evaluate_gates, evaluate_portfolio_gates, portfolio_trial_members,
)
from agents.research import alpha_candidate_ranker as ranker
from agents.research.alpha_statistics import sample_kurtosis, sample_skewness


def test_declared_portfolio_uses_strategy_union_and_requires_forward_reconciled_returns(monkeypatch, tmp_path) -> None:
    def component(name: str, strategy: str) -> CandidateEvidence:
        return CandidateEvidence(
            name=name, source=f"backtest_{name}_20260927.json", strategy=strategy,
            sharpe=2, net_edge_bps=30, n_observations=50, test_span_years=4,
            train_sharpe=2, test_sharpe=1.8, purged=True, embargo_bars=1,
            signal_half_life_minutes=60, holding_period_minutes=60,
            capacity_inr=10_000_000, gross_notional=20_000_000, instruments_held=10,
            min_position_inr=100, point_in_time=True,
            universe_benchmark={"applicable": True, "excess_annual_bps": 500, "t_stat": 3},
            era_stability={"early": {"t_stat": 3}, "late": {"t_stat": 3}},
        )

    a, a_trial, a_other, b = (component("a", "A"),
                              component("a_trial", "A-confirmation"),
                              component("a_other", "A-confirmation"),
                              component("b", "B"))
    a_trial.confirms = "a"
    days = [(date(2026, 9, 20) + timedelta(days=i)).isoformat() for i in range(30)]
    a_returns = {day: .003 + (i % 3) * .001 for i, day in enumerate(days)}
    b_returns = {day: .004 + (i % 5) * .001 for i, day in enumerate(days)}
    combined = {}
    active = {"a_trial": .6, "b": .4}
    for index, day in enumerate(days):
        if index == 0 or day[:7] != days[index - 1][:7]:
            active = {"a_trial": .6, "b": .4}
        daily = active["a_trial"] * a_returns[day] + active["b"] * b_returns[day]
        combined[day] = daily
        active = {"a_trial": active["a_trial"] * (1 + a_returns[day]) / (1 + daily),
                  "b": active["b"] * (1 + b_returns[day]) / (1 + daily)}
    record = {
        "component_daily_returns": {"a_trial": a_returns, "b": b_returns},
        "component_daily_benchmark_returns": {
            "a_trial": {day: .001 for day in days}, "b": {day: .001 for day in days}},
        "combined_daily_returns": combined,
    }
    observations = list(record["combined_daily_returns"].values())
    spread = stdev(observations)
    portfolio = CandidateEvidence(
        name="book", source="backtest_book_20260927.json", strategy="made_up",
        n_observations=30, gross_notional=50_000_000, point_in_time=True,
        purged=True, embargo_bars=1, train_sharpe=2, test_sharpe=1.8,
        deflation_series={"n": 30, "sharpe": mean(observations) / spread,
                          "std_per_observation": spread,
                          "skewness": sample_skewness(observations),
                          "kurtosis": sample_kurtosis(observations),
                          "basis": "portfolio daily returns"},
        portfolio_study={
            "portfolio_of": ["a_trial", "b"], "capital_weights": {"a_trial": .6, "b": .4},
            "holding_period_minutes": {"a_trial": 60, "b": 60},
            "sizing_rule": "fixed_capital_weights", "rebalance_calendar": "monthly",
            "declared_at": "2026-09-18T12:00:00+00:00",
        },
        portfolio_evidence=record,
    )
    corpus = {member.name: member for member in (a, a_trial, a_other, b, portfolio)}
    pool, error = portfolio_trial_members(portfolio, corpus)
    assert error is None and {member.name for member in pool} == {"a", "a_trial", "b"}
    scored = {name: evaluate_gates(corpus[name], {"deflated_probability": .99})
              for name in ("a_trial", "b")}

    def gates():
        return {gate.name: gate for gate in evaluate_portfolio_gates(
            portfolio, evaluate_gates(portfolio, {"deflated_probability": .99}),
            corpus, scored, set(corpus))}

    result = gates()
    assert all(result[name].passed for name in (
        "portfolio_declaration", "portfolio_components", "portfolio_forward",
        "purged_walk_forward", "deflated_sharpe", "era_stability",
        "universe_benchmark", "signal_half_life", "position_granularity",
        "portfolio_correlation"))
    assert "a_trial|b" in record["pairwise_correlation"]

    monkeypatch.setattr(ranker, "load_deduped_evidence_corpus", lambda **_: (list(corpus.values()), 0))
    monkeypatch.setattr(ranker, "current_data_quality",
                        lambda: {"classification": "RESEARCH_CLEAN", "alpha_allowed": True})
    rows = ranker.rank_candidates(report_path=tmp_path / "ranked.json", emit_log=False)
    book = next(row for row in rows if row["alpha_name"] == "book")
    assert book["deflated_sharpe"]["n_trials_screened"] == 3
    assert book["deflated_sharpe"]["portfolio_trial_members"] == ["a", "a_trial", "b"]
    assert next(g for g in book["gates"] if g["gate"] == "portfolio_forward")["passed"]

    portfolio.portfolio_study["portfolio_of"] = ["a_trial"]
    invalid = gates()
    assert not invalid["portfolio_declaration"].passed
    assert not invalid["portfolio_components"].passed
    assert invalid["portfolio_correlation"].passed  # diagnostic, never a veto
    portfolio.portfolio_study["portfolio_of"] = ["a_trial", "b"]

    record["combined_daily_returns"][days[0]] += .01
    assert not gates()["portfolio_forward"].passed
    record["combined_daily_returns"][days[0]] -= .01
    portfolio.deflation_series["sharpe"] += 1
    assert not gates()["portfolio_forward"].passed
    portfolio.deflation_series["sharpe"] -= 1
    portfolio.portfolio_study["rebalance_calendar"] = "daily"
    assert not gates()["portfolio_forward"].passed
    portfolio.portfolio_study["rebalance_calendar"] = "monthly"
    portfolio.portfolio_study["declared_at"] = "2026-10-02T12:00:00+00:00"
    assert not gates()["portfolio_forward"].passed
    portfolio.portfolio_study["declared_at"] = "2026-09-18T12:00:00+00:00"
    scored["a_trial"] = [gate for gate in scored["a_trial"] if gate.name != "point_in_time"]
    assert not gates()["portfolio_components"].passed


def test_combined_era_stability_fails_sign_flip_and_unestimable_halves() -> None:
    days = [(date(2026, 9, 20) + timedelta(days=i)).isoformat() for i in range(20)]
    assert not ranker._portfolio_era_gate(days, [0.001] * 20).passed
    assert not ranker._portfolio_era_gate(days, [0.001] * 10 + [-0.001] * 10).passed
