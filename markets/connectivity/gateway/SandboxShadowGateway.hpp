// ============================================================================
// File: connectivity/gateway/SandboxShadowGateway.hpp
// Purpose: Mirror every accepted PAPER order to the Upstox sandbox (place, then
//          cancel) to measure what the broker actually does -- ack latency,
//          rejects, 429 rate limiting -- while paper stays authoritative for
//          fills, positions and P&L. The sandbox never executes (MFT-035), so it
//          cannot replace paper; it runs beside it.
//
// Safety: the base URL is a constant and the token is the SANDBOX token only --
// no fallback to the live one. Sandbox I/O runs on its own worker thread behind a
// bounded queue; the message thread never waits on the network.
//
// Authorization: docs/mft_readiness/core_edit_authorizations/mft-129.md
// ============================================================================
#ifndef EVENT_STREET_CONNECTIVITY_GATEWAY_SANDBOX_SHADOW_GATEWAY_HPP
#define EVENT_STREET_CONNECTIVITY_GATEWAY_SANDBOX_SHADOW_GATEWAY_HPP

#include "markets/connectivity/gateway/UpstoxOrderGateway.hpp"
#include "markets/connectivity/gateway/execution_gateway.h"
#include "markets/connectivity/upstox/UpstoxHttpClient.hpp"
#include "apps/trading-core/engine/types.h"

#include <algorithm>
#include <atomic>
#include <chrono>
#include <functional>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace hft::prod {

inline constexpr const char* kUpstoxSandboxOrderBase = "https://api-sandbox.upstox.com/v3";

struct SandboxShadowStats {
    uint64_t queued = 0;
    uint64_t dropped = 0;          // queue full: the shadow copy was skipped, paper unaffected
    uint64_t accepted = 0;         // sandbox place returned 2xx with an order id
    uint64_t rejected = 0;         // any other non-2xx except 429
    uint64_t rate_limited = 0;     // 429 on place
    uint64_t cancelled = 0;
    uint64_t cancel_failed = 0;    // a sandbox order we could not cancel (left open there)
    uint64_t ack_p50_us = 0, ack_p95_us = 0, ack_p99_us = 0, ack_max_us = 0;
    size_t ack_samples = 0;
    std::string last_error;
    bool enabled = false;
};

class SandboxShadowGateway final : public IExecutionGateway {
public:
    // (method, path relative to kUpstoxSandboxOrderBase, JSON body) -> response.
    using Transport = std::function<UpstoxHttpResponse(const std::string&, const std::string&, const std::string&)>;

    // The only production transport: fixed base URL, sandbox token.
    static Transport sandbox_transport(std::string sandbox_token) {
        auto client = std::make_shared<UpstoxHttpClient>(kUpstoxSandboxOrderBase);
        return [client, token = std::move(sandbox_token)](const std::string& method, const std::string& path,
                                                         const std::string& body) {
            if (method == "POST") return client->post_json(path, body, token);
            return client->del(path, token);
        };
    }

    SandboxShadowGateway(std::unique_ptr<IExecutionGateway> inner, Transport transport,
                         uint64_t calls_per_second, AsyncJsonLogger* logger = nullptr)
        : inner_(std::move(inner)),
          transport_(std::move(transport)),
          limiter_(std::max<uint64_t>(1, calls_per_second), 1),
          logger_(logger),
          enabled_(static_cast<bool>(transport_)) {
        options_.product = "I";
        options_.sandbox = true;
        if (enabled_) worker_ = std::thread([this] { worker_loop(); });
    }

    ~SandboxShadowGateway() override {
        stop_.store(true, std::memory_order_release);
        if (worker_.joinable()) worker_.join();
    }

    SandboxShadowGateway(const SandboxShadowGateway&) = delete;
    SandboxShadowGateway& operator=(const SandboxShadowGateway&) = delete;

    OrderId submit(const OrderIntent& intent, const L2OrderBook& book) override {
        const OrderId id = inner_->submit(intent, book);
        if (enabled_ && id != 0 && inner_->last_reject() == RejectReason::None) {
            if (queue_.push(Job{intent, id})) queued_.fetch_add(1, std::memory_order_relaxed);
            else dropped_.fetch_add(1, std::memory_order_relaxed);
        }
        return id;
    }

    bool cancel(OrderId id) override { return inner_->cancel(id); }
    bool amend(OrderId id, Quantity qty, PriceTicks price) override { return inner_->amend(id, qty, price); }
    bool poll_report(ExecutionReport& out) override { return inner_->poll_report(out); }
    size_t expire_gtd(int64_t now) override { return inner_->expire_gtd(now); }
    void update_config(const ProdConfig& cfg) override { inner_->update_config(cfg); }
    void cancel_all() override { inner_->cancel_all(); }
    std::vector<std::string> flatten_all(const FixedL2BookStore& books) override { return inner_->flatten_all(books); }
    std::vector<std::string> flatten_intraday(const FixedL2BookStore& books) override {
        return inner_->flatten_intraday(books);
    }
    bool flatten_symbol(const std::string& symbol, const FixedL2BookStore& books) override {  // MFT-156
        return inner_->flatten_symbol(symbol, books);
    }
    void reevaluate_open_orders(const L2OrderBook& book) override { inner_->reevaluate_open_orders(book); }
    RejectReason last_reject() const override { return inner_->last_reject(); }
    bool last_soft_warning() const override { return inner_->last_soft_warning(); }
    RejectReason last_soft_reason() const override { return inner_->last_soft_reason(); }
    uint64_t last_risk_us() const override { return inner_->last_risk_us(); }

    // Wait (bounded) until every queued order has been shadowed, so end-of-session
    // stats describe the whole session. Jobs still queued past the timeout are
    // never placed on the sandbox. Returns true if the queue fully drained.
    bool drain(std::chrono::milliseconds timeout) {
        const auto deadline = std::chrono::steady_clock::now() + timeout;
        while (done_.load(std::memory_order_acquire) < queued_.load(std::memory_order_acquire)) {
            if (!enabled_ || std::chrono::steady_clock::now() >= deadline) return false;
            std::this_thread::sleep_for(std::chrono::milliseconds(2));
        }
        return true;
    }

    SandboxShadowStats stats() const {
        std::lock_guard<std::mutex> lock(mutex_);
        SandboxShadowStats s = stats_;
        s.enabled = enabled_;
        s.queued = queued_.load(std::memory_order_relaxed);
        s.dropped = dropped_.load(std::memory_order_relaxed);
        s.ack_samples = ack_us_.size();
        if (!ack_us_.empty()) {
            std::vector<uint64_t> sorted = ack_us_;
            std::sort(sorted.begin(), sorted.end());
            const auto at = [&](double p) { return sorted[std::min(sorted.size() - 1, static_cast<size_t>(p * sorted.size()))]; };
            s.ack_p50_us = at(0.50);
            s.ack_p95_us = at(0.95);
            s.ack_p99_us = at(0.99);
            s.ack_max_us = sorted.back();
        }
        return s;
    }

    // Exposed for tests: the payload the sandbox receives for an intent.
    std::string payload_for(const OrderIntent& intent, OrderId id) const {
        // MFT-152: the shadow measures sandbox ack latency and always sends
        // "I" (options_.product). A per-intent product would override that,
        // so the mirrored copy drops it and the shadow stays byte-identical.
        OrderIntent mirrored = intent;
        mirrored.product = Product::Unset;
        return UpstoxOrderGateway::build_place_order_payload_string(mirrored, options_, mirrored.price,
                                                                   "void_shadow_" + std::to_string(id));
    }

private:
    struct Job {
        OrderIntent intent;
        OrderId id = 0;
    };
    // ponytail: ack samples capped at 20,000 (~2.8 h at the 2 orders/s ceiling); past the
    // cap the percentiles describe the first 20,000 -- switch to a streaming sketch if needed.
    static constexpr size_t kMaxAckSamples = 20000;

    bool acquire() {  // pace EVERY sandbox call; give up only when stopping
        while (!limiter_.try_acquire()) {
            if (stop_.load(std::memory_order_acquire)) return false;
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        }
        return true;
    }

    static std::string first_order_id(const std::string& body) {
        const auto j = nlohmann::json::parse(body, nullptr, false);
        if (j.is_discarded() || !j.contains("data") || !j["data"].is_object()) return {};
        const auto& d = j["data"];
        if (d.contains("order_ids") && d["order_ids"].is_array() && !d["order_ids"].empty() && d["order_ids"][0].is_string())
            return d["order_ids"][0].get<std::string>();
        if (d.contains("order_id") && d["order_id"].is_string()) return d["order_id"].get<std::string>();
        return {};
    }

    void note_error(const UpstoxHttpResponse& r) {
        stats_.last_error = "HTTP " + std::to_string(r.status) + " " + (r.error.empty() ? r.body.substr(0, 160) : r.error.substr(0, 160));
    }

    void shadow_one(const Job& job) {
        if (!acquire()) return;
        const auto t0 = std::chrono::steady_clock::now();
        const UpstoxHttpResponse placed = transport_("POST", "/order/place", payload_for(job.intent, job.id));
        const auto ack_us = static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now() - t0).count());
        const std::string broker_id = placed.ok() ? first_order_id(placed.body) : std::string{};
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (!broker_id.empty()) {
                ++stats_.accepted;
                if (ack_us_.size() < kMaxAckSamples) ack_us_.push_back(ack_us);
            } else if (placed.status == 429) {
                ++stats_.rate_limited;
                note_error(placed);
            } else {
                ++stats_.rejected;
                note_error(placed);
            }
        }
        if (broker_id.empty()) return;
        // Cancel even while stopping: an order left open on the sandbox is a leak.
        for (int attempt = 0; attempt < 3; ++attempt) {
            while (!limiter_.try_acquire()) std::this_thread::sleep_for(std::chrono::milliseconds(5));
            const UpstoxHttpResponse c = transport_("DELETE", "/order/cancel?order_id=" + UpstoxHttpClient::url_encode(broker_id), "");
            if (c.ok()) {
                std::lock_guard<std::mutex> lock(mutex_);
                ++stats_.cancelled;
                return;
            }
            if (c.status != 429) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(500));
        }
        std::lock_guard<std::mutex> lock(mutex_);
        ++stats_.cancel_failed;
        stats_.last_error = "cancel failed for sandbox order " + broker_id;
        if (logger_) logger_->log("system", "WARN", "sandbox_shadow_cancel_failed", {{"sandbox_order_id", broker_id}});
    }

    void worker_loop() {
        Job job;
        while (!stop_.load(std::memory_order_acquire)) {
            if (queue_.pop(job)) {
                shadow_one(job);
                done_.fetch_add(1, std::memory_order_release);
            } else {
                std::this_thread::sleep_for(std::chrono::milliseconds(1));
            }
        }
    }

    std::unique_ptr<IExecutionGateway> inner_;
    Transport transport_;
    OrderThrottleLimiter limiter_;
    AsyncJsonLogger* logger_ = nullptr;
    const bool enabled_;
    UpstoxOrderGatewayOptions options_;
    SpscQueue<Job, 256> queue_;
    std::atomic<uint64_t> queued_{0};
    std::atomic<uint64_t> dropped_{0};
    std::atomic<uint64_t> done_{0};  // jobs the worker has finished (placed, or failed to)
    std::atomic<bool> stop_{false};
    mutable std::mutex mutex_;
    SandboxShadowStats stats_;
    std::vector<uint64_t> ack_us_;
    std::thread worker_;
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_GATEWAY_SANDBOX_SHADOW_GATEWAY_HPP
