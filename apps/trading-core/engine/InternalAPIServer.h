// ============================================================================
// File: core/engine/InternalAPIServer.h
// Purpose: Lightweight localhost REST API for agent supervision and metrics.
// ============================================================================

#ifndef EVENT_STREET_CORE_ENGINE_INTERNAL_API_SERVER_H
#define EVENT_STREET_CORE_ENGINE_INTERNAL_API_SERVER_H

#include "apps/trading-core/connectivity/NetworkConfig.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <cctype>
#include <cstdlib>
#include <functional>
#include <sstream>
#include <string>
#include <string_view>
#include <thread>

#ifdef __linux__
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>
#endif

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
        if (port < 0 || running_.load(std::memory_order_acquire)) return false;
        handler_ = std::move(handler);
        // MFT-085: read once at startup, before the worker thread exists --
        // no synchronization needed for the reads in handle_client(), since
        // thread creation below establishes happens-before. Left empty
        // (fails closed, not open) if the env var is unset; see
        // docs/mft_readiness/core_edit_authorizations/mft-085.md.
        if (const char* secret = std::getenv("INTERNAL_API_SECRET"); secret != nullptr) {
            required_secret_ = secret;
        } else {
            required_secret_.clear();
        }
#ifdef __linux__
        const int fd = ::socket(AF_INET, SOCK_STREAM, 0);
        if (fd < 0) return false;

        int yes = 1;
        (void)::setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));

        sockaddr_in addr{};
        addr.sin_family = AF_INET;
        // MFT-084: was INADDR_ANY (every interface) -- this server has no
        // authentication and serves killswitch/pause/resume/config-reload/
        // order-cancel, so it must only ever be reachable from the same
        // host. See docs/mft_readiness/core_edit_authorizations/mft-084.md.
        addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        addr.sin_port = htons(static_cast<uint16_t>(port));
        if (::bind(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
            ::close(fd);
            return false;
        }
        if (::listen(fd, 32) != 0) {
            ::close(fd);
            return false;
        }

        sockaddr_in bound{};
        socklen_t bound_len = sizeof(bound);
        if (::getsockname(fd, reinterpret_cast<sockaddr*>(&bound), &bound_len) == 0) {
            port_.store(ntohs(bound.sin_port), std::memory_order_release);
        } else {
            port_.store(port, std::memory_order_release);
        }
        listen_fd_.store(fd, std::memory_order_release);
        running_.store(true, std::memory_order_release);
        worker_ = std::thread([this] { serve_loop(); });
        return true;
#else
        (void)port;
        return false;
#endif
    }

    void stop() {
        if (!running_.exchange(false, std::memory_order_acq_rel)) return;
#ifdef __linux__
        const int fd = listen_fd_.exchange(-1, std::memory_order_acq_rel);
        if (fd >= 0) ::close(fd);
#endif
        if (worker_.joinable()) worker_.join();
    }

    int port() const { return port_.load(std::memory_order_acquire); }

    // MFT-086: the source address of the request currently being handled,
    // "ip:port" or empty if none is in flight. Safe to read without
    // synchronization because serve_loop() is fully sequential -- accept(),
    // then handle_client() runs to completion (including the handler_
    // call), then close(), before the next accept() -- so at most one
    // request's address is ever live at a time.
    const std::string& current_client_address() const { return current_client_address_; }

private:
#ifdef __linux__
    void serve_loop() {
        while (running_.load(std::memory_order_acquire)) {
            const int fd = listen_fd_.load(std::memory_order_acquire);
            if (fd < 0) break;
            fd_set read_fds;
            FD_ZERO(&read_fds);
            FD_SET(fd, &read_fds);
            timeval timeout{};
            timeout.tv_sec = 0;
            timeout.tv_usec = 200000;
            const int ready = ::select(fd + 1, &read_fds, nullptr, nullptr, &timeout);
            if (ready <= 0) continue;

            sockaddr_in client{};
            socklen_t len = sizeof(client);
            const int client_fd = ::accept(fd, reinterpret_cast<sockaddr*>(&client), &len);
            if (client_fd < 0) continue;
            NetworkConfig::configure_rest_socket(client_fd);
            handle_client(client_fd, client);
            ::close(client_fd);
        }
    }

    void handle_client(int client_fd, const sockaddr_in& client) {
        std::array<char, 16384> request{};
        const ssize_t n = ::recv(client_fd, request.data(), request.size() - 1, 0);
        if (n <= 0) {
            send_response(client_fd, {400, "application/json", "{\"ok\":false,\"error\":\"empty_request\"}\n"});
            return;
        }
        std::string_view req(request.data(), static_cast<size_t>(n));
        const size_t method_end = req.find(' ');
        if (method_end == std::string_view::npos) {
            send_response(client_fd, {400, "application/json", "{\"ok\":false,\"error\":\"bad_request\"}\n"});
            return;
        }
        const size_t path_end = req.find(' ', method_end + 1);
        if (path_end == std::string_view::npos) {
            send_response(client_fd, {400, "application/json", "{\"ok\":false,\"error\":\"bad_request\"}\n"});
            return;
        }

        const std::string_view method = req.substr(0, method_end);
        std::string_view path = req.substr(method_end + 1, path_end - method_end - 1);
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
        // the same host, which loopback alone does not.
        if (method == "POST") {
            const std::string_view provided = find_header_value(req, "X-Internal-Api-Secret");
            if (required_secret_.empty() || !constant_time_equals(provided, required_secret_)) {
                send_response(client_fd, {401, "application/json", "{\"ok\":false,\"error\":\"unauthorized\"}\n"});
                return;
            }
        }

        std::string_view body;
        if (const size_t body_start = req.find("\r\n\r\n"); body_start != std::string_view::npos) {
            body = req.substr(body_start + 4);
        }

        current_client_address_ = format_client_address(client);
        InternalApiResponse response;
        if (handler_) {
            response = handler_(method, path, body);
        } else {
            response = {503, "application/json", "{\"ok\":false,\"error\":\"handler_unavailable\"}\n"};
        }
        current_client_address_.clear();
        send_response(client_fd, response);
    }

    // MFT-086: best-effort formatting -- an unparseable address logs as
    // "unknown" rather than failing the request, since the control action
    // itself must still proceed and be logged even if the source string
    // cannot be rendered.
    static std::string format_client_address(const sockaddr_in& addr) {
        char buf[INET_ADDRSTRLEN] = {};
        const char* ok = ::inet_ntop(AF_INET, &addr.sin_addr, buf, sizeof(buf));
        return (ok ? std::string(buf) : std::string("unknown")) + ":" + std::to_string(ntohs(addr.sin_port));
    }

    void send_response(int client_fd, const InternalApiResponse& response) const {
        const std::string status = status_text(response.status);
        std::ostringstream out;
        out << "HTTP/1.1 " << status << "\r\n"
            << "Content-Type: " << response.content_type << "\r\n"
            << "Content-Length: " << response.body.size() << "\r\n"
            << "Connection: close\r\n"
            << "Cache-Control: no-store\r\n\r\n"
            << response.body;
        const std::string text = out.str();
        size_t sent = 0;
        while (sent < text.size()) {
            const ssize_t wrote = ::send(client_fd, text.data() + sent, text.size() - sent, MSG_NOSIGNAL);
            if (wrote <= 0) break;
            sent += static_cast<size_t>(wrote);
        }
    }
#endif

    static std::string status_text(int status) {
        switch (status) {
            case 200: return "200 OK";
            case 202: return "202 Accepted";
            case 400: return "400 Bad Request";
            case 401: return "401 Unauthorized";
            case 404: return "404 Not Found";
            case 405: return "405 Method Not Allowed";
            case 503: return "503 Service Unavailable";
            default: return std::to_string(status) + " OK";
        }
    }

    // MFT-085: scans only the header block (before the first blank line),
    // never the body -- a request body containing something that looks
    // like a header line must never be treated as one. Header name match
    // is case-insensitive per HTTP semantics; the value is trimmed of
    // surrounding spaces the way an HTTP header value legally carries them.
    static std::string_view find_header_value(std::string_view request, std::string_view header_name) {
        const size_t headers_end = request.find("\r\n\r\n");
        const std::string_view header_block =
            (headers_end == std::string_view::npos) ? request : request.substr(0, headers_end);
        size_t line_start = header_block.find("\r\n");
        line_start = (line_start == std::string_view::npos) ? header_block.size() : line_start + 2;
        while (line_start < header_block.size()) {
            size_t line_end = header_block.find("\r\n", line_start);
            if (line_end == std::string_view::npos) line_end = header_block.size();
            const std::string_view line = header_block.substr(line_start, line_end - line_start);
            if (const size_t colon = line.find(':'); colon != std::string_view::npos) {
                const std::string_view name = line.substr(0, colon);
                const auto ci_equal = [](char a, char b) {
                    return std::tolower(static_cast<unsigned char>(a)) == std::tolower(static_cast<unsigned char>(b));
                };
                if (name.size() == header_name.size() &&
                    std::equal(name.begin(), name.end(), header_name.begin(), header_name.end(), ci_equal)) {
                    std::string_view value = line.substr(colon + 1);
                    while (!value.empty() && value.front() == ' ') value.remove_prefix(1);
                    while (!value.empty() && value.back() == ' ') value.remove_suffix(1);
                    return value;
                }
            }
            if (line_end >= header_block.size()) break;
            line_start = line_end + 2;
        }
        return {};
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
    std::atomic<bool> running_{false};
    std::atomic<int> listen_fd_{-1};
    std::atomic<int> port_{0};
    std::thread worker_;
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_ENGINE_INTERNAL_API_SERVER_H
