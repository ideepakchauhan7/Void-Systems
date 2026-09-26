// Purpose: MFT-152 step 5 (ADR 0002) -- paced release of a portfolio book's
// delivery orders.
//
// A monthly rebalance emits ~100-140 intents at once. The gateway's per-second
// token bucket REJECTS what exceeds it (OrderThrottle), so without pacing most
// of a rebalance would simply be lost. Delivery intents are therefore queued
// here -- the newest intent per symbol wins, keeping its place in line -- and
// released at a steady `orders_per_minute` (default 60, clamped below the
// broker's 500/min). Each released intent then takes the normal path:
// IExecutionGateway -> RiskGate -> OMS.
//
// The queue is cleared on any kill, on a portfolio lock and at the EOD mark:
// a stale limit price must never carry overnight; the strategy re-emits.
#ifndef VOID_SYSTEMS_APPS_TRADING_CORE_ENGINE_DELIVERY_INTENT_PACER_H
#define VOID_SYSTEMS_APPS_TRADING_CORE_ENGINE_DELIVERY_INTENT_PACER_H

#include "apps/trading-core/oms/order_manager.h"

#include <algorithm>
#include <cstdint>
#include <deque>
#include <functional>
#include <string>
#include <vector>

namespace hft::prod {

class DeliveryIntentPacer {
public:
    static constexpr uint64_t kBurst = 5;

    explicit DeliveryIntentPacer(uint64_t orders_per_minute = 60)
        : per_minute_(std::clamp<uint64_t>(orders_per_minute, 1, 400)),
          tokens_(static_cast<double>(std::min<uint64_t>(kBurst, per_minute_))) {}

    // Newest intent per symbol wins and keeps its place in line.
    void enqueue(const OrderIntent& intent) {
        for (auto& queued : queue_) {
            if (queued.symbol == intent.symbol) {
                queued = intent;
                return;
            }
        }
        queue_.push_back(intent);
    }

    // Releases up to the rate allows, in arrival order, skipping (and keeping)
    // intents whose symbol `releasable` rejects -- e.g. no live book yet.
    std::vector<OrderIntent> release(int64_t now_ns, const std::function<bool(const OrderIntent&)>& releasable) {
        refill(now_ns);
        std::vector<OrderIntent> out;
        for (auto it = queue_.begin(); it != queue_.end() && tokens_ >= 1.0;) {
            if (!releasable(*it)) {
                ++it;
                continue;
            }
            out.push_back(*it);
            it = queue_.erase(it);
            tokens_ -= 1.0;
        }
        return out;
    }

    size_t clear() {
        const size_t dropped = queue_.size();
        queue_.clear();
        return dropped;
    }

    size_t size() const { return queue_.size(); }

private:
    void refill(int64_t now_ns) {
        if (last_refill_ns_ == 0) last_refill_ns_ = now_ns;
        const double elapsed_s = static_cast<double>(std::max<int64_t>(0, now_ns - last_refill_ns_)) / 1e9;
        last_refill_ns_ = now_ns;
        const double burst = static_cast<double>(std::min<uint64_t>(kBurst, per_minute_));
        tokens_ = std::min(burst, tokens_ + elapsed_s * static_cast<double>(per_minute_) / 60.0);
    }

    uint64_t per_minute_;
    double tokens_;
    int64_t last_refill_ns_ = 0;
    std::deque<OrderIntent> queue_;
};

} // namespace hft::prod

#endif
