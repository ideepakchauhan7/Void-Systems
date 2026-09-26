from __future__ import annotations

import pandas as pd
import pytest

from data.research.momentum_relative_stop_monitor import (
    book_and_universe,
    drift,
    evaluate,
    rebalance_cost,
)


def _closes() -> pd.DataFrame:
    days = pd.bdate_range("2026-09-30", periods=5)
    return pd.DataFrame({
        "A": [100, 110, 121, 121, 121],
        "B": [100, 100, 100, 100, 100],
        "C": [100, 90, 90, 90, 90],
        "D": [100, 100, 100, 100, 100],
    }, index=days, dtype=float)


def test_drift_lets_weights_float_and_returns_value_changes() -> None:
    closes = _closes()
    r, end = drift(closes, pd.Series({"A": 0.5, "B": 0.5}), closes.index[0], closes.index[2])
    assert r.round(6).tolist() == [0.05, pytest.approx(1.105 / 1.05 - 1, abs=1e-6)]
    assert end["A"] == pytest.approx(121 / 221)


def test_entry_cost_is_charged_on_the_first_day_and_excess_is_against_the_universe() -> None:
    closes = _closes()
    membership = pd.DataFrame(True, index=closes.index, columns=closes.columns)
    ledger = [{"decision_date": "2026-09-30", "holdings": [
        {"instrument": "A", "target_weight": 0.5}, {"instrument": "B", "target_weight": 0.5}]}]
    out = book_and_universe(closes, membership, ledger, 5_000_000)
    entry = rebalance_cost(pd.Series(dtype=float), pd.Series({"A": 0.5, "B": 0.5}), 5_000_000)
    assert 0.0005 < entry < 0.003
    assert out["book"].iloc[0] == pytest.approx(0.05 - entry)
    assert out["universe"].iloc[0] == pytest.approx(0.0)  # A +10%, C -10%, B and D flat


def test_stop_fires_only_at_or_below_the_level() -> None:
    days = pd.bdate_range("2026-10-01", periods=3)
    flat = pd.DataFrame({"book": [0.0, 0.0, 0.0], "universe": [0.0, 0.0, 0.0]}, index=days)
    assert evaluate(flat)["status"] == "WITHIN_LIMIT"
    bad = pd.DataFrame({"book": [-0.10, -0.05, 0.0], "universe": [0.0, 0.0, 0.0]}, index=days)
    result = evaluate(bad)
    assert result["status"] == "BREACHED"
    assert result["first_breach_date"] == str(days[1].date())
    assert result["window_complete"] is False
    assert evaluate(flat.iloc[0:0])["status"] == "NO_FORWARD_DECISION_YET"
