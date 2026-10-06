"""Stock-borrow constraints for cash-equity shorts (data.research.slb_borrow)."""
from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from data.research.slb_borrow import (
    DATA_MISSING,
    NO_BORROW,
    NOT_ELIGIBLE,
    BorrowBook,
    BorrowConfig,
    SeriesQuote,
    constrain_shorts,
    leg_pnl,
    _assert_no_naked_short,
)

DAYS = pd.bdate_range("2024-01-01", periods=10)
PRICE = 100.0


def frames(short_notional: float = -10_000.0, days=DAYS):
    target = pd.DataFrame({"A": short_notional}, index=days)
    target.iloc[0] = 0.0          # the signal starts on day 1: day 0 has no previous session to read
    prices = pd.DataFrame({"A": PRICE}, index=days)
    return target, prices


def book_with(quantity: float = 1_000.0, expiry: date = date(2024, 3, 1), fee: float = 0.1,
              eligible: bool | None = True, missing: set = frozenset(), days=DAYS) -> BorrowBook:
    book = BorrowBook()
    for d in days:
        if d in missing:
            book.quotes[d], book.eligible[d] = None, None
            continue
        book.quotes[d] = {"A": [SeriesQuote(expiry, fee, quantity)]} if quantity else {}
        book.eligible[d] = None if eligible is None else ({"A"} if eligible else set())
    return book


REALISTIC = BorrowConfig.for_mode("realistic", expected_hold_days=5)




def test_rejected_when_borrow_quantity_is_zero():
    target, prices = frames()
    out = constrain_shorts(target, prices, book_with(quantity=0), REALISTIC)
    assert (out.positions["A"] == 0).all()
    assert all(r.reason == NO_BORROW for r in out.rejections)


def test_rejected_and_unknown_when_borrow_data_missing_in_realistic_mode():
    target, prices = frames()
    out = constrain_shorts(target, prices, book_with(missing=set(DAYS)), REALISTIC)
    assert (out.positions["A"] == 0).all()
    assert out.rejections and all(r.reason == DATA_MISSING and r.status == "UNKNOWN" for r in out.rejections)
    # The optimistic sensitivity is the only mode that may assume borrow existed.
    optimistic = constrain_shorts(target, prices, book_with(missing=set(DAYS)),
                                  BorrowConfig.for_mode("optimistic", expected_hold_days=5))
    assert (optimistic.positions["A"].iloc[1:] < 0).all()


def test_short_is_sized_by_available_borrow_quantity():
    target, prices = frames(-10_000.0)                       # 100 shares wanted
    out = constrain_shorts(target, prices, book_with(quantity=40), REALISTIC)
    assert out.borrowed_shares["A"].iloc[1] == 40
    assert out.positions["A"].iloc[1] == pytest.approx(-40 * PRICE)
    partial = out.rejections[0]
    assert partial.intended_qty == 60 and partial.available_qty == 40
    # Conservative mode does not size down: 40 < 1.5 x headroom of 100 wanted.
    cons = constrain_shorts(target, prices, book_with(quantity=40),
                            BorrowConfig.for_mode("conservative", expected_hold_days=5, max_adv_fraction=1.0))
    assert (cons.positions["A"] == 0).all()


def test_borrow_fees_reduce_pnl():
    days = DAYS
    target, _ = frames()
    prices = pd.DataFrame({"A": [PRICE - i for i in range(len(days))]}, index=days)   # falling: short earns
    cheap = constrain_shorts(target, prices, book_with(fee=0.0), REALISTIC)
    costly = constrain_shorts(target, prices, book_with(fee=0.5), REALISTIC)
    assert costly.fees.sum() > 0 and cheap.fees.sum() == 0
    gross_c, _ = leg_pnl(costly.positions, prices, costly.borrowed_shares)
    gross_0, _ = leg_pnl(cheap.positions, prices, cheap.borrowed_shares)
    assert gross_c.sum() - costly.fees.sum() < gross_0.sum() - cheap.fees.sum()


def test_short_cannot_outlive_its_borrow_without_rollover():
    expiry = DAYS[4].date()
    target, prices = frames()
    book = book_with(expiry=expiry, fee=0.01)
    # From the expiry session on, nothing is lent any more: the rollover must fail.
    for d in DAYS[3:]:
        book.quotes[d] = {}
    out = constrain_shorts(target, prices, book, BorrowConfig.for_mode("realistic", expected_hold_days=1))
    assert out.positions["A"].iloc[1] < 0
    assert (out.positions["A"].loc[DAYS[4]:] == 0).all()
    assert out.forced_exits and out.forced_exits[0]["reason"] == "borrow_expired_no_rollover"


def test_no_short_when_not_historically_eligible():
    target, prices = frames()
    out = constrain_shorts(target, prices, book_with(quantity=0, eligible=False), REALISTIC)
    assert (out.positions["A"] == 0).all()
    assert all(r.reason == NOT_ELIGIBLE for r in out.rejections)


def test_decision_never_reads_same_day_or_future_borrow_data():
    target, prices = frames()
    target.iloc[5], target.iloc[6:] = -11_000.0, -12_000.0     # rebalances on day 5 and day 6
    book = book_with(quantity=0)
    # Borrow appears ONLY on day 5's own file. Day 5's decision must not see it;
    # day 6 (reading day 5) may.
    book.quotes[DAYS[5]] = {"A": [SeriesQuote(date(2024, 3, 1), 0.1, 1_000.0)]}
    out = constrain_shorts(target, prices, book, REALISTIC)
    assert (out.positions["A"].loc[:DAYS[5]] == 0).all()
    assert out.positions["A"].loc[DAYS[6]] < 0


def test_no_naked_short_is_ever_created():
    target, prices = frames()
    for book in (book_with(), book_with(quantity=0), book_with(quantity=7),
                 book_with(missing=set(DAYS[::2]))):
        out = constrain_shorts(target, prices, book, REALISTIC)
        assert not ((out.positions < 0) & (out.borrowed_shares <= 0)).to_numpy().any()
    with pytest.raises(AssertionError):
        _assert_no_naked_short(pd.DataFrame({"A": [-1.0]}), pd.DataFrame({"A": [0]}))


def test_theoretical_mode_allows_every_short_and_charges_nothing():
    target, prices = frames()
    out = constrain_shorts(target, prices, book_with(quantity=0, eligible=False),
                           BorrowConfig.for_mode("theoretical"))
    assert (out.positions["A"].iloc[1:] < 0).all() and out.fees.sum() == 0 and not out.rejections


def test_longs_pass_unchanged():
    target, prices = frames(5_000.0)
    out = constrain_shorts(target, prices, book_with(quantity=0), REALISTIC)
    assert (out.positions["A"].iloc[1:] == 5_000.0).all() and out.attempts == 0


def test_rejected_short_is_not_retried_until_the_next_rebalance():
    target, prices = frames()
    target.iloc[6:] = -20_000.0                              # a rebalance on day 6
    book = book_with(quantity=0)
    for d in DAYS[2:]:                                       # borrow appears after the day-1 decision
        book.quotes[d] = {"A": [SeriesQuote(date(2024, 3, 1), 0.1, 1_000.0)]}
    out = constrain_shorts(target, prices, book, REALISTIC)
    assert (out.positions["A"].loc[:DAYS[5]] == 0).all()    # no late entry between rebalances
    assert out.positions["A"].loc[DAYS[6]] < 0               # the next rebalance can open it
    assert out.attempts == 2                                 # day 1 and day 6, not daily
