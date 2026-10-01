"""Regression checks for series valuation and non-spendable entitlements."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from data.research.momentum_net_validation import replay
from data.research.momentum_reconciliation import (
    dividend_rupees, entitlement_summary, prepare_successor_events, valuation_overlay,
)
from test_momentum_net_validation import FEES


def test_BE_marks_are_not_orders_and_adjustment_basis_must_match():
    days = pd.bdate_range("2020-01-01", periods=4)
    close = pd.DataFrame({"A": [50., np.nan, np.nan, np.nan]}, index=days)
    raw = pd.DataFrame({"A": [100., np.nan, np.nan, np.nan]}, index=days)
    be = pd.DataFrame({"A": [np.nan, 120., 65., 70.]}, index=days)
    marked, basis, audit = valuation_overlay(close, raw, be, {"A": [(date(2020, 1, 3), .5)]})
    assert marked.A.tolist() == [50., 60., 65., 70.]
    assert audit["filled_BE_cells"] == 3
    weights = pd.DataFrame({"A": [1.]}, index=days[:1])
    book, a = replay(marked, raw, weights, start=0, capital=10000, delay=0, slip_bps=2, fees=FEES)
    assert book.orders.tolist() == [1, 0, 0, 0]
    assert a["final_unliquidated_mark_inr"] == 198 * 70
    assert a["held_missing_price_name_days"] == 0
    refused, _, failed = valuation_overlay(close, raw, be, {"A": []})
    assert refused.A.isna().sum() == 3
    assert "A" in failed["rejected_basis"]


def test_dividend_inventory_is_pretrade_and_never_spendable():
    days = pd.bdate_range("2020-01-01", periods=3)
    close = pd.DataFrame({"A": [100., 90., 90.]}, index=days)
    weights = pd.DataFrame({"A": [1.]}, index=days[:1])
    event = {"subject": "Dividend - Rs 10 Per Share", "ex_date": "2020-01-02", "pre_ex_adjustment_factor": 1.}
    book, a = replay(close, close, weights, start=0, capital=10000, delay=0, slip_bps=2, fees=FEES,
                     action_details={(1, 0): [event]})
    summary = entitlement_summary(a["held_action_records"])
    assert summary["indicative_gross_dividend_inr"] == 990
    assert summary["cash_or_NAV_credited_inr"] == 0
    assert book.pnl.iloc[1] == -990
    _, ex_day_buy = replay(close, close, weights, start=0, capital=10000, delay=1, slip_bps=2, fees=FEES,
                           action_details={(1, 0): [event]})
    assert ex_day_buy["held_action_records"] == []
    rows = [dict(a["held_action_records"][0]), dict(a["held_action_records"][0])]
    assert entitlement_summary(rows)["indicative_gross_dividend_inr"] == 0


def test_dividend_receivable_offsets_ex_drop_and_only_later_becomes_cash():
    days = pd.bdate_range("2020-01-01", periods=6)
    close = pd.DataFrame({"A": [100., 90., 90., 90., 90., 90.]}, index=days)
    weights = pd.DataFrame({"A": [1.]}, index=days[:1])
    event = {"subject": "Dividend - Rs 10 Per Share", "ex_date": "2020-01-02",
             "pre_ex_adjustment_factor": 1., "gross_dividend_per_share": 10.}
    book, audit = replay(close, close, weights, start=0, capital=10000, delay=0, slip_bps=2,
                         fees=FEES, action_details={(1, 0): [event]},
                         dividend_delay_calendar_days=4)
    assert book.pnl.iloc[1] == 0
    assert book.cash.iloc[1] == book.cash.iloc[0]
    assert book.cash.iloc[3] == pytest.approx(book.cash.iloc[0] + 990)
    assert audit["gross_dividend_entitlement_inr"] == 990
    assert audit["dividend_cash_received_inr"] == 990
    assert audit["final_dividend_receivable_inr"] == 0


def test_successor_conversion_locks_source_and_values_only_whole_shares():
    days = pd.bdate_range("2020-01-01", periods=5)
    close = pd.DataFrame({"OLD": [100., 101., np.nan, np.nan, np.nan],
                          "NEW": [np.nan, np.nan, 80., 82., 84.]}, index=days)
    raw = close.copy()
    weights = pd.DataFrame({"OLD": [1., 0.], "NEW": [0., 0.]}, index=days[:2])
    event = {"event_id": "old_to_new", "source_index": 0, "successor_index": 1,
             "record_index": 1, "release_index": 2, "ratio_numerator": 1,
             "ratio_denominator": 2, "source_scale": 1., "successor_scale": 1.}
    book, audit = replay(close, raw, weights, start=0, capital=10000, delay=0,
                         slip_bps=2, fees=FEES, successor_events=[event])
    entitlement = audit["successor_entitlements"][0]
    assert book.orders.tolist() == [1, 0, 0, 0, 1]
    assert entitlement["source_shares"] == 99
    assert entitlement["whole_successor_shares"] == 49
    assert entitlement["fractional_successor_shares_unvalued"] == .5
    assert audit["successor_blackout_name_days"] == 1
    assert audit["held_missing_price_name_days"] == 0
    assert audit["pending_successor_events_at_end"] == []



def test_a_synthetic_source_fraction_converts_whole_shares_only():
    """MFT-212: a share count scaled by an implied demerger factor is not whole."""
    days = pd.bdate_range("2020-01-01", periods=5)
    close = pd.DataFrame({"OLD": [100., 101., np.nan, np.nan, np.nan],
                          "NEW": [np.nan, np.nan, 80., 82., 84.]}, index=days)
    weights = pd.DataFrame({"OLD": [1., 0.], "NEW": [0., 0.]}, index=days[:2])
    event = {"event_id": "old_to_new", "source_index": 0, "successor_index": 1,
             "record_index": 1, "release_index": 2, "ratio_numerator": 1,
             "ratio_denominator": 2, "source_scale": 1.5, "successor_scale": 1.}
    _, audit = replay(close, close, weights, start=0, capital=10000, delay=0,
                      slip_bps=2, fees=FEES, successor_events=[event])
    entitlement = audit["successor_entitlements"][0]
    assert entitlement["source_shares"] == 148  # 99 units x 1.5
    assert entitlement["fractional_source_shares_unvalued"] == .5
    assert entitlement["whole_successor_shares"] == 74

def test_one_source_snapshot_can_release_multiple_successor_legs():
    days = pd.bdate_range("2020-01-01", periods=4)
    close = pd.DataFrame({"OLD": [100., 101., np.nan, np.nan],
                          "NEW1": [np.nan, np.nan, 60., 61.],
                          "NEW2": [np.nan, np.nan, 400., 405.]}, index=days)
    weights = pd.DataFrame({"OLD": [1.], "NEW1": [0.], "NEW2": [0.]}, index=days[:1])
    common = {"conversion_group": "old_scheme", "source_index": 0,
              "record_index": 1, "release_index": 2, "source_scale": 1.}
    events = [
        {**common, "event_id": "old_to_new1", "successor_index": 1,
         "ratio_numerator": 1, "ratio_denominator": 1, "successor_scale": 1.},
        {**common, "event_id": "old_to_new2", "successor_index": 2,
         "ratio_numerator": 1, "ratio_denominator": 10, "successor_scale": 1.},
    ]
    _, audit = replay(close, close, weights, start=0, capital=10000, delay=0,
                      slip_bps=2, fees=FEES, successor_events=events)
    entitlements = {row["event_id"]: row for row in audit["successor_entitlements"]}
    assert entitlements["old_to_new1"]["whole_successor_shares"] == 99
    assert entitlements["old_to_new2"]["whole_successor_shares"] == 9
    assert {row["source_shares"] for row in entitlements.values()} == {99}
    assert audit["successor_blackout_name_days"] == 1
    assert audit["pending_successor_events_at_end"] == []


def test_successor_source_lock_can_precede_official_record_date():
    days = pd.bdate_range("2021-05-17", periods=4)
    closes = pd.DataFrame({"OLD": [100., np.nan, np.nan, np.nan],
                           "NEW": [np.nan, np.nan, np.nan, 80.]}, index=days)
    protocol = {"promotion_allowed": False, "transitions": [{
        "event_id": "scheme", "source": "OLD", "successor": "NEW",
        "source_lock_date": "2021-05-18", "record_date": "2021-05-19",
        "release_date": "2021-05-20", "ratio_numerator": 1, "ratio_denominator": 1,
    }]}

    event = prepare_successor_events(protocol, closes, {"OLD": [], "NEW": []})[0]

    assert event["record_index"] == 1
    assert event["record_date"] == "2021-05-19"


@pytest.mark.parametrize("subject,expected", [
    ("Annual General Meeting/Dividend - Rs 1.25/- Per Share", 1.25),
    ("Dividend - Re 1 Per Share", 1.),
    ("Revised Dividend Rs 2 Per Share", None),
    ("Dividend 20%", None),
    ("Bonus 1:1 / Dividend Rs 2 Per Share", None),
    ("Dividend Rs 1 Per Share / Special Dividend Rs 2 Per Share", None),
    ("Dividend Rs 2", None),
])
def test_unambiguous_rupee_amount_only(subject, expected):
    assert dividend_rupees(subject) == expected
