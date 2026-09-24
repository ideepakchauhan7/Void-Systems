// ============================================================================
// File: infrastructure/metrics/prometheus_server.h
// Purpose: Lightweight Prometheus and health HTTP endpoint for the trading engine.
// ============================================================================

#ifndef EVENT_STREET_INFRASTRUCTURE_METRICS_PROMETHEUS_SERVER_H
#define EVENT_STREET_INFRASTRUCTURE_METRICS_PROMETHEUS_SERVER_H

#include "apps/trading-core/pnl/pnl_engine.h"
#include "core/metrics/metrics.h"

#include "core/net/http_server.h"

#include <algorithm>
#include <mutex>
#include <sstream>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace hft::prod {

struct PrometheusMetricsSnapshot {
    Metrics metrics;
    std::vector<std::pair<std::string, Quantity>> positions;
    int64_t realized_pnl = 0;
    int64_t unrealized_pnl = 0;
    int64_t daily_pnl = 0;
    int64_t weekly_pnl = 0;
    int64_t monthly_pnl = 0;
    int64_t max_drawdown = 0;
    NotionalPaise gross_exposure = 0;
    bool risk_locked = false;
    int64_t published_ns = 0;
};

class PrometheusMetricsServer {
public:
    PrometheusMetricsServer() = default;
    PrometheusMetricsServer(const PrometheusMetricsServer&) = delete;
    PrometheusMetricsServer& operator=(const PrometheusMetricsServer&) = delete;
    ~PrometheusMetricsServer() { stop(); }

    // MFT-127: served by core/net/http_server.h (Boost.Beast). The raw-socket
    // loop it replaced read each request with one recv(), so a request split
    // across TCP writes was parsed from its first fragment.
    bool start(int port) {
        return server_.start("0.0.0.0", port,
            [this](const HttpServer::Request& request, const std::string&) { return handle(request); });
    }

    void stop() { server_.stop(); }

    int port() const { return server_.port(); }

    void publish(const Metrics& metrics, const PositionPnL& pnl, bool risk_locked) {
        PrometheusMetricsSnapshot next;
        next.metrics = metrics;
        next.positions = pnl.open_positions();
        next.realized_pnl = pnl.realized_pnl();
        next.unrealized_pnl = pnl.unrealized_pnl();
        next.daily_pnl = pnl.daily_pnl();
        next.weekly_pnl = pnl.weekly_pnl();
        next.monthly_pnl = pnl.monthly_pnl();
        next.max_drawdown = pnl.max_drawdown();
        next.gross_exposure = pnl.gross_exposure();
        next.risk_locked = risk_locked;
        next.published_ns = now_ns();
        {
            std::lock_guard<std::mutex> lock(snapshot_mutex_);
            snapshot_ = std::move(next);
        }
    }

    std::string render_prometheus() const {
        PrometheusMetricsSnapshot snapshot;
        {
            std::lock_guard<std::mutex> lock(snapshot_mutex_);
            snapshot = snapshot_;
        }

        std::ostringstream out;
        emit_counter(out, "void_systems_messages_total", "Normalized market-data events processed", snapshot.metrics.messages);
        emit_counter(out, "void_systems_orders_total", "Orders submitted", snapshot.metrics.orders, R"({strategy="obi_momentum"})");
        emit_counter(out, "void_systems_fills_total", "Execution fills", snapshot.metrics.fills, R"({strategy="obi_momentum"})");
        emit_counter(out, "void_systems_cancels_total", "Order cancels", snapshot.metrics.cancels, R"({strategy="obi_momentum"})");
        emit_counter(out, "void_systems_amends_total", "Order amends", snapshot.metrics.amends, R"({strategy="obi_momentum"})");
        emit_counter(out, "void_systems_dropped_messages_total", "Dropped market-data or log messages", snapshot.metrics.dropped_messages);
        emit_counter(out, "void_systems_reconnects_total", "Feed reconnect events", snapshot.metrics.reconnects);
        emit_counter(out, "void_systems_book_gaps_total", "Detected order-book sequence gaps", snapshot.metrics.book_gaps);
        emit_counter(out, "void_systems_stale_feed_events_total", "Rejected stale feed updates", snapshot.metrics.stale_feed_events);
        emit_counter(out, "void_systems_shallow_depth_drops_total",
                     "Feed ticks dropped below the required book depth", snapshot.metrics.shallow_depth_drops);
        emit_counter(out, "void_systems_malformed_messages_total", "Malformed feed messages", snapshot.metrics.malformed_messages);
        emit_counter(out, "void_systems_heartbeats_total", "Feed heartbeat messages", snapshot.metrics.heartbeats);
        emit_counter(out, "void_systems_kill_switches_total", "Kill switch activations", snapshot.metrics.kill_switches);
        emit_counter(out, "void_systems_soft_limit_warnings_total", "Soft risk-limit warnings", snapshot.metrics.soft_limit_warnings);
        emit_counter(out, "void_systems_feed_inter_tick_gap_us_total",
                     "Cumulative source-time between successive feed events", snapshot.metrics.feed_inter_tick_gap_us);
        emit_counter(out, "void_systems_feed_currentts_observations_total",
                     "Feed events sourced from Upstox currentTs", snapshot.metrics.feed_currentts_observations);
        emit_counter(out, "void_systems_feed_currentts_regressions_total",
                     "Non-monotonic Upstox currentTs observations", snapshot.metrics.feed_currentts_regressions);

        out << "# HELP void_systems_rejects_total Rejected orders by reason\n";
        out << "# TYPE void_systems_rejects_total counter\n";
        uint64_t reject_total = 0;
        for (size_t i = 0; i < snapshot.metrics.rejects_by_reason.size(); ++i) {
            reject_total += snapshot.metrics.rejects_by_reason[i];
            out << "void_systems_rejects_total{reason=\"" << to_string(static_cast<RejectReason>(i))
                << "\"} " << snapshot.metrics.rejects_by_reason[i] << "\n";
        }
        out << "void_systems_rejects_total{reason=\"ALL\"} " << reject_total << "\n";

        emit_gauge(out, "void_systems_position_qty", "Open position quantity by symbol", snapshot.positions);
        emit_gauge(out, "void_systems_realized_pnl_paise", "Realized PnL in paise", snapshot.realized_pnl);
        emit_gauge(out, "void_systems_unrealized_pnl_paise", "Unrealized PnL in paise", snapshot.unrealized_pnl);
        emit_gauge(out, "void_systems_daily_pnl_paise", "Daily PnL in paise", snapshot.daily_pnl);
        emit_gauge(out, "void_systems_weekly_pnl_paise", "Weekly PnL in paise", snapshot.weekly_pnl);
        emit_gauge(out, "void_systems_monthly_pnl_paise", "Monthly PnL in paise", snapshot.monthly_pnl);
        emit_gauge(out, "void_systems_max_drawdown_paise", "Peak-to-trough drawdown in paise", snapshot.max_drawdown);
        emit_gauge(out, "void_systems_gross_exposure_paise", "Gross exposure in paise", snapshot.gross_exposure);
        emit_gauge(out, "void_systems_risk_locked", "Risk kill switch state", snapshot.risk_locked ? 1 : 0);
        emit_gauge(out, "void_systems_metrics_snapshot_age_ns", "Age of latest metrics snapshot in nanoseconds",
                   snapshot.published_ns == 0 ? 0 : std::max<int64_t>(0, now_ns() - snapshot.published_ns));

        out << "# HELP void_systems_latency_us Trading latency histogram in microseconds\n";
        out << "# TYPE void_systems_latency_us histogram\n";
        emit_latency_histogram(out, "feed_to_signal", snapshot.metrics.feed_to_signal_hist);
        emit_latency_histogram(out, "signal", snapshot.metrics.signal_hist);
        emit_latency_histogram(out, "risk", snapshot.metrics.risk_hist);
        emit_latency_histogram(out, "gateway", snapshot.metrics.gateway_hist);
        emit_latency_histogram(out, "fill", snapshot.metrics.fill_hist);
        emit_latency_histogram(out, "end_to_end", snapshot.metrics.end_to_end_hist);
        return out.str();
    }

private:
    static std::string label_escape(std::string_view value) {
        std::string out;
        out.reserve(value.size());
        for (const char c : value) {
            if (c == '\\' || c == '"') out.push_back('\\');
            out.push_back(c);
        }
        return out;
    }

    static void emit_counter(std::ostringstream& out, std::string_view name, std::string_view help,
                             uint64_t value, std::string_view labels = {}) {
        out << "# HELP " << name << " " << help << "\n";
        out << "# TYPE " << name << " counter\n";
        out << name << labels << " " << value << "\n";
    }

    static void emit_gauge(std::ostringstream& out, std::string_view name, std::string_view help, int64_t value) {
        out << "# HELP " << name << " " << help << "\n";
        out << "# TYPE " << name << " gauge\n";
        out << name << " " << value << "\n";
    }

    static void emit_gauge(std::ostringstream& out, std::string_view name, std::string_view help,
                           const std::vector<std::pair<std::string, Quantity>>& positions) {
        out << "# HELP " << name << " " << help << "\n";
        out << "# TYPE " << name << " gauge\n";
        if (positions.empty()) {
            out << name << "{symbol=\"NONE\"} 0\n";
            return;
        }
        for (const auto& [symbol, qty] : positions) {
            out << name << "{symbol=\"" << label_escape(symbol) << "\"} " << qty << "\n";
        }
    }

    static void emit_latency_histogram(std::ostringstream& out, std::string_view stage, const LatencyHistogram& hist) {
        uint64_t cumulative = 0;
        for (size_t i = 0; i < LatencyHistogram::kLimits.size(); ++i) {
            cumulative += hist.buckets[i];
            out << "void_systems_latency_us_bucket{stage=\"" << stage << "\",le=\"" << LatencyHistogram::kLimits[i]
                << "\"} " << cumulative << "\n";
        }
        cumulative += hist.buckets[LatencyHistogram::kLimits.size()];
        out << "void_systems_latency_us_bucket{stage=\"" << stage << "\",le=\"+Inf\"} " << cumulative << "\n";
        out << "void_systems_latency_us_count{stage=\"" << stage << "\"} " << cumulative << "\n";
    }

    HttpReply handle(const HttpServer::Request& request) const {
        std::string_view path(request.target().data(), request.target().size());
        if (const size_t query = path.find('?'); query != std::string_view::npos) {
            path = path.substr(0, query);
        }
        if (path == "/metrics") return {200, "text/plain; version=0.0.4", render_prometheus()};
        if (path == "/healthz" || path == "/readyz" || path == "/") return {200, "text/plain", "ok\n"};
        return {404, "text/plain", "not found\n"};
    }

    mutable std::mutex snapshot_mutex_;
    PrometheusMetricsSnapshot snapshot_;
    HttpServer server_;  // last: destroyed (and stopped) before the snapshot its thread reads
};

} // namespace hft::prod

#endif // EVENT_STREET_INFRASTRUCTURE_METRICS_PROMETHEUS_SERVER_H
