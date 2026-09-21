// ============================================================================
// File: simulation/market_simulator/mock_feed.h
// Purpose: Deterministic synthetic market-data feed used for paper acceptance without credentials.
// ============================================================================

#ifndef EVENT_STREET_SIMULATION_MARKET_SIMULATOR_MOCK_FEED_H
#define EVENT_STREET_SIMULATION_MARKET_SIMULATOR_MOCK_FEED_H

#include "markets/connectivity/session/reconnect_policy.h"
#include "apps/trading-core/orderbook/l2_book.h"
#include <algorithm>
#include <string>
#include <utility>
#include <vector>

namespace hft::prod {

class FeedHandler {
public:
    explicit FeedHandler(std::string symbol) : symbol_(std::move(symbol)) {}

    std::vector<NormalizedMessage> mock_session() const {
        std::vector<NormalizedMessage> out;
        NormalizedMessage snap;
        snap.type = NormalizedMessage::Type::Snapshot;
        snap.symbol = symbol_;
        snap.fixed_symbol.assign(symbol_);
        snap.seq = 1;
        for (size_t i = 0; i < kBookDepth; ++i) {
            snap.bids[i] = {rupees_to_paise(100.00 - static_cast<double>(i) * 0.05),
                            1200 - static_cast<Quantity>(i) * 50};
            snap.asks[i] = {rupees_to_paise(100.10 + static_cast<double>(i) * 0.05),
                            800 - static_cast<Quantity>(i) * 40};
        }
        L2OrderBook checksum_book(symbol_);
        checksum_book.apply_snapshot(snap.seq, snap.bids, snap.asks, 0);
        snap.checksum = checksum_book.compute_checksum();
        out.push_back(snap);
        for (uint64_t i = 2; i < 40; ++i) {
            NormalizedMessage update;
            update.type = NormalizedMessage::Type::Update;
            update.symbol = symbol_;
            update.fixed_symbol.assign(symbol_);
            update.seq = i;
            update.side = i % 2 == 0 ? Side::Buy : Side::Sell;
            update.price = i % 2 == 0 ? rupees_to_paise(99.95 - static_cast<double>(i % 3) * 0.05)
                                       : rupees_to_paise(100.15 + static_cast<double>(i % 3) * 0.05);
            update.qty = 900 + static_cast<Quantity>(i * 10);
            out.push_back(update);
        }
        out.push_back({NormalizedMessage::Type::Disconnect, symbol_});
        out.push_back({NormalizedMessage::Type::Malformed, symbol_});
        out.push_back({NormalizedMessage::Type::Heartbeat, symbol_});
        return out;
    }

    bool should_reconnect(int attempt) const { return attempt > 0 && attempt <= 5; }

    static int backoff_ms(int attempt) {
        return reconnect_backoff_ms(attempt);
    }

private:
    std::string symbol_;
};

} // namespace hft::prod

#endif // EVENT_STREET_SIMULATION_MARKET_SIMULATOR_MOCK_FEED_H
