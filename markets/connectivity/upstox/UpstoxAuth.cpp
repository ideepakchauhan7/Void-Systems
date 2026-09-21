// ============================================================================
// File: connectivity/upstox/UpstoxAuth.cpp
// Purpose: OAuth2 auth-code flow and encrypted Upstox token vault.
// ============================================================================

#include "markets/connectivity/upstox/UpstoxAuth.hpp"

#include <nlohmann/json.hpp>
#include <openssl/evp.h>
#include <openssl/rand.h>

#include <array>
#include <chrono>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <system_error>
#include <vector>

#ifdef __linux__
#include <sys/stat.h>
#endif

namespace hft::prod {
namespace {

constexpr int kIstOffsetSeconds = 5 * 3600 + 30 * 60;
constexpr int kUpstoxExpiryIstSeconds = 3 * 3600 + 30 * 60;
constexpr int kPbkdfIterations = 200000;

std::string read_text_file(const std::filesystem::path& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in.is_open()) return {};
    std::ostringstream ss;
    ss << in.rdbuf();
    return ss.str();
}

bool write_private_file(const std::filesystem::path& path, const std::string& body) {
    std::error_code ec;
    std::filesystem::create_directories(path.parent_path(), ec);
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    if (!out.is_open()) return false;
    out << body;
    out.close();
#ifdef __linux__
    chmod(path.c_str(), S_IRUSR | S_IWUSR);
#endif
    return true;
}

std::string trim(std::string value) {
    while (!value.empty() && (value.back() == '\r' || value.back() == '\n' || value.back() == ' ' || value.back() == '\t')) {
        value.pop_back();
    }
    size_t start = 0;
    while (start < value.size() && (value[start] == ' ' || value[start] == '\t')) ++start;
    if (start > 0) value.erase(0, start);
    if (value.size() >= 2 && ((value.front() == '"' && value.back() == '"') ||
                              (value.front() == '\'' && value.back() == '\''))) {
        value = value.substr(1, value.size() - 2);
    }
    return value;
}

std::string base64_encode(const std::vector<unsigned char>& bytes) {
    if (bytes.empty()) return {};
    std::string out(4 * ((bytes.size() + 2) / 3), '\0');
    const int n = EVP_EncodeBlock(reinterpret_cast<unsigned char*>(out.data()),
                                  bytes.data(),
                                  static_cast<int>(bytes.size()));
    out.resize(static_cast<size_t>(n));
    return out;
}

std::vector<unsigned char> base64_decode(const std::string& value) {
    if (value.empty()) return {};
    std::vector<unsigned char> out(3 * value.size() / 4 + 3);
    const int n = EVP_DecodeBlock(out.data(),
                                  reinterpret_cast<const unsigned char*>(value.data()),
                                  static_cast<int>(value.size()));
    if (n < 0) throw std::runtime_error("invalid base64 token vault");
    size_t len = static_cast<size_t>(n);
    size_t padding = 0;
    if (!value.empty() && value.back() == '=') ++padding;
    if (value.size() > 1 && value[value.size() - 2] == '=') ++padding;
    len = len >= padding ? len - padding : 0;
    out.resize(len);
    return out;
}

void random_bytes(std::vector<unsigned char>& bytes) {
    if (RAND_bytes(bytes.data(), static_cast<int>(bytes.size())) != 1) {
        throw std::runtime_error("RAND_bytes failed");
    }
}

std::array<unsigned char, 32> derive_key(const std::string& secret,
                                         const std::vector<unsigned char>& salt) {
    std::array<unsigned char, 32> key{};
    if (PKCS5_PBKDF2_HMAC(secret.c_str(),
                          static_cast<int>(secret.size()),
                          salt.data(),
                          static_cast<int>(salt.size()),
                          kPbkdfIterations,
                          EVP_sha256(),
                          static_cast<int>(key.size()),
                          key.data()) != 1) {
        throw std::runtime_error("PBKDF2 failed");
    }
    return key;
}

UpstoxToken token_from_json(const nlohmann::json& j) {
    UpstoxToken token;
    token.access_token = j.value("access_token", "");
    token.refresh_token = j.value("refresh_token", "");
    token.extended_token = j.value("extended_token", "");
    token.issued_at_ms = j.value("issued_at_ms", UpstoxAuth::wall_clock_ms());
    if (j.contains("expires_at")) {
        if (j["expires_at"].is_string()) token.expires_at_ms = std::stoll(j["expires_at"].get<std::string>());
        if (j["expires_at"].is_number_integer()) token.expires_at_ms = j["expires_at"].get<int64_t>();
    }
    token.expires_at_ms = j.value("expires_at_ms", token.expires_at_ms);
    if (token.expires_at_ms <= 0) token.expires_at_ms = UpstoxAuth::next_upstox_expiry_ms();
    return token;
}

nlohmann::json token_to_json(const UpstoxToken& token) {
    return {
        {"access_token", token.access_token},
        {"refresh_token", token.refresh_token},
        {"extended_token", token.extended_token},
        {"issued_at_ms", token.issued_at_ms},
        {"expires_at_ms", token.expires_at_ms}
    };
}

} // namespace

UpstoxAuth::UpstoxAuth(UpstoxCredentials credentials,
                       std::filesystem::path token_file,
                       std::string token_url,
                       std::string authorization_url)
    : credentials_(std::move(credentials)),
      token_file_(std::move(token_file)),
      token_url_(std::move(token_url)),
      auth_dialog_url_(std::move(authorization_url)) {}

UpstoxCredentials UpstoxAuth::credentials_from_environment(const std::filesystem::path& dotenv_path) {
    UpstoxCredentials credentials;
    if (auto v = env_or_dotenv("UPSTOX_API_KEY", dotenv_path)) credentials.api_key = *v;
    if (auto v = env_or_dotenv("UPSTOX_SECRET_KEY", dotenv_path)) credentials.api_secret = *v;
    if (auto v = env_or_dotenv("UPSTOX_REDIRECT_URI", dotenv_path)) credentials.redirect_uri = *v;
    return credentials;
}

std::optional<std::string> UpstoxAuth::env_or_dotenv(const std::string& key,
                                                     const std::filesystem::path& dotenv_path) {
    if (const char* env = std::getenv(key.c_str()); env != nullptr && std::string_view(env).size() > 0) {
        return std::string(env);
    }
    std::ifstream in(dotenv_path);
    if (!in.is_open()) return std::nullopt;
    std::string line;
    while (std::getline(in, line)) {
        line = trim(line);
        if (line.empty() || line.front() == '#') continue;
        const auto eq = line.find('=');
        if (eq == std::string::npos) continue;
        if (trim(line.substr(0, eq)) == key) return trim(line.substr(eq + 1));
    }
    return std::nullopt;
}

int64_t UpstoxAuth::wall_clock_ms() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
}

int64_t UpstoxAuth::next_upstox_expiry_ms(int64_t now_ms) {
    const int64_t now_s = now_ms / 1000;
    const int64_t ist_s = now_s + kIstOffsetSeconds;
    const int64_t day_start_ist = (ist_s / 86400) * 86400;
    int64_t expiry_ist = day_start_ist + kUpstoxExpiryIstSeconds;
    if (ist_s >= expiry_ist) expiry_ist += 86400;
    return (expiry_ist - kIstOffsetSeconds) * 1000;
}

std::string UpstoxAuth::extract_bounded_error_detail(const std::string& body, size_t max_fallback_chars) {
    if (body.empty()) {
        return "";
    }
    try {
        const auto json = nlohmann::json::parse(body, nullptr, false);
        if (!json.is_discarded() && json.is_object()) {
            // Pattern 1: {"status": "error", "errors": [{"errorCode": "...", "message": "..."}]}
            // matching the pattern in data/research/expired_instruments.py
            if (json.contains("errors") && json["errors"].is_array() && !json["errors"].empty()) {
                const auto& first_err = json["errors"][0];
                if (first_err.is_object()) {
                    std::string msg;
                    if (first_err.contains("errorCode") && first_err["errorCode"].is_string()) {
                        msg = first_err["errorCode"].get<std::string>();
                    }
                    if (first_err.contains("message") && first_err["message"].is_string()) {
                        const std::string text = first_err["message"].get<std::string>();
                        if (!text.empty()) {
                            msg = msg.empty() ? text : (msg + ": " + text);
                        }
                    }
                    if (!msg.empty()) {
                        if (msg.size() > max_fallback_chars) {
                            return msg.substr(0, max_fallback_chars) + "...";
                        }
                        return msg;
                    }
                }
            }
            // Pattern 2: OAuth standard error {"error": "...", "error_description": "..."}
            if (json.contains("error") || json.contains("error_description")) {
                std::string msg;
                if (json.contains("error") && json["error"].is_string()) {
                    msg = json["error"].get<std::string>();
                }
                if (json.contains("error_description") && json["error_description"].is_string()) {
                    const std::string desc = json["error_description"].get<std::string>();
                    if (!desc.empty()) {
                        msg = msg.empty() ? desc : (msg + ": " + desc);
                    }
                }
                if (!msg.empty()) {
                    if (msg.size() > max_fallback_chars) {
                        return msg.substr(0, max_fallback_chars) + "...";
                    }
                    return msg;
                }
            }
            // Pattern 3: {"message": "..."}
            if (json.contains("message") && json["message"].is_string()) {
                std::string msg = json["message"].get<std::string>();
                if (!msg.empty()) {
                    if (msg.size() > max_fallback_chars) {
                        return msg.substr(0, max_fallback_chars) + "...";
                    }
                    return msg;
                }
            }
        }
    } catch (...) {
        // Fall through to bounded string
    }

    // Fallback: sanitize control chars/whitespace and truncate
    std::string sanitized;
    sanitized.reserve(std::min(body.size(), max_fallback_chars + 4));
    bool in_space = false;
    for (char c : body) {
        if (sanitized.size() >= max_fallback_chars) break;
        if (static_cast<unsigned char>(c) < 32 || c == 127) {
            if (!in_space && !sanitized.empty()) {
                sanitized.push_back(' ');
                in_space = true;
            }
        } else {
            sanitized.push_back(c);
            in_space = false;
        }
    }
    while (!sanitized.empty() && sanitized.back() == ' ') {
        sanitized.pop_back();
    }
    if (body.size() > sanitized.size() && !sanitized.empty()) {
        sanitized += "...";
    }
    return sanitized;
}

std::string UpstoxAuth::authorization_url(const std::string& state) const {
    return auth_dialog_url_ +
        "?response_type=code&client_id=" + UpstoxHttpClient::url_encode(credentials_.api_key) +
        "&redirect_uri=" + UpstoxHttpClient::url_encode(credentials_.redirect_uri) +
        "&state=" + UpstoxHttpClient::url_encode(state);
}

UpstoxToken UpstoxAuth::exchange_auth_code(const std::string& code) {
    if (!credentials_.valid()) throw std::runtime_error("missing Upstox OAuth credentials");
    UpstoxHttpClient client("https://api.upstox.com");
    const auto response = client.post_form(token_url_, {
        {"code", code},
        {"client_id", credentials_.api_key},
        {"client_secret", credentials_.api_secret},
        {"redirect_uri", credentials_.redirect_uri},
        {"grant_type", "authorization_code"}
    });
    if (!response.ok()) {
        const std::string detail = extract_bounded_error_detail(response.body);
        const std::string err_text = !detail.empty() ? detail : response.error;
        throw std::runtime_error("Upstox token exchange failed: HTTP " +
                                 std::to_string(response.status) +
                                 (err_text.empty() ? "" : " " + err_text));
    }
    auto json = nlohmann::json::parse(response.body);
    auto token = token_from_json(json);
    token.issued_at_ms = wall_clock_ms();
    if (token.expires_at_ms <= token.issued_at_ms) token.expires_at_ms = next_upstox_expiry_ms(token.issued_at_ms);
    if (!store_token(token)) throw std::runtime_error("failed to persist encrypted Upstox token");
    return token;
}

std::optional<UpstoxToken> UpstoxAuth::load_token() const {
    if (auto env_token = env_or_dotenv("UPSTOX_ACCESS_TOKEN")) {
        UpstoxToken token;
        token.access_token = *env_token;
        token.issued_at_ms = wall_clock_ms();
        token.expires_at_ms = next_upstox_expiry_ms(token.issued_at_ms);
        return token;
    }
    const std::string envelope = read_text_file(token_file_);
    if (envelope.empty()) return std::nullopt;
    const std::string plaintext = decrypt_token_json(envelope);
    return token_from_json(nlohmann::json::parse(plaintext));
}

bool UpstoxAuth::store_token(const UpstoxToken& token) const {
    if (!credentials_.valid() || token.access_token.empty()) return false;
    return write_private_file(token_file_, encrypt_token_json(token_to_json(token).dump()));
}

bool UpstoxAuth::ensure_valid_token(UpstoxToken& out, std::string& error) {
    auto loaded = load_token();
    if (!loaded) {
        error = "no Upstox token available; authorize at " + authorization_url();
        return false;
    }
    if (token_valid_for(*loaded, 30 * 60 * 1000LL)) {
        out = *loaded;
        return true;
    }
    auto refreshed = refresh_access_token(*loaded, error);
    if (!refreshed) return false;
    out = *refreshed;
    store_token(out);
    return true;
}

bool UpstoxAuth::token_valid_for(const UpstoxToken& token, int64_t min_valid_ms) const {
    return token.valid(wall_clock_ms(), min_valid_ms);
}

std::optional<UpstoxToken> UpstoxAuth::refresh_access_token(const UpstoxToken& token, std::string& error) {
    if (token.refresh_token.empty()) {
        error = "Upstox token expires before required margin and no refresh token is present; authorize at " + authorization_url();
        return std::nullopt;
    }
    UpstoxHttpClient client("https://api.upstox.com");
    const auto response = client.post_form(token_url_, {
        {"refresh_token", token.refresh_token},
        {"client_id", credentials_.api_key},
        {"client_secret", credentials_.api_secret},
        {"redirect_uri", credentials_.redirect_uri},
        {"grant_type", "refresh_token"}
    });
    if (!response.ok()) {
        const std::string detail = extract_bounded_error_detail(response.body);
        const std::string err_text = !detail.empty() ? detail : response.error;
        error = "Upstox token refresh failed: HTTP " + std::to_string(response.status) +
                (err_text.empty() ? "" : " " + err_text);
        return std::nullopt;
    }
    auto refreshed = token_from_json(nlohmann::json::parse(response.body));
    refreshed.issued_at_ms = wall_clock_ms();
    if (refreshed.refresh_token.empty()) refreshed.refresh_token = token.refresh_token;
    if (refreshed.expires_at_ms <= refreshed.issued_at_ms) refreshed.expires_at_ms = next_upstox_expiry_ms(refreshed.issued_at_ms);
    return refreshed;
}

std::string UpstoxAuth::encrypt_token_json(const std::string& plaintext) const {
    std::vector<unsigned char> salt(16);
    std::vector<unsigned char> iv(12);
    std::vector<unsigned char> tag(16);
    std::vector<unsigned char> ciphertext(plaintext.size() + 16);
    random_bytes(salt);
    random_bytes(iv);
    const auto key = derive_key(credentials_.api_secret, salt);

    EVP_CIPHER_CTX* ctx = EVP_CIPHER_CTX_new();
    if (!ctx) throw std::runtime_error("EVP_CIPHER_CTX_new failed");
    int len = 0;
    int total = 0;
    if (EVP_EncryptInit_ex(ctx, EVP_aes_256_gcm(), nullptr, nullptr, nullptr) != 1 ||
        EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_SET_IVLEN, static_cast<int>(iv.size()), nullptr) != 1 ||
        EVP_EncryptInit_ex(ctx, nullptr, nullptr, key.data(), iv.data()) != 1 ||
        EVP_EncryptUpdate(ctx, ciphertext.data(), &len,
                          reinterpret_cast<const unsigned char*>(plaintext.data()),
                          static_cast<int>(plaintext.size())) != 1) {
        EVP_CIPHER_CTX_free(ctx);
        throw std::runtime_error("AES-GCM encrypt failed");
    }
    total = len;
    if (EVP_EncryptFinal_ex(ctx, ciphertext.data() + total, &len) != 1) {
        EVP_CIPHER_CTX_free(ctx);
        throw std::runtime_error("AES-GCM final failed");
    }
    total += len;
    ciphertext.resize(static_cast<size_t>(total));
    if (EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_GET_TAG, static_cast<int>(tag.size()), tag.data()) != 1) {
        EVP_CIPHER_CTX_free(ctx);
        throw std::runtime_error("AES-GCM tag failed");
    }
    EVP_CIPHER_CTX_free(ctx);

    return nlohmann::json{
        {"version", 1},
        {"cipher", "AES-256-GCM"},
        {"kdf", "PBKDF2-HMAC-SHA256"},
        {"iterations", kPbkdfIterations},
        {"salt", base64_encode(salt)},
        {"iv", base64_encode(iv)},
        {"tag", base64_encode(tag)},
        {"ciphertext", base64_encode(ciphertext)}
    }.dump(2);
}

std::string UpstoxAuth::decrypt_token_json(const std::string& envelope) const {
    if (!credentials_.valid()) throw std::runtime_error("missing Upstox OAuth credentials for token vault");
    const auto j = nlohmann::json::parse(envelope);
    const auto salt = base64_decode(j.at("salt").get<std::string>());
    const auto iv = base64_decode(j.at("iv").get<std::string>());
    const auto tag = base64_decode(j.at("tag").get<std::string>());
    const auto ciphertext = base64_decode(j.at("ciphertext").get<std::string>());
    const auto key = derive_key(credentials_.api_secret, salt);

    std::vector<unsigned char> plaintext(ciphertext.size() + 16);
    EVP_CIPHER_CTX* ctx = EVP_CIPHER_CTX_new();
    if (!ctx) throw std::runtime_error("EVP_CIPHER_CTX_new failed");
    int len = 0;
    int total = 0;
    if (EVP_DecryptInit_ex(ctx, EVP_aes_256_gcm(), nullptr, nullptr, nullptr) != 1 ||
        EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_SET_IVLEN, static_cast<int>(iv.size()), nullptr) != 1 ||
        EVP_DecryptInit_ex(ctx, nullptr, nullptr, key.data(), iv.data()) != 1 ||
        EVP_DecryptUpdate(ctx, plaintext.data(), &len, ciphertext.data(), static_cast<int>(ciphertext.size())) != 1) {
        EVP_CIPHER_CTX_free(ctx);
        throw std::runtime_error("AES-GCM decrypt failed");
    }
    total = len;
    if (EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_SET_TAG, static_cast<int>(tag.size()), const_cast<unsigned char*>(tag.data())) != 1 ||
        EVP_DecryptFinal_ex(ctx, plaintext.data() + total, &len) != 1) {
        EVP_CIPHER_CTX_free(ctx);
        throw std::runtime_error("encrypted Upstox token authentication failed");
    }
    total += len;
    EVP_CIPHER_CTX_free(ctx);
    return std::string(reinterpret_cast<char*>(plaintext.data()), static_cast<size_t>(total));
}

} // namespace hft::prod
