#pragma once

#include "markets/strategies/stat_arb/StatArbTypes.hpp"
#include <deque>

namespace void_systems::stat_arb {

struct RegimeConfig {
    double adx_trend_threshold = 25.0;
    double adx_ranging_threshold = 20.0;
    double vix_high_threshold = 22.0;
    double vix_extreme_threshold = 25.0;
    double hurst_trending = 0.55;
    double hurst_reverting = 0.45;
    double crisis_intraday_down_pct = -3.0;
    int macro_buffer_minutes = 30;
};

struct Candle {
    uint64_t timestamp_ns = 0;
    double open = 0.0;
    double high = 0.0;
    double low = 0.0;
    double close = 0.0;
};

class RegimeFilter {
public:
    explicit RegimeFilter(RegimeConfig cfg = {}) : cfg_(cfg) {}
    RegimeDecision update(const Candle& candle, double vix, double vix_change_3d_pct, bool event_window);
    RegimeDecision current() const { return last_; }

private:
    double estimate_adx() const;
    double estimate_hurst() const;
    double bollinger_width_pct() const;

    RegimeConfig cfg_;
    std::deque<Candle> candles_;
    RegimeDecision last_;
    uint64_t update_count_ = 0;
    double cached_hurst_ = 0.5;
    static constexpr size_t kMaxCandles = 256;
};

} // namespace void_systems::stat_arb
