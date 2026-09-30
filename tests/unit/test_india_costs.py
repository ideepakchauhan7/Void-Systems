from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from data.research.india_costs import (
    InstrumentClass,
    brokerage_for,
    costs_for_fills,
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


def test_flattrade_brokerage_is_nil_in_every_class_at_every_size() -> None:
    """MFT-186: Flattrade charges nil brokerage in every segment. Under Upstox it
    was flat Rs 20 (delivery, options) or min(Rs 20, 0.10%/0.05%) (intraday,
    futures) -- the largest line of the stack at a Rs 5M book's ~Rs 37k legs."""
    for cls in InstrumentClass:
        for notional in (1_000.0, 37_000.0, 1_000_000.0):
            assert brokerage_for(notional, rates_for(cls)) == 0.0


def test_dp_is_charged_on_delivery_sells_only_with_gst() -> None:
    """MFT-189: Rs 20 + GST per scrip sold from demat, which no model charged."""
    for cls in (InstrumentClass.EQUITY_DELIVERY, InstrumentClass.EQUITY_ETF_DELIVERY):
        sell = one_side(37_000.0, True, cls)
        assert sell.dp == 20.0
        assert sell.gst == pytest.approx((sell.exchange + sell.sebi + 20.0) * 0.18)
        assert one_side(37_000.0, False, cls).dp == 0.0
    for cls in (InstrumentClass.EQUITY_INTRADAY, InstrumentClass.EQUITY_FUTURES, InstrumentClass.EQUITY_OPTIONS):
        assert one_side(37_000.0, True, cls).dp == 0.0


def test_dp_is_charged_once_per_sell_order_not_per_fill() -> None:
    split = costs_for_fills([("o1", "SELL", 20_000.0), ("o1", "SELL", 17_000.0), ("o2", "BUY", 37_000.0)],
                            InstrumentClass.EQUITY_DELIVERY)
    assert split["dp"] == 20.0
    two = costs_for_fills([("o1", "SELL", 18_500.0), ("o2", "SELL", 18_500.0)], InstrumentClass.EQUITY_DELIVERY)
    assert two["dp"] == 40.0


def test_a_small_book_pays_more_than_the_canonical_table_says() -> None:
    """The canonical bps table is quoted at Rs 10L a leg. The flat DP charge makes
    a Rs 37k delivery leg ~6 bps dearer, so the gap is pinned."""
    canonical = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_DELIVERY)
    small_book = round_trip_bps(37_000.0, InstrumentClass.EQUITY_DELIVERY)
    assert canonical == pytest.approx(22.48, abs=0.05)
    assert small_book == pytest.approx(28.63, abs=0.05)


def test_equity_etf_pays_stt_only_on_the_sell_side_at_a_hundredth_of_shares() -> None:
    """MFT-183: ETF units pay 0.001% STT on the sale and none on the purchase,
    against 0.1% both sides for shares. That is what makes an index-ETF book
    cheaper than equity delivery by ~20 bps a round trip."""
    assert one_side(1_000_000.0, False, InstrumentClass.EQUITY_ETF_DELIVERY).stt == 0.0
    assert one_side(1_000_000.0, True, InstrumentClass.EQUITY_ETF_DELIVERY).stt == pytest.approx(10.0)
    etf = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_ETF_DELIVERY)
    assert etf == pytest.approx(2.58, abs=0.01)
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
