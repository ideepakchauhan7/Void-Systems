// ============================================================================
// File: connectivity/feeds/UpstoxFeedHandler.hpp
// Purpose: Upstox WebSocket v3 protobuf feed handler and tick normalizer.
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_FEEDS_UPSTOX_FEED_HANDLER_HPP
#define EVENT_STREET_CONNECTIVITY_FEEDS_UPSTOX_FEED_HANDLER_HPP

#include "apps/trading-core/orderbook/l2_book.h"
#include "core/logging/async_json_logger.h"

#include <array>
#include <cstddef>
#include <functional>
#include <string>
#include <vector>

namespace hft::prod {

constexpr size_t kUpstoxDepth = 20;

struct UpstoxDepthLevel {
    double bid = 0.0;
    double ask = 0.0;
    uint64_t bid_qty = 0;
    uint64_t ask_qty = 0;
};

struct Tick {
    uint64_t timestamp_ns = 0;
    std::string instrument_key;
    double ltp = 0.0;
    double bid = 0.0;
    double ask = 0.0;
    uint64_t bid_qty = 0;
    uint64_t ask_qty = 0;
    double volume = 0.0;
    double oi = 0.0;
    std::array<UpstoxDepthLevel, kUpstoxDepth> depth{};
    size_t depth_size = 0;
    bool timestamp_is_source = false;
    bool timestamp_from_currentts = false;
    FixedSymbol fixed_symbol;
};

struct UpstoxFeedOptions {
    std::string access_token;
    std::vector<std::string> instrument_keys;
    std::string mode = "full";
    int heartbeat_timeout_ms = 10000;
    int max_reconnect_attempts = 5;
    bool pre_resolve_dns = true;
    int dns_cache_ttl_sec = 600;
    int socket_busy_poll_us = 0;
    int socket_receive_buffer_bytes = 1 * 1024 * 1024;
    bool tcp_quick_ack = true;
    // Skips the authorize call and connects here instead. Test-only.
    std::string feed_url_override;
    // Consulted before every connection attempt (MFT-128): a non-empty token that
    // differs from access_token replaces it, so a token refreshed mid-session is
    // used on the next reconnect. Empty = keep the start-up token forever.
    std::function<std::string()> token_source;
};

class UpstoxFeedHandler {
public:
    explicit UpstoxFeedHandler(UpstoxFeedOptions options, AsyncJsonLogger* logger = nullptr);

    bool decode_frame(const void* data,
                      size_t size,
                      std::vector<Tick>& out_ticks,
                      std::vector<NormalizedMessage>* out_l2 = nullptr);
    bool poll_tick(Tick& out);
    size_t run(const MarketDataSink& sink, size_t max_messages, uint64_t max_runtime_ms = 0);

    static bool tick_to_l2_snapshot(const Tick& tick, uint64_t seq, NormalizedMessage& out);

    const std::string& access_token() const { return options_.access_token; }
    size_t token_refreshes() const { return token_refreshes_; }

private:
    void refresh_access_token();
    std::string authorize_redirect_url() const;
    bool enqueue_tick(const Tick& tick);

    UpstoxFeedOptions options_;
    AsyncJsonLogger* logger_ = nullptr;
    size_t token_refreshes_ = 0;
    SpscQueue<Tick, kQueueCapacity> tick_queue_;
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_FEEDS_UPSTOX_FEED_HANDLER_HPP
