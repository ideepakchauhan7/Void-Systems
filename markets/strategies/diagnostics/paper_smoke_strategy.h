// ============================================================================
// File: strategies/diagnostics/paper_smoke_strategy.h
// Purpose: Exercise the order path end to end in PAPER MODE ONLY.
//
// THIS IS NOT AN ALPHA. It makes no claim to profitability and must never be
// treated as a candidate. It exists because the desk has run thirteen research
// studies and placed zero orders, so the path
//
//     strategy -> OrderIntent -> IExecutionGateway -> RiskGate -> OMS -> fill
//
// has never been exercised by anything that emits an intent. The engine's
// requote/amend reconciliation and quote-cooldown pacing
// (trading_system.h::reconcile_existing_intent / intent_recently_touched) are
// live, load-bearing code with no test coverage since the OBI strategy was
// deleted -- and with `max_orders_per_second: 10` and `quote_cooldown_ms:
// 30000`, those two are what decide whether a real strategy can act at all.
//
// WHY IT QUOTES A PASSIVE LIMIT RATHER THAN CROSSING
//
// `reconcile_existing_intent` returns early unless the intent is a LIMIT type
// with a NON-EMPTY tag, so a market order would exercise none of the code this
// exists to cover. Quoting a limit well behind the touch also means the order
// rests rather than filling instantly, which is what lets the amend path run.
//
// THREE SAFETY PROPERTIES, IN ORDER OF IMPORTANCE
//
//   1. It refuses to emit anything unless `paper_trade` is set. The check is on
//      every call, not just at construction, because config is hot-reloadable
//      and a reload could flip the mode underneath a running strategy.
//   2. It quotes ONE symbol -- the first it is shown -- and never more, so it
//      cannot fan out across a universe.
//   3. It never sends more than 2 x `kMaxIntents` intents in a session (quotes,
//      then paced crosses), and never holds more than one share. A pacing
//      bug in the engine would otherwise be able to spend the whole order
//      budget, and the point of this class is to test that budget, not to
//      exhaust it.
//
// It is registered in the factory under "paper_smoke" and is deliberately
// absent from `is_supported_strategy` in any non-paper build.
// ============================================================================

#ifndef EVENT_STREET_STRATEGIES_DIAGNOSTICS_PAPER_SMOKE_STRATEGY_H
#define EVENT_STREET_STRATEGIES_DIAGNOSTICS_PAPER_SMOKE_STRATEGY_H

#include "markets/strategies/base/strategy.h"

#include <algorithm>
#include <string>
#include <vector>

namespace hft::prod {

class PaperSmokeStrategy final : public IStrategy {
public:
    // How far behind the touch to rest. Wide enough that the quote does not
    // fill on arrival -- an instant fill would skip the amend path entirely,
    // which is the main thing being tested.
    static constexpr int64_t kQuoteBackoffTicks = 5;
    // A session's worth of intents. Small on purpose: this is a smoke test, and
    // the order budget it is testing is 10/sec against a broker cap.
    static constexpr int kMaxIntents = 50;
    // One tag for everything, so the engine only ever holds ONE paper_smoke order:
    // `reconcile_existing_intent` reprices the resting quote rather than opening
    // a second order beside it -- including for the cross below.
    static constexpr const char* kQuoteTag = "paper_smoke";

    explicit PaperSmokeStrategy(ProdConfig cfg) : cfg_(std::move(cfg)) {}

    void update_config(ProdConfig cfg) override { cfg_ = std::move(cfg); }

    void on_session_phase(IndiaMarketPhase phase) override {
        // Forget the quote when the session turns over, so a stale price from
        // the previous phase is never amended into a new one.
        if (phase != IndiaMarketPhase::Normal) last_quote_ = 0;
    }

    void on_book(const std::string& symbol, const L2OrderBook& book,
                 const PositionPnL& pnl, std::vector<OrderIntent>& out_intents) override {
        // (1) Paper only. Re-checked every call because config is hot-reloadable.
        if (!cfg_.paper_trade) return;

        // (2) One symbol, whichever arrives first.
        if (symbol_.empty()) symbol_ = symbol;
        if (symbol != symbol_) return;

        const PriceTicks bid = book.best_bid().price;
        if (bid <= 0) return;

        // Once the quoting budget is spent, reprice the resting quote THROUGH the
        // ask so the FILL path is exercised too; paper fills it on the next book
        // (`reevaluate_open_orders`, MFT-027).
        //
        // MFT-101 (2026-09-24): this used to be a SECOND order under its own tag,
        // on the belief that a resting paper order could never fill. It can, so
        // the cross filled and then the market fell through the still-resting
        // quote and filled that too: long 2 from a strategy meant to hold 1. Using
        // the quote's own tag makes the cross an amend of the one order.
        if (intents_sent_ >= kMaxIntents) {
            if (pnl.net_qty(symbol) != 0 || cross_intents_ >= kMaxIntents) return;
            const PriceTicks ask = book.best_ask().price;
            if (ask <= 0 || ask <= bid) return;
            // Strictly THROUGH the ask, not at it: `crosses_limit` under
            // `paper_limit_fill_requires_price_through` needs limit > ask for a
            // buy, so an order priced at the touch rests instead of filling.
            // One spread through is unambiguous.
            const PriceTicks through = ask + (ask - bid);
            // The engine drops a reprice inside `quote_cooldown_ms`, so retry at
            // that pace -- even at an unchanged price, since the last attempt may
            // have been dropped -- and not on every tick, so the bounded retries
            // are not spent while each one is still being dropped.
            const int64_t now = now_ns();
            const int64_t cooldown_ns = static_cast<int64_t>(cfg_.quote_cooldown_ms) * 1'000'000LL;
            if (last_cross_ns_ > 0 && now - last_cross_ns_ < cooldown_ns) return;
            out_intents.emplace_back(symbol, Side::Buy, OrderType::Limit, /*qty=*/1, through, /*tag=*/kQuoteTag);
            last_quote_ = through;
            last_cross_ns_ = now;
            ++cross_intents_;
            return;
        }

        // Rest well behind the bid so the quote does not fill on arrival.
        const PriceTicks quote = bid - kQuoteBackoffTicks;
        if (quote <= 0) return;

        // Only re-quote when the price actually moved. Without this the engine
        // would see an identical intent every tick, `reconcile_existing_intent`
        // would no-op on the price match, and the amend path would never run.
        if (quote == last_quote_) return;

        // Never add to an existing position: this is a path test, not a
        // position-taking strategy. `net_qty` is the only feedback IStrategy
        // gets -- there is no fill callback.
        if (pnl.net_qty(symbol) != 0) return;

        OrderIntent intent(symbol, Side::Buy, OrderType::Limit,
                           /*qty=*/1, quote, /*tag=*/kQuoteTag);
        out_intents.push_back(std::move(intent));
        last_quote_ = quote;
        ++intents_sent_;
    }

    int intents_sent() const noexcept { return intents_sent_; }

private:
    ProdConfig cfg_;
    std::string symbol_;
    PriceTicks last_quote_ = 0;
    int intents_sent_ = 0;
    int cross_intents_ = 0;
    int64_t last_cross_ns_ = 0;
};

} // namespace hft::prod

#endif // EVENT_STREET_STRATEGIES_DIAGNOSTICS_PAPER_SMOKE_STRATEGY_H
