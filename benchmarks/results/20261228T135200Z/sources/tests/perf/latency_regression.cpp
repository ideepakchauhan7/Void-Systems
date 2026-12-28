#include "apps/trading-core/engine/FastPath.hpp"
#include "apps/trading-core/engine/Timestamps.hpp"
#include "apps/trading-core/orderbook/FastOrderBook.hpp"
#include "core/metrics/LatencyTracker.hpp"

#include "tests/perf/benchmark_report.h"
#include <latch>
#include <fstream>
#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <numeric>
#include <string>
#include <thread>
#include <vector>

#if defined(__linux__)
#include <pthread.h>
#include <sched.h>
#endif

using namespace hft::prod;

namespace {

struct FakeTickPayload {
    std::uint64_t ts;
    double bid;
    double ask;
    double last;
    std::uint64_t bid_qty;
    std::uint64_t ask_qty;
};

struct DecodedTick {
    std::uint64_t ts;
    double bid;
    double ask;
    double last;
    std::uint64_t bid_qty;
    std::uint64_t ask_qty;
};

struct OrderLite {
    std::uint64_t ts;
    double price;
    std::uint64_t qty;
    std::uint8_t side;
};

struct RunningSignals {
    double vwap_num = 0.0;
    double vwap_den = 0.0;
    double ema = 0.0;
    double avg_gain = 0.0;
    double avg_loss = 0.0;
    double last = 0.0;
    bool seeded = false;

    double update(double price, double volume) noexcept {
        vwap_num += price * volume;
        vwap_den += volume;
        constexpr double alpha = 2.0 / 15.0;
        if (!seeded) {
            ema = price;
            last = price;
            seeded = true;
        } else {
            ema += alpha * (price - ema);
            const double delta = price - last;
            avg_gain = (avg_gain * 13.0 + std::max(0.0, delta)) / 14.0;
            avg_loss = (avg_loss * 13.0 + std::max(0.0, -delta)) / 14.0;
            last = price;
        }
        const double vwap = vwap_den > 0.0 ? vwap_num / vwap_den : price;
        const double rs = avg_loss > 0.0 ? avg_gain / avg_loss : 100.0;
        const double rsi = 100.0 - 100.0 / (1.0 + rs);
        return (price - vwap) + (price - ema) + rsi * 0.0001;
    }
};

std::uint64_t iterations() {
    if (const char* env = std::getenv("VOID_SYSTEMS_LATENCY_ITERS")) {
        const auto parsed = std::strtoull(env, nullptr, 10);
        if (parsed > 0) return parsed;
    }
    return 1'000'000;
}

std::uint64_t queue_iterations() {
    if (const char* env = std::getenv("VOID_SYSTEMS_QUEUE_ITERS")) {
        const auto parsed = std::strtoull(env, nullptr, 10);
        if (parsed > 0) return parsed;
    }
    return 10'000'000;
}

// MFT-061: a real cross-thread round trip costs far more per item than the
// same-thread version below (actual cache-line handoff, not a compiler
// fiction), so this defaults far lower to keep CI wall time reasonable
// while still giving the percentile calculation a meaningful sample size.
std::uint64_t cross_core_queue_iterations() {
    if (const char* env = std::getenv("VOID_SYSTEMS_CROSS_CORE_QUEUE_ITERS")) {
        const auto parsed = std::strtoull(env, nullptr, 10);
        if (parsed > 0) return parsed;
    }
    return 2'000'000;
}

std::uint64_t percentile(std::vector<std::uint64_t>& samples, double q) {
    if (samples.empty()) return 0;
    const auto idx = static_cast<std::size_t>(std::min<double>(samples.size() - 1, samples.size() * q));
    std::nth_element(samples.begin(), samples.begin() + static_cast<long>(idx), samples.end());
    return samples[idx];
}

bool regression_failed = false;
void assert_latency(const char* name, std::uint64_t value_ns, std::uint64_t limit_ns) {
    // MFT-060: support per-stage environment variable override (e.g.
    // VOID_SYSTEMS_LIMIT_TICK_PARSE=500) for noisy virtualized/cloud runners.
    std::string env_var = "VOID_SYSTEMS_LIMIT_";
    for (const char* p = name; *p; ++p) {
        env_var.push_back(static_cast<char>(std::toupper(static_cast<unsigned char>(*p))));
    }
    if (const char* override_val = std::getenv(env_var.c_str())) {
        const auto parsed = std::strtoull(override_val, nullptr, 10);
        if (parsed > 0) limit_ns = parsed;
    }
    std::cout << name << "_p99_ns=" << value_ns << " limit_ns=" << limit_ns << "\n";
    if (value_ns > limit_ns) {
        std::cerr << "latency regression: " << name << " p99 " << value_ns
                  << "ns exceeds " << limit_ns << "ns\n";
        regression_failed = true;
    }
}

DecodedTick parse_fake_tick(const std::array<std::uint8_t, sizeof(FakeTickPayload)>& bytes) noexcept {
    DecodedTick out{};
    std::memcpy(&out, bytes.data(), sizeof(out));
    return out;
}

// Pick distinct physical cores from the allowed logical CPUs. Unknown topology
// cannot substantiate a cross-core claim and is refused.
int topology_id(int cpu, const char* field) {
    std::ifstream in("/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/topology/" + field);
    int value = -1;
    if (!(in >> value)) return -1;
    return value;
}
bool pick_two_distinct_cpus(int& cpu_a, int& cpu_b) noexcept {
#if defined(__linux__)
    cpu_set_t available{};
    if (sched_getaffinity(0, sizeof(available), &available) != 0) return false;
    int first = -1;
    int last = -1;
    for (int cpu = 0; cpu < CPU_SETSIZE; ++cpu) {
        if (CPU_ISSET(cpu, &available)) {
            if (first < 0) first = cpu;
            if (topology_id(first, "core_id") >= 0 && topology_id(cpu, "core_id") >= 0 &&
                topology_id(first, "physical_package_id") >= 0 && topology_id(cpu, "physical_package_id") >= 0 &&
                (topology_id(first, "core_id") != topology_id(cpu, "core_id") ||
                 topology_id(first, "physical_package_id") != topology_id(cpu, "physical_package_id"))) last = cpu;
        }
    }
    if (first < 0 || last < 0 || first == last) return false;
    cpu_a = first;
    cpu_b = last;
    return true;
#else
    (void)cpu_a;
    (void)cpu_b;
    return false;
#endif
}

} // namespace

int run_once() {
    // MFT-061: must run BEFORE bench::pin_single_cpu() below. That call
    // narrows the calling (main) thread's own affinity mask to a single
    // CPU for the rest of this function -- exactly what the single-thread
    // benchmarks want, but it means a later sched_getaffinity() call from
    // this same thread would see only the one CPU it was just pinned to,
    // silently reporting "fewer than two CPUs available" on a genuinely
    // multi-core machine. Discover the real, process-wide affinity first.
    int cross_core_cpu_a = -1;
    int cross_core_cpu_b = -1;
    const bool cross_core_available = pick_two_distinct_cpus(cross_core_cpu_a, cross_core_cpu_b);

    bench::require(cross_core_available, "two verified physical cores required for cross-core benchmark");
    bench::pin_single_cpu();
    Clock::calibrate(std::chrono::milliseconds(100));
    const std::uint64_t n = iterations();
    std::vector<std::uint64_t> samples;
    samples.reserve(static_cast<std::size_t>(n));

    FakeTickPayload payload{Clock::now_ns(), 100.0, 100.05, 100.02, 1000, 900};
    std::array<std::uint8_t, sizeof(FakeTickPayload)> bytes{};
    std::memcpy(bytes.data(), &payload, sizeof(payload));
    volatile double sink = 0.0;

    samples.clear();
    const auto stage_start_0 = bench::ns();
    for (std::uint64_t i = 0; i < n; ++i) {
        const auto t0 = Clock::now_ns();
        const auto tick = parse_fake_tick(bytes);
        sink += tick.last;
        const auto t1 = Clock::now_ns();
        samples.push_back(t1 - t0);
    }
    // MFT-060: tightened from 5,000 ns to 250 ns based on empirical p99 of
    // 10-46 ns (mean 16.6 ns). Provides 5.4x headroom over observed max.
    const auto stage_elapsed_0 = bench::ns() - stage_start_0;
    bench::report("tick_parse", samples, stage_elapsed_0, samples.size());
    assert_latency("tick_parse", percentile(samples, 0.99), 250);

    FastOrderBook book(100.0);
    samples.clear();
    const auto stage_start_1 = bench::ns();
    for (std::uint64_t i = 0; i < n; ++i) {
        const double price = 99.0 + static_cast<double>(i % 200) * 0.05;
        const auto t0 = Clock::now_ns();
        book.update_bid(price, 100.0 + static_cast<double>(i & 31U));
        book.update_ask(price + 0.10, 100.0 + static_cast<double>(i & 31U));
        sink += book.mid();
        const auto t1 = Clock::now_ns();
        samples.push_back(t1 - t0);
    }
    // MFT-060: tightened from 1,000 ns to 200 ns based on empirical p99 of
    // 28-39 ns (mean 32.9 ns). Provides 5.1x headroom over observed max.
    const auto stage_elapsed_1 = bench::ns() - stage_start_1;
    bench::report("orderbook_update", samples, stage_elapsed_1, samples.size());
    assert_latency("orderbook_update", percentile(samples, 0.99), 200);

    RunningSignals signals;
    samples.clear();
    const auto stage_start_2 = bench::ns();
    for (std::uint64_t i = 0; i < n; ++i) {
        const double price = 100.0 + std::sin(static_cast<double>(i) * 0.001) * 0.25;
        const auto t0 = Clock::now_ns();
        sink += signals.update(price, 1000.0 + static_cast<double>(i & 127U));
        const auto t1 = Clock::now_ns();
        samples.push_back(t1 - t0);
    }
    // MFT-060: tightened from 2,000 ns to 250 ns based on empirical p99 of
    // 26-33 ns (mean 30.0 ns). Provides 7.5x headroom over observed max.
    const auto stage_elapsed_2 = bench::ns() - stage_start_2;
    bench::report("signal_calculation", samples, stage_elapsed_2, samples.size());
    assert_latency("signal_calculation", percentile(samples, 0.99), 250);

    fast::SPSCQueue<OrderLite, 1024> queue;
    OrderLite order{Clock::now_ns(), 100.05, 1, 1};
    OrderLite out{};
    const std::uint64_t qn = queue_iterations();
    std::uint64_t queue_sink = 0;
    std::vector<std::uint64_t> pair_samples;
    pair_samples.reserve(qn);
    const auto q0 = bench::ns();
    for (std::uint64_t i = 0; i < qn; ++i) {
        order.qty = i + 1;
        const auto t = bench::ns();
        bench::require(queue.push(order) && queue.pop(out) && out.qty == i + 1, "same-thread queue mismatch");
        queue_sink += 1;
        pair_samples.push_back(bench::ns() - t);
    }
    const auto q1 = bench::ns();
    bench::report("spsc_same_thread_pair", pair_samples, q1 - q0, queue_sink);
    // Retain the original uninstrumented throughput gate as a separate check.
    // The percentile loop above adds two clock reads per completed pair.
    const auto raw_start = bench::ns();
    std::uint64_t raw_completed = 0;
    for (std::uint64_t j = 0; j < qn; ++j) {
        order.qty = j + 1;
        bench::require(queue.push(order) && queue.pop(out) && out.qty == j + 1, "raw queue mismatch");
        ++raw_completed;
    }
    const auto raw_elapsed = bench::ns() - raw_start;
    sink += static_cast<double>(queue_sink);
    const double msg_per_sec = static_cast<double>(raw_completed * 2) / (static_cast<double>(raw_elapsed) / 1e9);
    // Reported as a double: integer division printed 0 ns because a push/pop pair
    // on an uncontended ring really is sub-nanosecond, and "0" reads as a broken
    // measurement rather than a fast one.
    //
    // READ THIS NUMBER NARROWLY. Producer and consumer are the SAME THREAD here,
    // so there is no cache-line handoff between cores -- which is the entire cost
    // of a real SPSC queue. The figure is an upper bound on throughput and says
    // nothing about production. It is not a claim this desk can process 1.7
    // billion messages a second, and it must never be quoted as one.
    const double queue_avg_ns = static_cast<double>(raw_elapsed) / static_cast<double>(raw_completed * 2);
    std::cout << "spsc_avg_ns=" << queue_avg_ns
              << " legacy_gate_ops_per_sec=" << static_cast<std::uint64_t>(msg_per_sec)
              << " completed_events_per_sec=" << static_cast<double>(raw_completed) * 1e9 / raw_elapsed
              << " (single-threaded, no cross-core handoff)\n";
    if (msg_per_sec < 100'000'000.0 || queue_avg_ns > 100.0) {
        std::cerr << "latency regression: SPSC throughput below target\n";
        regression_failed = true;
    }

    // MFT-061: the benchmark above is a genuine measurement of the queue's
    // compute cost, but it is not a cross-core benchmark and the comment
    // beside it says so. This one is real: a producer and a consumer run on
    // two separate std::threads, pinned to two DISTINCT CPUs when the
    // process has at least two available (refused otherwise -- see
    // pick_two_distinct_cpus()), pushing/popping through the SAME
    // fast::SPSCQueue the engine uses on its real tick-to-trade path. The
    // reported figure measures this synthetic saturated queue workload:
    // wall-clock handoff latency from the producer stamping an item to the
    // consumer observing it, which is precisely the cache-line traffic the
    // same-thread benchmark above cannot generate.
    const int cpu_a = cross_core_cpu_a;
    const int cpu_b = cross_core_cpu_b;
    if (!cross_core_available) {
        std::cout << "spsc_cross_core_handoff_p99_ns=SKIPPED reason=fewer_than_two_cpus_available\n";
    } else {
        fast::SPSCQueue<OrderLite, 1024> cross_core_queue;
        const std::uint64_t cqn = cross_core_queue_iterations();
        std::vector<std::uint64_t> handoff_samples;
        handoff_samples.reserve(static_cast<std::size_t>(cqn));
        std::uint64_t underflowed_samples = 0;

        std::latch ready(2), start(1);
        bool producer_pinned = false, consumer_pinned = false;
        std::uint64_t sent_count = 0, received_count = 0, mismatches = 0;
        int observed_a = -1, observed_b = -1;
        auto pin_self = [](int cpu) {
#if defined(__linux__)
            cpu_set_t mask{};
            CPU_SET(cpu, &mask);
            if (pthread_setaffinity_np(pthread_self(), sizeof(mask), &mask) != 0) return false;
            cpu_set_t actual{};
            return pthread_getaffinity_np(pthread_self(), sizeof(actual), &actual) == 0 &&
                CPU_COUNT(&actual) == 1 && CPU_ISSET(cpu, &actual) && sched_getcpu() == cpu;
#else
            (void)cpu;
            return false;
#endif
        };
        std::thread producer([&]() {
            producer_pinned = pin_self(cpu_a);
#if defined(__linux__)
            observed_a = sched_getcpu();
#endif
            ready.count_down(); start.wait();
            for (std::uint64_t sent = 0; sent < cqn; ++sent) {
                OrderLite item{bench::ns(), 100.05, sent + 1, 1};
                while (!cross_core_queue.push(item)) {}
                ++sent_count;
            }
        });
        std::thread consumer([&]() {
            consumer_pinned = pin_self(cpu_b);
#if defined(__linux__)
            observed_b = sched_getcpu();
#endif
            ready.count_down(); start.wait();
            OrderLite received{};
            for (std::uint64_t got = 0; got < cqn; ++got) {
                while (!cross_core_queue.pop(received)) {}
                if (received.qty != got + 1) ++mismatches;
                const auto now = bench::ns();
                if (now >= received.ts) handoff_samples.push_back(now - received.ts);
                else ++underflowed_samples;
                ++received_count;
            }
        });
        ready.wait();
        const auto cross_core_t0 = bench::ns();
        start.count_down();
        producer.join(); consumer.join();
        const auto cross_core_t1 = bench::ns();
        bench::require(producer_pinned && consumer_pinned && observed_a != observed_b,
                       "cross-core affinity not verified");
        bench::require(sent_count == cqn && received_count == cqn && mismatches == 0 && underflowed_samples == 0,
                       "cross-core event count, ordering or clock mismatch");
        bench::report("spsc_cross_core_handoff", handoff_samples, cross_core_t1 - cross_core_t0, received_count,
                      {{"producer_cpu", observed_a}, {"consumer_cpu", observed_b},
                       {"affinity_verified", true},
                       {"producer_physical_core", topology_id(cpu_a, "core_id")},
                       {"consumer_physical_core", topology_id(cpu_b, "core_id")},
                       {"producer_package", topology_id(cpu_a, "physical_package_id")},
                       {"consumer_package", topology_id(cpu_b, "physical_package_id")}, {"sent", sent_count}, {"received", received_count},
                       {"sequence_mismatches", mismatches}});

        const double cross_core_msg_per_sec =
            static_cast<double>(received_count) / (static_cast<double>(cross_core_t1 - cross_core_t0) / 1e9);
        std::cout << "spsc_cross_core_completed_events_per_sec=" << static_cast<std::uint64_t>(cross_core_msg_per_sec)
                  << " (producer on cpu" << cpu_a << ", consumer on cpu" << cpu_b << ", real cache-line handoff)\n";
        // MFT-060: tightened from 1,000,000 ns to 400,000 ns (400 us) based on
        // empirical p99 of 53-122 us across sockets (mean 79.5 us). Gives
        // 3.3x headroom over worst observed cross-socket p99 while detecting
        // descheduling stalls or thread placement regressions.
        assert_latency("spsc_cross_core_handoff", percentile(handoff_samples, 0.99), 400'000);
    }

    fast::MemoryPool<OrderLite, 16384> pool;
    samples.clear();
    const auto stage_start_3 = bench::ns();
    for (std::uint64_t i = 0; i < n; ++i) {
        const auto t0 = Clock::now_ns();
        auto* ptr = pool.allocate();
        ptr->price = 100.0;
        const double allocated = ptr->price;
        pool.deallocate(ptr);
        const auto t1 = Clock::now_ns();
        sink += allocated;
        samples.push_back(t1 - t0);
    }
    // MFT-060: tightened from 500 ns to 200 ns based on empirical p99 of
    // 26-46 ns (mean 32.3 ns). Provides 4.3x headroom over observed max.
    const auto stage_elapsed_3 = bench::ns() - stage_start_3;
    bench::report("memory_pool", samples, stage_elapsed_3, samples.size());
    assert_latency("memory_pool", percentile(samples, 0.99), 200);

    samples.clear();
    const auto stage_start_4 = bench::ns();
    for (std::uint64_t i = 0; i < n; ++i) {
        const auto t0 = Clock::now_ns();
        const auto tick = parse_fake_tick(bytes);
        book.update_bid(tick.bid, static_cast<double>(tick.bid_qty));
        book.update_ask(tick.ask, static_cast<double>(tick.ask_qty));
        const double signal = signals.update(tick.last, 1000.0);
        if (signal > -1e9) {
            order.ts = tick.ts;
            order.price = book.best_ask();
            order.qty = 1;
            order.side = 1;
        }
        const auto t1 = Clock::now_ns();
        // The loop's output must be consumed or -O3 deletes the body and this
        // measures two clock calls. It did exactly that: full_pipeline reported a
        // p99 of 16 ns, LOWER than the 48 ns of tick_parse which is its own first
        // stage. The other three benchmarks above accumulate into `sink` for this
        // reason; this one did not.
        sink += signal + order.price + static_cast<double>(order.ts);
        samples.push_back(t1 - t0);
    }
    // MFT-060: tightened from 100,000 ns to 2,000 ns based on empirical p99
    // of 188-281 ns (mean 236.3 ns). Provides 7.1x headroom over observed max
    // while catching genuine microsecond-scale pipeline regressions.
    const auto stage_elapsed_4 = bench::ns() - stage_start_4;
    bench::report("full_pipeline", samples, stage_elapsed_4, samples.size());
    assert_latency("full_pipeline", percentile(samples, 0.99), 2'000);

    if (sink == -1.0) std::cout << "sink=" << sink << "\n";
    std::cout << (regression_failed ? "latency_regression FAILED\n" : "latency_regression passed\n");
    return 0;
}

int main() {
#if defined(__linux__)
    cpu_set_t original{};
    if (sched_getaffinity(0, sizeof(original), &original) != 0) return 23;
#endif
    try {
        for (bench::run = 1; bench::run <= 5; ++bench::run) {
#if defined(__linux__)
            if (sched_setaffinity(0, sizeof(original), &original) != 0) return 23;
#endif
            const int code = run_once();
            if (code != 0) return code;
        }
    } catch (const std::exception& e) { std::cerr << e.what() << "\n"; return 24; }
    return regression_failed ? 20 : 0;
}
