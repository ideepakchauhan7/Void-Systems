#include "markets/strategies/stat_arb/basis_arb/FairValueCalculator.hpp"
#include <cmath>
#include <gtest/gtest.h>

using namespace void_systems::stat_arb;

TEST(FairValueCalculator, PricesFuturesAboveSpotWithFiniteBasis) {
    FairValueCalculator calc({0.073, 1.5, 0.2, 50});
    const uint64_t now = 1'700'000'000'000'000'000ULL;
    const uint64_t expiry = now + 10ULL * 86'400'000'000'000ULL;
    calc.set_dividends("NIFTY", {{now + 2ULL * 86'400'000'000'000ULL, 10.0, 0.02}});
    const auto s = calc.calculate("NIFTY", 22000.0, 22070.0, expiry, 1, now);
    EXPECT_GT(s.fair_futures_price, 22000.0);
    EXPECT_EQ(s.actual_futures_price, 22070.0);
    EXPECT_TRUE(std::isfinite(s.basis_deviation_pct));
    EXPECT_GT(s.min_edge_required, 0.0);
}
