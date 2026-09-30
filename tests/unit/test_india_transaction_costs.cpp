// Verifies the canonical Indian cost schedule. The numbers here are the reason
// the >10 bps edge rule exists -- if these drift, every backtest silently lies.

#include "markets/strategies/costs/india_transaction_costs.h"

#include <cmath>
#include <gtest/gtest.h>
#include <iostream>

using namespace void_systems::costs;

constexpr double kNotional = 1'000'000.0;  // ₹10 lakh per leg

static bool near(double a, double b, double tol = 1e-6) {
    return std::fabs(a - b) <= tol;
}

// Equity intraday: STT 0.025% sell only, stamp 0.003% buy only
TEST(IndiaTransactionCosts, EquityIntradayStatutoryLegs) {
    const auto sell = one_side(kNotional, true, InstrumentClass::EquityIntraday);
    EXPECT_TRUE(near(sell.stt, 250.0));        // 0.00025 * 10L
    EXPECT_TRUE(near(sell.stamp_duty, 0.0));   // stamp is buy-side only
    const auto buy = one_side(kNotional, false, InstrumentClass::EquityIntraday);
    EXPECT_TRUE(near(buy.stt, 0.0));           // intraday buyer pays no STT
    EXPECT_TRUE(near(buy.stamp_duty, 30.0));   // 0.00003 * 10L

    // Flattrade (MFT-186): nil brokerage.
    EXPECT_TRUE(near(buy.brokerage, 0.0));
    // GST applies to brokerage + exchange + SEBI, never to STT or stamp.
    const double expected_gst = (buy.brokerage + buy.exchange + buy.sebi) * 0.18;
    EXPECT_TRUE(near(buy.gst, expected_gst));
}

// The regression this whole header exists to prevent
// SlippageModel used to charge STT at a flat 0.0001 (1 bp) for everything.
// Equity intraday is 2.5x that; options premium is 15x.
TEST(IndiaTransactionCosts, OldFlatSttBugStaysFixed) {
    const double old_buggy_stt = kNotional * 0.0001;
    EXPECT_TRUE(near(old_buggy_stt, 100.0));
    EXPECT_TRUE(one_side(kNotional, true, InstrumentClass::EquityIntraday).stt > old_buggy_stt * 2.0);
    EXPECT_TRUE(one_side(kNotional, true, InstrumentClass::EquityOptions).stt > old_buggy_stt * 14.0);
}

// Post-2026-04-01 F&O rates
TEST(IndiaTransactionCosts, Post2026FnoRates) {
    // Futures STT went 0.02% -> 0.05% on 1 Apr 2026.
    EXPECT_TRUE(near(one_side(kNotional, true, InstrumentClass::EquityFutures).stt, 500.0));
    // Options STT went 0.10% -> 0.15% of premium on the short side.
    EXPECT_TRUE(near(one_side(kNotional, true, InstrumentClass::EquityOptions).stt, 1500.0));
    // Buyers of futures/options pay no STT.
    EXPECT_TRUE(near(one_side(kNotional, false, InstrumentClass::EquityFutures).stt, 0.0));
    EXPECT_TRUE(near(one_side(kNotional, false, InstrumentClass::EquityOptions).stt, 0.0));
}

// Equity delivery is the only class charging STT on BOTH sides
TEST(IndiaTransactionCosts, DeliveryChargesSttOnBothSides) {
    EXPECT_TRUE(near(one_side(kNotional, false, InstrumentClass::EquityDelivery).stt, 1000.0));
    EXPECT_TRUE(near(one_side(kNotional, true, InstrumentClass::EquityDelivery).stt, 1000.0));
}

// Round-trip floor vs the >10 bps design rule
TEST(IndiaTransactionCosts, RoundTripFloorAndPrintedTable) {
    const double intraday_bps = round_trip_bps(kNotional, InstrumentClass::EquityIntraday);
    // Sanity band: comfortably above 2 bps and well under 10, i.e. a real
    // strategy must clear costs with room to spare, not scrape past them.
    EXPECT_TRUE(intraday_bps > 3.0);
    EXPECT_TRUE(intraday_bps < 10.0);

    // Options are drastically more expensive per rupee of premium -- any
    // options strategy needs a far larger edge than a cash one.
    const double options_bps = round_trip_bps(kNotional, InstrumentClass::EquityOptions);
    EXPECT_TRUE(options_bps > intraday_bps * 3.0);

    // Costs must be monotone in the obvious direction.
    EXPECT_TRUE(round_trip_bps(kNotional, InstrumentClass::EquityFutures) > intraday_bps);

    // Currency carries neither STT nor CTT and commodities pay CTT at a
    // fifth of the futures STT rate, so both must come out below equity.
    // This is the whole reason those classes were added.
    EXPECT_TRUE(round_trip_bps(kNotional, InstrumentClass::CurrencyFutures) <
           round_trip_bps(kNotional, InstrumentClass::CommodityFutures));
    EXPECT_TRUE(round_trip_bps(kNotional, InstrumentClass::CommodityFutures) < intraday_bps);

    std::cout << "round_trip_bps @ 10L/leg"
              << "  intraday=" << intraday_bps
              << "  futures=" << round_trip_bps(kNotional, InstrumentClass::EquityFutures)
              << "  options=" << options_bps
              << "  delivery=" << round_trip_bps(kNotional, InstrumentClass::EquityDelivery)
              << "  comm_fut=" << round_trip_bps(kNotional, InstrumentClass::CommodityFutures)
              << "  comm_opt=" << round_trip_bps(kNotional, InstrumentClass::CommodityOptions)
              << "  curr_fut=" << round_trip_bps(kNotional, InstrumentClass::CurrencyFutures)
              << "  curr_opt=" << round_trip_bps(kNotional, InstrumentClass::CurrencyOptions)
              << "  etf_del=" << round_trip_bps(kNotional, InstrumentClass::EquityEtfDelivery) << "\n";
}

// Flattrade (MFT-186): brokerage is nil in every class and at every ticket size.
TEST(IndiaTransactionCosts, FlattradeBrokerageIsNilEverywhere) {
    for (const auto cls : {InstrumentClass::EquityDelivery, InstrumentClass::EquityIntraday,
                           InstrumentClass::EquityFutures, InstrumentClass::EquityOptions,
                           InstrumentClass::CommodityFutures, InstrumentClass::CommodityOptions,
                           InstrumentClass::CurrencyFutures, InstrumentClass::CurrencyOptions,
                           InstrumentClass::EquityEtfDelivery}) {
        for (const double notional : {1'000.0, 37'000.0, 1'000'000.0}) {
            EXPECT_TRUE(near(one_side(notional, false, cls).brokerage, 0.0));
            EXPECT_TRUE(near(one_side(notional, true, cls).brokerage, 0.0));
        }
    }
}

// MFT-189: Rs 20 + GST per scrip sold from demat; delivery classes only, sells only.
TEST(IndiaTransactionCosts, DpChargeOnDeliverySellsOnly) {
    for (const auto cls : {InstrumentClass::EquityDelivery, InstrumentClass::EquityEtfDelivery}) {
        const auto sell = one_side(37'000.0, true, cls);
        EXPECT_TRUE(near(sell.dp, 20.0));
        EXPECT_TRUE(near(sell.gst, (sell.exchange + sell.sebi + 20.0) * 0.18));
        EXPECT_TRUE(near(one_side(37'000.0, false, cls).dp, 0.0));
        EXPECT_TRUE(near(round_trip(37'000.0, cls).dp, 20.0));
    }
    for (const auto cls : {InstrumentClass::EquityIntraday, InstrumentClass::EquityFutures,
                           InstrumentClass::EquityOptions}) {
        EXPECT_TRUE(near(one_side(37'000.0, true, cls).dp, 0.0));
    }
    EXPECT_TRUE(near(one_side(0.0, true, InstrumentClass::EquityDelivery).total(), 0.0));
    // A flat per-sell charge weighs more on small tickets.
    EXPECT_TRUE(round_trip_bps(37'000.0, InstrumentClass::EquityDelivery) >
                round_trip_bps(1'000'000.0, InstrumentClass::EquityDelivery));
}

// Degenerate inputs
TEST(IndiaTransactionCosts, DegenerateInputs) {
    const auto zero = one_side(0.0, true, InstrumentClass::EquityIntraday);
    EXPECT_TRUE(near(zero.total(), 0.0));
    const auto negative = one_side(-5000.0, true, InstrumentClass::EquityIntraday);
    EXPECT_TRUE(near(negative.total(), 0.0));
    EXPECT_TRUE(near(round_trip_bps(0.0, InstrumentClass::EquityIntraday), 0.0));
}

// Slippage passes through and is floored at zero
TEST(IndiaTransactionCosts, SlippagePassesThroughFlooredAtZero) {
    EXPECT_TRUE(near(one_side(kNotional, true, InstrumentClass::EquityIntraday, 750.0).slippage, 750.0));
    EXPECT_TRUE(near(one_side(kNotional, true, InstrumentClass::EquityIntraday, -750.0).slippage, 0.0));
}
