#include "markets/strategies/stat_arb/regime/RegimeFilter.hpp"
#include <iostream>

using namespace void_systems::stat_arb;

int main() {
    RegimeFilter filter;
    RegimeDecision d;
    for (int i = 0; i < 64; ++i) {
        const double px = 100.0 + (i % 4) * 0.03;
        d = filter.update({static_cast<uint64_t>(i), px, px + 0.05, px - 0.05, px}, 15.0, 0.0, false);
    }
    if (!(d.regime == Regime::Ranging || d.regime == Regime::HighVol)) return 1;
    d = filter.update({100, 100, 101, 99, 100}, 26.0, 5.0, false);
    if (d.regime != Regime::HighVol) return 2;
    if (d.size_multiplier != 0.0) return 3;
    d = filter.update({101, 100, 101, 99, 100}, 15.0, 0.0, true);
    if (d.regime != Regime::Event) return 4;
    std::cout << "test_regime_filter passed\n";
    return 0;
}
