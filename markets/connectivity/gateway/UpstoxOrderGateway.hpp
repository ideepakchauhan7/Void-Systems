// ============================================================================
// File: connectivity/gateway/UpstoxOrderGateway.hpp
// Purpose: Upstox REST order gateway implementing the IExecutionGateway boundary.
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_GATEWAY_UPSTOX_ORDER_GATEWAY_HPP
#define EVENT_STREET_CONNECTIVITY_GATEWAY_UPSTOX_ORDER_GATEWAY_HPP

#include "markets/connectivity/gateway/execution_gateway.h"
#include "markets/connectivity/upstox/UpstoxHttpClient.hpp"
#include "research/data/reference_data/UpstoxInstrumentMaster.hpp"

#include <nlohmann/json.hpp>

#include <atomic>
#include <mutex>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace hft::prod {

struct UpstoxOrderGatewayOptions {
    std::string access_token;
    std::string order_base_url = "https://api-hft.upstox.com/v3";
    std::string account_base_url = "https://api.upstox.com";
    bool sandbox = false;
    std::string product = "I";
    bool is_amo = false;
    bool slice = true;
    int market_protection = 0;
    double required_margin_multiplier = 1.10;
    NotionalPaise minimum_available_margin_paise = 0;
    bool pre_resolve_dns = true;
    long dns_cache_timeout_sec = 600;
    uint64_t max_orders_per_second = 15;
    uint64_t burst_orders = 10;
    // MFT-122: sent as the X-Algo-Name header on every order request when
    // non-empty. Left empty until Upstox issues a registered algo name
    // (MFT-094) -- an empty value omits the header entirely rather than
    // sending it blank.
    std::string algo_name;
    // MFT-122: optional egress proxy / static-IP mechanism, forwarded to
    // UpstoxHttpClient's curl setup. Empty means direct connection.
    std::string egress_proxy_url;
};

class UpstoxOrderPayloadTemplate {
public:
    UpstoxOrderPayloadTemplate() = default;
    UpstoxOrderPayloadTemplate(std::string prefix,
                               std::string after_qty,
                               std::string after_price,
                               std::string after_tag,
                               std::string suffix);

    std::string render(Quantity qty,
                       PriceTicks price,
                       PriceTicks trigger_price,
                       const std::string& tag) const;

private:
    std::string prefix_;
    std::string after_qty_;
    std::string after_price_;
    std::string after_tag_;
    std::string suffix_;
};

class UpstoxOrderGateway final : public IExecutionGateway {
public:
    UpstoxOrderGateway(OrderManager& oms,
                       PositionPnL& pnl,
                       RiskGate& risk,
                       const UpstoxInstrumentMaster* instruments,
                       UpstoxOrderGatewayOptions options,
                       AsyncJsonLogger* logger = nullptr);

    OrderId submit(const OrderIntent& intent, const L2OrderBook& book) override;
    bool cancel(OrderId id) override;
    bool amend(OrderId id, Quantity qty, PriceTicks price) override;
    bool poll_report(ExecutionReport& out) override;
    void cancel_all() override;
    std::vector<std::string> flatten_all(const FixedL2BookStore& books) override;
    std::vector<std::string> flatten_intraday(const FixedL2BookStore& books) override;  // MFT-152
    bool flatten_symbol(const std::string& symbol, const FixedL2BookStore& books) override;  // MFT-156
    // MFT-117: re-derives the access token exactly as the constructor's own
    // resolution does (sandbox-then-regular env/.env lookup) so a refreshed
    // credential reaches a running live engine on every reload_config() call
    // rather than only at process construction. Never blanks a working token
    // if a fresh value cannot be resolved. See
    // docs/mft_readiness/core_edit_authorizations/mft-117.md.
    void update_config(const ProdConfig& cfg) override;

    // Read accessor for the currently active access token, public matching
    // this class's own established precedent of exposing an internal value
    // directly for testing (build_place_order_payload, reconcile_ambiguous_placement).
    const std::string& access_token() const { return options_.access_token; }

    RejectReason last_reject() const override { return last_reject_.load(std::memory_order_relaxed); }
    bool last_soft_warning() const override { return last_soft_warning_.load(std::memory_order_relaxed); }
    RejectReason last_soft_reason() const override { return last_soft_reason_.load(std::memory_order_relaxed); }
    uint64_t last_risk_us() const override { return last_risk_us_.load(std::memory_order_relaxed); }

    NotionalPaise fetch_available_margin_paise();
    nlohmann::json sync_positions();
    bool sync_positions_checked(nlohmann::json& out);
    bool sync_open_orders_checked(nlohmann::json& out);
    bool poll_order_status(OrderId client_order_id);
    // MFT-025: called internally from submit_impl() when placement's own
    // response is ambiguous (network failure/timeout, or an ok() response
    // with an unparseable/empty body) -- queries the broker's own order
    // book for an order carrying `expected_tag` (the persisted,
    // never-reused tag MFT-024 made possible) before a reject is declared
    // locally. Public, matching this class's existing precedent of
    // exposing an internal mechanism directly for testing
    // (build_place_order_payload is the same kind of exposure) -- the
    // "duplicate submit" scenario this item's DoD asks for is exactly
    // "call this twice for the same order and confirm it's idempotent,"
    // which is only directly testable if this is callable on its own.
    // Returns true (order synced, not rejected) if found; false if
    // genuinely absent, in which case the caller's existing reject logic
    // still applies. See docs/mft_readiness/core_edit_authorizations/mft-025.md.
    bool reconcile_ambiguous_placement(OrderId id, const std::string& expected_tag);

    // MFT-122: pure decision extracted from submit_impl() so the
    // present-when-configured/absent-when-not contract is directly
    // testable without a real HTTP round trip -- UpstoxHttpClient itself
    // has no injectable transport (see the MFT-025 tests' own comment on
    // this), so this is the seam that actually is testable.
    static std::vector<std::string> build_algo_name_header(const std::string& algo_name);

    static nlohmann::json build_place_order_payload(const OrderIntent& intent,
                                                    const UpstoxOrderGatewayOptions& options,
                                                    PriceTicks rounded_price);
    static std::string build_place_order_payload_string(const OrderIntent& intent,
                                                        const UpstoxOrderGatewayOptions& options,
                                                        PriceTicks rounded_price,
                                                        const std::string& tag);
    static nlohmann::json build_modify_order_payload(const std::string& broker_order_id,
                                                     Quantity qty,
                                                     PriceTicks price,
                                                     PriceTicks trigger_price,
                                                     TimeInForce tif,
                                                     OrderType type,
                                                     int market_protection);

private:
    OrderId submit_impl(const OrderIntent& raw_intent, const L2OrderBook& book, bool allow_reduce_only);
    std::vector<std::string> flatten_positions(const std::vector<std::pair<std::string, Quantity>>& positions,
                                               const FixedL2BookStore& books);  // MFT-152, MFT-156
    bool margin_check(const OrderIntent& intent, const L2OrderBook& book);
    std::string render_place_order_payload(const OrderIntent& intent,
                                           PriceTicks rounded_price,
                                           const std::string& tag);
    std::string broker_id_for(OrderId id) const;
    void push_report(const ExecutionReport& report);
    void poll_open_orders_once();
    bool apply_order_details(OrderId client_order_id, const nlohmann::json& data);
    // MFT-031: GET /v2/order/trades?order_id=<exchange_order_id> -- each
    // element of the response's "data" array is one individual trade at its
    // own execution price (a different meaning of "average_price" than the
    // order-details endpoint's running average). Returns only trades whose
    // trade_id has not already been applied for this client_order_id,
    // marking them applied as a side effect. Empty on any request/parse
    // failure -- the caller's existing blended-average path is the fallback.
    // See docs/mft_readiness/core_edit_authorizations/mft-031.md.
    std::vector<std::pair<Quantity, PriceTicks>> fetch_new_trades(
        OrderId client_order_id, const std::string& exchange_order_id);

    OrderManager& oms_;
    PositionPnL& pnl_;
    RiskGate& risk_;
    const UpstoxInstrumentMaster* instruments_;
    UpstoxOrderGatewayOptions options_;
    AsyncJsonLogger* logger_;
    UpstoxHttpClient order_http_;
    UpstoxHttpClient account_http_;
    OrderThrottleLimiter throttle_;
    SpscQueue<ExecutionReport, 1024> reports_;

    mutable std::mutex map_mutex_;
    std::unordered_map<OrderId, std::string> client_to_broker_;
    std::unordered_map<std::string, OrderId> broker_to_client_;
    std::unordered_map<OrderId, Quantity> reported_fill_qty_;
    // MFT-031: trade_ids already applied via fetch_new_trades(), so a
    // re-poll of /v2/order/trades never re-credits the same trade twice.
    std::unordered_map<OrderId, std::unordered_set<std::string>> processed_trade_ids_;
    nlohmann::json last_positions_;
    int64_t last_poll_ns_ = 0;
    std::mutex template_mutex_;
    std::unordered_map<std::string, UpstoxOrderPayloadTemplate> place_templates_;

    std::atomic<RejectReason> last_reject_{RejectReason::None};
    std::atomic<bool> last_soft_warning_{false};
    std::atomic<RejectReason> last_soft_reason_{RejectReason::None};
    std::atomic<uint64_t> last_risk_us_{0};
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_GATEWAY_UPSTOX_ORDER_GATEWAY_HPP
