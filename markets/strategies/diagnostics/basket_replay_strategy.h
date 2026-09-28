// ============================================================================
// File: strategies/diagnostics/basket_replay_strategy.h
// Purpose: Replay a frozen rebalance basket through the real order path, in
// PAPER MODE ONLY (MFT-143; route approved in MFT-141, basket and criteria in
// MFT-142).
//
// THIS IS NOT AN ALPHA. It has no signal: every order comes from a basket file
// built from the frozen forward-holdout ledger. It exists so the five MFT-102
// sessions can validate the held-book path (ADR 0002): enter a delivery basket,
// carry it across restarts, freeze it on a kill, liquidate it on command.
//
// Per symbol, at most ONE intent per process, on that symbol's first valid book:
//   * basket leg, flat          -> buy floor(target_inr / best ask) at market
//   * basket leg, held          -> buy the leg's `top_up_qty` if the session basket
//                                  gives one, else nothing (hold)
//   * delivery position not in the basket -> sell it in full (exit)
// Held legs emitting nothing is what makes a restart idempotent. `top_up_qty` is
// the unfilled rest of the leg's first order, computed from the campaign journal
// by `basket_replay.py prepare` (2026-09-28: a pause and restart cut six entry
// orders mid-fill, RICOAUTO at 57 of 345 shares, and nothing ever bought the
// rest). It is the order's own remainder, never a re-weight at today's price, and
// the next prepare recomputes it from the fills, so a restart still cannot
// double-buy. A continuing
// name is NOT trimmed back to weight at a rebalance (declared deviation from the
// backtest, which trims; it matters only if a new decision lands mid-campaign).
//
// The product is not chosen here: the engine stamps Delivery from the
// `execution_profiles` entry the replay config gives this name.
// ============================================================================

#ifndef EVENT_STREET_STRATEGIES_DIAGNOSTICS_BASKET_REPLAY_STRATEGY_H
#define EVENT_STREET_STRATEGIES_DIAGNOSTICS_BASKET_REPLAY_STRATEGY_H

#include "markets/strategies/base/strategy.h"

#include <nlohmann/json.hpp>

#include <cmath>
#include <fstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace hft::prod {

class BasketReplayStrategy final : public IStrategy {
public:
    static constexpr const char* kTag = "basket_replay";
    static constexpr const char* kSchema = "mft-143-basket-replay-v1";

    explicit BasketReplayStrategy(ProdConfig cfg) : cfg_(std::move(cfg)) { load(cfg_.basket_replay_path); }

    void update_config(ProdConfig cfg) override { cfg_ = std::move(cfg); }

    void on_book(const std::string& symbol, const L2OrderBook& book,
                 const PositionPnL& pnl, std::vector<OrderIntent>& out_intents) override {
        if (!cfg_.paper_trade || !loaded_) return;  // re-checked: config is hot-reloadable
        if (acted_.count(symbol)) return;
        const Quantity held = pnl.net_qty(symbol);
        const PriceTicks ask = book.best_ask().price;
        const PriceTicks bid = book.best_bid().price;
        if (ask <= 0 || bid <= 0) return;  // wait for a valid book; do not mark acted

        const auto leg = legs_.find(symbol);
        if (leg == legs_.end()) {
            if (held > 0 && pnl.position_product(symbol) == Product::Delivery) {
                out_intents.emplace_back(symbol, Side::Sell, OrderType::Market, held, bid, kTag);
            }
            acted_.insert(symbol);
            return;
        }
        acted_.insert(symbol);
        if (held != 0) {
            if (held > 0 && leg->second.top_up_qty > 0 && pnl.position_product(symbol) == Product::Delivery) {
                out_intents.emplace_back(symbol, Side::Buy, OrderType::Market, leg->second.top_up_qty, ask, kTag);
            }
            return;  // hold
        }
        const auto qty = static_cast<Quantity>(std::floor(leg->second.target_inr * 100.0 / static_cast<double>(ask)));
        if (qty <= 0) {
            ++unaffordable_;
            return;
        }
        out_intents.emplace_back(symbol, Side::Buy, OrderType::Market, qty, ask, kTag);
    }

    bool loaded() const noexcept { return loaded_; }
    size_t legs() const noexcept { return legs_.size(); }
    size_t refused_out_of_scope() const noexcept { return refused_out_of_scope_; }
    size_t unaffordable() const noexcept { return unaffordable_; }

private:
    void load(const std::filesystem::path& path) {
        if (path.empty()) return;
        try {
            std::ifstream in(path);
            const auto j = nlohmann::json::parse(in);
            if (j.value("schema", std::string{}) != kSchema) return;
            std::unordered_set<std::string> scope;
            for (const auto& key : j.at("scope_keys")) scope.insert(key.get<std::string>());
            for (const auto& leg : j.at("legs")) {
                const auto key = leg.at("instrument_key").get<std::string>();
                const double target_inr = leg.at("target_inr").get<double>();
                if (!scope.count(key)) {
                    ++refused_out_of_scope_;  // refused and counted, never sized to zero
                    continue;
                }
                if (target_inr > 0.0) legs_[key] = {target_inr, leg.value("top_up_qty", Quantity{0})};
            }
            loaded_ = !legs_.empty();
        } catch (const std::exception&) {
            legs_.clear();
            loaded_ = false;
        }
    }

    struct Leg {
        double target_inr = 0.0;
        Quantity top_up_qty = 0;  // the first order's unfilled rest; 0 = hold as is
    };

    ProdConfig cfg_;
    bool loaded_ = false;
    std::unordered_map<std::string, Leg> legs_;  // instrument key -> leg
    std::unordered_set<std::string> acted_;
    size_t refused_out_of_scope_ = 0;
    size_t unaffordable_ = 0;
};

} // namespace hft::prod

#endif // EVENT_STREET_STRATEGIES_DIAGNOSTICS_BASKET_REPLAY_STRATEGY_H
