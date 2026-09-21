// ============================================================================
// File: connectivity/feeds/market_data_source.h
// Purpose: Market-data source interface and vector-backed source for deterministic sessions.
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_FEEDS_MARKET_DATA_SOURCE_H
#define EVENT_STREET_CONNECTIVITY_FEEDS_MARKET_DATA_SOURCE_H

#include "apps/trading-core/orderbook/l2_book.h"
#include <vector>

namespace hft::prod {

class IMarketDataSource {
public:
    virtual ~IMarketDataSource() = default;
    virtual bool next(NormalizedMessage& out) = 0;
};

class VectorMarketDataSource final : public IMarketDataSource {
public:
    explicit VectorMarketDataSource(const std::vector<NormalizedMessage>& messages) : messages_(messages) {}

    bool next(NormalizedMessage& out) override {
        if (index_ >= messages_.size()) return false;
        out = messages_[index_++];
        return true;
    }

private:
    const std::vector<NormalizedMessage>& messages_;
    size_t index_ = 0;
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_FEEDS_MARKET_DATA_SOURCE_H
