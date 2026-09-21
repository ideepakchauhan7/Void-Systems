// ============================================================================
// File: core/engine/Timestamps.hpp
// Purpose: TSC-backed nanosecond timestamps for latency measurement.
// ============================================================================

#ifndef EVENT_STREET_CORE_ENGINE_TIMESTAMPS_HPP
#define EVENT_STREET_CORE_ENGINE_TIMESTAMPS_HPP

#include <atomic>
#include <chrono>
#include <cstdint>
#include <ctime>
#include <thread>

namespace hft::prod {

class Clock {
public:
    static std::uint64_t rdtsc() noexcept {
        std::uint32_t lo = 0;
        std::uint32_t hi = 0;
        __asm__ __volatile__("lfence\nrdtsc" : "=a"(lo), "=d"(hi) :: "memory");
        return (static_cast<std::uint64_t>(hi) << 32U) | lo;
    }

    static std::uint64_t now_ns() noexcept {
        const double ratio = tsc_to_ns_ratio_.load(std::memory_order_relaxed);
        return static_cast<std::uint64_t>(static_cast<double>(rdtsc()) * ratio);
    }

    static void calibrate(std::chrono::milliseconds window = std::chrono::milliseconds(25)) {
        const auto start_wall = std::chrono::steady_clock::now();
        const std::uint64_t start_tsc = rdtsc();
        std::this_thread::sleep_for(window);
        const std::uint64_t end_tsc = rdtsc();
        const auto end_wall = std::chrono::steady_clock::now();
        const auto elapsed_ns = std::chrono::duration_cast<std::chrono::nanoseconds>(end_wall - start_wall).count();
        const std::uint64_t elapsed_tsc = end_tsc - start_tsc;
        if (elapsed_tsc > 0 && elapsed_ns > 0) {
            tsc_to_ns_ratio_.store(static_cast<double>(elapsed_ns) / static_cast<double>(elapsed_tsc),
                                   std::memory_order_relaxed);
        }
    }

    static std::uint64_t wall_clock_ns() noexcept {
        timespec ts{};
        clock_gettime(CLOCK_REALTIME, &ts);
        return static_cast<std::uint64_t>(ts.tv_sec) * 1'000'000'000ULL + static_cast<std::uint64_t>(ts.tv_nsec);
    }

private:
    inline static std::atomic<double> tsc_to_ns_ratio_{1.0};
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_ENGINE_TIMESTAMPS_HPP
