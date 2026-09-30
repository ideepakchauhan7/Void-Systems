from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from data.research.india_costs import (
    InstrumentClass,
    brokerage_for,
    one_side,
    rates_for,
    round_trip_bps,
)


CPP_BINARY = Path("build/test_india_transaction_costs")


def test_equity_intraday_stt_is_sell_side_only() -> None:
    assert one_side(1_000_000.0, True, InstrumentClass.EQUITY_INTRADAY).stt == pytest.approx(250.0)
    assert one_side(1_000_000.0, False, InstrumentClass.EQUITY_INTRADAY).stt == pytest.approx(0.0)


def test_stamp_duty_is_buy_side_only() -> None:
    assert one_side(1_000_000.0, False, InstrumentClass.EQUITY_INTRADAY).stamp_duty == pytest.approx(30.0)
    assert one_side(1_000_000.0, True, InstrumentClass.EQUITY_INTRADAY).stamp_duty == pytest.approx(0.0)


def test_delivery_is_the_only_class_charging_stt_both_sides() -> None:
    assert one_side(1_000_000.0, False, InstrumentClass.EQUITY_DELIVERY).stt == pytest.approx(1000.0)
    assert one_side(1_000_000.0, True, InstrumentClass.EQUITY_DELIVERY).stt == pytest.approx(1000.0)


def test_post_april_2026_fno_rates() -> None:
    assert one_side(1_000_000.0, True, InstrumentClass.EQUITY_FUTURES).stt == pytest.approx(500.0)
    assert one_side(1_000_000.0, True, InstrumentClass.EQUITY_OPTIONS).stt == pytest.approx(1500.0)


def test_gst_applies_to_brokerage_exchange_sebi_but_not_stt_or_stamp() -> None:
    side = one_side(1_000_000.0, False, InstrumentClass.EQUITY_INTRADAY)
    assert side.gst == pytest.approx((side.brokerage + side.exchange + side.sebi) * 0.18)


def test_brokerage_crossover_between_flat_and_percentage() -> None:
    rates = rates_for(InstrumentClass.EQUITY_INTRADAY)
    assert brokerage_for(10_000.0, rates) == pytest.approx(10.0)     # 0.10% binds
    assert brokerage_for(1_000_000.0, rates) == pytest.approx(20.0)  # flat fee binds
    assert brokerage_for(0.0, rates) == 0.0


def test_delivery_and_options_brokerage_has_no_percentage_alternative() -> None:
    """The correction that mattered. Both were modelled as min(Rs 20, 0.03%), so
    at the ~Rs 37,000 order a Rs 5M book across ~135 legs actually places, the
    model charged Rs 11.10 against a real Rs 20 -- an 80% understatement of the
    largest single component of the cost stack at that size. Invisible above the
    cap, which is why eleven years of Rs 50M backtests never surfaced it."""
    for cls in (InstrumentClass.EQUITY_DELIVERY, InstrumentClass.EQUITY_OPTIONS):
        rates = rates_for(cls)
        for notional in (1_000.0, 37_000.0, 1_000_000.0):
            assert brokerage_for(notional, rates) == pytest.approx(20.0)


def test_a_small_book_pays_far_more_than_the_canonical_table_says() -> None:
    """The canonical bps table is quoted at Rs 10L a leg and is unchanged by this
    correction. A desk reading it at its own order size would be badly wrong, so
    the gap is pinned rather than left to be rediscovered."""
    canonical = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_DELIVERY)
    small_book = round_trip_bps(37_000.0, InstrumentClass.EQUITY_DELIVERY)
    assert canonical == pytest.approx(22.70, abs=0.05)
    assert small_book > canonical + 10.0


def test_equity_etf_pays_stt_only_on_the_sell_side_at_a_hundredth_of_shares() -> None:
    """MFT-183: ETF units pay 0.001% STT on the sale and none on the purchase,
    against 0.1% both sides for shares. That is what makes an index-ETF book
    cheaper than equity delivery by ~20 bps a round trip."""
    assert one_side(1_000_000.0, False, InstrumentClass.EQUITY_ETF_DELIVERY).stt == 0.0
    assert one_side(1_000_000.0, True, InstrumentClass.EQUITY_ETF_DELIVERY).stt == pytest.approx(10.0)
    etf = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_ETF_DELIVERY)
    assert etf == pytest.approx(2.82, abs=0.01)
    assert round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_DELIVERY) - etf > 19.0


def test_options_cost_far_exceeds_cash() -> None:
    cash = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_INTRADAY)
    options = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_OPTIONS)
    assert options > cash * 3.0


def test_currency_derivatives_carry_neither_stt_nor_ctt() -> None:
    """The reason currency is the cheapest thing on the desk: it sits outside
    both the securities and the commodities transaction-tax regimes."""
    for sell_side in (True, False):
        assert one_side(1_000_000.0, sell_side, InstrumentClass.CURRENCY_FUTURES).stt == 0.0
        assert one_side(1_000_000.0, sell_side, InstrumentClass.CURRENCY_OPTIONS).stt == 0.0


def test_commodity_ctt_is_sell_side_and_a_fifth_of_equity_futures_stt() -> None:
    assert one_side(1_000_000.0, True, InstrumentClass.COMMODITY_FUTURES).stt == pytest.approx(100.0)
    assert one_side(1_000_000.0, False, InstrumentClass.COMMODITY_FUTURES).stt == pytest.approx(0.0)
    equity = one_side(1_000_000.0, True, InstrumentClass.EQUITY_FUTURES).stt
    assert one_side(1_000_000.0, True, InstrumentClass.COMMODITY_FUTURES).stt == pytest.approx(equity / 5.0)


def test_the_cost_floor_ranking_across_every_class() -> None:
    """Pins the ordering Move 1 established. Currency futures are ~26x cheaper
    than equity intraday, which is the finding that made these classes worth
    adding -- if this ordering ever changes, a rate has been edited."""
    bps = {c: round_trip_bps(10_000_000.0, c) for c in InstrumentClass}
    assert bps[InstrumentClass.CURRENCY_FUTURES] < bps[InstrumentClass.COMMODITY_FUTURES]
    assert bps[InstrumentClass.COMMODITY_FUTURES] < bps[InstrumentClass.EQUITY_INTRADAY]
    assert bps[InstrumentClass.EQUITY_INTRADAY] < bps[InstrumentClass.EQUITY_FUTURES]
    assert bps[InstrumentClass.CURRENCY_OPTIONS] < bps[InstrumentClass.COMMODITY_OPTIONS]
    assert bps[InstrumentClass.COMMODITY_OPTIONS] < bps[InstrumentClass.EQUITY_OPTIONS]
    assert bps[InstrumentClass.EQUITY_DELIVERY] > bps[InstrumentClass.EQUITY_FUTURES]


def test_degenerate_notionals() -> None:
    assert one_side(0.0, True).total == pytest.approx(0.0)
    assert one_side(-5000.0, True).total == pytest.approx(0.0)
    assert round_trip_bps(0.0) == 0.0


@pytest.mark.skipif(not CPP_BINARY.exists(), reason="C++ cost test binary not built")
def test_python_mirror_matches_the_cpp_source_of_truth() -> None:
    """The C++ header is authoritative. This asserts the Python mirror charges the
    same round-trip cost, so research and execution cannot silently diverge -- the
    exact failure mode that motivated unifying the cost model in the first place."""
    output = subprocess.run([str(CPP_BINARY)], capture_output=True, text=True, timeout=60, check=True).stdout
    match = re.search(
        r"round_trip_bps @ 10L/leg\s+intraday=([\d.]+)\s+futures=([\d.]+)\s+options=([\d.]+)"
        r"\s+delivery=([\d.]+)\s+comm_fut=([\d.]+)\s+comm_opt=([\d.]+)"
        r"\s+curr_fut=([\d.]+)\s+curr_opt=([\d.]+)\s+etf_del=([\d.]+)",
        output,
    )
    assert match, f"could not parse C++ cost output:\n{output}"

    cpp = {
        InstrumentClass.EQUITY_INTRADAY: float(match.group(1)),
        InstrumentClass.EQUITY_FUTURES: float(match.group(2)),
        InstrumentClass.EQUITY_OPTIONS: float(match.group(3)),
        InstrumentClass.EQUITY_DELIVERY: float(match.group(4)),
        InstrumentClass.COMMODITY_FUTURES: float(match.group(5)),
        InstrumentClass.COMMODITY_OPTIONS: float(match.group(6)),
        InstrumentClass.CURRENCY_FUTURES: float(match.group(7)),
        InstrumentClass.CURRENCY_OPTIONS: float(match.group(8)),
        InstrumentClass.EQUITY_ETF_DELIVERY: float(match.group(9)),
    }
    for instrument_class, cpp_bps in cpp.items():
        python_bps = round_trip_bps(1_000_000.0, instrument_class)
        assert python_bps == pytest.approx(cpp_bps, abs=1e-3), (
            f"{instrument_class.value}: python={python_bps} cpp={cpp_bps} -- "
            "the Python mirror has drifted from void-systems/markets/strategies/costs/india_transaction_costs.h"
        )
