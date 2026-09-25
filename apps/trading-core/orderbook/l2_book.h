// ============================================================================
// File: core/orderbook/l2_book.h
// Purpose: Fixed-depth L2 order book, normalized market-data events, and per-symbol book store.
// ============================================================================

#ifndef EVENT_STREET_CORE_ORDERBOOK_L2_BOOK_H
#define EVENT_STREET_CORE_ORDERBOOK_L2_BOOK_H

#include "apps/trading-core/engine/types.h"
#include <algorithm>
#include <array>
#include <functional>
#include <limits>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <iostream>

namespace hft::prod {

// MFT-009: the index feed is explicitly identified by the vendor namespace.
// Do not infer index-ness from a symbol spelling such as NIFTY; futures and
// options may use the same root and must retain the five-level requirement.
inline bool is_index_instrument_key(std::string_view symbol) {
    return symbol.rfind("NSE_INDEX|", 0) == 0 || symbol.rfind("BSE_INDEX|", 0) == 0;
}

struct NormalizedMessage {
    // Idle: no market data for UpstoxFeedOptions::idle_poll_ms; carries no data (MFT-135).
    enum class Type { Snapshot, Update, Malformed, Disconnect, Heartbeat, FeedDrop, Idle } type = Type::Malformed;
    std::string symbol;
    uint64_t seq = 0;
    std::array<Level, kBookDepth> bids{};
    std::array<Level, kBookDepth> asks{};
    PriceTicks ltp = 0;
    Side side = Side::Buy;
    PriceTicks price = 0;
    Quantity qty = 0;
    uint32_t checksum = 0;
    int64_t ts_ns = now_ns();
    // Source timestamp from the market-data payload, before the engine
    // replaces ts_ns with local capture time for latency measurement.
    int64_t source_ts_ns = 0;
    // True only when source_ts_ns came from Upstox FeedResponse.currentTs;
    // false for per-trade ltt timestamps, replay data, and local fallbacks.
    bool source_ts_from_currentts = false;
    // MFT-008: populated only for FeedDrop control events. The engine keeps
    // these outside the book state machine so a shallow feed cannot look like
    // a valid snapshot while still becoming observable to operations.
    size_t observed_depth = 0;
    size_t required_depth = 0;
    // Number of valid levels in a snapshot. The fixed-width arrays remain
    // five slots wide; index snapshots may legally populate only slot zero.
    size_t book_depth = kBookDepth;
    FixedSymbol fixed_symbol;

    NormalizedMessage() = default;

    NormalizedMessage(Type message_type, std::string symbol_value)
        : type(message_type), symbol(std::move(symbol_value)), ts_ns(now_ns()) {
        fixed_symbol.assign(symbol);
    }
};

using MarketDataEvent = NormalizedMessage;
using MarketDataSink = std::function<bool(const NormalizedMessage&)>;

class L2OrderBook {
public:
    explicit L2OrderBook(std::string symbol = {}) : symbol_(std::move(symbol)) {}

    bool apply_snapshot(uint64_t seq, const std::array<Level, kBookDepth>& bids,
                        const std::array<Level, kBookDepth>& asks, uint32_t checksum,
                        PriceTicks last_trade = 0, size_t depth = kBookDepth) {
        if (sequence_ != 0 && seq <= sequence_) {
            stale_update_ = true;
            return false;
        }
        const size_t minimum_depth = is_index_instrument_key(symbol_) ? 1 : kBookDepth;
        if (depth < minimum_depth || depth > kBookDepth ||
            !valid_snapshot_side(bids, true, depth) || !valid_snapshot_side(asks, false, depth) ||
            bids[0].price >= asks[0].price) {
            if (depth < minimum_depth) fprintf(stderr, "[DEBUG] apply_snapshot: depth %zu < %zu\n", depth, minimum_depth);
            if (depth > kBookDepth) fprintf(stderr, "[DEBUG] apply_snapshot: depth %zu > %zu\n", depth, kBookDepth);
            if (!valid_snapshot_side(bids, true, depth)) fprintf(stderr, "[DEBUG] apply_snapshot: invalid bids side\n");
            if (!valid_snapshot_side(asks, false, depth)) fprintf(stderr, "[DEBUG] apply_snapshot: invalid asks side\n");
            if (bids[0].price >= asks[0].price) fprintf(stderr, "[DEBUG] apply_snapshot: cross\n");
            return false;
        }
        bids_ = bids;
        asks_ = asks;
        if (last_trade > 0) last_trade_ = last_trade;
        sequence_ = seq;
        gap_detected_ = false;
        stale_update_ = false;
        checksum_ok_ = checksum == 0 || checksum == compute_checksum();
        return checksum_ok_;
    }

    bool apply_update(uint64_t seq, Side side, PriceTicks price, Quantity qty, uint32_t checksum = 0) {
        if (seq <= sequence_) {
            stale_update_ = true;
            return false;
        }
        // MFT-006: this is an internal book-state consistency check only.
        // UpstoxFeedHandler assigns seq locally, so it cannot prove that the
        // live vendor stream did not lose a packet.
        if (seq != sequence_ + 1) {
            gap_detected_ = true;
            return false;
        }
        if (price <= 0 || qty < 0) {
            return false;
        }

        auto candidate_bids = bids_;
        auto candidate_asks = asks_;
        auto& levels = side == Side::Buy ? candidate_bids : candidate_asks;
        upsert_level(levels, side, price, qty);
        if (!valid_book(candidate_bids, candidate_asks)) {
            return false;
        }

        bids_ = candidate_bids;
        asks_ = candidate_asks;
        sequence_ = seq;
        stale_update_ = false;
        checksum_ok_ = checksum == 0 || checksum == compute_checksum();
        return checksum_ok_;
    }

    Level best_bid() const { return bids_[0]; }
    Level best_ask() const { return asks_[0]; }
    const std::array<Level, kBookDepth>& bids() const { return bids_; }
    const std::array<Level, kBookDepth>& asks() const { return asks_; }
    PriceTicks mid() const {
        const auto bid = best_bid();
        const auto ask = best_ask();
        return bid.price > 0 && ask.price > 0 ? (bid.price + ask.price) / 2 : 0;
    }
    PriceTicks last_trade() const { return last_trade_; }
    PriceTicks mark_price() const { return last_trade_ > 0 ? last_trade_ : mid(); }
    void set_last_trade(PriceTicks last_trade) {
        if (last_trade > 0) last_trade_ = last_trade;
    }
    uint64_t sequence() const { return sequence_; }
    bool gap_detected() const { return gap_detected_; }
    bool stale_update() const { return stale_update_; }
    bool checksum_ok() const { return checksum_ok_; }
    const std::string& symbol() const { return symbol_; }

    Quantity aggregated_qty(Side side, PriceTicks price) const {
        const auto& levels = side == Side::Buy ? bids_ : asks_;
        Quantity total = 0;
        for (const auto& level : levels) {
            if (level.price == price && level.qty > 0) total += level.qty;
        }
        return total;
    }

    uint32_t compute_checksum() const {
        uint32_t hash = 2166136261u;
        auto mix = [&hash](int64_t value) {
            uint64_t v = static_cast<uint64_t>(value);
            for (int i = 0; i < 8; ++i) {
                hash ^= static_cast<uint8_t>((v >> (i * 8)) & 0xff);
                hash *= 16777619u;
            }
        };
        for (size_t i = 0; i < kBookDepth; ++i) {
            mix(bids_[i].price);
            mix(bids_[i].qty);
            mix(asks_[i].price);
            mix(asks_[i].qty);
        }
        return hash;
    }

private:
    static bool valid_snapshot_side(const std::array<Level, kBookDepth>& levels, bool bids, size_t depth) {
        PriceTicks previous = bids ? std::numeric_limits<PriceTicks>::max() : 0;
        for (size_t i = 0; i < depth; ++i) {
            const auto& level = levels[i];
            if (level.price <= 0 || level.qty <= 0) return false;
            if (bids && level.price >= previous) return false;
            if (!bids && previous != 0 && level.price <= previous) return false;
            previous = level.price;
        }
        return true;
    }

    static bool valid_book(const std::array<Level, kBookDepth>& bids,
                           const std::array<Level, kBookDepth>& asks) {
        if (bids[0].price <= 0 || bids[0].qty <= 0 || asks[0].price <= 0 || asks[0].qty <= 0) {
            return false;
        }
        if (bids[0].price >= asks[0].price) return false;
        return valid_update_side(bids, true) && valid_update_side(asks, false);
    }

    static bool valid_update_side(const std::array<Level, kBookDepth>& levels, bool bids) {
        PriceTicks previous = bids ? std::numeric_limits<PriceTicks>::max() : 0;
        bool seen_empty = false;
        for (const auto& level : levels) {
            if (level.qty == 0 && level.price == 0) {
                seen_empty = true;
                continue;
            }
            if (seen_empty || level.price <= 0 || level.qty <= 0) return false;
            if (bids && level.price >= previous) return false;
            if (!bids && previous != 0 && level.price <= previous) return false;
            previous = level.price;
        }
        return true;
    }

    static void upsert_level(std::array<Level, kBookDepth>& levels, Side side, PriceTicks price, Quantity qty) {
        for (auto& level : levels) {
            if (level.price == price) {
                level = qty == 0 ? Level{} : Level{price, qty};
                compact(levels, side);
                return;
            }
        }
        if (qty == 0) return;
        levels[kBookDepth - 1] = {price, qty};
        compact(levels, side);
    }

    static void compact(std::array<Level, kBookDepth>& levels, Side side) {
        std::array<Level, kBookDepth> valid{};
        size_t n = 0;
        for (const auto& level : levels) {
            if (level.price > 0 && level.qty > 0 && n < kBookDepth) valid[n++] = level;
        }
        for (size_t i = 1; i < n; ++i) {
            Level key = valid[i];
            size_t j = i;
            while (j > 0 && (side == Side::Buy ? valid[j - 1].price < key.price
                                                : valid[j - 1].price > key.price)) {
                valid[j] = valid[j - 1];
                --j;
            }
            valid[j] = key;
        }
        levels = valid;
    }

    std::string symbol_;
    std::array<Level, kBookDepth> bids_{};
    std::array<Level, kBookDepth> asks_{};
    PriceTicks last_trade_ = 0;
    uint64_t sequence_ = 0;
    bool gap_detected_ = false;
    bool stale_update_ = false;
    bool checksum_ok_ = true;
};

class FixedL2BookStore {
public:
    void reserve(size_t n) { books_.reserve(n); }

    void ensure_symbol(const std::string& symbol) {
        if (!symbol.empty()) books_.try_emplace(symbol, L2OrderBook(symbol));
    }

    bool apply(const NormalizedMessage& msg, L2OrderBook** out_book = nullptr) {
        if (msg.symbol.empty()) return false;
        auto [it, _] = books_.try_emplace(msg.symbol, L2OrderBook(msg.symbol));
        bool ok = false;
        if (msg.type == NormalizedMessage::Type::Snapshot) {
            ok = it->second.apply_snapshot(msg.seq, msg.bids, msg.asks, msg.checksum, msg.ltp,
                                            msg.book_depth == 0 ? kBookDepth : msg.book_depth);
        } else if (msg.type == NormalizedMessage::Type::Update) {
            ok = it->second.apply_update(msg.seq, msg.side, msg.price, msg.qty, msg.checksum);
            if (ok && msg.ltp > 0) it->second.set_last_trade(msg.ltp);
        }
        if (ok && out_book) *out_book = &it->second;
        return ok;
    }

    L2OrderBook* find(const std::string& symbol) {
        auto it = books_.find(symbol);
        return it == books_.end() ? nullptr : &it->second;
    }

    const L2OrderBook* find(const std::string& symbol) const {
        auto it = books_.find(symbol);
        return it == books_.end() ? nullptr : &it->second;
    }

    size_t size() const { return books_.size(); }

private:
    std::unordered_map<std::string, L2OrderBook> books_;
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_ORDERBOOK_L2_BOOK_H
