// ============================================================================
// File: connectivity/feeds/FastFeedHandler.cpp
// Purpose: Allocation-minimized Upstox protobuf tick parser helpers.
// ============================================================================

#include "markets/connectivity/feeds/UpstoxFeedHandler.hpp"
#include "marketDataFeedv3.pb.h"

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <limits>

namespace hft::prod {
namespace {

namespace up = com::upstox::marketdatafeederv3udapi::rpc::proto;

std::uint64_t ms_to_ns_fast(std::int64_t ms) noexcept {
    return ms > 0 ? static_cast<std::uint64_t>(ms) * 1'000'000ULL : static_cast<std::uint64_t>(now_ns());
}

} // namespace

bool parse_tick_fast(const std::uint8_t* data, std::size_t len, Tick& out) noexcept {
    if (data == nullptr || len == 0 || len > static_cast<std::size_t>(std::numeric_limits<int>::max())) return false;
    thread_local up::FeedResponse response;
    response.Clear();
    if (!response.ParseFromArray(data, static_cast<int>(len))) return false;
    if (response.feeds().empty()) return false;

    const auto& item = *response.feeds().begin();
    const auto& key = item.first;
    const auto& feed = item.second;
    out = Tick{};
    out.instrument_key = key;
    out.fixed_symbol.assign(key);
    out.timestamp_is_source = response.currentts() > 0;
    out.timestamp_from_currentts = response.currentts() > 0;
    out.timestamp_ns = ms_to_ns_fast(response.currentts());

    if (feed.has_ltpc()) {
        out.ltp = feed.ltpc().ltp();
        if (feed.ltpc().ltt() > 0) {
            out.timestamp_ns = ms_to_ns_fast(feed.ltpc().ltt());
            out.timestamp_is_source = true;
            out.timestamp_from_currentts = false;
        }
        return out.ltp > 0;
    }
    if (feed.has_fullfeed() && feed.fullfeed().has_marketff()) {
        const auto& market = feed.fullfeed().marketff();
        if (market.has_ltpc()) {
            out.ltp = market.ltpc().ltp();
            if (market.ltpc().ltt() > 0) {
                out.timestamp_ns = ms_to_ns_fast(market.ltpc().ltt());
                out.timestamp_is_source = true;
                out.timestamp_from_currentts = false;
            }
        }
        if (market.has_marketlevel() && market.marketlevel().bidaskquote_size() > 0) {
            const auto& quote = market.marketlevel().bidaskquote(0);
            out.bid = quote.bidp();
            out.ask = quote.askp();
            out.bid_qty = static_cast<std::uint64_t>(std::max<std::int64_t>(0, quote.bidq()));
            out.ask_qty = static_cast<std::uint64_t>(std::max<std::int64_t>(0, quote.askq()));
            out.depth[0] = {out.bid, out.ask, out.bid_qty, out.ask_qty};
            out.depth_size = 1;
        }
        out.volume = static_cast<double>(market.vtt());
        out.oi = market.oi();
        return out.ltp > 0 || out.bid > 0 || out.ask > 0;
    }
    return false;
}

} // namespace hft::prod
