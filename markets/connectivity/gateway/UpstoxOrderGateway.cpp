// ============================================================================
// File: connectivity/gateway/UpstoxOrderGateway.cpp
// Purpose: Upstox REST order gateway implementing the IExecutionGateway boundary.
// ============================================================================

#include "markets/connectivity/gateway/UpstoxOrderGateway.hpp"
#include "markets/connectivity/upstox/UpstoxAuth.hpp"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <iomanip>
#include <sstream>
#include <stdexcept>
#include <utility>

namespace hft::prod {
namespace {

std::string validity(TimeInForce tif) {
    return tif == TimeInForce::IOC ? "IOC" : "DAY";
}

std::string order_type(OrderType type) {
    return to_string(type);
}

std::string transaction_type(Side side) {
    return side == Side::Buy ? "BUY" : "SELL";
}

std::string sanitize_tag(std::string tag, OrderId id = 0) {
    if (tag.empty()) tag = "void_systems";
    if (id != 0) tag += "_" + std::to_string(id);
    if (tag.size() > 40) tag.resize(40);
    return tag;
}

NotionalPaise rupee_number_to_paise(const nlohmann::json& j, std::initializer_list<const char*> path) {
    const nlohmann::json* cur = &j;
    for (const char* key : path) {
        if (!cur->is_object() || !cur->contains(key)) return 0;
        cur = &(*cur)[key];
    }
    try {
        if (cur->is_number()) return rupees_to_paise(cur->get<double>());
        if (cur->is_string()) return rupees_to_paise(std::stod(cur->get<std::string>()));
    } catch (...) {
        return 0;
    }
    return 0;
}

OrderStatus status_from_upstox(std::string status) {
    std::transform(status.begin(), status.end(), status.begin(), [](unsigned char c) {
        return static_cast<char>(std::toupper(c));
    });
    if (status == "COMPLETE" || status == "COMPLETED" || status == "FILLED") return OrderStatus::Filled;
    if (status == "CANCELLED" || status == "CANCELED") return OrderStatus::Cancelled;
    if (status == "REJECTED") return OrderStatus::Rejected;
    if (status == "OPEN" || status == "TRIGGER_PENDING" || status == "VALIDATION_PENDING") return OrderStatus::Live;
    return OrderStatus::Live;
}

Quantity json_qty(const nlohmann::json& j, const char* key) {
    if (!j.contains(key)) return 0;
    try {
        if (j[key].is_number_integer()) return j[key].get<Quantity>();
        if (j[key].is_number()) return static_cast<Quantity>(std::llround(j[key].get<double>()));
        if (j[key].is_string()) return static_cast<Quantity>(std::stoll(j[key].get<std::string>()));
    } catch (...) {
        return 0;
    }
    return 0;
}

PriceTicks json_price(const nlohmann::json& j, const char* key) {
    if (!j.contains(key)) return 0;
    try {
        if (j[key].is_number()) return rupees_to_paise(j[key].get<double>());
        if (j[key].is_string()) return rupees_to_paise(std::stod(j[key].get<std::string>()));
    } catch (...) {
        return 0;
    }
    return 0;
}

std::string json_escape(const std::string& value) {
    std::string out;
    out.reserve(value.size() + 4);
    for (const char c : value) {
        switch (c) {
            case '\\': out += "\\\\"; break;
            case '"': out += "\\\""; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default: out.push_back(c); break;
        }
    }
    return out;
}

std::string paise_json_number(PriceTicks value) {
    if (value == 0) return "0";
    std::ostringstream out;
    out << std::fixed << std::setprecision(2) << paise_to_rupees(value);
    return out.str();
}

// MFT-152: the product sent to Upstox. The intent's when the engine set one
// (a "portfolio" execution profile stamps Delivery), otherwise the configured
// default -- so every intent that leaves product Unset, which is every intent
// today, is sent exactly as before.
std::string resolved_product(const OrderIntent& intent, const UpstoxOrderGatewayOptions& options) {
    switch (intent.product) {
        case Product::Intraday: return "I";
        case Product::Delivery: return "D";
        case Product::Unset: break;
    }
    return options.product;
}

UpstoxOrderPayloadTemplate make_place_template(const OrderIntent& intent,
                                               const UpstoxOrderGatewayOptions& options) {
    return UpstoxOrderPayloadTemplate(
        "{\"quantity\":",
        ",\"product\":\"" + json_escape(resolved_product(intent, options)) +
            "\",\"validity\":\"" + validity(intent.time_in_force) +
            "\",\"price\":",
        ",\"tag\":\"",
        "\",\"instrument_token\":\"" + json_escape(intent.symbol) +
            "\",\"order_type\":\"" + order_type(intent.type) +
            "\",\"transaction_type\":\"" + transaction_type(intent.side) +
            "\",\"disclosed_quantity\":0,\"trigger_price\":",
        ",\"is_amo\":" + std::string(options.is_amo ? "true" : "false") +
            ",\"slice\":" + std::string(options.slice ? "true" : "false") +
            ",\"market_protection\":" + std::to_string(options.market_protection) + "}");
}

std::string template_key(const OrderIntent& intent, const UpstoxOrderGatewayOptions& options) {
    return intent.symbol + "|" + to_string(intent.side) + "|" + to_string(intent.type) + "|" +
           validity(intent.time_in_force) + "|" + resolved_product(intent, options) + "|" +
           (options.is_amo ? "1" : "0") + "|" + (options.slice ? "1" : "0") + "|" +
           std::to_string(options.market_protection);
}

} // namespace

UpstoxOrderPayloadTemplate::UpstoxOrderPayloadTemplate(std::string prefix,
                                                       std::string after_qty,
                                                       std::string after_price,
                                                       std::string after_tag,
                                                       std::string suffix)
    : prefix_(std::move(prefix)),
      after_qty_(std::move(after_qty)),
      after_price_(std::move(after_price)),
      after_tag_(std::move(after_tag)),
      suffix_(std::move(suffix)) {}

std::string UpstoxOrderPayloadTemplate::render(Quantity qty,
                                               PriceTicks price,
                                               PriceTicks trigger_price,
                                               const std::string& tag) const {
    const std::string qty_text = std::to_string(qty);
    const std::string price_text = paise_json_number(price);
    const std::string trigger_text = paise_json_number(trigger_price);
    const std::string tag_text = json_escape(tag);
    std::string out;
    out.reserve(prefix_.size() + after_qty_.size() + after_price_.size() + after_tag_.size() + suffix_.size() +
                qty_text.size() + price_text.size() + trigger_text.size() + tag_text.size());
    out += prefix_;
    out += qty_text;
    out += after_qty_;
    out += price_text;
    out += after_price_;
    out += tag_text;
    out += after_tag_;
    out += trigger_text;
    out += suffix_;
    return out;
}

UpstoxOrderGateway::UpstoxOrderGateway(OrderManager& oms,
                                       PositionPnL& pnl,
                                       RiskGate& risk,
                                       const UpstoxInstrumentMaster* instruments,
                                       UpstoxOrderGatewayOptions options,
                                       AsyncJsonLogger* logger)
    : oms_(oms),
      pnl_(pnl),
      risk_(risk),
      instruments_(instruments),
      options_(std::move(options)),
      logger_(logger),
      order_http_(options_.sandbox ? "https://api-sandbox.upstox.com/v3" : options_.order_base_url,
                  options_.pre_resolve_dns, options_.dns_cache_timeout_sec, options_.egress_proxy_url),
      account_http_(options_.account_base_url, options_.pre_resolve_dns, options_.dns_cache_timeout_sec,
                    options_.egress_proxy_url),
      throttle_(options_.max_orders_per_second, options_.burst_orders) {}

OrderId UpstoxOrderGateway::submit(const OrderIntent& raw_intent, const L2OrderBook& book) {
    return submit_impl(raw_intent, book, false);
}

OrderId UpstoxOrderGateway::submit_impl(const OrderIntent& raw_intent, const L2OrderBook& book, bool allow_reduce_only) {
    last_reject_.store(RejectReason::None, std::memory_order_relaxed);
    last_soft_warning_.store(false, std::memory_order_relaxed);
    last_soft_reason_.store(RejectReason::None, std::memory_order_relaxed);
    if (!allow_reduce_only && !throttle_.try_acquire()) {
        last_reject_.store(RejectReason::OrderThrottle, std::memory_order_relaxed);
        return 0;
    }
    if (options_.access_token.empty()) {
        last_reject_.store(RejectReason::KillSwitch, std::memory_order_relaxed);
        return 0;
    }
    OrderIntent intent = raw_intent;
    if (instruments_) {
        if (!instruments_->validate_quantity(intent.symbol, intent.qty)) {
            last_reject_.store(RejectReason::BadQuantity, std::memory_order_relaxed);
            return 0;
        }
        if (intent.price > 0) intent.price = instruments_->round_price_to_tick(intent.symbol, intent.price);
        if (intent.trigger_price > 0) intent.trigger_price = instruments_->round_price_to_tick(intent.symbol, intent.trigger_price);
        if (intent.stop_loss_price > 0) intent.stop_loss_price = instruments_->round_price_to_tick(intent.symbol, intent.stop_loss_price);
    }

    const int64_t risk_start = now_ns();
    const auto decision = risk_.check(intent, book, oms_, pnl_);
    last_risk_us_.store(static_cast<uint64_t>((now_ns() - risk_start) / 1000), std::memory_order_relaxed);
    if (!decision.allowed()) {
        last_reject_.store(decision.reason, std::memory_order_relaxed);
        return 0;
    }
    if (decision.soft_warning) {
        last_soft_warning_.store(true, std::memory_order_relaxed);
        last_soft_reason_.store(decision.soft_reason, std::memory_order_relaxed);
    }
    if (!margin_check(intent, book)) return 0;

    const OrderId id = oms_.submit(intent);
    if (id == 0) {
        const RejectReason reason = (oms_.last_reject_reason() != RejectReason::None)
            ? oms_.last_reject_reason()
            : (oms_.is_exhausted() ? RejectReason::OrderSlotsExhausted : RejectReason::QueueOverflow);
        last_reject_.store(reason, std::memory_order_relaxed);
        if (logger_) {
            logger_->log_fast("orders", "WARN", "order_submit_failed",
                              std::string("\"reason\":\"") + to_string(reason) +
                              "\",\"symbol\":\"" + intent.symbol + "\"");
        }
        return 0;
    }

    // MFT-024: the broker-facing tag's numeric suffix now comes from the
    // persisted, never-repeats-across-restarts sequence rather than the
    // process-local `id` (which resets to 1 every restart -- exactly the
    // "no broker-side dedupe key is possible" gap this item closes).
    // Falls back to `id` only if the just-submitted order cannot be read
    // back at all, which should never happen immediately after a
    // successful submit() -- kept as a defensive fallback rather than an
    // assert, since a broker tag is not worth crashing the process over.
    const auto submitted = oms_.get(id);
    const uint64_t tag_sequence = submitted ? submitted->persisted_sequence : id;
    const std::string tag = sanitize_tag(intent.tag, tag_sequence);
    const std::string payload = render_place_order_payload(
        intent, is_market_type(intent.type) ? 0 : intent.price, tag);
    const auto response = order_http_.post_json(
        "/order/place", payload, options_.access_token, build_algo_name_header(options_.algo_name));
    if (!response.ok()) {
        // MFT-025: a network-level failure (including a real timeout --
        // ok() is false either way) says nothing about whether the broker
        // actually received the order. Check its own order book by tag
        // before declaring a reject -- see
        // docs/mft_readiness/core_edit_authorizations/mft-025.md.
        if (reconcile_ambiguous_placement(id, tag)) return id;
        // MFT-026: !response.ok() means the HTTP call itself failed
        // (network error, timeout, non-2xx) -- a transport failure, not
        // the kill switch. See docs/mft_readiness/core_edit_authorizations/mft-026.md.
        oms_.reject(id, RejectReason::TransportFailure);
        last_reject_.store(RejectReason::TransportFailure, std::memory_order_relaxed);
        if (logger_) logger_->log_fast("orders", "ERROR", "upstox_place_order_failed",
                                       std::string("\"http_status\":") + std::to_string(response.status));
        push_report({ExecutionReport::Type::Rejected, id, {}, RejectReason::TransportFailure, {}, now_ns()});
        return 0;
    }

    std::string broker_id;
    try {
        const auto json = nlohmann::json::parse(response.body);
        if (json.contains("data") && json["data"].contains("order_ids") &&
            json["data"]["order_ids"].is_array() && !json["data"]["order_ids"].empty()) {
            broker_id = json["data"]["order_ids"][0].get<std::string>();
        } else if (json.contains("data") && json["data"].contains("order_id")) {
            broker_id = json["data"]["order_id"].get<std::string>();
        }
    } catch (...) {
        broker_id.clear();
    }
    if (broker_id.empty()) {
        // MFT-025: an ok() response with an unparseable/empty body is the
        // same ambiguity as a network failure -- the broker may still
        // have placed it. Same reconciliation before rejecting.
        if (reconcile_ambiguous_placement(id, tag)) return id;
        // MFT-026: response.ok() here means the HTTP transport succeeded;
        // an empty/unparseable body is the broker's own response failing
        // to give us a usable order id, i.e. a broker rejection, not the
        // kill switch. See docs/mft_readiness/core_edit_authorizations/mft-026.md.
        oms_.reject(id, RejectReason::BrokerRejection);
        last_reject_.store(RejectReason::BrokerRejection, std::memory_order_relaxed);
        push_report({ExecutionReport::Type::Rejected, id, {}, RejectReason::BrokerRejection, {}, now_ns()});
        return 0;
    }

    {
        std::lock_guard<std::mutex> lock(map_mutex_);
        client_to_broker_[id] = broker_id;
        broker_to_client_[broker_id] = id;
        reported_fill_qty_[id] = 0;
    }
    risk_.record_submit();
    oms_.acknowledge(id, broker_id);
    push_report({ExecutionReport::Type::Accepted, id, broker_id, RejectReason::None, {}, now_ns()});
    return id;
}

bool UpstoxOrderGateway::cancel(OrderId id) {
    if (!risk_.can_cancel_orders()) {
        last_reject_.store(RejectReason::MarketClosed, std::memory_order_relaxed);
        return false;
    }
    const std::string broker_id = broker_id_for(id);
    if (broker_id.empty()) return false;
    const auto response = order_http_.del("/order/cancel?order_id=" + UpstoxHttpClient::url_encode(broker_id),
                                          options_.access_token);
    if (!response.ok()) {
        // MFT-034: Broker cancel call failed (network error, timeout, or 4xx/5xx).
        // Do not assume the order remains live locally -- query the broker's ground
        // truth to reconcile state.
        poll_order_status(id);
        return false;
    }
    const bool ok = oms_.cancel(id) && oms_.cancelled(id);
    if (ok) {
        push_report({ExecutionReport::Type::Cancelled, id, broker_id, RejectReason::None, {}, now_ns()});
        return true;
    }

    // MFT-034: State divergence detected: broker accepted the cancel (HTTP 200 OK),
    // but local oms_.cancel/cancelled failed (local-fail: order already in a terminal
    // or diverged local state). Reconcile directly from broker state rather than
    // assuming local state is correct.
    if (logger_) {
        logger_->log_fast("orders", "WARN", "upstox_cancel_state_divergence",
                          std::string("\"client_order_id\":") + std::to_string(id) +
                              ",\"broker_order_id\":\"" + json_escape(broker_id) + "\"");
    }
    poll_order_status(id);
    return false;
}

bool UpstoxOrderGateway::amend(OrderId id, Quantity qty, PriceTicks price) {
    const std::string broker_id = broker_id_for(id);
    auto rec = oms_.get(id);
    if (broker_id.empty() || !rec) return false;
    if (instruments_ && price > 0) price = instruments_->round_price_to_tick(rec->symbol, price);
    const auto payload = build_modify_order_payload(
        broker_id, qty, price, rec->trigger_price, rec->time_in_force, rec->type, options_.market_protection);
    const auto response = order_http_.put_json("/order/modify", payload.dump(), options_.access_token);
    if (!response.ok()) return false;
    const bool ok = oms_.amend(id, qty, price);
    if (ok) push_report({ExecutionReport::Type::Amended, id, broker_id, RejectReason::None, {}, now_ns()});
    return ok;
}

bool UpstoxOrderGateway::poll_report(ExecutionReport& out) {
    if (reports_.pop(out)) return true;
    poll_open_orders_once();
    return reports_.pop(out);
}

void UpstoxOrderGateway::cancel_all() {
    for (const auto& order : oms_.open_orders()) cancel(order.client_order_id);
}

std::vector<std::string> UpstoxOrderGateway::flatten_all(const FixedL2BookStore& books) {
    return flatten_positions(pnl_.open_positions(), books);
}

std::vector<std::string> UpstoxOrderGateway::flatten_intraday(const FixedL2BookStore& books) {
    return flatten_positions(pnl_.open_intraday_positions(), books);
}

bool UpstoxOrderGateway::flatten_symbol(const std::string& symbol, const FixedL2BookStore& books) {
    const Quantity qty = pnl_.net_qty(symbol);
    return qty == 0 || flatten_positions({{symbol, qty}}, books).empty();
}

std::vector<std::string> UpstoxOrderGateway::flatten_positions(
    const std::vector<std::pair<std::string, Quantity>>& positions, const FixedL2BookStore& books) {
    std::vector<std::string> skipped;  // MFT-156: reported to the caller, retried on the next book
    for (const auto& [symbol, qty] : positions) {
        if (qty == 0) continue;
        const L2OrderBook* book = books.find(symbol);
        if (!book || book->mid() <= 0) {
            skipped.push_back(symbol);
            continue;
        }
        OrderIntent flatten;
        flatten.symbol = symbol;
        flatten.side = qty > 0 ? Side::Sell : Side::Buy;
        flatten.type = OrderType::Market;
        flatten.qty = std::llabs(qty);
        flatten.price = book->mid();
        flatten.tag = "emergency_flatten";
        // MFT-152: a delivery holding is sold as "D"; sending it as the
        // configured "I" would open an intraday short beside it.
        flatten.product = pnl_.position_product(symbol);
        if (submit_impl(flatten, *book, true) == 0) skipped.push_back(symbol);
    }
    return skipped;
}

void UpstoxOrderGateway::update_config(const ProdConfig&) {
    // MFT-117: mirrors TradingSystem's constructor exactly (sandbox token
    // first when configured, else the regular access token, both via
    // UpstoxAuth::env_or_dotenv, which re-reads the environment/.env fresh
    // on every call -- no caching to work around). Only overwrites when a
    // fresh, non-empty value is found, so a transient lookup failure (or an
    // operator briefly clearing the variable) can never blank a working
    // token. See docs/mft_readiness/core_edit_authorizations/mft-117.md.
    std::string refreshed;
    if (options_.sandbox) {
        if (auto sandbox_token = UpstoxAuth::env_or_dotenv("UPSTOX_SANDBOX_ACCESS_TOKEN")) {
            refreshed = *sandbox_token;
        }
    }
    if (refreshed.empty()) {
        if (auto token = UpstoxAuth::env_or_dotenv("UPSTOX_ACCESS_TOKEN")) refreshed = *token;
    }
    if (!refreshed.empty()) options_.access_token = refreshed;
}

NotionalPaise UpstoxOrderGateway::fetch_available_margin_paise() {
    const auto response = account_http_.get("/v3/user/get-funds-and-margin",
                                            options_.access_token,
                                            {"Api-Version: 3.0"});
    if (!response.ok()) return 0;
    const auto json = nlohmann::json::parse(response.body);
    NotionalPaise total = rupee_number_to_paise(json, {"data", "available_to_trade", "total"});
    if (total <= 0) total = rupee_number_to_paise(json, {"data", "equity", "available_margin"});
    return total;
}

nlohmann::json UpstoxOrderGateway::sync_positions() {
    nlohmann::json out;
    return sync_positions_checked(out) ? out : nlohmann::json{};
}

bool UpstoxOrderGateway::sync_positions_checked(nlohmann::json& out) {
    const auto response = account_http_.get("/v2/portfolio/short-term-positions", options_.access_token);
    if (!response.ok()) return false;
    try {
        out = nlohmann::json::parse(response.body);
    } catch (...) {
        return false;
    }
    std::lock_guard<std::mutex> lock(map_mutex_);
    last_positions_ = out;
    return true;
}

bool UpstoxOrderGateway::sync_open_orders_checked(nlohmann::json& out) {
    const auto response = account_http_.get("/v2/order/retrieve-all", options_.access_token);
    if (!response.ok()) return false;
    try {
        out = nlohmann::json::parse(response.body);
    } catch (...) {
        return false;
    }
    return true;
}

bool UpstoxOrderGateway::poll_order_status(OrderId client_order_id) {
    const std::string broker_id = broker_id_for(client_order_id);
    if (broker_id.empty()) return false;
    const auto response = account_http_.get("/v2/order/details?order_id=" + UpstoxHttpClient::url_encode(broker_id),
                                            options_.access_token);
    if (!response.ok()) return false;
    const auto json = nlohmann::json::parse(response.body);
    if (!json.contains("data")) return false;
    return apply_order_details(client_order_id, json["data"]);
}

std::vector<std::string> UpstoxOrderGateway::build_algo_name_header(const std::string& algo_name) {
    // MFT-122: omitted entirely rather than sent empty -- Upstox has not
    // issued a registered name yet (MFT-094).
    if (algo_name.empty()) return {};
    return {"X-Algo-Name: " + algo_name};
}

nlohmann::json UpstoxOrderGateway::build_place_order_payload(const OrderIntent& intent,
                                                             const UpstoxOrderGatewayOptions& options,
                                                             PriceTicks rounded_price) {
    const PriceTicks trigger_price = is_stop_type(intent.type)
        ? (intent.trigger_price > 0 ? intent.trigger_price : intent.stop_loss_price)
        : 0;
    return {
        {"quantity", intent.qty},
        {"product", resolved_product(intent, options)},
        {"validity", validity(intent.time_in_force)},
        {"price", is_market_type(intent.type) ? 0.0 : paise_to_rupees(rounded_price)},
        {"tag", sanitize_tag(intent.tag)},
        {"instrument_token", intent.symbol},
        {"order_type", order_type(intent.type)},
        {"transaction_type", transaction_type(intent.side)},
        {"disclosed_quantity", 0},
        {"trigger_price", paise_to_rupees(trigger_price)},
        {"is_amo", options.is_amo},
        {"slice", options.slice},
        {"market_protection", options.market_protection}
    };
}

std::string UpstoxOrderGateway::build_place_order_payload_string(const OrderIntent& intent,
                                                                 const UpstoxOrderGatewayOptions& options,
                                                                 PriceTicks rounded_price,
                                                                 const std::string& tag) {
    const PriceTicks trigger_price = is_stop_type(intent.type)
        ? (intent.trigger_price > 0 ? intent.trigger_price : intent.stop_loss_price)
        : 0;
    const UpstoxOrderPayloadTemplate template_payload = make_place_template(intent, options);
    return template_payload.render(intent.qty, is_market_type(intent.type) ? 0 : rounded_price, trigger_price, tag);
}

std::string UpstoxOrderGateway::render_place_order_payload(const OrderIntent& intent,
                                                           PriceTicks rounded_price,
                                                           const std::string& tag) {
    const PriceTicks trigger_price = is_stop_type(intent.type)
        ? (intent.trigger_price > 0 ? intent.trigger_price : intent.stop_loss_price)
        : 0;
    std::lock_guard<std::mutex> lock(template_mutex_);
    const auto key = template_key(intent, options_);
    auto it = place_templates_.find(key);
    if (it == place_templates_.end()) {
        it = place_templates_.emplace(key, make_place_template(intent, options_)).first;
    }
    return it->second.render(intent.qty, is_market_type(intent.type) ? 0 : rounded_price, trigger_price, tag);
}

nlohmann::json UpstoxOrderGateway::build_modify_order_payload(const std::string& broker_order_id,
                                                              Quantity qty,
                                                              PriceTicks price,
                                                              PriceTicks trigger_price,
                                                              TimeInForce tif,
                                                              OrderType type,
                                                              int market_protection) {
    return {
        {"quantity", qty},
        {"validity", validity(tif)},
        {"price", is_market_type(type) ? 0.0 : paise_to_rupees(price)},
        {"order_id", broker_order_id},
        {"order_type", order_type(type)},
        {"disclosed_quantity", 0},
        {"trigger_price", is_stop_type(type) ? paise_to_rupees(trigger_price) : 0.0},
        {"market_protection", market_protection}
    };
}

bool UpstoxOrderGateway::margin_check(const OrderIntent& intent, const L2OrderBook& book) {
    const PriceTicks trigger = intent.trigger_price > 0 ? intent.trigger_price : intent.stop_loss_price;
    const PriceTicks ref = is_market_type(intent.type) ? (trigger > 0 ? trigger : book.mid()) : intent.price;
    const NotionalPaise required = static_cast<NotionalPaise>(
        static_cast<double>(safe_notional(ref, intent.qty)) * options_.required_margin_multiplier);
    const NotionalPaise available = fetch_available_margin_paise();
    if (available < options_.minimum_available_margin_paise || available < required) {
        last_reject_.store(RejectReason::GrossExposure, std::memory_order_relaxed);
        if (logger_) {
            logger_->log_fast("risk", "WARN", "upstox_margin_rejected",
                              std::string("\"available_paise\":") + std::to_string(available) +
                                  ",\"required_paise\":" + std::to_string(required));
        }
        return false;
    }
    return true;
}

std::string UpstoxOrderGateway::broker_id_for(OrderId id) const {
    std::lock_guard<std::mutex> lock(map_mutex_);
    auto it = client_to_broker_.find(id);
    return it == client_to_broker_.end() ? std::string{} : it->second;
}

void UpstoxOrderGateway::push_report(const ExecutionReport& report) {
    if (!reports_.push(report) && logger_) logger_->log_fast("system", "WARN", "upstox_report_queue_overflow");
}

void UpstoxOrderGateway::poll_open_orders_once() {
    const int64_t now = now_ns();
    if (now - last_poll_ns_ < 250'000'000LL) return;
    last_poll_ns_ = now;
    for (const auto& order : oms_.open_orders()) {
        (void)poll_order_status(order.client_order_id);
    }
}

std::vector<std::pair<Quantity, PriceTicks>> UpstoxOrderGateway::fetch_new_trades(
        OrderId client_order_id, const std::string& exchange_order_id) {
    std::vector<std::pair<Quantity, PriceTicks>> out;
    if (exchange_order_id.empty()) return out;
    const auto response = account_http_.get(
        "/v2/order/trades?order_id=" + UpstoxHttpClient::url_encode(exchange_order_id),
        options_.access_token);
    if (!response.ok()) return out;
    nlohmann::json json;
    try {
        json = nlohmann::json::parse(response.body);
    } catch (...) {
        return out;
    }
    if (!json.contains("data") || !json["data"].is_array()) return out;

    std::lock_guard<std::mutex> lock(map_mutex_);
    auto& seen = processed_trade_ids_[client_order_id];
    for (const auto& trade : json["data"]) {
        const std::string trade_id = trade.value("trade_id", "");
        if (trade_id.empty() || seen.count(trade_id)) continue;
        // Upstox's per-trade "average_price" is this individual trade's own
        // execution price, not a running average -- a different meaning
        // than the same field name on the order-details endpoint.
        const Quantity qty = json_qty(trade, "quantity");
        const PriceTicks price = json_price(trade, "average_price");
        if (qty <= 0 || price <= 0) continue;
        seen.insert(trade_id);
        out.emplace_back(qty, price);
    }
    return out;
}

bool UpstoxOrderGateway::apply_order_details(OrderId client_order_id, const nlohmann::json& data) {
    const std::string status = data.value("status", "");
    const OrderStatus mapped = status_from_upstox(status);
    const Quantity filled_qty = json_qty(data, "filled_quantity");
    const PriceTicks avg_price = json_price(data, "average_price");
    auto rec = oms_.get(client_order_id);
    if (!rec) return false;

    Quantity already = 0;
    {
        std::lock_guard<std::mutex> lock(map_mutex_);
        already = reported_fill_qty_[client_order_id];
    }
    if (filled_qty > already) {
        const Quantity delta = filled_qty - already;
        // MFT-031: price each newly-seen trade at its OWN execution price
        // rather than the order's blended running average, which mis-states
        // FIFO realized P&L the moment an order fills at more than one
        // price. See docs/mft_readiness/core_edit_authorizations/mft-031.md.
        const auto new_trades = fetch_new_trades(client_order_id, rec->exchange_order_id);
        Quantity accounted = 0;
        bool applied_any = false;
        for (const auto& [trade_qty, trade_price] : new_trades) {
            if (trade_qty <= 0 || trade_price <= 0) continue;
            auto fill = oms_.on_fill(client_order_id, trade_qty, trade_price);
            if (!fill) continue;
            pnl_.apply_fill(*fill);
            risk_.record_fill();
            push_report({ExecutionReport::Type::Fill, client_order_id, rec->exchange_order_id, RejectReason::None, *fill, now_ns()});
            accounted += trade_qty;
            applied_any = true;
        }
        // Fallback: the trades endpoint failed, lagged, or under-reported --
        // never let a reported fill go silently uncredited. Prices only the
        // unaccounted remainder, at the same blended average this path used
        // exclusively before this change.
        const Quantity remainder = delta - accounted;
        if (remainder > 0 && avg_price > 0) {
            auto fill = oms_.on_fill(client_order_id, remainder, avg_price);
            if (fill) {
                pnl_.apply_fill(*fill);
                risk_.record_fill();
                push_report({ExecutionReport::Type::Fill, client_order_id, rec->exchange_order_id, RejectReason::None, *fill, now_ns()});
                applied_any = true;
            }
        }
        if (applied_any) {
            sync_positions();
            std::lock_guard<std::mutex> lock(map_mutex_);
            reported_fill_qty_[client_order_id] = filled_qty;
        }
    }
    if (mapped == OrderStatus::Cancelled) {
        // MFT-034: Idempotent cancellation report. If the order was already cancelled
        // locally, do not push duplicate Cancelled execution reports.
        const bool was_already_cancelled = (rec->status == OrderStatus::Cancelled);
        if (oms_.cancel(client_order_id)) oms_.cancelled(client_order_id);
        if (!was_already_cancelled) {
            push_report({ExecutionReport::Type::Cancelled, client_order_id, rec->exchange_order_id, RejectReason::None, {}, now_ns()});
        }
    } else if (mapped == OrderStatus::Rejected) {
        // MFT-026: the broker's own status feed explicitly reported this
        // order as rejected -- a broker rejection, not the kill switch.
        // See docs/mft_readiness/core_edit_authorizations/mft-026.md.
        oms_.reject(client_order_id, RejectReason::BrokerRejection);
        push_report({ExecutionReport::Type::Rejected, client_order_id, rec->exchange_order_id, RejectReason::BrokerRejection, {}, now_ns()});
    }
    return true;
}

bool UpstoxOrderGateway::reconcile_ambiguous_placement(OrderId id, const std::string& expected_tag) {
    // Already reconciled -- idempotent. Covers this item's "duplicate
    // submit" test: two ambiguous-outcome checks (or one check racing the
    // periodic poll_open_orders_once()) for the same order must never
    // push a second Accepted report.
    if (!broker_id_for(id).empty()) return true;

    const auto response = account_http_.get("/v2/order/retrieve-all", options_.access_token);
    if (!response.ok()) return false;  // the reconciliation query itself is ambiguous too -- see this item's Scope note.

    nlohmann::json json;
    try {
        json = nlohmann::json::parse(response.body);
    } catch (...) {
        return false;
    }
    if (!json.contains("data") || !json["data"].is_array()) return false;

    for (const auto& row : json["data"]) {
        if (!row.is_object() || row.value("tag", std::string{}) != expected_tag) continue;
        const std::string broker_id = row.value("order_id", std::string{});
        if (broker_id.empty()) continue;

        {
            std::lock_guard<std::mutex> lock(map_mutex_);
            client_to_broker_[id] = broker_id;
            broker_to_client_[broker_id] = id;
            reported_fill_qty_[id] = 0;
        }
        risk_.record_submit();
        oms_.acknowledge(id, broker_id);
        push_report({ExecutionReport::Type::Accepted, id, broker_id, RejectReason::None, {}, now_ns()});
        apply_order_details(id, row);  // syncs whatever fills/status already accumulated by the time this ran
        if (logger_) {
            logger_->log_fast("orders", "WARN", "upstox_ambiguous_placement_reconciled",
                              std::string("\"tag\":\"") + json_escape(expected_tag) +
                                  "\",\"broker_order_id\":\"" + json_escape(broker_id) + "\"");
        }
        return true;
    }
    return false;  // genuinely absent from the broker's own order book -- the reject stands.
}

} // namespace hft::prod
