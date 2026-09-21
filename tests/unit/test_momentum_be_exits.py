"""BE exits must respect inventory, intent, capacity and non-spendable proceeds."""
import numpy as np
import pandas as pd
import pytest

from data.research.momentum_net_validation import replay, validation_cost
from test_momentum_net_validation import FEES


def sample():
    days = pd.bdate_range("2020-01-01", periods=8)
    marked = pd.DataFrame({"A": [100.] * 8}, index=days)
    raw = marked.copy()
    raw.iloc[1:] = np.nan
    decisions = pd.DataFrame({"A": [1., 0.]}, index=days[:2])
    evidence = {k: marked * (v / 100) for k, v in
                {"close": 100, "low": 90, "high": 110, "volume": 1000, "lag_volume": 1000}.items()}
    evidence.update(participation=.01, extra_bps=25)
    kwargs = dict(start=0, capital=10000, delay=0, slip_bps=2, fees=FEES)
    return marked, raw, decisions, evidence, kwargs


def test_BE_quarantine_partial_fills_and_delayed_cash():
    marked, raw, decisions, evidence, kwargs = sample()
    book, audit = replay(marked, raw, decisions, be_exit=evidence, **kwargs)
    assert book.orders.tolist() == [1, 0, 0, 1, 1, 1, 1, 1]
    assert all(s["shares"] == 10 for s in audit["BE_sales"])
    net_sale = 1000 - validation_cost(1000, True, 27, FEES)
    assert book.cash.iloc[5] == book.cash.iloc[0]
    assert book.cash.iloc[6] == pytest.approx(book.cash.iloc[0] + net_sale)
    assert audit["final_BE_receivable_inr"] == pytest.approx(net_sale * 3)
    assert audit["final_unliquidated_mark_inr"] == pytest.approx(4900)
    assert book.equity.iloc[-1] == pytest.approx(book.cash.iloc[-1] + net_sale * 3 + 4900)
    # No BE acquisition even when a positive target is scheduled there.
    be_only = raw * np.nan
    empty, _ = replay(marked, be_only, decisions, be_exit=evidence, **kwargs)
    assert empty.orders.sum() == 0


@pytest.mark.parametrize("blocked", ["daily_low", "missing_volume", "bonus", "cancel_intent"])
def test_BE_missing_evidence_and_delivery_never_fabricate_sales(blocked):
    marked, raw, decisions, evidence, kwargs = sample()
    if blocked == "daily_low":
        evidence["low"] = marked.copy()
    elif blocked == "missing_volume":
        evidence["lag_volume"][:] = np.nan
    elif blocked == "bonus":
        kwargs["action_kinds"] = {(2, 0): ["bonus"]}
    else:
        decisions.loc[marked.index[2]] = 1.
    book, audit = replay(marked, raw, decisions, be_exit=evidence, **kwargs)
    assert audit["BE_sales"] == []
    assert book.orders.sum() == 1


def test_successor_grant_is_quarantined_and_fraction_is_not_sold():
    marked, raw, _, evidence, kwargs = sample()
    marked["B"] = 100.
    raw["B"] = np.nan
    for k in ("close", "low", "high", "volume", "lag_volume"):
        evidence[k]["B"] = evidence[k]["A"]
    decisions = pd.DataFrame({"A": [1., 0.], "B": [0., 0.]}, index=marked.index[[0, 2]])
    event = dict(event_id="conversion", source_index=0, successor_index=1,
                 record_index=1, release_index=2, ratio_numerator=1, ratio_denominator=2,
                 source_scale=1., successor_scale=1.)
    _, audit = replay(marked, raw, decisions, successor_events=[event], be_exit=evidence, **kwargs)
    assert audit["BE_sales"][0]["date"] == str(marked.index[5].date())
    assert all(s["instrument"] == "B" for s in audit["BE_sales"])
    assert sum(s["shares"] for s in audit["BE_sales"]) == 30
    assert audit["successor_entitlements"][0]["fractional_successor_shares_unvalued"] == .5
