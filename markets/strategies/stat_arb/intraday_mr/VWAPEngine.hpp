#pragma once

#include "markets/strategies/stat_arb/StatArbTypes.hpp"
#include <deque>
#include <map>

namespace void_systems::stat_arb {

struct VWAPSnapshot {
    double session_vwap = 0.0;
    double rolling_vwap_15m = 0.0;
    double rolling_vwap_30m = 0.0;
    double rolling_vwap_60m = 0.0;
    double deviation_pct = 0.0;
    double deviation_sigma = 0.0;
    double volume_ratio = 1.0;
};

class VWAPEngine {
public:
    void set_expected_volume_profile(std::map<int, double> expected_pct_by_minute) { expected_profile_ = std::move(expected_pct_by_minute); }
    VWAPSnapshot update(uint64_t timestamp_ns, double price, double volume, int minute_of_day);
    void reset();

private:
    struct Tick { uint64_t ts; double price; double volume; };
    double rolling_vwap(uint64_t now, uint64_t window_ns) const;
    double rolling_std(uint64_t now, uint64_t window_ns, double center) const;
    double expected_volume_pct(int minute_of_day) const;

    double cumulative_pv_ = 0.0;
    double cumulative_volume_ = 0.0;
    std::deque<Tick> ticks_;
    std::map<int, double> expected_profile_;
};

} // namespace void_systems::stat_arb
