#include "markets/strategies/stat_arb/intraday_mr/OrderFlowAnalyzer.hpp"

namespace void_systems::stat_arb {

OrderFlowSnapshot OrderFlowAnalyzer::update(const MarketSnapshot& book, const TradePrint* trade) {
    OrderFlowSnapshot out;
    if (!book.bid_levels.empty() && !book.ask_levels.empty()) {
        const double b = book.bid_levels.front().qty;
        const double a = book.ask_levels.front().qty;
        out.ofi_l1 = safe_div(b - a, b + a);
    }
    out.ofi_weighted = weighted_ofi(book);
    const uint64_t ts = book.timestamp_ns ? book.timestamp_ns : now_ns();
    if (trade && trade->qty > 0.0) {
        trades_.push_back(*trade);
        const double sv = signed_volume(*trade);
        cumulative_delta_ += sv;
        avg_trade_size_ = 0.99 * avg_trade_size_ + 0.01 * trade->qty;
        const double mid = (trade->bid + trade->ask) * 0.5;
        out.large_impact_trade = trade->qty > 5.0 * std::max(1.0, avg_trade_size_) && std::fabs(trade->price - mid) > 0.0;
        if (out.large_impact_trade) {
            post_impact_trades_ = 10;
            impact_direction_ = sv > 0.0 ? 1.0 : -1.0;
        } else if (post_impact_trades_ > 0) {
            --post_impact_trades_;
        }
    }
    const uint64_t keep_ns = 300ULL * 1'000'000'000ULL;
    while (!trades_.empty() && trades_.front().timestamp_ns + keep_ns < ts) trades_.pop_front();
    out.delta_30s = rolling_delta(ts, 30ULL * 1'000'000'000ULL);
    out.delta_60s = rolling_delta(ts, 60ULL * 1'000'000'000ULL);
    out.delta_300s = rolling_delta(ts, keep_ns);
    out.cumulative_delta = cumulative_delta_;
    if (post_impact_trades_ > 0 && impact_direction_ != 0.0) {
        const bool reversed = (impact_direction_ < 0.0 && out.ofi_weighted > 0.0) ||
                              (impact_direction_ > 0.0 && out.ofi_weighted < 0.0);
        out.absorption_score = reversed ? clamp(std::fabs(out.ofi_weighted), 0.0, 1.0) : 0.0;
    }
    return out;
}

double OrderFlowAnalyzer::weighted_ofi(const MarketSnapshot& book) {
    double num = 0.0;
    double den = 0.0;
    const size_t levels = std::min<size_t>(5, std::min(book.bid_levels.size(), book.ask_levels.size()));
    for (size_t i = 0; i < levels; ++i) {
        const double w = static_cast<double>(6 - static_cast<int>(i + 1)) / 15.0;
        num += w * (book.bid_levels[i].qty - book.ask_levels[i].qty);
        den += w * (book.bid_levels[i].qty + book.ask_levels[i].qty);
    }
    return safe_div(num, den);
}

double OrderFlowAnalyzer::signed_volume(const TradePrint& trade) {
    if (trade.price >= trade.ask && trade.ask > 0.0) return trade.qty;
    if (trade.price <= trade.bid && trade.bid > 0.0) return -trade.qty;
    return 0.0;
}

double OrderFlowAnalyzer::rolling_delta(uint64_t now, uint64_t window_ns) const {
    double total = 0.0;
    for (const auto& t : trades_) {
        if (t.timestamp_ns + window_ns >= now) total += signed_volume(t);
    }
    return total;
}

} // namespace void_systems::stat_arb
