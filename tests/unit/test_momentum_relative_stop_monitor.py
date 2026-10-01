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
    ledger = [{"decision_date": "2026-09-30", "recorded_at": "2026-09-30T15:29:00+05:30", "holdings": [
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


def test_late_target_does_not_earn_returns_before_the_first_available_close() -> None:
    closes = _closes()
    membership = pd.DataFrame(True, index=closes.index, columns=closes.columns)
    ledger = [{"decision_date": "2026-09-30", "recorded_at": "2026-10-01T20:45:00+05:30",
               "holdings": [{"instrument": "A", "target_weight": 1.}]}]
    returns = book_and_universe(closes, membership, ledger, 5_000_000)
    assert returns.index[0] == closes.index[3]  # first close after capture, then the next synthetic bar
    assert (returns.book <= 0).all()  # both preceding +10% moves are unearned
    ledger[0].pop("recorded_at")
    with pytest.raises(ValueError, match="capture timestamp"):
        book_and_universe(closes, membership, ledger, 5_000_000)


def test_missing_forward_prices_are_not_flat_returns_and_catchup_targets_do_not_count_as_months():
    closes = _closes()
    membership = pd.DataFrame(True, index=closes.index, columns=closes.columns)
    ledger = [{"decision_date": "2026-09-30", "recorded_at": "2026-10-01T20:45:00+05:30",
               "holdings": [{"instrument": "A", "target_weight": 1.}]}]
    ledger.append({**ledger[0], "decision_date": "2026-10-01"})
    returns = book_and_universe(closes, membership, ledger, 5_000_000)
    assert returns.attrs["decisions_entered"] == 1
    assert returns.attrs["complete_return_periods"] == 0
    assert returns.attrs["targets_superseded_before_entry"] == 1
    closes.loc[closes.index[3], "A"] = float("nan")
    with pytest.raises(ValueError, match="Unpriced held"):
        book_and_universe(closes, membership, ledger, 5_000_000)


def test_unpriced_held_name_blocks_the_monitor_visibly(tmp_path, monkeypatch):
    # A held name moved to NSE's BE series has no close in the EQ-only panel (MFT-199):
    # the monitor must say BLOCKED_UNPRICED, name it, and exit non-zero (MFT-209).
    import json
    import sys
    from data.research import momentum_relative_stop_monitor as m

    closes = _closes()
    closes.loc[closes.index[3], "A"] = float("nan")
    ledger = {"2026-09-30": {"decision_date": "2026-09-30", "recorded_at": "2026-09-29T20:45:00+05:30",
                             "holdings": [{"instrument": "A", "target_weight": .5},
                                          {"instrument": "B", "target_weight": .5}]}}
    (tmp_path / "protocol.json").write_text(json.dumps(
        {"frozen_source_sha256": {}, "alpha_name": "a2mom_test", "capital_inr": 5_000_000}))
    monkeypatch.setattr(m, "_load_ledger", lambda path: ledger)
    monkeypatch.setattr(m, "load_closes_pit", lambda: (closes, {}))
    monkeypatch.setattr(m, "pit_notional_panel", lambda: closes)
    monkeypatch.setattr(m, "select_universe",
                        lambda panel, params: pd.DataFrame(True, index=closes.index, columns=closes.columns))
    with pytest.raises(m.UnpricedHolding, match="A"):
        drift(closes, pd.Series({"A": .5, "B": .5}), closes.index[0], closes.index[-1])
    monkeypatch.setattr(sys, "argv", ["monitor", "--out-dir", str(tmp_path)])
    assert m.main() == 1
    snapshot = json.loads((tmp_path / "relative_stop.json").read_text())
    assert snapshot["status"] == "BLOCKED_UNPRICED"
    assert snapshot["unpriced_instruments"] == ["A"]
