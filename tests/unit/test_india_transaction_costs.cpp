// Verifies the canonical Indian cost schedule. The numbers here are the reason
// the >10 bps edge rule exists -- if these drift, every backtest silently lies.

#include "markets/strategies/costs/india_transaction_costs.h"

#undef NDEBUG
#include <cassert>
#include <cmath>
#include <iostream>

using namespace void_systems::costs;

static bool near(double a, double b, double tol = 1e-6) {
    return std::fabs(a - b) <= tol;
}

int main() {
    constexpr double kNotional = 1'000'000.0;  // ₹10 lakh per leg

    // ---- Equity intraday: STT 0.025% sell only, stamp 0.003% buy only -------
    {
        const auto sell = one_side(kNotional, true, InstrumentClass::EquityIntraday);
        assert(near(sell.stt, 250.0));        // 0.00025 * 10L
        assert(near(sell.stamp_duty, 0.0));   // stamp is buy-side only
        const auto buy = one_side(kNotional, false, InstrumentClass::EquityIntraday);
        assert(near(buy.stt, 0.0));           // intraday buyer pays no STT
        assert(near(buy.stamp_duty, 30.0));   // 0.00003 * 10L

        // Brokerage is min(flat 20, 0.03%) -- at ₹10L the flat fee binds.
        assert(near(buy.brokerage, 20.0));
        // GST applies to brokerage + exchange + SEBI, never to STT or stamp.
        const double expected_gst = (buy.brokerage + buy.exchange + buy.sebi) * 0.18;
        assert(near(buy.gst, expected_gst));
    }

    // ---- The regression this whole header exists to prevent -----------------
    // SlippageModel used to charge STT at a flat 0.0001 (1 bp) for everything.
    // Equity intraday is 2.5x that; options premium is 15x.
    {
        const double old_buggy_stt = kNotional * 0.0001;
        assert(near(old_buggy_stt, 100.0));
        assert(one_side(kNotional, true, InstrumentClass::EquityIntraday).stt > old_buggy_stt * 2.0);
        assert(one_side(kNotional, true, InstrumentClass::EquityOptions).stt > old_buggy_stt * 14.0);
    }

    // ---- Post-2026-04-01 F&O rates ------------------------------------------
    {
        // Futures STT went 0.02% -> 0.05% on 1 Apr 2026.
        assert(near(one_side(kNotional, true, InstrumentClass::EquityFutures).stt, 500.0));
        // Options STT went 0.10% -> 0.15% of premium on the short side.
        assert(near(one_side(kNotional, true, InstrumentClass::EquityOptions).stt, 1500.0));
        // Buyers of futures/options pay no STT.
        assert(near(one_side(kNotional, false, InstrumentClass::EquityFutures).stt, 0.0));
        assert(near(one_side(kNotional, false, InstrumentClass::EquityOptions).stt, 0.0));
    }

    // ---- Equity delivery is the only class charging STT on BOTH sides -------
    {
        assert(near(one_side(kNotional, false, InstrumentClass::EquityDelivery).stt, 1000.0));
        assert(near(one_side(kNotional, true, InstrumentClass::EquityDelivery).stt, 1000.0));
    }

    // ---- Round-trip floor vs the >10 bps design rule ------------------------
    {
        const double intraday_bps = round_trip_bps(kNotional, InstrumentClass::EquityIntraday);
        // Sanity band: comfortably above 2 bps and well under 10, i.e. a real
        // strategy must clear costs with room to spare, not scrape past them.
        assert(intraday_bps > 3.0);
        assert(intraday_bps < 10.0);

        // Options are drastically more expensive per rupee of premium -- any
        // options strategy needs a far larger edge than a cash one.
        const double options_bps = round_trip_bps(kNotional, InstrumentClass::EquityOptions);
        assert(options_bps > intraday_bps * 3.0);

        // Costs must be monotone in the obvious direction.
        assert(round_trip_bps(kNotional, InstrumentClass::EquityFutures) > intraday_bps);

        // Currency carries neither STT nor CTT and commodities pay CTT at a
        // fifth of the futures STT rate, so both must come out below equity.
        // This is the whole reason those classes were added.
        assert(round_trip_bps(kNotional, InstrumentClass::CurrencyFutures) <
               round_trip_bps(kNotional, InstrumentClass::CommodityFutures));
        assert(round_trip_bps(kNotional, InstrumentClass::CommodityFutures) < intraday_bps);

        std::cout << "round_trip_bps @ 10L/leg"
                  << "  intraday=" << intraday_bps
                  << "  futures=" << round_trip_bps(kNotional, InstrumentClass::EquityFutures)
                  << "  options=" << options_bps
                  << "  delivery=" << round_trip_bps(kNotional, InstrumentClass::EquityDelivery)
                  << "  comm_fut=" << round_trip_bps(kNotional, InstrumentClass::CommodityFutures)
                  << "  comm_opt=" << round_trip_bps(kNotional, InstrumentClass::CommodityOptions)
                  << "  curr_fut=" << round_trip_bps(kNotional, InstrumentClass::CurrencyFutures)
                  << "  curr_opt=" << round_trip_bps(kNotional, InstrumentClass::CurrencyOptions) << "\n";
    }

    // ---- Small tickets are dominated by the flat brokerage ------------------
    {
        // Intraday is min(₹20, 0.10%): at ₹10k a leg that is ₹10, and the flat
        // fee binds from ₹20k upward.
        assert(near(one_side(10'000.0, false, InstrumentClass::EquityIntraday).brokerage, 10.0));
        assert(near(one_side(50'000.0, false, InstrumentClass::EquityIntraday).brokerage, 20.0));
        // Futures is min(₹20, 0.05%), so its cap binds later than intraday's.
        assert(near(one_side(10'000.0, false, InstrumentClass::EquityFutures).brokerage, 5.0));
        // Cost in bps must fall as ticket size rises toward the cap.
        assert(round_trip_bps(50'000.0, InstrumentClass::EquityIntraday) >
               round_trip_bps(5'000'000.0, InstrumentClass::EquityIntraday));
    }

    // ---- Delivery and options have NO percentage alternative ----------------
    {
        // This is the correction that mattered: both were modelled as
        // min(₹20, 0.03%), so at the ~₹37k order a ₹5M book across ~135 legs
        // actually places, the model charged ₹11.10 against a real ₹20. The
        // error is invisible above the cap, which is why eleven years of ₹50M
        // backtests never saw it.
        for (const double notional : {1'000.0, 37'000.0, 1'000'000.0}) {
            assert(near(one_side(notional, false, InstrumentClass::EquityDelivery).brokerage, 20.0));
            assert(near(one_side(notional, false, InstrumentClass::EquityOptions).brokerage, 20.0));
        }
        // And the flat fee is a fee, not a floor: it never exceeds the notional
        // itself on a degenerately small ticket.
        assert(one_side(5.0, false, InstrumentClass::EquityDelivery).brokerage <= 5.0);
    }

    // ---- Degenerate inputs --------------------------------------------------
    {
        const auto zero = one_side(0.0, true, InstrumentClass::EquityIntraday);
        assert(near(zero.total(), 0.0));
        const auto negative = one_side(-5000.0, true, InstrumentClass::EquityIntraday);
        assert(near(negative.total(), 0.0));
        assert(near(round_trip_bps(0.0, InstrumentClass::EquityIntraday), 0.0));
    }

    // ---- Slippage passes through and is floored at zero ---------------------
    {
        assert(near(one_side(kNotional, true, InstrumentClass::EquityIntraday, 750.0).slippage, 750.0));
        assert(near(one_side(kNotional, true, InstrumentClass::EquityIntraday, -750.0).slippage, 0.0));
    }

    std::cout << "test_india_transaction_costs passed\n";
    return 0;
}
