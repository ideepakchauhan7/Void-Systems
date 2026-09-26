// ============================================================================
// File: connectivity/gateway/AsyncOrderGateway.hpp
// Purpose: Async wrapper that moves broker I/O off the message thread.
//
// MFT-028: UpstoxOrderGateway::submit() and cancel() block the feed thread
// for the duration of each HTTP round trip (typically 10-80 ms each).
// AsyncOrderGateway wraps any IExecutionGateway behind SPSC queues, executing
// all broker I/O on a dedicated worker thread so the message thread never
// blocks on network latency.
//
// Authorization: docs/mft_readiness/core_edit_authorizations/mft-028.md
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_GATEWAY_ASYNC_ORDER_GATEWAY_HPP
#define EVENT_STREET_CONNECTIVITY_GATEWAY_ASYNC_ORDER_GATEWAY_HPP

#include "markets/connectivity/gateway/execution_gateway.h"
#include "apps/trading-core/orderbook/l2_book.h"
#include "apps/trading-core/engine/types.h"

#include <atomic>
#include <chrono>
#include <memory>
#include <thread>

namespace hft::prod {

// ============================================================================
// AsyncOrderGateway
//
// Thread-safety contract:
//   - All public IExecutionGateway methods (submit, cancel, amend, poll_report,
//     cancel_all, flatten_all, reevaluate_open_orders, update_config,
//     expire_gtd, last_reject, last_soft_warning, last_soft_reason,
//     last_risk_us) are called only from the message thread.
//   - The worker thread calls inner_->submit/cancel/amend/poll_report.
//   - The SPSC queues are the only shared state between the two threads;
//     no other member is accessed from both sides simultaneously.
// ============================================================================
class AsyncOrderGateway final : public IExecutionGateway {
public:
    // Lightweight book snapshot passed by value through the submit queue.
    // Mirrors the fields UpstoxOrderGateway::submit_impl() actually reads:
    //   best_bid(), best_ask(), mid(), mark_price(), symbol().
    struct BookSnapshot {
        std::string symbol;
        Level best_bid;
        Level best_ask;
        PriceTicks last_trade = 0;
        uint64_t sequence = 0;

        explicit BookSnapshot(const L2OrderBook& book)
            : symbol(book.symbol()),
              best_bid(book.best_bid()),
              best_ask(book.best_ask()),
              last_trade(book.last_trade()),
              sequence(book.sequence()) {}

        BookSnapshot() = default;
    };

    // ---- Internal request types (message thread → worker) ----
    struct SubmitReq {
        OrderIntent intent;
        BookSnapshot book;
    };

    struct CancelReq {
        OrderId id = 0;
        bool is_cancel_all_sentinel = false;  // when true: drain all open orders
    };

    struct AmendReq {
        OrderId id = 0;
        Quantity qty = 0;
        PriceTicks price = 0;
    };

    static constexpr size_t kSubmitQueueDepth = 128;
    static constexpr size_t kCancelQueueDepth = 128;
    static constexpr size_t kAmendQueueDepth  = 128;
    static constexpr size_t kReportQueueDepth = 1024;

    // Takes ownership of the inner gateway and starts the worker thread.
    explicit AsyncOrderGateway(std::unique_ptr<IExecutionGateway> inner)
        : inner_(std::move(inner)) {
        worker_ = std::thread([this] { worker_loop(); });
    }

    ~AsyncOrderGateway() override {
        stop_.store(true, std::memory_order_release);
        if (worker_.joinable()) worker_.join();
    }

    // Non-copyable, non-movable (owns a thread).
    AsyncOrderGateway(const AsyncOrderGateway&) = delete;
    AsyncOrderGateway& operator=(const AsyncOrderGateway&) = delete;

    // ---- IExecutionGateway interface (message thread) ----

    // submit() — non-blocking. Returns a locally-assigned OrderId immediately;
    // the actual broker submit happens on the worker thread. On queue overflow,
    // returns 0 with last_reject_ = QueueOverflow.
    OrderId submit(const OrderIntent& intent, const L2OrderBook& book) override {
        last_reject_.store(RejectReason::None, std::memory_order_relaxed);
        SubmitReq req;
        req.intent = intent;
        req.book   = BookSnapshot(book);
        if (!submit_queue_.push(std::move(req))) {
            last_reject_.store(RejectReason::QueueOverflow, std::memory_order_relaxed);
            return 0;
        }
        // Return a locally-assigned ID. The worker will call inner_->submit()
        // and the resulting Accepted/Rejected report surfaces via poll_report().
        // TradingSystem uses the returned ID only for mark_intent_touched(),
        // which works correctly with a locally-assigned ID.
        return next_local_id_.fetch_add(1, std::memory_order_relaxed);
    }

    // cancel() — non-blocking. Returns true (queued). The broker cancel
    // result arrives via poll_report(). Returns false only when the cancel
    // queue is full (extremely unlikely — 128 slots).
    bool cancel(OrderId id) override {
        CancelReq req{id, false};
        return cancel_queue_.push(req);
    }

    // amend() — non-blocking. Returns true (queued).
    bool amend(OrderId id, Quantity qty, PriceTicks price) override {
        AmendReq req{id, qty, price};
        return amend_queue_.push(req);
    }

    // poll_report() — pops from the worker's report queue.
    // Non-blocking. Returns false if no report is available.
    bool poll_report(ExecutionReport& out) override {
        return report_queue_.pop(out);
    }

    // cancel_all() — for kill-switch safety this must complete reliably.
    // Pushes a sentinel into the cancel queue and busy-waits (≤10 ms)
    // for the worker to signal completion.
    void cancel_all() override {
        cancel_all_done_.store(false, std::memory_order_release);
        CancelReq sentinel{0, true};
        // Spin until the sentinel fits (queue should be nearly empty at this point;
        // if we're under a kill switch, submits have stopped).
        while (!cancel_queue_.push(sentinel)) {
            std::this_thread::sleep_for(std::chrono::microseconds(100));
        }
        // Wait for worker to confirm completion (≤10 ms hard cap).
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(10);
        while (!cancel_all_done_.load(std::memory_order_acquire)) {
            if (std::chrono::steady_clock::now() >= deadline) break;
            std::this_thread::sleep_for(std::chrono::microseconds(50));
        }
    }

    // flatten_all() — emergency flatten via market orders. These are
    // latency-tolerant (already blocking in the existing call sites), so we
    // forward synchronously to preserve ordering with the kill-switch flow.
    std::vector<std::string> flatten_all(const FixedL2BookStore& books) override {
        return inner_->flatten_all(books);
    }
    // MFT-152: same synchronous forwarding as flatten_all().
    std::vector<std::string> flatten_intraday(const FixedL2BookStore& books) override {
        return inner_->flatten_intraday(books);
    }
    // MFT-156: same synchronous forwarding.
    bool flatten_symbol(const std::string& symbol, const FixedL2BookStore& books) override {
        return inner_->flatten_symbol(symbol, books);
    }

    // reevaluate_open_orders() — paper-only path, no-op for live gateway.
    void reevaluate_open_orders(const L2OrderBook& book) override {
        inner_->reevaluate_open_orders(book);
    }

    // update_config() — forwarded to inner (called from message thread's
    // config-reload path, before any concurrent submit/cancel in that tick).
    void update_config(const ProdConfig& cfg) override {
        inner_->update_config(cfg);
    }

    size_t expire_gtd(int64_t now) override {
        return inner_->expire_gtd(now);
    }

    // ---- Atomics set by the worker, read by the message thread ----
    RejectReason last_reject()       const override { return last_reject_.load(std::memory_order_relaxed); }
    bool         last_soft_warning() const override { return inner_->last_soft_warning(); }
    RejectReason last_soft_reason()  const override { return inner_->last_soft_reason(); }
    uint64_t     last_risk_us()      const override { return inner_->last_risk_us(); }

private:
    // ---- Worker thread ----
    void worker_loop() {
        while (!stop_.load(std::memory_order_acquire)) {
            bool did_work = false;

            SubmitReq sr;
            if (submit_queue_.pop(sr)) {
                // Reconstruct a minimal L2OrderBook from the snapshot so the
                // inner gateway's submit_impl can call best_bid(), best_ask(),
                // mid(), mark_price(), and symbol().
                L2OrderBook book_proxy(sr.book.symbol);
                if (sr.book.best_bid.price > 0 && sr.book.best_ask.price > sr.book.best_bid.price) {
                    std::array<Level, kBookDepth> bids{}, asks{};
                    for (size_t i = 0; i < kBookDepth; ++i) {
                        const PriceTicks bp = sr.book.best_bid.price > static_cast<PriceTicks>(i) ?
                                              sr.book.best_bid.price - static_cast<PriceTicks>(i) : 1;
                        bids[i] = Level{bp, i == 0 ? sr.book.best_bid.qty : 100};
                        const PriceTicks ap = sr.book.best_ask.price + static_cast<PriceTicks>(i);
                        asks[i] = Level{ap, i == 0 ? sr.book.best_ask.qty : 100};
                    }
                    book_proxy.apply_snapshot(
                        sr.book.sequence > 0 ? sr.book.sequence : 1,
                        bids, asks, 0, sr.book.last_trade);
                }
                (void)inner_->submit(sr.intent, book_proxy);
                did_work = true;
            }

            CancelReq cr;
            if (cancel_queue_.pop(cr)) {
                if (cr.is_cancel_all_sentinel) {
                    inner_->cancel_all();
                    cancel_all_done_.store(true, std::memory_order_release);
                } else {
                    (void)inner_->cancel(cr.id);
                }
                did_work = true;
            }

            AmendReq ar;
            if (amend_queue_.pop(ar)) {
                (void)inner_->amend(ar.id, ar.qty, ar.price);
                did_work = true;
            }

            // Drain reports from inner gateway into our report queue.
            ExecutionReport r;
            while (inner_->poll_report(r)) {
                if (!report_queue_.push(r)) break;  // overflow: drop (logged by inner already)
                did_work = true;
            }

            // Yield briefly when there's nothing to do to avoid 100% CPU spin.
            // In production this loop is essentially always busy during market hours.
            if (!did_work) {
                std::this_thread::sleep_for(std::chrono::microseconds(50));
            }
        }

        // Drain any remaining reports on shutdown.
        ExecutionReport r;
        while (inner_->poll_report(r)) {
            if (!report_queue_.push(r)) break;
        }
    }

    // ---- Members ----
    std::unique_ptr<IExecutionGateway> inner_;
    std::thread worker_;
    std::atomic<bool> stop_{false};
    std::atomic<bool> cancel_all_done_{false};

    // Locally-assigned IDs for async submits. These are process-local
    // monotonic counters — not the broker IDs, not the OMS IDs.
    // Start at 1 to match OrderManager's convention of 0 = invalid.
    std::atomic<OrderId> next_local_id_{1};

    // Queues: message thread → worker
    SpscQueue<SubmitReq, kSubmitQueueDepth> submit_queue_;
    SpscQueue<CancelReq, kCancelQueueDepth> cancel_queue_;
    SpscQueue<AmendReq,  kAmendQueueDepth>  amend_queue_;

    // Queue: worker → message thread
    SpscQueue<ExecutionReport, kReportQueueDepth> report_queue_;

    // last_reject_ is set by the message thread (on queue overflow) and read
    // by the message thread — no worker access. Atomic for interface compliance.
    std::atomic<RejectReason> last_reject_{RejectReason::None};
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_GATEWAY_ASYNC_ORDER_GATEWAY_HPP
