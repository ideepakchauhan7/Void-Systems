// ============================================================================
// File: connectivity/upstox/UpstoxAuth.hpp
// Purpose: OAuth2 auth-code flow and encrypted Upstox token vault.
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_UPSTOX_AUTH_HPP
#define EVENT_STREET_CONNECTIVITY_UPSTOX_AUTH_HPP

#include "markets/connectivity/upstox/UpstoxHttpClient.hpp"

#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>

namespace hft::prod {

struct UpstoxCredentials {
    std::string api_key;
    std::string api_secret;
    std::string redirect_uri;
    bool valid() const { return !api_key.empty() && !api_secret.empty() && !redirect_uri.empty(); }
};

struct UpstoxToken {
    std::string access_token;
    std::string refresh_token;
    std::string extended_token;
    int64_t issued_at_ms = 0;
    int64_t expires_at_ms = 0;

    bool valid(int64_t now_ms, int64_t min_valid_ms) const {
        return !access_token.empty() && expires_at_ms > now_ms + min_valid_ms;
    }
};

class UpstoxAuth {
public:
    explicit UpstoxAuth(UpstoxCredentials credentials,
                        std::filesystem::path token_file = "runtime/upstox_token.enc",
                        std::string token_url = "https://api.upstox.com/v2/login/authorization/token",
                        std::string authorization_url = "https://api.upstox.com/v2/login/authorization/dialog");

    static UpstoxCredentials credentials_from_environment(const std::filesystem::path& dotenv_path = ".env");
    static std::optional<std::string> env_or_dotenv(const std::string& key,
                                                    const std::filesystem::path& dotenv_path = ".env");
    static int64_t wall_clock_ms();
    static int64_t next_upstox_expiry_ms(int64_t now_ms = wall_clock_ms());
    static std::string extract_bounded_error_detail(const std::string& body, size_t max_fallback_chars = 120);

    std::string authorization_url(const std::string& state = "void-systems") const;
    UpstoxToken exchange_auth_code(const std::string& code);
    std::optional<UpstoxToken> load_token() const;
    bool store_token(const UpstoxToken& token) const;
    bool ensure_valid_token(UpstoxToken& out, std::string& error);
    bool token_valid_for(const UpstoxToken& token, int64_t min_valid_ms) const;

    const UpstoxCredentials& credentials() const { return credentials_; }
    const std::filesystem::path& token_file() const { return token_file_; }

private:
    std::optional<UpstoxToken> refresh_access_token(const UpstoxToken& token, std::string& error);
    std::string encrypt_token_json(const std::string& plaintext) const;
    std::string decrypt_token_json(const std::string& envelope) const;

    UpstoxCredentials credentials_;
    std::filesystem::path token_file_;
    std::string token_url_;
    std::string auth_dialog_url_;
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_UPSTOX_AUTH_HPP
