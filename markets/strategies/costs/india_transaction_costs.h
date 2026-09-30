// ============================================================================
// File: strategies/costs/india_transaction_costs.h
// Purpose: Single source of truth for Indian equity/F&O round-trip trading costs.
//
// This desk's design rule is a net-of-cost edge above 10 bps per round trip
// (see CLAUDE.md). That rule is only meaningful if every component -- backtester,
// research, and pre-trade gating -- charges the SAME costs. Before this header
// there were two divergent models: the backtester omitted stamp duty and GST
// entirely, while SlippageModel charged STT at 1 bp against a true 2.5 bps for
// equity intraday. Both flattered results, in different ways.
//
// Rates below are per SEBI/exchange schedules current as of 2026-08. The
// 2026-04-01 Budget hike to F&O STT is included: futures 0.02% -> 0.05%,
// options premium 0.10% -> 0.15%. Equity delivery and intraday were unchanged.
// Anything that quotes the pre-April-2026 F&O numbers is stale.
//
// 2026-09-30 (MFT-183): the NSE cash transaction charge is 0.00307% from
// 2026-03-01 (NSE circular of 2026-02-27: Rs 306.99 + Rs 0.01 IPFT per crore a
// side), not 0.00297%. EquityEtfDelivery added for equity ETFs (NIFTYBEES).
// Rates confirmed by the Head of Trading; sources in
// docs/mft_readiness/evidence/mft-183-2026-09-30.md.
//
// 2026-09-30 (MFT-189, MFT-186): BROKER RATES ARE FLATTRADE'S. Brokerage is nil
// in every segment (flattrade.in/charges, read 2026-09-30), and a depository (DP)
// charge of Rs 20 + GST is paid per scrip sold from demat (delivery classes only),
// which no model here charged before. Head of Trading's decision, in session chat:
// docs/mft_readiness/evidence/mft-189-2026-09-30.md. The paper engine's own
// brokerage (config `brokerage_per_executed_order`) is separate and still
// models the executing broker.
// ============================================================================

#ifndef EVENT_STREET_STRATEGIES_COSTS_INDIA_TRANSACTION_COSTS_H
#define EVENT_STREET_STRATEGIES_COSTS_INDIA_TRANSACTION_COSTS_H

#include <algorithm>
#include <cmath>

namespace void_systems::costs {

enum class InstrumentClass {
    EquityDelivery,
    EquityIntraday,
    EquityFutures,
    EquityOptions,
    // MCX and currency derivatives. Added 2026-09-03 to price a cost regime the
    // desk had never costed: every strategy tested to date assumed the equity
    // stack, and these carry no STT at all -- commodities pay CTT at a fifth of
    // the futures STT rate, currency pays neither.
    CommodityFutures,
    CommodityOptions,
    CurrencyFutures,
    CurrencyOptions,
    // Equity ETF units held overnight (NIFTYBEES). Added 2026-09-30 (MFT-183):
    // STT is 0.001% on the sell side only, against 0.1% both sides for shares.
    EquityEtfDelivery,
};

// All rates are fractions of the charged base (not percentages, not bps).
// For options the charged base is PREMIUM turnover, never notional/contract value.
struct CostRates {
    double stt_buy = 0.0;
    double stt_sell = 0.0;
    double exchange_txn = 0.0;   // charged both sides
    double sebi = 0.0;           // charged both sides
    double stamp_buy = 0.0;      // buy side only; state duty, not GST-able
    double gst_rate = 0.18;      // on brokerage + exchange + SEBI + DP
    double brokerage_flat = 0.0;       // rupees per executed order
    double brokerage_pct = 0.0;        // effective charge is min(flat, pct * notional)
    double dp_per_sell = 0.0;          // rupees per sell from demat (delivery); GST-able
};

// BROKERAGE (Flattrade, MFT-186): nil in every class, so `min(flat, pct * notional)`
// is kept as the one formula with both terms 0. Under Upstox (until 2026-09-30)
// it was flat Rs 20 delivery/options, min(Rs 20, 0.10%) intraday, min(Rs 20,
// 0.05%) futures -- at a Rs 5M book's ~Rs 37k legs the largest line of the stack
// (research log, 2026-09-06). Commodity and currency brokerage, unverified until
// now, is nil too on Flattrade's published schedule.
inline constexpr double kBrokerageFlat = 0.0;
inline constexpr double kBrokeragePct = 0.0;
// DP (MFT-189): Rs 20 per scrip sold from demat. Charged per sell ORDER here,
// which is exact when a scrip is sold in one order a day and overstates when a
// sale is split -- the conservative side.
inline constexpr double kDpPerSell = 20.0;

inline constexpr CostRates rates_for(InstrumentClass cls) {
    switch (cls) {
        case InstrumentClass::EquityDelivery:
            // STT 0.1% BOTH sides -- the only class where the buyer pays STT.
            return CostRates{0.001, 0.001, 0.0000307, 0.000001, 0.00015, 0.18, kBrokerageFlat, kBrokeragePct, kDpPerSell};
        case InstrumentClass::EquityIntraday:
            return CostRates{0.0, 0.00025, 0.0000307, 0.000001, 0.00003, 0.18, kBrokerageFlat, kBrokeragePct, 0.0};
        case InstrumentClass::EquityFutures:
            // STT 0.05% sell since 2026-04-01 (was 0.02%).
            return CostRates{0.0, 0.0005, 0.0000173, 0.000001, 0.00002, 0.18, kBrokerageFlat, kBrokeragePct, 0.0};
        case InstrumentClass::EquityOptions:
            // STT 0.15% of PREMIUM on the short side since 2026-04-01 (was 0.10%).
            // Exchange charges are also an order of magnitude higher than cash.
            return CostRates{0.0, 0.0015, 0.0003503, 0.000001, 0.00003, 0.18, kBrokerageFlat, kBrokeragePct, 0.0};
        case InstrumentClass::CommodityFutures:
            // CTT 0.01% sell side, non-agri only. A fifth of the equity-futures
            // STT rate, and MCX exchange charges are lower than NSE's too.
            return CostRates{0.0, 0.0001, 0.000021, 0.000001, 0.00002, 0.18, kBrokerageFlat, kBrokeragePct, 0.0};
        case InstrumentClass::CommodityOptions:
            // CTT 0.05% of PREMIUM on the short side. Exchange charge 0.0418%,
            // higher than equity options', which is what dominates here.
            return CostRates{0.0, 0.0005, 0.000418, 0.000001, 0.00003, 0.18, kBrokerageFlat, kBrokeragePct, 0.0};
        case InstrumentClass::CurrencyFutures:
            // No STT and no CTT: currency derivatives are outside both regimes.
            // What remains is an exchange charge of 0.00035% and a token stamp
            // duty, which is why this is the cheapest instrument on the desk.
            return CostRates{0.0, 0.0, 0.0000035, 0.000001, 0.000001, 0.18, kBrokerageFlat, kBrokeragePct, 0.0};
        case InstrumentClass::CurrencyOptions:
            // No STT/CTT either, but exchange charges of 0.0311% of PREMIUM.
            return CostRates{0.0, 0.0, 0.000311, 0.000001, 0.000001, 0.18, kBrokerageFlat, kBrokeragePct, 0.0};
        case InstrumentClass::EquityEtfDelivery:
            // STT 0.001% sell only; stamp charged at the equity-delivery 0.015%
            // (no ETF-specific rate found, so the conservative one).
            return CostRates{0.0, 0.00001, 0.0000307, 0.000001, 0.00015, 0.18, kBrokerageFlat, kBrokeragePct, kDpPerSell};
    }
    return CostRates{};
}

struct CostBreakdown {
    double brokerage = 0.0;
    double stt = 0.0;
    double exchange = 0.0;
    double sebi = 0.0;
    double stamp_duty = 0.0;
    double gst = 0.0;
    double slippage = 0.0;
    double dp = 0.0;

    double total() const {
        return brokerage + stt + exchange + sebi + stamp_duty + gst + slippage + dp;
    }
};

inline double brokerage_for(double notional, const CostRates& r) {
    if (notional <= 0.0) return 0.0;
    return std::min(r.brokerage_flat, r.brokerage_pct * notional);
}

// Cost of ONE side. `notional` is turnover for cash/futures and PREMIUM turnover
// for options. `slippage` is caller-supplied execution slippage in rupees.
inline CostBreakdown one_side(double notional, bool sell_side, InstrumentClass cls, double slippage = 0.0) {
    const CostRates r = rates_for(cls);
    const double n = std::max(0.0, notional);
    CostBreakdown c;
    c.brokerage = brokerage_for(n, r);
    c.stt = n * (sell_side ? r.stt_sell : r.stt_buy);
    c.exchange = n * r.exchange_txn;
    c.sebi = n * r.sebi;
    c.stamp_duty = sell_side ? 0.0 : n * r.stamp_buy;
    c.dp = (sell_side && n > 0.0) ? r.dp_per_sell : 0.0;
    c.gst = (c.brokerage + c.exchange + c.sebi + c.dp) * r.gst_rate;
    c.slippage = std::max(0.0, slippage);
    return c;
}

// Cost of a full round trip at the same notional per leg, excluding slippage.
inline CostBreakdown round_trip(double notional, InstrumentClass cls) {
    const CostBreakdown buy = one_side(notional, false, cls);
    const CostBreakdown sell = one_side(notional, true, cls);
    CostBreakdown c;
    c.brokerage = buy.brokerage + sell.brokerage;
    c.stt = buy.stt + sell.stt;
    c.exchange = buy.exchange + sell.exchange;
    c.sebi = buy.sebi + sell.sebi;
    c.stamp_duty = buy.stamp_duty + sell.stamp_duty;
    c.gst = buy.gst + sell.gst;
    c.dp = buy.dp + sell.dp;
    return c;
}

// Round-trip cost in basis points of one leg's notional. This is the number the
// >10 bps edge rule is measured against; a strategy whose expected gross move is
// below this is structurally unprofitable no matter how well it is executed.
inline double round_trip_bps(double notional, InstrumentClass cls) {
    if (notional <= 0.0) return 0.0;
    return round_trip(notional, cls).total() / notional * 10000.0;
}

} // namespace void_systems::costs

#endif // EVENT_STREET_STRATEGIES_COSTS_INDIA_TRANSACTION_COSTS_H
