"""MFT-170: the MFT-168 drawdown and cost-stress gates, and the daily excess path."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd

from agents.research.alpha_candidate_ranker import CandidateEvidence
from agents.research.risk_cost_gates import evaluate_risk_cost_gates, new_risk_cost_document
from data.research.bar_backtester import risk_block
from data.research.momentum_study import daily_selection_excess, oos_selection_excess

BASIS = "net selection excess over an equal-weighted hold of the book's own universe"


def test_daily_excess_sums_exactly_to_the_deflated_period_series() -> None:
    rng = np.random.default_rng(3)
    days = pd.bdate_range("2024-01-01", periods=80)
    closes = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, .01, (80, 4)), axis=0)),
                          index=days, columns=list("abcd"))
    closes.iloc[30:33, 2] = np.nan  # a mid-period gap is carried, not dropped
    membership = pd.DataFrame(True, index=days, columns=closes.columns)
    outcome = SimpleNamespace(test_net_pnl=pd.Series(rng.normal(0, 5e3, 80), index=days),
                              test_rebalance_dates=[days[5], days[25], days[50]])
    daily = daily_selection_excess(outcome, 1e6, closes, membership)
    periods = oos_selection_excess(outcome, 1e6, closes, membership)
    starts = pd.DatetimeIndex(sorted(periods.index))
    summed = daily.groupby(starts[starts.searchsorted(daily.index, side="left") - 1]).sum()
    assert np.allclose(summed.reindex(periods.index).to_numpy(), periods.to_numpy(), atol=1e-12)


def _evidence(**kw) -> CandidateEvidence:
    base = dict(name="x", source="backtest_x_20261001.json", sharpe=1.0, net_edge_bps=50.0,
                gross_notional=5e6, generated_at="2026-10-01T10:00:00+05:30",
                deflation_series={"basis": BASIS, "sharpe": 0.3, "n": 70, "skewness": 0.0,
                                  "kurtosis": 3.0, "std_per_observation": 0.02})
    base.update(kw)
    return CandidateEvidence(**base)


def _gate(gates, name):
    return next(g for g in gates if g.name == name)


def test_relative_drawdown_uses_the_trailing_year_of_excess() -> None:
    days = pd.bdate_range("2020-01-01", periods=400)
    book = pd.Series(100.0, index=days)
    ok = risk_block(book, 5e6, BASIS, "delivery", pd.Series(-0.0004, index=days))  # ~-10%/yr
    bad = risk_block(book, 5e6, BASIS, "delivery", pd.Series(-0.0006, index=days))  # ~-15%/yr
    assert risk_block(book, 5e6, BASIS, "delivery") is None  # only the study knows S
    deflated = {"deflated_probability": 0.5, "required_probability": 0.95,
                "benchmark_sharpe_from_selection_bias": 0.1}
    assert _gate(evaluate_risk_cost_gates(_evidence(risk=ok), deflated), "drawdown").passed
    assert not _gate(evaluate_risk_cost_gates(_evidence(risk=bad), deflated), "drawdown").passed


def test_absolute_drawdown_and_silence() -> None:
    days = pd.bdate_range("2020-01-01", periods=300)
    net = "net book return per session, out of sample"
    series = {"basis": net, "sharpe": 0.1, "n": 300, "skewness": 0.0, "kurtosis": 3.0,
              "std_per_observation": 0.01}
    deflated = {"deflated_probability": 0.5, "required_probability": 0.95,
                "benchmark_sharpe_from_selection_bias": 0.0}
    calm = risk_block(pd.Series(1_000.0, index=days), 5e6, net, "delivery")
    crash = risk_block(pd.Series([-400_000.0] + [0.0] * 299, index=days), 5e6, net, "delivery")
    assert _gate(evaluate_risk_cost_gates(_evidence(risk=calm, deflation_series=series), deflated), "drawdown").passed
    assert not _gate(evaluate_risk_cost_gates(_evidence(risk=crash, deflation_series=series), deflated), "drawdown").passed  # 8% session
    # New and silent fails both gates; old and silent is scored only retroactively.
    silent = evaluate_risk_cost_gates(_evidence(deflation_series=series), deflated)
    assert {g.name for g in silent if not g.passed} == {"drawdown", "cost_stress"}
    old = _evidence(generated_at="2026-09-30T10:00:00+05:30", deflation_series=series, max_drawdown=2e6)
    assert not new_risk_cost_document(old)
    assert [(g.name, g.passed) for g in evaluate_risk_cost_gates(old, deflated)] == [("drawdown", False)]


def test_cost_stress_charges_edge_and_significance() -> None:
    deflated = {"deflated_probability": 0.96, "required_probability": 0.95,
                "benchmark_sharpe_from_selection_bias": 0.0}
    risk = {"series_basis": BASIS, "book_class": "relative", "capital_inr": 5e6,
            "product": "delivery", "worst_trailing_252_frac": -0.05}
    cheap = {"slippage_bps_per_side": 2.0, "fill_per_entry_notional": 2.0,
             "fill_turnover_per_observation": 0.5}
    heavy = dict(cheap, fill_turnover_per_observation=20.0)
    assert _gate(evaluate_risk_cost_gates(_evidence(risk=risk, cost_sensitivity=cheap), deflated), "cost_stress").passed
    # 8 bps x 20x turnover / 2% std drops the Sharpe 0.8 and flips a passing verdict.
    assert not _gate(evaluate_risk_cost_gates(_evidence(risk=risk, cost_sensitivity=heavy), deflated), "cost_stress").passed
    # 8 bps x 2 fills eats a 20 bps edge against the 10 bps hurdle.
    assert not _gate(evaluate_risk_cost_gates(_evidence(risk=risk, cost_sensitivity=cheap, net_edge_bps=20.0), deflated), "cost_stress").passed


def test_the_cost_class_not_the_emitters_label_decides_a_delivery_book() -> None:
    """MFT-234 item 2: an ETF delivery book was labelled intraday and judged by Rs 15,000 a day."""
    days = pd.bdate_range("2020-01-01", periods=300)
    net = "net book return per session, out of sample"
    series = {"basis": net, "sharpe": 0.1, "n": 300, "skewness": 0.0, "kurtosis": 3.0,
              "std_per_observation": 0.01}
    deflated = {"deflated_probability": 0.5, "required_probability": 0.95,
                "benchmark_sharpe_from_selection_bias": 0.0}
    session = risk_block(pd.Series([-100_000.0] + [1_000.0] * 299, index=days), 5e6, net, "intraday")  # -2%

    def drawdown(classes):
        cost = {"instrument_class": classes, "slippage_bps_per_side": 2.0,
                "fill_per_entry_notional": 2.0, "fill_turnover_per_observation": 0.1}
        evidence = _evidence(risk=session, deflation_series=series, cost_sensitivity=cost)
        return _gate(evaluate_risk_cost_gates(evidence, deflated), "drawdown").passed

    assert drawdown(["equity_etf_delivery"])
    assert drawdown(["equity_delivery", "equity_etf_delivery"])
    assert not drawdown(["equity_delivery", "equity_futures"])  # a hedged book keeps its label
