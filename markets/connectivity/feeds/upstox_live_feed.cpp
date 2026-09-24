// ============================================================================
// File: connectivity/feeds/upstox_live_feed.cpp
// Purpose: Compatibility wrapper for the UpstoxFeedHandler v3 implementation.
// ============================================================================

#include "markets/connectivity/feeds/upstox_live_feed.h"

#include "markets/connectivity/feeds/UpstoxFeedHandler.hpp"
#include "markets/connectivity/upstox/UpstoxAuth.hpp"

#include <memory>
#include <string_view>

namespace hft::prod {

std::string resolve_upstox_access_token(const std::filesystem::path& config_path) {
    if (auto token = UpstoxAuth::env_or_dotenv("UPSTOX_ACCESS_TOKEN")) return *token;
    const auto credentials = UpstoxAuth::credentials_from_environment();
    if (!credentials.valid()) return {};
    try {
        std::filesystem::path token_file = "runtime/upstox_token.enc";
        if (!config_path.empty()) {
            token_file = load_config(config_path).upstox_token_file;
        }
        UpstoxAuth auth(credentials, token_file);
        auto stored = auth.load_token();
        if (!stored || !auth.token_valid_for(*stored, 30 * 60 * 1000LL)) return {};
        return stored->access_token;
    } catch (...) {
        return {};
    }
}

size_t run_upstox_feed(
    const ProdConfig& cfg,
    const MarketDataSink& sink,
    AsyncJsonLogger* logger,
    size_t max_messages,
    uint64_t max_runtime_ms) {
    if (!sink || max_messages == 0) return 0;

    std::string access_token;
    if (auto token = UpstoxAuth::env_or_dotenv("UPSTOX_ACCESS_TOKEN")) {
        access_token = *token;
    } else {
        const auto credentials = UpstoxAuth::credentials_from_environment();
        if (credentials.valid()) {
            try {
                UpstoxAuth auth(credentials, cfg.upstox_token_file);
                auto stored = auth.load_token();
                if (stored && auth.token_valid_for(*stored, 30 * 60 * 1000LL)) {
                    access_token = stored->access_token;
                }
            } catch (...) {
                access_token.clear();
            }
        }
    }
    if (access_token.empty()) {
        if (logger) logger->log("system", "WARN", "upstox_live_feed_missing_token");
        return 0;
    }

    UpstoxFeedOptions options;
    options.access_token = std::move(access_token);
    // MFT-128: re-resolve before every reconnect, through the same env / .env / vault
    // lookup used above, so a token refreshed mid-session does not need a restart.
    options.token_source = [config_path = cfg.config_path] { return resolve_upstox_access_token(config_path); };
    options.instrument_keys = cfg.instrument_keys;
    options.mode = cfg.upstox_market_data_mode;
    options.heartbeat_timeout_ms = cfg.heartbeat_timeout_ms;
    options.max_reconnect_attempts = cfg.max_reconnect_attempts;
    options.pre_resolve_dns = cfg.pre_resolve_dns;
    options.dns_cache_ttl_sec = cfg.dns_cache_ttl_sec;
    options.socket_busy_poll_us = cfg.socket_busy_poll_us;
    options.socket_receive_buffer_bytes = cfg.socket_receive_buffer_bytes;
    options.tcp_quick_ack = cfg.tcp_quick_ack;
    auto handler = std::make_unique<UpstoxFeedHandler>(std::move(options), logger);
    return handler->run(sink, max_messages, max_runtime_ms);
}

} // namespace hft::prod
