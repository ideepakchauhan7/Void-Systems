"""Cash, timing, and missing-price invariants for the diagnostic replay."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from data.research.momentum_net_validation import paired_metrics, replay, validation_cost
from data.research.momentum_volatility_overlay import causal_exposure_schedule
from data.research.india_costs import InstrumentClass, one_side, rates_for

FEES = json.loads(Path("intelligence/agents/reports/momentum_validation_20260917/protocol.json").read_text())


def test_volatility_overlay_uses_only_63_sessions_before_the_decision():
    dates = pd.bdate_range("2020-01-01", periods=80)
    returns = np.where(np.arange(80) % 2, 0.01, -0.01)
    equity = 10000 * pd.Series(1 + returns, index=dates).cumprod()
    book = pd.DataFrame({"equity": equity})
    decisions = pd.DatetimeIndex([dates[50], dates[65]])

    exposure = causal_exposure_schedule(book, decisions, capital=10000)
    expected = min(1.0, 0.12 / (pd.Series(returns[2:65]).std(ddof=1) * np.sqrt(252)))
    assert exposure.iloc[0] == 0.0
    assert exposure.iloc[1] == pytest.approx(expected)

    shocked = book.copy()
    shocked.loc[dates[66]:, "equity"] *= 4
    assert causal_exposure_schedule(shocked, decisions, capital=10000).equals(exposure)


def run(prices, raw_prices=None, delay=0):
    dates = pd.bdate_range("2020-01-01", periods=len(prices))
    close = pd.DataFrame({"A": prices}, index=dates)
    raw = pd.DataFrame({"A": raw_prices if raw_prices is not None else prices}, index=dates)
    decisions = pd.DataFrame({"A": [1.]}, index=dates[:1])
    return replay(close, raw, decisions, start=0, capital=10000, delay=delay, slip_bps=2, fees=FEES)


def test_buy_hold_compounds_and_only_actual_orders_pay_costs():
    book, audit = run([100, 110, 121, 121])
    # 99 shares, not fixed INR exposure. 10% then 10% earns INR 2079 gross.
    entry = validation_cost(9900, False, 2, FEES)
    exit_fee = validation_cost(11979, True, 2, FEES)
    assert book.pnl.sum() == pytest.approx(2079 - entry - exit_fee)
    assert book.orders.tolist() == [1, 0, 0, 1]
    assert (book.cash >= 0).all()
    assert audit["final_unliquidated_mark_inr"] == pytest.approx(0)
    assert book.cost.sum() == pytest.approx(entry + exit_fee)


def test_missing_price_does_not_delete_loss_or_create_a_fill():
    book, audit = run([100, np.nan, 50, 50])
    assert audit["held_missing_price_name_days"] == 1
    assert book.pnl.iloc[1] == 0  # stale valuation explicitly flagged
    assert book.pnl.iloc[2] == -4950  # recovery across gap realises full loss
    missing_end, audit_end = run([100, 100, np.nan, np.nan])
    assert missing_end.orders.sum() == 1
    assert audit_end["final_unliquidated_mark_inr"] == 9900
    assert audit_end["final_zero_recovery_equity_inr"] == pytest.approx(missing_end.cash.iloc[-1])


def test_delay_and_split_are_not_lookahead_or_turnover():
    immediate, _ = run([100, 200, 200, 200])
    delayed, _ = run([100, 200, 200, 200], delay=1)
    assert immediate.pnl.iloc[1] == pytest.approx(9900)
    assert delayed.pnl.iloc[0] == 0
    assert delayed.pnl.iloc[1] < 0  # buys after jump, cannot earn it
    split, _ = run([50, 50, 50, 50], [100, 100, 50, 50])
    assert split.orders.tolist() == [1, 0, 0, 1]
    assert split.pnl.iloc[2] == 0
    assert split.turnover.iloc[-1] == 9900  # 198 raw shares after 2-for-1 split
    fractional, audit = run([100 / 1.5, 100 / 1.5, 100 / 1.5, 100 / 1.5], [100, 100, 100 / 1.5, 100 / 1.5])
    assert audit["fractional_entitlement_names"] == ["A"]
    assert audit["final_unliquidated_mark_inr"] == pytest.approx((100 / 1.5) * 0.5)


def test_cost_overlay_and_input_contracts():
    canonical = one_side(50000, True, InstrumentClass.EQUITY_DELIVERY).total
    delta = (FEES["cash_exchange_rate_current"] - rates_for(InstrumentClass.EQUITY_DELIVERY).exchange_txn
             + FEES["residual_ipft_rate_current"]) * 50000
    assert validation_cost(50000, True, 0, FEES) - canonical == pytest.approx((20 + delta) * 1.18)
    assert validation_cost(0, True, 2, FEES) == 0
    with pytest.raises(ValueError):
        validation_cost(float("nan"), False, 2, FEES)
    with pytest.raises(ValueError):
        run([100, 100], delay=-1)
    book, _ = run([100, 105, 100, 110])
    metrics = paired_metrics(book, book, 10000)
    assert metrics["annualized_mean_monthly_net_excess_pct"] == 0
    assert metrics["paired_3month_block_bootstrap_95_interval_pct"] == [0., 0.]
    with pytest.raises(ValueError):
        paired_metrics(book, book.iloc[1:], 10000)


def test_locked_asset_is_not_spent_again_at_next_rebalance():
    dates = pd.bdate_range("2020-01-01", periods=4)
    close = pd.DataFrame({"A": [100, np.nan, np.nan, np.nan], "B": [100]*4}, index=dates)
    decisions = pd.DataFrame({"A": [0.5, 0.0], "B": [0.5, 1.0]}, index=dates[:2])
    book, audit = replay(close, close, decisions, start=0, capital=10000, delay=0,
                         slip_bps=2, fees=FEES)
    # Missing A remains an asset, so only liquid equity can fund B. The cash
    # reserve remains intact rather than the fallback spending almost all cash.
    assert book.cash.iloc[1] > 50
    assert audit["final_unliquidated_positions"][0]["instrument"] == "A"
    assert audit["final_unliquidated_mark_inr"] == 4900


def test_raw_panel_takes_the_earlier_series_as_the_panel_does(monkeypatch, tmp_path):
    """MFT-212: an EQ and a BE print on one day is not a collision; two EQ prints are."""
    from datetime import date as day_
    from data.research import momentum_net_validation as nv
    days = [day_(2026, 1, 1), day_(2026, 1, 2), day_(2026, 1, 3)]
    rows = {days[0]: [("EQ", 10.0), ("BE", 11.0)],
            days[1]: [("BE", 12.0), ("EQ", 13.0), ("EQ", 14.0)],
            days[2]: [("BE", 15.0)]}
    monkeypatch.setattr(nv, "stored_days", lambda root: days)
    monkeypatch.setattr(nv, "raw_path", lambda root, d: type("P", (), {"read_bytes": lambda self: d.isoformat().encode()})())
    monkeypatch.setattr(nv, "parse", lambda payload, d, series: [
        {"isin": "X", "close": c, "series": s} for s, c in rows[d] if s in series])
    monkeypatch.setattr(nv, "pit_isin_aliases", lambda root: {"NSE_EQ_X": "A"})
    closes = pd.DataFrame({"A": [1.0, 1.0, 1.0]}, index=pd.to_datetime(days))
    raw, audit = nv.raw_panel(closes, series=("EQ", "BE"), pit_root=tmp_path)
    assert raw["A"].iloc[0] == 10.0 and np.isnan(raw["A"].iloc[1]) and raw["A"].iloc[2] == 15.0
    assert audit["conflicting_cells"] == 1
    executable, audit = nv.raw_panel(closes, series=("EQ", "BE"), execution_series=("EQ",), pit_root=tmp_path)
    assert executable["A"].iloc[0] == 10.0 and executable["A"].iloc[2:].isna().all()
    assert audit["adjusted_without_raw"] == 1  # BE day has raw lineage but cannot fill as EQ
    raw, _ = nv.raw_panel(closes, series=("BE",), pit_root=tmp_path)
    assert list(raw["A"]) == [11.0, 12.0, 15.0]
