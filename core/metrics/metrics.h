// ============================================================================
// File: infrastructure/metrics/metrics.h
// Purpose: Latency histograms and trading counters exported by the engine.
// ============================================================================

#ifndef EVENT_STREET_INFRASTRUCTURE_METRICS_METRICS_H
#define EVENT_STREET_INFRASTRUCTURE_METRICS_METRICS_H

#include "apps/trading-core/engine/types.h"
#include <array>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <system_error>

namespace hft::prod {

struct LatencyHistogram {
    static constexpr std::array<uint64_t, 8> kLimits{1, 5, 10, 25, 50, 100, 250, 1000};
    std::array<uint64_t, kLimits.size() + 1> buckets{};

    void record(uint64_t micros) {
        for (size_t i = 0; i < kLimits.size(); ++i) {
            if (micros <= kLimits[i]) {
                buckets[i]++;
                return;
            }
        }
        buckets[kLimits.size()]++;
    }

    uint64_t count() const {
        uint64_t total = 0;
        for (const auto value : buckets) total += value;
        return total;
    }

    uint64_t percentile_upper_bound(double percentile) const {
        const uint64_t total = count();
        if (total == 0) return 0;
        const auto target = std::max<uint64_t>(1, static_cast<uint64_t>(std::ceil(static_cast<double>(total) * percentile)));
        uint64_t cumulative = 0;
        for (size_t i = 0; i < buckets.size(); ++i) {
            cumulative += buckets[i];
            if (cumulative >= target) {
                return i < kLimits.size() ? kLimits[i] : kLimits.back() + 1;
            }
        }
        return kLimits.back() + 1;
    }
};

struct Metrics {
    uint64_t feed_to_signal_us = 0;
    uint64_t signal_us = 0;
    uint64_t risk_us = 0;
    uint64_t oms_us = 0;
    uint64_t idle_polls = 0;  // MFT-135: engine serviced while the live feed was silent
    uint64_t paper_fill_us = 0;
    uint64_t end_to_end_us = 0;
    uint64_t messages = 0;
    uint64_t orders = 0;
    uint64_t fills = 0;
    uint64_t cancels = 0;
    uint64_t amends = 0;
    uint64_t dropped_messages = 0;
    uint64_t reconnects = 0;
    uint64_t book_gaps = 0;
    uint64_t stale_feed_events = 0;
    uint64_t shallow_depth_drops = 0;
    uint64_t malformed_messages = 0;
    uint64_t heartbeats = 0;
    uint64_t kill_switches = 0;
    uint64_t soft_limit_warnings = 0;
    // Feed timestamp quality, distinct from local processing latency. The
    // inter-tick value is cumulative source-time elapsed in microseconds.
    uint64_t feed_inter_tick_gap_us = 0;
    uint64_t feed_currentts_observations = 0;
    uint64_t feed_currentts_regressions = 0;
    std::array<uint64_t, 32> rejects_by_reason{};
    // Most recent submission reject, published with the rest of the snapshot.
    RejectReason last_reject_reason = RejectReason::None;
    LatencyHistogram feed_to_signal_hist;
    LatencyHistogram signal_hist;
    LatencyHistogram risk_hist;
    LatencyHistogram gateway_hist;
    LatencyHistogram fill_hist;
    LatencyHistogram end_to_end_hist;

    void record_reject(RejectReason reason) {
        const auto idx = static_cast<size_t>(reason);
        if (idx < rejects_by_reason.size()) rejects_by_reason[idx]++;
        last_reject_reason = reason;
    }

    bool write_csv(const std::filesystem::path& path) const {
        std::error_code ec;
        std::filesystem::create_directories(path.parent_path(), ec);
        std::ofstream out(path);
        if (!out.is_open()) return false;
        out << "metric,value\n";
        out << "feed_to_signal_us," << feed_to_signal_us << "\n";
        out << "signal_us," << signal_us << "\n";
        out << "risk_us," << risk_us << "\n";
        out << "oms_us," << oms_us << "\n";
        out << "paper_fill_us," << paper_fill_us << "\n";
        out << "end_to_end_us," << end_to_end_us << "\n";
        out << "messages," << messages << "\n";
        out << "orders," << orders << "\n";
        out << "fills," << fills << "\n";
        out << "cancels," << cancels << "\n";
        out << "amends," << amends << "\n";
        out << "fill_rate," << (orders == 0 ? 0.0 : static_cast<double>(fills) / static_cast<double>(orders)) << "\n";
        out << "cancel_rate," << (orders == 0 ? 0.0 : static_cast<double>(cancels) / static_cast<double>(orders)) << "\n";
        out << "dropped_messages," << dropped_messages << "\n";
        out << "reconnects," << reconnects << "\n";
        out << "book_gaps," << book_gaps << "\n";
        out << "stale_feed_events," << stale_feed_events << "\n";
        out << "shallow_depth_drops," << shallow_depth_drops << "\n";
        out << "malformed_messages," << malformed_messages << "\n";
        out << "heartbeats," << heartbeats << "\n";
        out << "idle_polls," << idle_polls << "\n";
        out << "kill_switches," << kill_switches << "\n";
        out << "soft_limit_warnings," << soft_limit_warnings << "\n";
        out << "feed_inter_tick_gap_us," << feed_inter_tick_gap_us << "\n";
        out << "feed_currentts_observations," << feed_currentts_observations << "\n";
        out << "feed_currentts_regressions," << feed_currentts_regressions << "\n";
        for (size_t i = 0; i < rejects_by_reason.size(); ++i) {
            out << "reject_" << i << "," << rejects_by_reason[i] << "\n";
        }
        write_latency_csv(out, "feed_to_signal", feed_to_signal_hist, feed_to_signal_us);
        write_latency_csv(out, "signal", signal_hist, signal_us);
        write_latency_csv(out, "risk", risk_hist, risk_us);
        write_latency_csv(out, "gateway", gateway_hist, oms_us);
        write_latency_csv(out, "fill", fill_hist, paper_fill_us);
        write_latency_csv(out, "end_to_end", end_to_end_hist, end_to_end_us);
        return true;
    }

private:
    static void write_latency_csv(std::ofstream& out, const char* stage,
                                  const LatencyHistogram& hist, uint64_t total_us) {
        const uint64_t count = hist.count();
        out << "latency_" << stage << "_count," << count << "\n";
        out << "latency_" << stage << "_avg_us," << (count == 0 ? 0.0 : static_cast<double>(total_us) / static_cast<double>(count)) << "\n";
        out << "latency_" << stage << "_p50_us," << hist.percentile_upper_bound(0.50) << "\n";
        out << "latency_" << stage << "_p95_us," << hist.percentile_upper_bound(0.95) << "\n";
        out << "latency_" << stage << "_p99_us," << hist.percentile_upper_bound(0.99) << "\n";
    }
};

} // namespace hft::prod

#endif // EVENT_STREET_INFRASTRUCTURE_METRICS_METRICS_H
