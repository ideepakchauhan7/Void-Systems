// ============================================================================
// File: connectivity/feeds/upstox_live_feed.h
// Purpose: Upstox WebSocket v3 live market-data adapter that normalizes
//          Protobuf feed frames into the hardened paper core message type.
// ============================================================================

#ifndef HFT_PROD_UPSTOX_LIVE_FEED_H
#define HFT_PROD_UPSTOX_LIVE_FEED_H

#include "apps/trading-core/orderbook/l2_book.h"
#include "core/config/config.h"
#include "core/logging/async_json_logger.h"

#include <cstddef>
#include <filesystem>
#include <string>

namespace hft::prod {

std::string resolve_upstox_access_token(
    const std::filesystem::path& config_path = {});

size_t run_upstox_feed(
    const ProdConfig& cfg,
    const MarketDataSink& sink,
    AsyncJsonLogger* logger,
    size_t max_messages,
    uint64_t max_runtime_ms = 0,
    int idle_poll_ms = 0);

} // namespace hft::prod

#endif // HFT_PROD_UPSTOX_LIVE_FEED_H
