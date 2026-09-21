// ============================================================================
// File: connectivity/gateway/FastOrderGateway.cpp
// Purpose: Pre-serialized order payload template for REST order placement.
// ============================================================================

#include <array>
#include <cstdio>
#include <cstring>
#include <string>

namespace hft::prod {

class OrderTemplate {
public:
    void init(const std::string& instrument,
              const std::string& product,
              const std::string& order_type,
              const std::string& side) noexcept {
        instrument_ = instrument;
        product_ = product;
        order_type_ = order_type;
        side_ = side;
    }

    const char* build(double price, int qty) noexcept {
        const int written = std::snprintf(
            json_buffer_.data(), json_buffer_.size(),
            "{\"quantity\":%d,\"product\":\"%s\",\"validity\":\"DAY\",\"price\":%.2f,"
            "\"tag\":\"void-systems\",\"instrument_token\":\"%s\",\"order_type\":\"%s\","
            "\"transaction_type\":\"%s\",\"disclosed_quantity\":0,\"trigger_price\":0,\"is_amo\":false}",
            qty,
            product_.c_str(),
            price,
            instrument_.c_str(),
            order_type_.c_str(),
            side_.c_str());
        size_ = written > 0 ? static_cast<std::size_t>(std::min<int>(written, static_cast<int>(json_buffer_.size() - 1))) : 0;
        json_buffer_[json_buffer_.size() - 1] = '\0';
        return json_buffer_.data();
    }

    std::size_t size() const noexcept { return size_; }

private:
    std::array<char, 256> json_buffer_{};
    std::size_t size_ = 0;
    std::string instrument_;
    std::string product_ = "I";
    std::string order_type_ = "LIMIT";
    std::string side_ = "BUY";
};

} // namespace hft::prod
