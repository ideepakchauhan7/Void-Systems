"""Python mirror of void-systems/markets/strategies/costs/india_transaction_costs.h.

The C++ header is the source of truth -- it is what the live engine and the
same-path backtester charge. This module exists only because the bar-level
research backtester is Python and must charge IDENTICAL costs; research that
prices trades differently from execution is how a desk convinces itself of an
edge it does not have.

The mirror is not trusted on faith. void-systems/tests/unit/test_india_costs.py runs the C++
binary ./build/test_india_transaction_costs and asserts the round-trip bps
printed there match this module to within a rupee-rounding tolerance, so the two
cannot silently drift. If you change a rate, change it in the header FIRST.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Iterable


class InstrumentClass(str, Enum):
    EQUITY_DELIVERY = "equity_delivery"
    EQUITY_INTRADAY = "equity_intraday"
    EQUITY_FUTURES = "equity_futures"
    EQUITY_OPTIONS = "equity_options"
    # MCX and currency derivatives -- a cost regime the desk had never costed.
    COMMODITY_FUTURES = "commodity_futures"
    COMMODITY_OPTIONS = "commodity_options"
    CURRENCY_FUTURES = "currency_futures"
    CURRENCY_OPTIONS = "currency_options"
    # Equity ETF units held overnight (NIFTYBEES), MFT-183.
    EQUITY_ETF_DELIVERY = "equity_etf_delivery"


@dataclass(frozen=True)
class CostRates:
    stt_buy: float
    stt_sell: float
    exchange_txn: float
    sebi: float
    stamp_buy: float
    gst_rate: float = 0.18
    brokerage_flat: float = 20.0
    brokerage_pct: float = 0.0003


# Mirrors `kBrokerageFlatOnly` in the header: a class with no percentage
# alternative sets the percentage high enough that the flat fee always binds, so
# `min(flat, pct * notional)` stays the one formula. See the header for why
# brokerage is per class and why getting it wrong is a small-book bug.
BROKERAGE_FLAT_ONLY = 1.0
# Commodity and currency brokerage is unverified against published rates; those
# classes are unused, so this is a known gap rather than a live error.
UNVERIFIED_BROKERAGE_PCT = 0.0003

# Rates current as of 2026-08 (NSE cash transaction charge 0.00307% from
# 2026-03-01, corrected by MFT-183), including the 2026-04-01 Budget hike to F&O STT
# (futures 0.02% -> 0.05%, options premium 0.10% -> 0.15%). For options the
# charged base is PREMIUM turnover, never contract value.
_RATES: dict[InstrumentClass, CostRates] = {
    InstrumentClass.EQUITY_DELIVERY: CostRates(0.001, 0.001, 0.0000307, 0.000001, 0.00015,
                                               0.18, 20.0, BROKERAGE_FLAT_ONLY),
    InstrumentClass.EQUITY_INTRADAY: CostRates(0.0, 0.00025, 0.0000307, 0.000001, 0.00003,
                                               0.18, 20.0, 0.001),
    InstrumentClass.EQUITY_FUTURES: CostRates(0.0, 0.0005, 0.0000173, 0.000001, 0.00002,
                                              0.18, 20.0, 0.0005),
    InstrumentClass.EQUITY_OPTIONS: CostRates(0.0, 0.0015, 0.0003503, 0.000001, 0.00003,
                                              0.18, 20.0, BROKERAGE_FLAT_ONLY),
    # CTT 0.01% sell side (non-agri); a fifth of the equity-futures STT rate.
    InstrumentClass.COMMODITY_FUTURES: CostRates(0.0, 0.0001, 0.000021, 0.000001, 0.00002,
                                                 0.18, 20.0, UNVERIFIED_BROKERAGE_PCT),
    # CTT 0.05% of premium on the short side; exchange charge 0.0418% dominates.
    InstrumentClass.COMMODITY_OPTIONS: CostRates(0.0, 0.0005, 0.000418, 0.000001, 0.00003,
                                                 0.18, 20.0, UNVERIFIED_BROKERAGE_PCT),
    # No STT and no CTT -- currency derivatives sit outside both regimes.
    InstrumentClass.CURRENCY_FUTURES: CostRates(0.0, 0.0, 0.0000035, 0.000001, 0.000001,
                                                0.18, 20.0, UNVERIFIED_BROKERAGE_PCT),
    InstrumentClass.CURRENCY_OPTIONS: CostRates(0.0, 0.0, 0.000311, 0.000001, 0.000001,
                                                0.18, 20.0, UNVERIFIED_BROKERAGE_PCT),
    # STT 0.001% sell only; stamp at the conservative equity-delivery 0.015%.
    InstrumentClass.EQUITY_ETF_DELIVERY: CostRates(0.0, 0.00001, 0.0000307, 0.000001, 0.00015,
                                                   0.18, 20.0, BROKERAGE_FLAT_ONLY),
}


def rates_for(instrument_class: InstrumentClass) -> CostRates:
    return _RATES[instrument_class]


@dataclass(frozen=True)
class CostBreakdown:
    brokerage: float = 0.0
    stt: float = 0.0
    exchange: float = 0.0
    sebi: float = 0.0
    stamp_duty: float = 0.0
    gst: float = 0.0
    slippage: float = 0.0

    @property
    def total(self) -> float:
        return self.brokerage + self.stt + self.exchange + self.sebi + self.stamp_duty + self.gst + self.slippage


def brokerage_for(notional: float, rates: CostRates) -> float:
    if notional <= 0.0:
        return 0.0
    return min(rates.brokerage_flat, rates.brokerage_pct * notional)


def one_side(
    notional: float,
    sell_side: bool,
    instrument_class: InstrumentClass = InstrumentClass.EQUITY_INTRADAY,
    slippage: float = 0.0,
) -> CostBreakdown:
    r = rates_for(instrument_class)
    n = max(0.0, notional)
    brokerage = brokerage_for(n, r)
    exchange = n * r.exchange_txn
    sebi = n * r.sebi
    return CostBreakdown(
        brokerage=brokerage,
        stt=n * (r.stt_sell if sell_side else r.stt_buy),
        exchange=exchange,
        sebi=sebi,
        stamp_duty=0.0 if sell_side else n * r.stamp_buy,
        gst=(brokerage + exchange + sebi) * r.gst_rate,
        slippage=max(0.0, slippage),
    )


def round_trip_cost(notional: float, instrument_class: InstrumentClass = InstrumentClass.EQUITY_INTRADAY) -> float:
    """Total statutory cost of buying and selling `notional` once, in rupees."""
    return one_side(notional, False, instrument_class).total + one_side(notional, True, instrument_class).total


def round_trip_bps(notional: float, instrument_class: InstrumentClass = InstrumentClass.EQUITY_INTRADAY) -> float:
    """Round-trip cost as basis points of one leg's notional -- the number the
    >10 bps edge rule is measured against."""
    if notional <= 0.0:
        return 0.0
    return round_trip_cost(notional, instrument_class) / notional * 10000.0


# MFT-048: the shared cost-aggregation entry point for OPERATIONAL code
# (reconciliation, tax, compliance) that needs a turnover-shaped cost summary
# over a real fill stream, not a single round trip. This replaces
# void-systems/intelligence/agents/shared/firm_management.transaction_costs(), which hardcoded its own
# rate table -- missing the 2026-04-01 F&O STT hike and charging every fill at
# the equity-intraday rate regardless of instrument -- alongside the header
# and this module's own _RATES table. That was a THIRD divergent cost model in
# a codebase whose whole point is that there is exactly one.
#
# round_trip_cost()/round_trip_bps() price exactly one buy and one sell of the
# SAME notional, which is what a research backtest wants but not what a real
# fill stream looks like: partial fills, unequal buy/sell notional, and
# multiple orders. one_side() is the right primitive for that, called once per
# fill on its own side.
def costs_for_fills(
    fills: Iterable[tuple[Any, str, float]],
    instrument_class: InstrumentClass = InstrumentClass.EQUITY_INTRADAY,
) -> dict[str, float]:
    """Aggregate statutory costs over a raw fill stream.

    Each fill is (order_key, side, notional). side must be "BUY" or "SELL";
    anything else (e.g. "UNKNOWN") is skipped, matching how callers already
    treat unresolvable sides. order_key groups fills so brokerage is charged
    once per ORDER, not once per fill -- a real broker charges a flat fee per
    executed order, and an order that fills in several partial pieces must
    not be charged that fee multiple times. This mirrors PositionPnL::apply_fill
    in void-systems/apps/trading-core/pnl/pnl_engine.h, which dedupes brokerage by client_order_id for
    exactly this reason. STT/exchange/SEBI/stamp duty ARE proportional to each
    fill's own notional and correctly sum fill-by-fill.

    This module has no opinion on what a "fill" or an "order" looks like as a
    dict -- callers extract (order_key, side, notional) from their own row
    shapes before calling this, keeping this module a pure mirror of the
    C++ header with no dependency on agent/ops row conventions.
    """
    r = rates_for(instrument_class)
    order_notional: dict[Any, float] = {}
    stt = exchange = sebi = stamp = 0.0
    buy_value = sell_value = turnover = 0.0
    for order_key, side, notional in fills:
        if notional <= 0.0 or side not in ("BUY", "SELL"):
            continue
        sell_side = side == "SELL"
        turnover += notional
        if sell_side:
            sell_value += notional
        else:
            buy_value += notional
        stt += notional * (r.stt_sell if sell_side else r.stt_buy)
        exchange += notional * r.exchange_txn
        sebi += notional * r.sebi
        if not sell_side:
            stamp += notional * r.stamp_buy
        order_notional[order_key] = order_notional.get(order_key, 0.0) + notional
    brokerage = sum(brokerage_for(n, r) for n in order_notional.values())
    gst = (brokerage + exchange + sebi) * r.gst_rate
    total = brokerage + stt + exchange + sebi + stamp + gst
    return {
        "brokerage": brokerage,
        "stt": stt,
        "exchange": exchange,
        "gst": gst,
        "sebi": sebi,
        "stamp_duty": stamp,
        "total": total,
        "turnover": turnover,
        "buy_value": buy_value,
        "sell_value": sell_value,
    }
