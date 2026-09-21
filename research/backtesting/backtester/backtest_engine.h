// ============================================================================
// File: simulation/backtester/backtest_engine.h
// Purpose: Same-strategy/risk/OMS backtesting engine with realistic fills and reports.
// ============================================================================

#ifndef EVENT_STREET_SIMULATION_BACKTESTER_BACKTEST_ENGINE_H
#define EVENT_STREET_SIMULATION_BACKTESTER_BACKTEST_ENGINE_H

#include "markets/connectivity/feeds/market_data_source.h"
#include "markets/connectivity/gateway/execution_gateway.h"
#include "core/config/config.h"
#include "core/metrics/metrics.h"
#include "markets/strategies/base/strategy.h"
#include "markets/strategies/costs/india_transaction_costs.h"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <nlohmann/json.hpp>
#include <numeric>
#include <optional>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace hft::prod {

// The cost schedule lives outside this namespace so the backtester and the
// research-side SlippageModel share one definition.
namespace costs = ::void_systems::costs;

// Per-fill statutory costs. This previously charged only exchange + SEBI + STT,
// silently omitting stamp duty (buy side) and GST (18% on brokerage + exchange +
// SEBI) -- together roughly 1.1 bps per round trip that every backtest kept as
// phantom profit. Rates now come from the canonical schedule so the backtester,
// SlippageModel, and any pre-trade gate cannot drift apart again.
struct BacktestCostModel {
    NotionalPaise brokerage_paise = rupees_to_paise(20.0);
    costs::InstrumentClass instrument_class = costs::InstrumentClass::EquityIntraday;
    // Overrides; when <0 the canonical rate for instrument_class is used. These
    // exist so config.yaml can still pin a rate for scenario analysis.
    double stt_bps_override = -1.0;
    double exchange_bps_override = -1.0;
    double sebi_bps_override = -1.0;

    // Brokerage is charged once per ORDER by the caller, so its GST rides along
    // here rather than in fee_for (which is called per fill).
    NotionalPaise brokerage_with_gst_paise() const {
        const double gst = costs::rates_for(instrument_class).gst_rate;
        return static_cast<NotionalPaise>(std::llround(static_cast<double>(brokerage_paise) * (1.0 + gst)));
    }

    NotionalPaise fee_for(const Fill& fill) const {
        const NotionalPaise notional = safe_notional(fill.price, fill.qty);
        const costs::CostRates r = costs::rates_for(instrument_class);
        const bool sell = fill.side == Side::Sell;

        const double stt_rate = stt_bps_override >= 0.0
            ? stt_bps_override / 10000.0
            : (sell ? r.stt_sell : r.stt_buy);
        const double exchange_rate = exchange_bps_override >= 0.0 ? exchange_bps_override / 10000.0 : r.exchange_txn;
        const double sebi_rate = sebi_bps_override >= 0.0 ? sebi_bps_override / 10000.0 : r.sebi;
        const double stamp_rate = sell ? 0.0 : r.stamp_buy;

        const double n = static_cast<double>(notional);
        const double exchange = n * exchange_rate;
        const double sebi = n * sebi_rate;
        const double total = n * stt_rate + exchange + sebi + n * stamp_rate + (exchange + sebi) * r.gst_rate;
        return static_cast<NotionalPaise>(std::llround(total));
    }
};

struct BacktestTrade {
    std::string symbol;
    Side entry_side = Side::Buy;
    int64_t entry_time_ns = 0;
    int64_t exit_time_ns = 0;
    Quantity qty = 0;
    PriceTicks entry_price = 0;
    PriceTicks exit_price = 0;
    NotionalPaise pnl_paise = 0;
    int64_t hold_ns = 0;
};

struct EquityPoint {
    int64_t ts_ns = 0;
    NotionalPaise equity_paise = 0;
};

struct BacktestResult {
    Metrics metrics;
    NotionalPaise total_pnl_paise = 0;
    double sharpe = 0.0;
    NotionalPaise max_drawdown_paise = 0;
    double win_rate = 0.0;
    std::vector<BacktestTrade> trades;
    std::vector<EquityPoint> equity_curve;
};

class BacktestExecutionGateway final : public IExecutionGateway {
public:
    BacktestExecutionGateway(OrderManager& oms, PositionPnL& pnl, RiskGate& risk,
                             BacktestCostModel cost_model, int slippage_bps)
        : oms_(oms),
          pnl_(pnl),
          risk_(risk),
          cost_model_(cost_model),
          slippage_bps_(std::clamp(slippage_bps, 0, 1000)) {}

    OrderId submit(const OrderIntent& intent, const L2OrderBook& book) override {
        last_reject_.store(RejectReason::None, std::memory_order_relaxed);
        const int64_t risk_start = now_ns();
        const auto decision = risk_.check(intent, book, oms_, pnl_);
        last_risk_us_.store(static_cast<uint64_t>((now_ns() - risk_start) / 1000), std::memory_order_relaxed);
        if (!decision.allowed()) {
            last_reject_.store(decision.reason, std::memory_order_relaxed);
            return 0;
        }
        const OrderId id = oms_.submit(intent);
        if (id == 0) {
            last_reject_.store(RejectReason::QueueOverflow, std::memory_order_relaxed);
            return 0;
        }
        risk_.record_submit();
        oms_.acknowledge(id, "BT-" + std::to_string(id));
        reports_.push({ExecutionReport::Type::Accepted, id, "BT-" + std::to_string(id), RejectReason::None, {}, now_ns()});
        if (is_market_type(intent.type)) pending_market_.insert(id);
        return id;
    }

    bool cancel(OrderId id) override {
        const bool ok = oms_.cancel(id) && oms_.cancelled(id);
        pending_market_.erase(id);
        if (ok) reports_.push({ExecutionReport::Type::Cancelled, id, {}, RejectReason::None, {}, now_ns()});
        return ok;
    }

    bool amend(OrderId id, Quantity qty, PriceTicks price) override {
        const bool ok = oms_.amend(id, qty, price);
        if (ok) reports_.push({ExecutionReport::Type::Amended, id, {}, RejectReason::None, {}, now_ns()});
        return ok;
    }

    bool poll_report(ExecutionReport& out) override { return reports_.pop(out); }
    RejectReason last_reject() const override { return last_reject_.load(std::memory_order_relaxed); }
    uint64_t last_risk_us() const override { return last_risk_us_.load(std::memory_order_relaxed); }

    void on_book(const L2OrderBook& book) {
        for (const auto& order : oms_.open_orders()) {
            if (order.symbol != book.symbol()) continue;
            if (pending_market_.contains(order.client_order_id)) {
                fill_order(order, market_fill_price(order.side, book));
                pending_market_.erase(order.client_order_id);
                continue;
            }
            if (!is_limit_type(order.type) || order.leaves_qty() <= 0) continue;
            const bool through = order.side == Side::Buy
                ? (book.best_ask().price < order.price || (book.last_trade() > 0 && book.last_trade() < order.price))
                : (book.best_bid().price > order.price || (book.last_trade() > 0 && book.last_trade() > order.price));
            if (through) fill_order(order, order.price);
        }
    }

private:
    PriceTicks market_fill_price(Side side, const L2OrderBook& book) const {
        const PriceTicks base = side == Side::Buy ? book.best_ask().price : book.best_bid().price;
        const PriceTicks slip = std::max<PriceTicks>(1, base * slippage_bps_ / 10000);
        return side == Side::Buy ? base + slip : std::max<PriceTicks>(1, base - slip);
    }

    void fill_order(const OrderRecord& order, PriceTicks price) {
        if (price <= 0 || order.leaves_qty() <= 0) return;
        auto fill = oms_.on_fill(order.client_order_id, order.leaves_qty(), price);
        if (!fill) return;
        pnl_.apply_fill(*fill);
        if (brokerage_charged_.insert(order.client_order_id).second) {
            pnl_.apply_fee(fill->symbol, cost_model_.brokerage_with_gst_paise());
        }
        pnl_.apply_fee(fill->symbol, cost_model_.fee_for(*fill));
        risk_.record_fill();
        reports_.push({ExecutionReport::Type::Fill, order.client_order_id, {}, RejectReason::None, *fill, now_ns()});
    }

    OrderManager& oms_;
    PositionPnL& pnl_;
    RiskGate& risk_;
    BacktestCostModel cost_model_;
    int slippage_bps_ = 0;
    std::unordered_set<OrderId> pending_market_;
    std::unordered_set<OrderId> brokerage_charged_;
    SpscQueue<ExecutionReport, 1024> reports_;
    std::atomic<RejectReason> last_reject_{RejectReason::None};
    std::atomic<uint64_t> last_risk_us_{0};
};

class BacktestRunner {
public:
    explicit BacktestRunner(ProdConfig cfg)
        : cfg_(std::move(cfg)), risk_(cfg_), gateway_(oms_, pnl_, risk_, cost_model_from_config(cfg_), cfg_.backtest_slippage_bps) {
        pnl_.set_brokerage_per_executed_order(0);
    }

    BacktestResult run(IMarketDataSource& source, IStrategy& strategy) {
        BacktestResult result;
        FixedL2BookStore books;
        books.reserve(cfg_.instrument_keys.size());
        for (const auto& symbol : cfg_.instrument_keys) books.ensure_symbol(symbol);

        NormalizedMessage msg;
        std::vector<OrderIntent> intents;
        while (source.next(msg)) {
            result.metrics.messages++;
            if (msg.type == NormalizedMessage::Type::Malformed) {
                result.metrics.malformed_messages++;
                continue;
            }
            if (msg.type == NormalizedMessage::Type::Heartbeat) {
                result.metrics.heartbeats++;
                continue;
            }
            if (msg.type == NormalizedMessage::Type::Disconnect) {
                result.metrics.reconnects++;
                continue;
            }
            L2OrderBook* book = nullptr;
            if (!books.apply(msg, &book) || book == nullptr) {
                result.metrics.dropped_messages++;
                continue;
            }
            pnl_.mark(book->symbol(), book->mid());
            gateway_.on_book(*book);
            drain_reports(result);

            intents.clear();
            strategy.on_book(book->symbol(), *book, pnl_, intents);
            for (const auto& intent : intents) {
                const OrderId id = gateway_.submit(intent, *book);
                result.metrics.risk_us += gateway_.last_risk_us();
                if (id == 0) {
                    result.metrics.record_reject(gateway_.last_reject());
                } else {
                    result.metrics.orders++;
                }
            }
            drain_reports(result);
            result.equity_curve.push_back({msg.ts_ns, pnl_.total_pnl()});
        }
        drain_reports(result);
        result.total_pnl_paise = pnl_.total_pnl();
        result.max_drawdown_paise = pnl_.max_drawdown();
        finalize_stats(result);
        return result;
    }

    static bool write_outputs(const BacktestResult& result, const std::filesystem::path& dir) {
        std::error_code ec;
        std::filesystem::create_directories(dir, ec);
        return write_equity(result, dir / "equity_curve.csv") &&
               write_trades(result, dir / "trades.csv") &&
               write_summary(result, dir / "summary.json");
    }

private:
    struct OpenLot {
        Side side = Side::Buy;
        Quantity qty = 0;
        PriceTicks price = 0;
        int64_t ts_ns = 0;
    };

    // Designated initializers, not positional: BacktestCostModel gained an
    // instrument_class field, and positional aggregate init would silently bind
    // stt_bps to it. The config bps values are applied as explicit overrides so
    // existing config.yaml scenario pins keep working; stamp duty and GST are
    // never overridable because omitting them was the original defect. NOTE: an
    // override pins STT across ALL instrument classes -- for an F&O backtest,
    // either clear the override or set backtest_stt_bps to the F&O rate (5 bps
    // futures / 15 bps options premium since 2026-04-01).
    static BacktestCostModel cost_model_from_config(const ProdConfig& cfg) {
        BacktestCostModel model;
        model.brokerage_paise = cfg.brokerage_per_executed_order_paise;
        model.stt_bps_override = cfg.backtest_stt_bps;
        model.exchange_bps_override = cfg.backtest_exchange_bps;
        model.sebi_bps_override = cfg.backtest_sebi_bps;
        return model;
    }

    void drain_reports(BacktestResult& result) {
        ExecutionReport report;
        while (gateway_.poll_report(report)) {
            if (report.type == ExecutionReport::Type::Fill) {
                result.metrics.fills++;
                record_trade_fill(report.fill, result);
            } else if (report.type == ExecutionReport::Type::Cancelled) {
                result.metrics.cancels++;
            } else if (report.type == ExecutionReport::Type::Amended) {
                result.metrics.amends++;
            }
        }
    }

    void record_trade_fill(const Fill& fill, BacktestResult& result) {
        auto& lots = open_lots_[fill.symbol];
        Quantity remaining = fill.qty;
        while (remaining > 0 && !lots.empty() && lots.front().side != fill.side) {
            auto& lot = lots.front();
            const Quantity close_qty = std::min(remaining, lot.qty);
            const int64_t direction = lot.side == Side::Buy ? 1 : -1;
            const NotionalPaise pnl = (fill.price - lot.price) * close_qty * direction;
            result.trades.push_back({fill.symbol, lot.side, lot.ts_ns, fill.ts_ns, close_qty,
                                     lot.price, fill.price, pnl, fill.ts_ns - lot.ts_ns});
            lot.qty -= close_qty;
            remaining -= close_qty;
            if (lot.qty == 0) lots.erase(lots.begin());
        }
        if (remaining > 0) lots.push_back({fill.side, remaining, fill.price, fill.ts_ns});
    }

    static void finalize_stats(BacktestResult& result) {
        if (result.trades.empty()) {
            result.win_rate = 0.0;
        } else {
            const auto wins = std::count_if(result.trades.begin(), result.trades.end(),
                                           [](const BacktestTrade& t) { return t.pnl_paise > 0; });
            result.win_rate = static_cast<double>(wins) / static_cast<double>(result.trades.size());
        }
        if (result.equity_curve.size() > 2) {
            std::vector<double> returns;
            returns.reserve(result.equity_curve.size() - 1);
            for (size_t i = 1; i < result.equity_curve.size(); ++i) {
                returns.push_back(static_cast<double>(result.equity_curve[i].equity_paise -
                                                      result.equity_curve[i - 1].equity_paise));
            }
            const double mean = std::accumulate(returns.begin(), returns.end(), 0.0) / static_cast<double>(returns.size());
            double var = 0.0;
            for (double r : returns) var += (r - mean) * (r - mean);
            var /= static_cast<double>(returns.size());
            result.sharpe = var <= 0.0 ? 0.0 : mean / std::sqrt(var) * std::sqrt(static_cast<double>(returns.size()));
        }
    }

    static bool write_equity(const BacktestResult& result, const std::filesystem::path& path) {
        std::ofstream out(path);
        if (!out.is_open()) return false;
        out << "ts_ns,equity_paise\n";
        for (const auto& point : result.equity_curve) out << point.ts_ns << "," << point.equity_paise << "\n";
        return true;
    }

    static bool write_trades(const BacktestResult& result, const std::filesystem::path& path) {
        std::ofstream out(path);
        if (!out.is_open()) return false;
        out << "symbol,entry_side,entry_time_ns,exit_time_ns,qty,entry_price_paise,exit_price_paise,pnl_paise,hold_ns\n";
        for (const auto& t : result.trades) {
            out << t.symbol << "," << to_string(t.entry_side) << "," << t.entry_time_ns << "," << t.exit_time_ns
                << "," << t.qty << "," << t.entry_price << "," << t.exit_price << "," << t.pnl_paise
                << "," << t.hold_ns << "\n";
        }
        return true;
    }

    static bool write_summary(const BacktestResult& result, const std::filesystem::path& path) {
        nlohmann::json j;
        j["total_pnl_paise"] = result.total_pnl_paise;
        j["sharpe"] = result.sharpe;
        j["max_drawdown_paise"] = result.max_drawdown_paise;
        j["win_rate"] = result.win_rate;
        j["trades"] = result.trades.size();
        j["orders"] = result.metrics.orders;
        j["fills"] = result.metrics.fills;
        std::ofstream out(path);
        if (!out.is_open()) return false;
        out << j.dump(2) << "\n";
        return true;
    }

    ProdConfig cfg_;
    OrderManager oms_;
    PositionPnL pnl_;
    RiskGate risk_;
    BacktestExecutionGateway gateway_;
    std::unordered_map<std::string, std::vector<OpenLot>> open_lots_;
};

} // namespace hft::prod

#endif // EVENT_STREET_SIMULATION_BACKTESTER_BACKTEST_ENGINE_H
