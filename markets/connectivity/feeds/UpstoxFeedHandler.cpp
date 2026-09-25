// ============================================================================
// File: connectivity/feeds/UpstoxFeedHandler.cpp
// Purpose: Upstox WebSocket v3 protobuf feed handler and tick normalizer.
// ============================================================================

#include "markets/connectivity/feeds/UpstoxFeedHandler.hpp"

#include "apps/trading-core/connectivity/NetworkConfig.hpp"
#include "markets/connectivity/session/dns_cache.h"
#include "markets/connectivity/session/reconnect_policy.h"
#include "markets/connectivity/upstox/UpstoxAuth.hpp"
#include "markets/connectivity/upstox/UpstoxHttpClient.hpp"
#include "marketDataFeedv3.pb.h"

#include <boost/asio/connect.hpp>
#include <boost/asio/ip/tcp.hpp>
#include <boost/asio/ssl/host_name_verification.hpp>
#include <boost/asio/ssl/stream.hpp>
#include <boost/beast/core.hpp>
#include <boost/beast/http.hpp>
#include <boost/beast/ssl.hpp>
#include <boost/beast/version.hpp>
#include <boost/beast/websocket.hpp>
#include <boost/beast/websocket/ssl.hpp>
#include <nlohmann/json.hpp>
#include <openssl/err.h>
#include <openssl/ssl.h>

#include <iostream>
#include <limits>
#include <algorithm>
#include <chrono>
#include <stdexcept>
#include <thread>

#if defined(__linux__)
#include <netinet/tcp.h>
#include <sys/socket.h>
#endif

namespace hft::prod {
namespace {

namespace beast = boost::beast;
namespace http = beast::http;
namespace net = boost::asio;
namespace ssl = net::ssl;
namespace websocket = beast::websocket;
using tcp = net::ip::tcp;
namespace up = com::upstox::marketdatafeederv3udapi::rpc::proto;

struct ParsedUrl {
    std::string protocol;
    std::string host;
    std::string port;
    std::string target;
};

ParsedUrl parse_url(const std::string& url) {
    ParsedUrl parsed;
    const auto scheme_pos = url.find("://");
    if (scheme_pos == std::string::npos) throw std::runtime_error("invalid Upstox websocket URL");
    parsed.protocol = url.substr(0, scheme_pos);
    if (parsed.protocol != "wss" && parsed.protocol != "https") throw std::runtime_error("invalid Upstox websocket URL scheme");
    const std::string rest = url.substr(scheme_pos + 3);
    const auto path_pos = rest.find('/');
    const std::string host_port = path_pos == std::string::npos ? rest : rest.substr(0, path_pos);
    parsed.target = path_pos == std::string::npos ? "/" : rest.substr(path_pos);
    const auto port_pos = host_port.find(':');
    if (port_pos == std::string::npos) {
        parsed.host = host_port;
        parsed.port = "443";
    } else {
        parsed.host = host_port.substr(0, port_pos);
        parsed.port = host_port.substr(port_pos + 1);
    }
    if (parsed.host.empty() || parsed.port.empty() || parsed.target.empty()) {
        throw std::runtime_error("invalid Upstox websocket URL authority");
    }
    return parsed;
}

uint64_t millis_to_ns(int64_t millis) {
    if (millis <= 0) return static_cast<uint64_t>(now_ns());
    return static_cast<uint64_t>(millis) * 1'000'000ULL;
}

void apply_ltpc(const up::LTPC& ltpc, Tick& tick) {
    tick.ltp = ltpc.ltp();
    if (ltpc.ltt() > 0) {
        tick.timestamp_ns = millis_to_ns(ltpc.ltt());
        tick.timestamp_is_source = true;
        tick.timestamp_from_currentts = false;
    }
}

void apply_market_level(const up::MarketLevel& level, Tick& tick) {
    const size_t depth = std::min<size_t>(kUpstoxDepth, static_cast<size_t>(level.bidaskquote_size()));
    fprintf(stderr, "[DEBUG] apply_market_level: bidaskquote_size %zu, depth %zu\n", level.bidaskquote_size(), depth);
    tick.depth_size = depth;
    for (size_t i = 0; i < depth; ++i) {
        const auto& quote = level.bidaskquote(static_cast<int>(i));
        tick.depth[i] = {
            quote.bidp(),
            quote.askp(),
            static_cast<uint64_t>(std::max<int64_t>(0, quote.bidq())),
            static_cast<uint64_t>(std::max<int64_t>(0, quote.askq()))
        };
    }
    if (depth > 0) {
        tick.bid = tick.depth[0].bid;
        tick.ask = tick.depth[0].ask;
        tick.bid_qty = tick.depth[0].bid_qty;
        tick.ask_qty = tick.depth[0].ask_qty;
    }
}

bool feed_to_tick(const std::string& instrument_key,
                  const up::Feed& feed,
                  uint64_t fallback_ts_ns,
                  bool fallback_from_currentts,
                  Tick& tick) {
    tick = Tick{};
    tick.instrument_key = instrument_key;
    tick.fixed_symbol.assign(instrument_key);
    tick.timestamp_ns = fallback_ts_ns;
    tick.timestamp_is_source = fallback_from_currentts;
    tick.timestamp_from_currentts = fallback_from_currentts;

    if (feed.has_ltpc()) {
        fprintf(stderr, "[DEBUG] feed_to_tick: has_ltpc=true\n");
        apply_ltpc(feed.ltpc(), tick);
        return tick.ltp > 0;
    }

    if (feed.has_firstlevelwithgreeks()) {
        fprintf(stderr, "[DEBUG] feed_to_tick: has_firstlevelwithgreeks=true\n");
        const auto& fl = feed.firstlevelwithgreeks();
        if (fl.has_ltpc()) apply_ltpc(fl.ltpc(), tick);
        if (fl.has_firstdepth()) {
            const auto& d = fl.firstdepth();
            tick.bid = d.bidp();
            tick.ask = d.askp();
            tick.bid_qty = static_cast<uint64_t>(std::max<int64_t>(0, d.bidq()));
            tick.ask_qty = static_cast<uint64_t>(std::max<int64_t>(0, d.askq()));
            tick.depth[0] = {tick.bid, tick.ask, tick.bid_qty, tick.ask_qty};
            tick.depth_size = 1;
        }
        tick.volume = static_cast<double>(fl.vtt());
        tick.oi = fl.oi();
        return tick.ltp > 0 || tick.bid > 0 || tick.ask > 0;
    }

    if (feed.has_fullfeed()) {
        fprintf(stderr, "[DEBUG] feed_to_tick: has_fullfeed=true\n");
        const auto& full = feed.fullfeed();
        if (full.has_marketff()) {
            fprintf(stderr, "[DEBUG] feed_to_tick: has_marketff=true\n");
            const auto& market = full.marketff();
            if (market.has_ltpc()) apply_ltpc(market.ltpc(), tick);
            if (market.has_marketlevel()) apply_market_level(market.marketlevel(), tick);
            tick.volume = static_cast<double>(market.vtt());
            tick.oi = market.oi();
            return tick.ltp > 0 || tick.depth_size > 0;
        }
        if (full.has_indexff()) {
            fprintf(stderr, "[DEBUG] feed_to_tick: has_indexff=true\n");
            const auto& index = full.indexff();
            if (index.has_ltpc()) apply_ltpc(index.ltpc(), tick);
            return tick.ltp > 0;
        }
    }

    return false;
}

bool emit_control_event(const MarketDataSink& sink,
                        NormalizedMessage::Type type,
                        const std::string& symbol) {
    NormalizedMessage event;
    event.type = type;
    event.symbol = symbol;
    event.fixed_symbol.assign(symbol);
    return sink(event);
}

void apply_socket_tuning(tcp::socket& socket,
                         int busy_poll_us,
                         int receive_buffer_bytes,
                         bool tcp_quick_ack) {
    NetworkConfig::configure_websocket(socket.native_handle());
    beast::error_code ignored;
    socket.set_option(tcp::no_delay(true), ignored);
    socket.set_option(net::socket_base::keep_alive(true), ignored);
    if (receive_buffer_bytes > 0) {
        socket.set_option(net::socket_base::receive_buffer_size(receive_buffer_bytes), ignored);
    }
#if defined(__linux__) && defined(SO_BUSY_POLL)
    if (busy_poll_us > 0) {
        const int value = busy_poll_us;
        (void)::setsockopt(socket.native_handle(), SOL_SOCKET, SO_BUSY_POLL, &value, sizeof(value));
    }
#else
    (void)busy_poll_us;
#endif
#if defined(__linux__) && defined(TCP_QUICKACK)
    if (tcp_quick_ack) {
        const int value = 1;
        (void)::setsockopt(socket.native_handle(), IPPROTO_TCP, TCP_QUICKACK, &value, sizeof(value));
    }
#else
    (void)tcp_quick_ack;
#endif
}

} // namespace

UpstoxFeedHandler::UpstoxFeedHandler(UpstoxFeedOptions options, AsyncJsonLogger* logger)
    : options_(std::move(options)), logger_(logger) {
    fprintf(stderr, "[DEBUG] UpstoxFeedHandler constructor called\n");
}

bool UpstoxFeedHandler::decode_frame(const void* data,
                                     size_t size,
                                     std::vector<Tick>& out_ticks,
                                     std::vector<NormalizedMessage>* out_l2,
                                     bool* out_is_market_info) {
    if (out_is_market_info) *out_is_market_info = false;
    if (data == nullptr || size == 0) return false;
    out_ticks.clear();
    if (out_l2) out_l2->clear();
    up::FeedResponse response;
    if (!response.ParseFromArray(data, static_cast<int>(size))) return false;
    if (out_is_market_info) *out_is_market_info = (response.type() == up::Type::market_info);
    const bool fallback_from_currentts = response.currentts() > 0;
    const uint64_t fallback_ts_ns = millis_to_ns(response.currentts());
    // This frame-local sequence only gives the temporary normalized messages
    // a valid book transition order. run() replaces it with the session-wide
    // handler-local delivery sequence before sending to the engine.
    uint64_t seq = 0;
    for (const auto& [instrument_key, feed] : response.feeds()) {
        Tick tick;
        if (!feed_to_tick(instrument_key, feed, fallback_ts_ns, fallback_from_currentts, tick)) continue;
        enqueue_tick(tick);
        out_ticks.push_back(std::move(tick));
        if (out_l2) {
            NormalizedMessage msg;
            if (tick_to_l2_snapshot(out_ticks.back(), ++seq, msg)) {
                out_l2->push_back(std::move(msg));
            } else if (!out_ticks.back().instrument_key.empty() &&
                       out_ticks.back().depth_size <
                           (is_index_instrument_key(out_ticks.back().instrument_key) ? 1 : kBookDepth)) {
                NormalizedMessage dropped(NormalizedMessage::Type::FeedDrop,
                                          out_ticks.back().instrument_key);
                dropped.observed_depth = out_ticks.back().depth_size;
                dropped.required_depth = is_index_instrument_key(out_ticks.back().instrument_key) ? 1 : kBookDepth;
                out_l2->push_back(std::move(dropped));
            }
        }
    }
    return !out_ticks.empty();
}

bool UpstoxFeedHandler::poll_tick(Tick& out) {
    return tick_queue_.pop(out);
}

size_t UpstoxFeedHandler::run(const MarketDataSink& sink, size_t max_messages, uint64_t max_runtime_ms) {
    if (!sink || options_.access_token.empty() || options_.instrument_keys.empty() || max_messages == 0) return 0;
    size_t delivered = 0;
    // Upstox does not provide a normalized sequence for these snapshots. This
    // is a handler-local delivery sequence for order-book state transitions,
    // not an external packet-loss or vendor-integrity proof.
    uint64_t seq = 0;
    const int attempts = std::max(1, options_.max_reconnect_attempts);
    const int op_timeout_ms = std::max(1000, options_.heartbeat_timeout_ms);
    const std::string& control_symbol = options_.instrument_keys.front();
    const auto start = std::chrono::steady_clock::now();
    const auto deadline = max_runtime_ms == 0
        ? std::chrono::steady_clock::time_point::max()
        : start + std::chrono::milliseconds(max_runtime_ms);
    auto runtime_expired = [&]() {
        return std::chrono::steady_clock::now() >= deadline;
    };
    auto remaining_ms = [&]() -> int {
        if (deadline == std::chrono::steady_clock::time_point::max()) return std::numeric_limits<int>::max();
        const auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(
            deadline - std::chrono::steady_clock::now()).count();
        return static_cast<int>(std::clamp<int64_t>(remaining, 1, std::numeric_limits<int>::max()));
    };

    for (int attempt = 1; attempt <= attempts && delivered < max_messages && !runtime_expired(); ++attempt) {
        size_t delivered_this_connection = 0;
        try {
            const ParsedUrl url = parse_url(options_.feed_url_override.empty()
                                                ? authorize_redirect_url()
                                                : options_.feed_url_override);
            if (runtime_expired()) break;
            if (logger_) logger_->log("system", "INFO", "upstox_feed_connecting", {{"attempt", attempt}, {"host", url.host}});

            net::io_context ioc;
            ssl::context ctx(ssl::context::tlsv12_client);
            ctx.set_default_verify_paths();
            ctx.set_verify_mode(ssl::verify_peer);
            ctx.set_verify_callback(ssl::host_name_verification(url.host));

            websocket::stream<beast::ssl_stream<beast::tcp_stream>> ws(ioc, ctx);
            auto& lowest = beast::get_lowest_layer(ws);
            if (!SSL_set_tlsext_host_name(ws.next_layer().native_handle(), url.host.c_str())) {
                beast::error_code ec{static_cast<int>(::ERR_get_error()), net::error::get_ssl_category()};
                throw beast::system_error{ec};
            }

            // Beast: "Timeouts are not available when performing blocking
            // calls." Every network step is therefore an async operation driven
            // here with a hard bound; a blocking call hung the 2026-09-22 session.
            auto drive = [&](auto initiate, int limit_ms) -> beast::error_code {
                beast::error_code result;
                bool done = false;
                initiate([&](beast::error_code ec, auto&&...) { result = ec; done = true; });
                // run_one_until, not run_for: the websocket's idle timer is
                // always pending, and run_for would wait it out on every step.
                const auto until = std::chrono::steady_clock::now() + std::chrono::milliseconds(std::max(1, limit_ms));
                ioc.restart();
                while (!done && ioc.run_one_until(until) > 0) {}
                if (!done) {
                    beast::error_code ignored;
                    lowest.socket().close(ignored);
                    ioc.restart();
                    while (!done && ioc.run_one() > 0) {}
                    result = net::error::timed_out;
                }
                return result;
            };
            auto require = [](beast::error_code ec) {
                if (ec) throw beast::system_error{ec};
            };
            const int step_ms = std::min(op_timeout_ms, remaining_ms());

            bool connected = false;
            if (options_.pre_resolve_dns) {
                if (auto resolved = DnsCache::resolve_ipv4(
                        url.host, url.port, std::chrono::seconds(std::max(1, options_.dns_cache_ttl_sec)))) {
                    beast::error_code endpoint_ec;
                    const auto address = net::ip::make_address(resolved->address, endpoint_ec);
                    if (!endpoint_ec) {
                        const tcp::endpoint endpoint(address, static_cast<unsigned short>(std::stoi(url.port)));
                        require(drive([&](auto handler) { lowest.async_connect(endpoint, handler); }, step_ms));
                        connected = true;
                    }
                }
            }
            if (!connected) {
                tcp::resolver resolver(ioc);
                const auto results = resolver.resolve(tcp::v4(), url.host, url.port);
                require(drive([&](auto handler) { lowest.async_connect(results, handler); }, step_ms));
            }
            apply_socket_tuning(lowest.socket(),
                                options_.socket_busy_poll_us,
                                options_.socket_receive_buffer_bytes,
                                options_.tcp_quick_ack);
            require(drive([&](auto handler) {
                ws.next_layer().async_handshake(ssl::stream_base::client, handler);
            }, step_ms));

            ws.set_option(websocket::stream_base::decorator([token = options_.access_token](websocket::request_type& req) {
                req.set(http::field::user_agent, "VoidSystems/upstox-feed-v3");
                req.set(http::field::authorization, "Bearer " + token);
            }));
            // With async reads these are live: a ping goes out after half the
            // idle interval, and a stream silent for the whole of it fails the
            // read, so a dead connection is detected instead of waited on.
            websocket::stream_base::timeout timeout{};
            timeout.handshake_timeout = std::chrono::milliseconds(op_timeout_ms);
            timeout.idle_timeout = std::chrono::milliseconds(op_timeout_ms);
            timeout.keep_alive_pings = true;
            ws.set_option(timeout);
            ws.control_callback([this](websocket::frame_type kind, beast::string_view) {
                if (!logger_) return;
                if (kind == websocket::frame_type::ping) logger_->log("system", "TRACE", "upstox_ws_ping");
                if (kind == websocket::frame_type::pong) logger_->log("system", "TRACE", "upstox_ws_pong");
            });
            websocket::permessage_deflate pmd;
            pmd.client_enable = false;
            ws.set_option(pmd);
            ws.read_message_max(16 * 1024 * 1024);
            require(drive([&](auto handler) { ws.async_handshake(url.host, url.target, handler); }, step_ms));

            const nlohmann::json sub = {
                {"guid", "void-systems-upstox-" + std::to_string(now_ns())},
                {"method", "sub"},
                {"data", {{"mode", options_.mode}, {"instrumentKeys", options_.instrument_keys}}}
            };
            const std::string subscription = sub.dump();
            ws.binary(true);
            require(drive([&](auto handler) { ws.async_write(net::buffer(subscription), handler); }, step_ms));
            if (logger_) logger_->log("system", "INFO", "upstox_feed_subscribed", {{"attempt", attempt}});
            else fprintf(stderr, "[FEED] attempt %d subscribed\n", attempt);

            bool subscription_control_seen = false;
            beast::flat_buffer buffer;
            std::vector<Tick> ticks;
            std::vector<NormalizedMessage> l2_messages;
            ticks.reserve(options_.instrument_keys.size());
            l2_messages.reserve(options_.instrument_keys.size());
            std::string disconnect_reason;

            while (delivered < max_messages && !runtime_expired()) {
                // Liveness is the idle timer's job; this bound is only the runtime deadline.
                beast::error_code ec;
                if (options_.idle_poll_ms <= 0) {
                    ec = drive([&](auto handler) { ws.async_read(buffer, handler); }, remaining_ms());
                } else {
                    // The read stays pending across slices: cancelling a websocket read
                    // mid-frame leaves the stream unusable. Each silent slice is an Idle.
                    bool done = false;
                    ws.async_read(buffer, [&](beast::error_code e, std::size_t) { ec = e; done = true; });
                    const auto until = std::chrono::steady_clock::now() + std::chrono::milliseconds(remaining_ms());
                    bool keep_running = true;
                    while (!done) {
                        const auto slice = std::min(until, std::chrono::steady_clock::now() +
                                                               std::chrono::milliseconds(options_.idle_poll_ms));
                        ioc.restart();
                        while (!done && ioc.run_one_until(slice) > 0) {}
                        if (done) break;
                        if (std::chrono::steady_clock::now() >= until ||
                            !(keep_running = emit_control_event(sink, NormalizedMessage::Type::Idle, control_symbol))) {
                            beast::error_code ignored;
                            lowest.socket().close(ignored);
                            ioc.restart();
                            while (!done && ioc.run_one() > 0) {}
                            ec = net::error::timed_out;
                            break;
                        }
                    }
                    if (!keep_running) return delivered;
                }
#if defined(__linux__) && defined(TCP_QUICKACK)
                if (options_.tcp_quick_ack && lowest.socket().is_open()) {
                    const int value = 1;
                    (void)::setsockopt(lowest.socket().native_handle(), IPPROTO_TCP, TCP_QUICKACK, &value, sizeof(value));
                }
#endif
                if (ec) {
                    // The read's only hard bound is the runtime deadline; a dead
                    // stream fails with Beast's own idle-timeout error instead.
                    if (ec == net::error::timed_out || runtime_expired()) break;
                    disconnect_reason = ec.message();
                    if (!emit_control_event(sink, NormalizedMessage::Type::Disconnect, control_symbol)) return delivered;
                    break;
                }
                if (ws.got_text()) {
                    buffer.consume(buffer.size());
                    if (!emit_control_event(sink, NormalizedMessage::Type::Heartbeat, control_symbol)) return delivered;
                    continue;
                }

                bool is_market_info = false;
                if (!decode_frame(buffer.data().data(), buffer.size(), ticks, &l2_messages, &is_market_info)) {
                    buffer.consume(buffer.size());
                    if (!subscription_control_seen && delivered == 0) {
                        subscription_control_seen = true;
                        if (!emit_control_event(sink, NormalizedMessage::Type::Heartbeat, control_symbol)) return delivered;
                        continue;
                    }
                    // Upstox v3 sends valid market_info frames (segment status
                    // changes) that carry no feeds; that is not corruption (MFT-145).
                    if (is_market_info) {
                        if (!emit_control_event(sink, NormalizedMessage::Type::Heartbeat, control_symbol)) return delivered;
                        continue;
                    }
                    if (!emit_control_event(sink, NormalizedMessage::Type::Malformed, control_symbol)) return delivered;
                    continue;
                }
                for (auto& msg : l2_messages) {
                    msg.seq = ++seq;
                    if (!sink(msg)) return delivered;
                    if (msg.type != NormalizedMessage::Type::FeedDrop) {
                        ++delivered;
                        ++delivered_this_connection;
                    }
                    if (delivered >= max_messages) break;
                }
                buffer.consume(buffer.size());
            }

            if (lowest.socket().is_open()) {
                (void)drive([&](auto handler) { ws.async_close(websocket::close_code::normal, handler); },
                            std::min(op_timeout_ms, remaining_ms()));
            }
            if (!logger_) {
                fprintf(stderr, "[FEED] attempt %d ended after %zu messages: %s\n",
                        attempt, delivered_this_connection, disconnect_reason.c_str());
            } else {
                logger_->log("system", "WARN", "upstox_feed_disconnected",
                             {{"attempt", attempt},
                              {"delivered_this_connection", delivered_this_connection},
                              {"reason", disconnect_reason}});
            }
        } catch (const std::exception& e) {
            if (logger_) logger_->log("system", "ERROR", "upstox_feed_error", {{"attempt", attempt}, {"error", e.what()}});
            else fprintf(stderr, "[FEED] attempt %d error: %s\n", attempt, e.what());
            if (!emit_control_event(sink, NormalizedMessage::Type::Disconnect, control_symbol)) {
                return delivered;
            }
        }
        if (delivered >= max_messages || runtime_expired()) break;
        // The budget bounds CONSECUTIVE failures. Counting every connection of
        // a multi-hour session would end the feed after a few routine drops.
        if (delivered_this_connection > 0) attempt = 0;
        if (attempt < attempts) {
            const auto backoff = std::min<int>(reconnect_backoff_ms(std::max(1, attempt)), remaining_ms());
            std::this_thread::sleep_for(std::chrono::milliseconds(backoff));
        }
    }

    return delivered;
}

bool UpstoxFeedHandler::tick_to_l2_snapshot(const Tick& tick, uint64_t seq, NormalizedMessage& out) {
    const size_t required_depth = is_index_instrument_key(tick.instrument_key) ? 1 : kBookDepth;
    if (tick.instrument_key.empty() || tick.depth_size < required_depth) {
        fprintf(stderr, "[DEBUG] tick_to_l2_snapshot: invalid depth %zu < %zu\n", tick.depth_size, required_depth);
        return false;
    }
    out = NormalizedMessage{};
    out.type = NormalizedMessage::Type::Snapshot;
    out.symbol = tick.instrument_key;
    out.fixed_symbol.assign(out.symbol);
    out.seq = seq;
    out.ts_ns = static_cast<int64_t>(tick.timestamp_ns);
    out.source_ts_ns = tick.timestamp_is_source ? out.ts_ns : 0;
    out.source_ts_from_currentts = tick.timestamp_from_currentts;
    out.book_depth = std::min<size_t>(tick.depth_size, kBookDepth);
    out.ltp = rupees_to_paise(tick.ltp);
    for (size_t i = 0; i < kBookDepth; ++i) {
        out.bids[i] = {rupees_to_paise(tick.depth[i].bid), static_cast<Quantity>(tick.depth[i].bid_qty)};
        out.asks[i] = {rupees_to_paise(tick.depth[i].ask), static_cast<Quantity>(tick.depth[i].ask_qty)};
    }
    // Upstox does not provide a checksum in this feed shape. This is a local
    // deterministic book fingerprint used only for internal consistency.
    L2OrderBook checksum_book(out.symbol);
    if (!checksum_book.apply_snapshot(seq, out.bids, out.asks, 0, out.ltp, out.book_depth)) {
        fprintf(stderr, "[DEBUG] tick_to_l2_snapshot: apply_snapshot failed\n");
        return false;
    }
    out.checksum = checksum_book.compute_checksum();
    return true;
}

std::string UpstoxFeedHandler::authorize_redirect_url() const {
    UpstoxHttpClient client("https://api.upstox.com", options_.pre_resolve_dns, options_.dns_cache_ttl_sec);
    auto response = client.get("/v3/feed/market-data-feed/authorize",
                               options_.access_token,
                               {"Accept: application/json"});
    if (!response.ok()) {
        const std::string detail = UpstoxAuth::extract_bounded_error_detail(response.body);
        const std::string err_text = !detail.empty() ? detail : response.error;
        throw std::runtime_error("Upstox market-data authorize failed: HTTP " +
                                 std::to_string(response.status) +
                                 (err_text.empty() ? "" : " " + err_text));
    }
    const auto json = nlohmann::json::parse(response.body);
    return json.at("data").at("authorized_redirect_uri").get<std::string>();
}

bool UpstoxFeedHandler::enqueue_tick(const Tick& tick) {
    return tick_queue_.push(tick);
}

} // namespace hft::prod
