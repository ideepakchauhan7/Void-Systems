// ============================================================================
// File: core/engine/InternalAPIServer.h
// Purpose: Lightweight localhost REST API for agent supervision and metrics.
// ============================================================================
//
// MFT-127: the transport is core/net/http_server.h (Boost.Beast). It replaced a
// raw-socket loop that read each request with one recv() -- so a request split
// across TCP writes lost its tail -- and served one connection at a time with no
// read timeout, so an idle local client could hold the kill switch endpoint.
// See docs/mft_readiness/core_edit_authorizations/mft-127.md.

#ifndef EVENT_STREET_CORE_ENGINE_INTERNAL_API_SERVER_H
#define EVENT_STREET_CORE_ENGINE_INTERNAL_API_SERVER_H

#include "apps/trading-core/connectivity/NetworkConfig.hpp"
#include "core/net/http_server.h"

#include <cstdlib>
#include <functional>
#include <string>
#include <string_view>

namespace hft::prod {

struct InternalApiResponse {
    int status = 200;
    std::string content_type = "application/json";
    std::string body = "{}\n";
};

class InternalAPIServer {
public:
    using Handler = std::function<InternalApiResponse(std::string_view method,
                                                       std::string_view path,
                                                       std::string_view body)>;

    InternalAPIServer() = default;
    InternalAPIServer(const InternalAPIServer&) = delete;
    InternalAPIServer& operator=(const InternalAPIServer&) = delete;
    ~InternalAPIServer() { stop(); }

    bool start(int port, Handler handler) {
        if (port < 0) return false;
        handler_ = std::move(handler);
        // MFT-085: read once at startup, before the server thread exists --
        // no synchronization needed for the reads in handle(), since thread
        // creation establishes happens-before. Left empty (fails closed, not
        // open) if the env var is unset; see
        // docs/mft_readiness/core_edit_authorizations/mft-085.md.
        if (const char* secret = std::getenv("INTERNAL_API_SECRET"); secret != nullptr) {
            required_secret_ = secret;
        } else {
            required_secret_.clear();
        }
        // MFT-084: loopback only, never every interface -- this server serves
        // killswitch/pause/resume/config-reload/order-cancel, so it must only
        // ever be reachable from the same host. See
        // docs/mft_readiness/core_edit_authorizations/mft-084.md.
        return server_.start("127.0.0.1", port,
            [this](const HttpServer::Request& request, const std::string& peer) { return handle(request, peer); },
            [](int fd) { NetworkConfig::configure_rest_socket(fd); });
    }

    void stop() { server_.stop(); }

    int port() const { return server_.port(); }

    // MFT-086: the source address of the request currently being handled,
    // "ip:port" or empty if none is in flight. Safe to read without
    // synchronization because HttpServer runs every handler call on its single
    // I/O thread, one at a time -- so at most one request's address is ever
    // live at a time.
    const std::string& current_client_address() const { return current_client_address_; }

private:
    HttpReply handle(const HttpServer::Request& request, const std::string& peer) {
        const std::string_view method(request.method_string().data(), request.method_string().size());
        std::string_view path(request.target().data(), request.target().size());
        if (const size_t query = path.find('?'); query != std::string_view::npos) {
            path = path.substr(0, query);
        }

        // MFT-085: every mutating verb this API dispatches is POST (the
        // domain router in trading_system.h has no other method that
        // reaches a route -- anything else is 405 before this point would
        // matter), so gating on the HTTP method alone, before any route is
        // even looked at, means a future POST route can never accidentally
        // ship unauthenticated the way a per-route allowlist could be
        // forgotten. Checked here and never passed to handler_, so the
        // domain layer can never see -- and therefore can never log -- the
        // secret or an unauthorized request's body. Loopback (MFT-084)
        // stops a remote attacker; this stops any other LOCAL process on
        // the same host, which loopback alone does not. Header lookup is
        // Beast's: case-insensitive, first occurrence, surrounding
        // whitespace trimmed.
        if (method == "POST") {
            const auto header = request.find("X-Internal-Api-Secret");
            const std::string_view provided = header == request.end()
                ? std::string_view{}
                : std::string_view(header->value().data(), header->value().size());
            if (required_secret_.empty() || !constant_time_equals(provided, required_secret_)) {
                return {401, "application/json", "{\"ok\":false,\"error\":\"unauthorized\"}\n"};
            }
        }

        if (!handler_) {
            return {503, "application/json", "{\"ok\":false,\"error\":\"handler_unavailable\"}\n"};
        }
        // Cleared on every exit, including a throwing handler.
        struct ClearOnExit {
            std::string& address;
            ~ClearOnExit() { address.clear(); }
        } clear_address{current_client_address_};
        current_client_address_ = peer;
        InternalApiResponse response = handler_(method, path, request.body());
        return {response.status, std::move(response.content_type), std::move(response.body)};
    }

    // MFT-085: length is compared up front (a length mismatch is not
    // secret-dependent, so branching on it leaks nothing), then every byte
    // is compared unconditionally so how MANY leading bytes matched can
    // never be inferred from timing -- an early-exit std::string::compare
    // would leak exactly that against an attacker with many low-latency
    // local attempts, which loopback-only (MFT-084) does not rule out.
    static bool constant_time_equals(std::string_view a, std::string_view b) {
        if (a.size() != b.size()) return false;
        unsigned char diff = 0;
        for (size_t i = 0; i < a.size(); ++i) {
            diff |= static_cast<unsigned char>(a[i]) ^ static_cast<unsigned char>(b[i]);
        }
        return diff == 0;
    }

    Handler handler_;
    std::string required_secret_;
    std::string current_client_address_;
    HttpServer server_;  // last: destroyed (and stopped) before the state its thread reads
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_ENGINE_INTERNAL_API_SERVER_H
