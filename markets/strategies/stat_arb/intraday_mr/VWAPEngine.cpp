#include "markets/strategies/stat_arb/intraday_mr/VWAPEngine.hpp"

namespace void_systems::stat_arb {

VWAPSnapshot VWAPEngine::update(uint64_t timestamp_ns, double price, double volume, int minute_of_day) {
    VWAPSnapshot out;
    if (price <= 0.0 || volume < 0.0) return out;
    cumulative_pv_ += price * volume;
    cumulative_volume_ += volume;
    ticks_.push_back({timestamp_ns, price, volume});
    const uint64_t keep_ns = 60ULL * 60ULL * 1'000'000'000ULL;
    while (!ticks_.empty() && ticks_.front().ts + keep_ns < timestamp_ns) ticks_.pop_front();
    out.session_vwap = safe_div(cumulative_pv_, cumulative_volume_, price);
    out.rolling_vwap_15m = rolling_vwap(timestamp_ns, 15ULL * 60ULL * 1'000'000'000ULL);
    out.rolling_vwap_30m = rolling_vwap(timestamp_ns, 30ULL * 60ULL * 1'000'000'000ULL);
    out.rolling_vwap_60m = rolling_vwap(timestamp_ns, keep_ns);
    const double stdev = rolling_std(timestamp_ns, 30ULL * 60ULL * 1'000'000'000ULL, out.rolling_vwap_30m);
    out.deviation_pct = safe_div(price - out.session_vwap, out.session_vwap) * 100.0;
    out.deviation_sigma = safe_div(price - out.rolling_vwap_30m, stdev);
    out.volume_ratio = safe_div(safe_div(cumulative_volume_, std::max(1e-9, expected_volume_pct(minute_of_day))),
                                std::max(1.0, cumulative_volume_), 1.0);
    return out;
}

void VWAPEngine::reset() {
    cumulative_pv_ = 0.0;
    cumulative_volume_ = 0.0;
    ticks_.clear();
}

double VWAPEngine::rolling_vwap(uint64_t now, uint64_t window_ns) const {
    double pv = 0.0;
    double vol = 0.0;
    for (const auto& t : ticks_) {
        if (t.ts + window_ns >= now) {
            pv += t.price * t.volume;
            vol += t.volume;
        }
    }
    return safe_div(pv, vol, ticks_.empty() ? 0.0 : ticks_.back().price);
}

double VWAPEngine::rolling_std(uint64_t now, uint64_t window_ns, double center) const {
    double sum = 0.0;
    int n = 0;
    for (const auto& t : ticks_) {
        if (t.ts + window_ns >= now) {
            sum += (t.price - center) * (t.price - center);
            ++n;
        }
    }
    return std::sqrt(safe_div(sum, std::max(1, n - 1), 1.0));
}

double VWAPEngine::expected_volume_pct(int minute_of_day) const {
    if (expected_profile_.empty()) return 1.0;
    auto it = expected_profile_.upper_bound(minute_of_day);
    if (it == expected_profile_.begin()) return it->second;
    --it;
    return std::max(1e-9, it->second);
}

} // namespace void_systems::stat_arb
