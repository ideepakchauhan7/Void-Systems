#pragma once
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <nlohmann/json.hpp>
#include <stdexcept>
#include <vector>
#if defined(__linux__)
#include <pthread.h>
#include <sched.h>
#endif

namespace bench {
inline int run = 0;
inline std::uint64_t ns() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
inline void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}
inline int pin_single_cpu() {
#if defined(__linux__)
    cpu_set_t available{};
    require(sched_getaffinity(0, sizeof(available), &available) == 0, "cannot read affinity");
    int chosen = -1;
    for (int cpu = 0; cpu < CPU_SETSIZE; ++cpu) if (CPU_ISSET(cpu, &available)) { chosen = cpu; break; }
    require(chosen >= 0, "empty CPU affinity");
    cpu_set_t mask{}; CPU_SET(chosen, &mask);
    require(pthread_setaffinity_np(pthread_self(), sizeof(mask), &mask) == 0, "cannot pin benchmark");
    cpu_set_t actual{};
    require(pthread_getaffinity_np(pthread_self(), sizeof(actual), &actual) == 0 &&
            CPU_COUNT(&actual) == 1 && CPU_ISSET(chosen, &actual) && sched_getcpu() == chosen,
            "benchmark affinity not verified");
    return chosen;
#else
    throw std::runtime_error("verified affinity requires Linux");
#endif
}
// Nearest-rank percentiles; wall time includes instrumentation and loop overhead.
inline void report(const char* stage, std::vector<std::uint64_t> samples,
                   std::uint64_t elapsed, std::uint64_t completed,
                   nlohmann::json extra = nlohmann::json::object()) {
    require(!samples.empty() && elapsed > 0 && completed > 0, "empty benchmark measurement");
    std::sort(samples.begin(), samples.end());
    auto p = [&](double q) { return samples[static_cast<size_t>(std::ceil(q * samples.size())) - 1]; };
    extra.update({{"schema", "void-benchmark-v1"}, {"run", run}, {"stage", stage},
                  {"samples", samples.size()}, {"completed_events", completed},
                  {"elapsed_ns", elapsed}, {"completed_events_per_sec", completed * 1e9 / elapsed},
                  {"p50_ns", p(.50)}, {"p95_ns", p(.95)}, {"p99_ns", p(.99)}});
#if defined(__linux__)
    extra["reporting_cpu"] = sched_getcpu();
#endif
    std::cout << extra.dump() << std::endl;
}
template<class F> void measure(const char* stage, std::uint64_t n, F operation) {
    std::vector<std::uint64_t> samples;
    samples.reserve(n);
    const auto start = ns();
    for (std::uint64_t i = 0; i < n; ++i) {
        const auto t = ns();
        operation(i);
        samples.push_back(ns() - t);
    }
    report(stage, std::move(samples), ns() - start, n);
}
}
