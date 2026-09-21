// ============================================================================
// File: infrastructure/metrics/LatencyMonitor.cpp
// Purpose: Small latency monitor utility for JSONL latency snapshots.
// ============================================================================

#include "core/metrics/LatencyTracker.hpp"

#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <thread>

namespace hft::prod {

void write_latency_snapshot(const std::filesystem::path& path,
                            const char* metric,
                            const LatencyStats& stats,
                            std::uint64_t timestamp_ns) {
    std::filesystem::create_directories(path.parent_path());
    std::ofstream out(path, std::ios::app);
    out << "{\"timestamp_ns\":" << timestamp_ns
        << ",\"metric\":\"" << metric
        << "\",\"count\":" << stats.count
        << ",\"p50\":" << stats.p50_ns
        << ",\"p95\":" << stats.p95_ns
        << ",\"p99\":" << stats.p99_ns
        << ",\"p999\":" << stats.p999_ns
        << ",\"max\":" << stats.max_ns
        << "}\n";
}

} // namespace hft::prod

#ifdef VOID_SYSTEMS_LATENCY_MONITOR_MAIN
int main(int argc, char** argv) {
    const std::filesystem::path out = argc > 1 ? argv[1] : "core/logs/latency.log";
    hft::prod::LatencyTracker tracker;
    const auto now = static_cast<std::uint64_t>(
        std::chrono::duration_cast<std::chrono::nanoseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count());
    hft::prod::write_latency_snapshot(out, "tick_to_signal",
                                      hft::prod::LatencyTracker::get_stats(tracker.tick_to_signal), now);
    std::cout << "latency monitor initialized " << out << "\n";
    return 0;
}
#endif
