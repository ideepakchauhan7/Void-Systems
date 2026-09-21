// ============================================================================
// File: infrastructure/metrics/LatencyTracker.hpp
// Purpose: Lock-free latency histograms for sub-microsecond regression checks.
// ============================================================================

#ifndef EVENT_STREET_INFRASTRUCTURE_METRICS_LATENCYTRACKER_HPP
#define EVENT_STREET_INFRASTRUCTURE_METRICS_LATENCYTRACKER_HPP

#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <ostream>

namespace hft::prod {

struct LatencyStats {
    std::uint64_t count = 0;
    std::uint64_t min_ns = 0;
    std::uint64_t p50_ns = 0;
    std::uint64_t p95_ns = 0;
    std::uint64_t p99_ns = 0;
    std::uint64_t p999_ns = 0;
    std::uint64_t max_ns = 0;
};

class LatencyTracker {
public:
    struct alignas(64) Histogram {
        static constexpr std::size_t BUCKETS = 1000;
        std::array<std::atomic<std::uint64_t>, BUCKETS> counts{};
        std::atomic<std::uint64_t> observed_min_ns{UINT64_MAX};
        std::atomic<std::uint64_t> observed_max_ns{0};
        std::uint64_t min_ns = 0;
        std::uint64_t max_ns = 1'000'000;
        std::uint64_t bucket_size_ns = 1'000;

        Histogram() = default;
        Histogram(std::uint64_t min_value_ns, std::uint64_t max_value_ns)
            : min_ns(min_value_ns),
              max_ns(std::max<std::uint64_t>(min_value_ns + BUCKETS, max_value_ns)),
              bucket_size_ns(std::max<std::uint64_t>(1, (max_ns - min_ns) / BUCKETS)) {}
    };

    Histogram tick_to_signal{0, 100'000};
    Histogram signal_to_order{0, 50'000};
    Histogram order_to_ack{0, 2'000'000};
    Histogram tick_to_trade{0, 2'000'000};
    Histogram feed_to_parse{0, 100'000};

    static void record(Histogram& h, std::uint64_t start_ns, std::uint64_t end_ns) noexcept {
        if (end_ns < start_ns) return;
        const std::uint64_t latency = end_ns - start_ns;
        const std::uint64_t adjusted = latency <= h.min_ns ? 0 : latency - h.min_ns;
        const std::size_t bucket = static_cast<std::size_t>(
            std::min<std::uint64_t>(adjusted / h.bucket_size_ns, Histogram::BUCKETS - 1));
        h.counts[bucket].fetch_add(1, std::memory_order_relaxed);
        update_min(h.observed_min_ns, latency);
        update_max(h.observed_max_ns, latency);
    }

    static LatencyStats get_stats(const Histogram& h) {
        LatencyStats stats;
        std::array<std::uint64_t, Histogram::BUCKETS> local{};
        for (std::size_t i = 0; i < Histogram::BUCKETS; ++i) {
            local[i] = h.counts[i].load(std::memory_order_relaxed);
            stats.count += local[i];
        }
        if (stats.count == 0) return stats;
        stats.min_ns = h.observed_min_ns.load(std::memory_order_relaxed);
        stats.max_ns = h.observed_max_ns.load(std::memory_order_relaxed);
        stats.p50_ns = percentile(h, local, stats.count, 0.50);
        stats.p95_ns = percentile(h, local, stats.count, 0.95);
        stats.p99_ns = percentile(h, local, stats.count, 0.99);
        stats.p999_ns = percentile(h, local, stats.count, 0.999);
        return stats;
    }

    void report(std::ostream& out) const {
        print(out, "tick_to_signal", get_stats(tick_to_signal));
        print(out, "signal_to_order", get_stats(signal_to_order));
        print(out, "order_to_ack", get_stats(order_to_ack));
        print(out, "tick_to_trade", get_stats(tick_to_trade));
        print(out, "feed_to_parse", get_stats(feed_to_parse));
    }

    static bool check_sla(std::uint64_t latency_ns, std::uint64_t threshold_ns) noexcept {
        return latency_ns <= threshold_ns;
    }

private:
    static void update_min(std::atomic<std::uint64_t>& target, std::uint64_t value) noexcept {
        std::uint64_t current = target.load(std::memory_order_relaxed);
        while (value < current && !target.compare_exchange_weak(
                                      current, value, std::memory_order_relaxed, std::memory_order_relaxed)) {}
    }

    static void update_max(std::atomic<std::uint64_t>& target, std::uint64_t value) noexcept {
        std::uint64_t current = target.load(std::memory_order_relaxed);
        while (value > current && !target.compare_exchange_weak(
                                      current, value, std::memory_order_relaxed, std::memory_order_relaxed)) {}
    }

    static std::uint64_t percentile(const Histogram& h,
                                    const std::array<std::uint64_t, Histogram::BUCKETS>& local,
                                    std::uint64_t total,
                                    double q) {
        const std::uint64_t target = std::max<std::uint64_t>(1, static_cast<std::uint64_t>(total * q));
        std::uint64_t cumulative = 0;
        for (std::size_t i = 0; i < Histogram::BUCKETS; ++i) {
            cumulative += local[i];
            if (cumulative >= target) return h.min_ns + (i + 1) * h.bucket_size_ns;
        }
        return h.max_ns;
    }

    static void print(std::ostream& out, const char* name, const LatencyStats& s) {
        out << name
            << " count=" << s.count
            << " min_ns=" << s.min_ns
            << " p50_ns=" << s.p50_ns
            << " p95_ns=" << s.p95_ns
            << " p99_ns=" << s.p99_ns
            << " p999_ns=" << s.p999_ns
            << " max_ns=" << s.max_ns << '\n';
    }
};

} // namespace hft::prod

#endif // EVENT_STREET_INFRASTRUCTURE_METRICS_LATENCYTRACKER_HPP
