// ============================================================================
// File: core/net/http_server.h
// Purpose: Small HTTP/1.1 server on Boost.Beast, shared by the internal
//          control API and the Prometheus endpoint.
// ============================================================================
//
// MFT-127. Both servers used to be hand-written on raw sockets and read each
// request with ONE recv(), parsing whatever came back. TCP is a byte stream,
// so a request split across writes lost its tail (a POST arriving without its
// secret header, a body cut short). They also served one connection at a time
// with no read timeout, so a local client that connected and sent nothing held
// the server -- including the kill switch endpoint -- indefinitely.
//
// This server lets Beast parse complete requests, gives every connection read
// and write deadlines, and keeps connections independent, so an idle one cannot
// stall another. Operations are ASYNC on purpose: Beast's timeouts do not apply
// to blocking calls (boost/beast/core/basic_stream.hpp), the defect MFT-125 fixed
// in the feed handler.
//
// One I/O thread runs everything, so handler calls never overlap -- callers may
// rely on that (InternalAPIServer's current_client_address() does).

#ifndef VOID_SYSTEMS_CORE_NET_HTTP_SERVER_H
#define VOID_SYSTEMS_CORE_NET_HTTP_SERVER_H

#include <boost/asio/io_context.hpp>
#include <boost/asio/ip/tcp.hpp>
#include <boost/asio/post.hpp>
#include <boost/beast/core.hpp>
#include <boost/beast/http.hpp>

#include <atomic>
#include <chrono>
#include <cstdint>
#include <exception>
#include <functional>
#include <memory>
#include <string>
#include <string_view>
#include <thread>
#include <utility>

namespace hft::prod {

struct HttpReply {
    int status = 200;
    std::string content_type = "application/json";
    std::string body;
};

class HttpServer {
public:
    using Request = boost::beast::http::request<boost::beast::http::string_body>;
    // Called on the server's single I/O thread with a complete request and the
    // peer's "ip:port".
    using Handler = std::function<HttpReply(const Request& request, const std::string& peer)>;
    // Called with each accepted socket's descriptor before it is read.
    using SocketHook = std::function<void(int native_fd)>;

    static constexpr std::chrono::seconds kReadTimeout{5};
    static constexpr std::chrono::seconds kWriteTimeout{5};
    static constexpr std::uint64_t kMaxBodyBytes = 64 * 1024;

    HttpServer() = default;
    HttpServer(const HttpServer&) = delete;
    HttpServer& operator=(const HttpServer&) = delete;
    ~HttpServer() { stop(); }

    // Binds bind_address:port (port 0 picks a free one) and starts serving.
    // Returns false if already running or the address cannot be bound.
    bool start(std::string_view bind_address, int port, Handler handler, SocketHook on_accept = {}) {
        if (port < 0 || port > 65535 || running_.load(std::memory_order_acquire)) return false;
        namespace net = boost::asio;
        boost::system::error_code ec;
        const auto address = net::ip::make_address(std::string(bind_address), ec);
        if (ec) return false;
        const Tcp::endpoint endpoint(address, static_cast<unsigned short>(port));

        ioc_.restart();
        acceptor_ = std::make_unique<Tcp::acceptor>(ioc_);
        acceptor_->open(endpoint.protocol(), ec);
        if (!ec) acceptor_->set_option(net::socket_base::reuse_address(true), ec);
        if (!ec) acceptor_->bind(endpoint, ec);
        if (!ec) acceptor_->listen(32, ec);
        if (ec) {
            acceptor_.reset();
            return false;
        }
        port_.store(acceptor_->local_endpoint(ec).port(), std::memory_order_release);

        handler_ = std::move(handler);
        on_accept_ = std::move(on_accept);
        running_.store(true, std::memory_order_release);
        do_accept();
        worker_ = std::thread([this] { ioc_.run(); });
        return true;
    }

    void stop() {
        if (!running_.exchange(false, std::memory_order_acq_rel)) return;
        boost::asio::post(ioc_, [this] {
            boost::system::error_code ignored;
            acceptor_->close(ignored);
            ioc_.stop();
        });
        if (worker_.joinable()) worker_.join();
        acceptor_.reset();
    }

    int port() const { return port_.load(std::memory_order_acquire); }

private:
    using Tcp = boost::asio::ip::tcp;

    class Session : public std::enable_shared_from_this<Session> {
    public:
        Session(Tcp::socket socket, HttpServer& server) : stream_(std::move(socket)), server_(server) {}

        void run() {
            parser_.body_limit(kMaxBodyBytes);
            stream_.expires_after(kReadTimeout);
            boost::beast::http::async_read(stream_, buffer_, parser_,
                [self = shared_from_this()](boost::beast::error_code ec, std::size_t) { self->on_read(ec); });
        }

    private:
        void on_read(boost::beast::error_code ec) {
            namespace http = boost::beast::http;
            if (ec) {
                // A peer that went away or idled past the deadline gets no reply;
                // a malformed or oversized request gets one it can act on.
                if (ec.category() != http::make_error_code(http::error::bad_target).category() ||
                    ec == http::error::end_of_stream || ec == http::error::partial_message) {
                    return;
                }
                const bool too_large = ec == http::error::body_limit || ec == http::error::header_limit;
                write(too_large ? HttpReply{413, "application/json", "{\"ok\":false,\"error\":\"request_too_large\"}\n"}
                                : HttpReply{400, "application/json", "{\"ok\":false,\"error\":\"bad_request\"}\n"});
                return;
            }
            HttpReply reply;
            try {
                reply = server_.handler_ ? server_.handler_(parser_.get(), peer())
                                         : HttpReply{503, "application/json", "{\"ok\":false,\"error\":\"handler_unavailable\"}\n"};
            } catch (const std::exception&) {
                // A throwing handler used to escape the server thread and
                // terminate the whole engine; the client gets a 500 instead.
                reply = {500, "application/json", "{\"ok\":false,\"error\":\"internal_error\"}\n"};
            }
            write(reply);
        }

        void write(const HttpReply& reply) {
            namespace http = boost::beast::http;
            response_.version(11);
            response_.result(static_cast<unsigned>(reply.status));
            response_.set(http::field::content_type, reply.content_type);
            response_.set(http::field::cache_control, "no-store");
            response_.keep_alive(false);
            response_.body() = reply.body;
            response_.prepare_payload();
            stream_.expires_after(kWriteTimeout);
            http::async_write(stream_, response_, [self = shared_from_this()](boost::beast::error_code, std::size_t) {
                boost::beast::error_code ignored;
                self->stream_.socket().shutdown(Tcp::socket::shutdown_send, ignored);
            });
        }

        std::string peer() const {
            boost::system::error_code ec;
            const auto endpoint = stream_.socket().remote_endpoint(ec);
            if (ec) return "unknown";
            return endpoint.address().to_string() + ":" + std::to_string(endpoint.port());
        }

        boost::beast::tcp_stream stream_;
        boost::beast::flat_buffer buffer_;
        boost::beast::http::request_parser<boost::beast::http::string_body> parser_;
        boost::beast::http::response<boost::beast::http::string_body> response_;
        HttpServer& server_;
    };

    void do_accept() {
        acceptor_->async_accept([this](boost::system::error_code ec, Tcp::socket socket) {
            if (ec == boost::asio::error::operation_aborted || !acceptor_->is_open()) return;
            if (!ec) {
                if (on_accept_) on_accept_(socket.native_handle());
                std::make_shared<Session>(std::move(socket), *this)->run();
            }
            do_accept();
        });
    }

    boost::asio::io_context ioc_{1};
    std::unique_ptr<Tcp::acceptor> acceptor_;
    Handler handler_;
    SocketHook on_accept_;
    std::atomic<bool> running_{false};
    std::atomic<int> port_{0};
    std::thread worker_;
};

} // namespace hft::prod

#endif // VOID_SYSTEMS_CORE_NET_HTTP_SERVER_H
