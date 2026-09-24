#include "markets/strategies/stat_arb/regime/RegimeFilter.hpp"
#include <gtest/gtest.h>

using namespace void_systems::stat_arb;

TEST(RegimeFilter, ClassifiesQuietHighVolAndEventRegimes) {
    RegimeFilter filter;
    RegimeDecision d;
    for (int i = 0; i < 64; ++i) {
        const double px = 100.0 + (i % 4) * 0.03;
        d = filter.update({static_cast<uint64_t>(i), px, px + 0.05, px - 0.05, px}, 15.0, 0.0, false);
    }
    EXPECT_TRUE(d.regime == Regime::Ranging || d.regime == Regime::HighVol);

    // The filter is stateful: each step below depends on the one before it.
    d = filter.update({100, 100, 101, 99, 100}, 26.0, 5.0, false);
    EXPECT_EQ(d.regime, Regime::HighVol);
    EXPECT_EQ(d.size_multiplier, 0.0);
    d = filter.update({101, 100, 101, 99, 100}, 15.0, 0.0, true);
    EXPECT_EQ(d.regime, Regime::Event);
}
