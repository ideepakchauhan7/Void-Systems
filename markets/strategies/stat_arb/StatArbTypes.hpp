#pragma once

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <limits>
#include <numeric>
#include <string>
#include <utility>
#include <vector>

#if defined(__x86_64__) || defined(__i386__)
#include <x86intrin.h>
#endif

namespace void_systems::stat_arb {

inline uint64_t now_ns() {
    return static_cast<uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count());
}

inline uint64_t rdtsc_ticks() {
#if defined(__x86_64__) || defined(__i386__)
    return __rdtsc();
#else
    return now_ns();
#endif
}

inline bool finite(double value) {
    return std::isfinite(value);
}

inline double clamp(double value, double lo, double hi) {
    return std::max(lo, std::min(hi, value));
}

inline double safe_div(double num, double den, double fallback = 0.0) {
    return std::fabs(den) > 1e-12 ? num / den : fallback;
}

inline double pctile(std::vector<double> values, double pct) {
    values.erase(std::remove_if(values.begin(), values.end(), [](double v) { return !finite(v); }), values.end());
    if (values.empty()) return 0.0;
    std::sort(values.begin(), values.end());
    const auto idx = static_cast<size_t>(clamp(std::round((values.size() - 1) * pct), 0.0, static_cast<double>(values.size() - 1)));
    return values[idx];
}

enum class Side : int8_t { Buy = 1, Sell = -1 };
enum class OrderKind : uint8_t { Limit, Market, IOC };
enum class StrategyState : uint8_t { Flat, Entering, Arbed, Exiting, LegRisk };
enum class Regime : uint8_t { Ranging, Trending, HighVol, Event, Crisis, Unknown };

struct BookLevel {
    double price = 0.0;
    double qty = 0.0;
};

struct MarketSnapshot {
    std::string instrument;
    uint64_t timestamp_ns = 0;
    double bid = 0.0;
    double ask = 0.0;
    double last = 0.0;
    double volume = 0.0;
    std::vector<BookLevel> bid_levels;
    std::vector<BookLevel> ask_levels;

    double mid() const {
        if (bid > 0.0 && ask > 0.0) return (bid + ask) * 0.5;
        return last;
    }

    double spread() const {
        return bid > 0.0 && ask > 0.0 ? ask - bid : 0.0;
    }

    bool valid() const {
        const double m = mid();
        return finite(m) && m > 0.0;
    }
};

struct LegIntent {
    std::string instrument;
    Side side = Side::Buy;
    OrderKind order_kind = OrderKind::Limit;
    int lots = 0;
    int quantity = 0;
    double limit_price = 0.0;
    std::string tag;
};

struct BasisSignal {
    uint64_t timestamp_ns = 0;
    double fair_futures_price = 0.0;
    double actual_futures_price = 0.0;
    double basis_deviation = 0.0;
    double basis_deviation_pct = 0.0;
    double min_edge_required = 0.0;
    double net_edge_available = 0.0;
    bool signal_active = false;
    int8_t direction = 0;
    double confidence = 0.0;
    int days_to_expiry = 0;
    double cost_of_carry_rate = 0.0;
};

struct PairSignal {
    uint64_t timestamp_ns = 0;
    std::string symbol_a;
    std::string symbol_b;
    double hedge_ratio = 1.0;
    double spread = 0.0;
    double spread_mean = 0.0;
    double spread_std = 1.0;
    double z_score = 0.0;
    double entry_threshold = 2.0;
    double exit_threshold = 0.3;
    double stop_threshold = 3.5;
    double confidence = 0.0;
    int8_t direction = 0;
    bool entry_signal = false;
    bool exit_signal = false;
    bool stop_signal = false;
    std::string reason;
};

struct CostBreakdown {
    double brokerage = 0.0;
    double stt = 0.0;
    double exchange = 0.0;
    double gst = 0.0;
    double sebi = 0.0;
    double stamp_duty = 0.0;
    double slippage = 0.0;
    double dp = 0.0;  // MFT-189: depository charge on delivery sells

    double total() const {
        return brokerage + stt + exchange + gst + sebi + stamp_duty + slippage + dp;
    }
};

struct RegimeDecision {
    Regime regime = Regime::Unknown;
    double adx = 0.0;
    double hurst = 0.5;
    double bollinger_width_pct = 0.0;
    double vix = 0.0;
    double vix_change_3d_pct = 0.0;
    bool event_window = false;
    double size_multiplier = 0.0;
    std::string reason;

    bool stat_arb_allowed() const {
        return regime == Regime::Ranging && size_multiplier > 0.0 && !event_window;
    }
};

inline std::string regime_name(Regime regime) {
    switch (regime) {
        case Regime::Ranging: return "RANGING";
        case Regime::Trending: return "TRENDING";
        case Regime::HighVol: return "HIGH_VOL";
        case Regime::Event: return "EVENT";
        case Regime::Crisis: return "CRISIS";
        default: return "UNKNOWN";
    }
}

} // namespace void_systems::stat_arb
