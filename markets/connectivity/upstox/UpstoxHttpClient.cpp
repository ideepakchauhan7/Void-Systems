// ============================================================================
// File: connectivity/upstox/UpstoxHttpClient.cpp
// Purpose: Reused libcurl HTTPS client for Upstox REST calls with keepalive.
// ============================================================================

#include "markets/connectivity/upstox/UpstoxHttpClient.hpp"

#include "apps/trading-core/connectivity/NetworkConfig.hpp"
#include "markets/connectivity/session/dns_cache.h"

#include <curl/curl.h>

#include <algorithm>
#include <cctype>
#include <chrono>
#include <mutex>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <utility>

namespace hft::prod {
namespace {

size_t write_callback(char* ptr, size_t size, size_t nmemb, void* userdata) {
    auto* out = static_cast<std::string*>(userdata);
    const size_t bytes = size * nmemb;
    out->append(ptr, bytes);
    return bytes;
}

std::string trim_right_slash(std::string value) {
    while (value.size() > 1 && value.back() == '/') value.pop_back();
    return value;
}

struct ParsedHttpUrl {
    std::string host;
    std::string port;
};

std::optional<ParsedHttpUrl> parse_http_url(const std::string& url) {
    const auto scheme_pos = url.find("://");
    if (scheme_pos == std::string::npos) return std::nullopt;
    const std::string scheme = url.substr(0, scheme_pos);
    const std::string rest = url.substr(scheme_pos + 3);
    const auto path_pos = rest.find('/');
    const std::string host_port = path_pos == std::string::npos ? rest : rest.substr(0, path_pos);
    if (host_port.empty()) return std::nullopt;
    const auto colon = host_port.rfind(':');
    if (colon != std::string::npos && host_port.find(']') == std::string::npos) {
        return ParsedHttpUrl{host_port.substr(0, colon), host_port.substr(colon + 1)};
    }
    return ParsedHttpUrl{host_port, scheme == "http" ? "80" : "443"};
}

void ensure_curl_global_init() {
    static std::once_flag flag;
    std::call_once(flag, [] {
        curl_global_init(CURL_GLOBAL_DEFAULT);
    });
}

std::string join_form(const std::map<std::string, std::string>& form) {
    std::string out;
    bool first = true;
    for (const auto& [key, value] : form) {
        if (!first) out.push_back('&');
        first = false;
        out += UpstoxHttpClient::url_encode(key);
        out.push_back('=');
        out += UpstoxHttpClient::url_encode(value);
    }
    return out;
}

int curl_socket_tune_callback(void*, curl_socket_t sockfd, curlsocktype purpose) {
    if (purpose == CURLSOCKTYPE_IPCXN) {
        NetworkConfig::configure_rest_socket(static_cast<int>(sockfd));
    }
    return CURL_SOCKOPT_OK;
}

} // namespace

UpstoxHttpClient::UpstoxHttpClient(std::string base_url,
                                   bool pre_resolve_dns,
                                   long dns_cache_timeout_sec,
                                   std::string proxy_url)
    : base_url_(trim_right_slash(std::move(base_url))),
      pre_resolve_dns_(pre_resolve_dns),
      dns_cache_timeout_sec_(std::max<long>(1, dns_cache_timeout_sec)),
      proxy_url_(std::move(proxy_url)) {
    ensure_curl_global_init();
    curl_ = curl_easy_init();
    if (!curl_) throw std::runtime_error("curl_easy_init failed");
    auto* curl = static_cast<CURL*>(curl_);
    curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L);
    curl_easy_setopt(curl, CURLOPT_USERAGENT, "VoidSystems/3.0");
    curl_easy_setopt(curl, CURLOPT_TCP_NODELAY, 1L);
    curl_easy_setopt(curl, CURLOPT_TCP_KEEPALIVE, 1L);
    curl_easy_setopt(curl, CURLOPT_TCP_KEEPIDLE, 10L);
    curl_easy_setopt(curl, CURLOPT_TCP_KEEPINTVL, 2L);
#ifdef CURLOPT_TCP_KEEPCNT
    curl_easy_setopt(curl, CURLOPT_TCP_KEEPCNT, 3L);
#endif
    curl_easy_setopt(curl, CURLOPT_SOCKOPTFUNCTION, curl_socket_tune_callback);
    curl_easy_setopt(curl, CURLOPT_DNS_CACHE_TIMEOUT, dns_cache_timeout_sec_);
    curl_easy_setopt(curl, CURLOPT_MAXCONNECTS, 5L);
    curl_easy_setopt(curl, CURLOPT_FRESH_CONNECT, 0L);
    curl_easy_setopt(curl, CURLOPT_FORBID_REUSE, 0L);
    curl_easy_setopt(curl, CURLOPT_SSL_SESSIONID_CACHE, 1L);
    curl_easy_setopt(curl, CURLOPT_HTTP_VERSION, CURL_HTTP_VERSION_2TLS);
#ifdef CURLOPT_TCP_FASTOPEN
    curl_easy_setopt(curl, CURLOPT_TCP_FASTOPEN, 1L);
#endif
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 1L);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 2L);
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT_MS, 1500L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, 5000L);
}

UpstoxHttpClient::~UpstoxHttpClient() {
    if (curl_) curl_easy_cleanup(static_cast<CURL*>(curl_));
}

UpstoxHttpResponse UpstoxHttpClient::get(const std::string& path,
                                         const std::string& bearer_token,
                                         const std::vector<std::string>& extra_headers) {
    return request("GET", absolute_url(path), {}, {}, bearer_token, extra_headers);
}

UpstoxHttpResponse UpstoxHttpClient::del(const std::string& path,
                                         const std::string& bearer_token,
                                         const std::vector<std::string>& extra_headers) {
    return request("DELETE", absolute_url(path), {}, {}, bearer_token, extra_headers);
}

UpstoxHttpResponse UpstoxHttpClient::post_json(const std::string& path,
                                               const std::string& json,
                                               const std::string& bearer_token,
                                               const std::vector<std::string>& extra_headers) {
    return request("POST", absolute_url(path), json, "application/json", bearer_token, extra_headers);
}

UpstoxHttpResponse UpstoxHttpClient::put_json(const std::string& path,
                                              const std::string& json,
                                              const std::string& bearer_token,
                                              const std::vector<std::string>& extra_headers) {
    return request("PUT", absolute_url(path), json, "application/json", bearer_token, extra_headers);
}

UpstoxHttpResponse UpstoxHttpClient::post_form(const std::string& absolute_url,
                                               const std::map<std::string, std::string>& form,
                                               const std::vector<std::string>& extra_headers) {
    return request("POST", absolute_url, join_form(form), "application/x-www-form-urlencoded", {}, extra_headers);
}

std::string UpstoxHttpClient::url_encode(std::string_view value) {
    std::string out;
    out.reserve(value.size() * 3);
    static constexpr char hex[] = "0123456789ABCDEF";
    for (const unsigned char c : value) {
        if (std::isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') {
            out.push_back(static_cast<char>(c));
        } else {
            out.push_back('%');
            out.push_back(hex[c >> 4]);
            out.push_back(hex[c & 0x0f]);
        }
    }
    return out;
}

bool UpstoxHttpClient::pre_resolve_url(const std::string& url, long ttl_sec) {
    const auto parsed = parse_http_url(url);
    if (!parsed) return false;
    return DnsCache::resolve_ipv4(parsed->host, parsed->port, std::chrono::seconds(std::max<long>(1, ttl_sec))).has_value();
}

UpstoxHttpResponse UpstoxHttpClient::request(const std::string& method,
                                             const std::string& url,
                                             const std::string& body,
                                             const std::string& content_type,
                                             const std::string& bearer_token,
                                             const std::vector<std::string>& extra_headers) {
    std::lock_guard<std::mutex> lock(mutex_);
    auto* curl = static_cast<CURL*>(curl_);
    UpstoxHttpResponse response;
    std::string response_body;
    char error_buffer[CURL_ERROR_SIZE]{};

    curl_easy_reset(curl);
    curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
    curl_easy_setopt(curl, CURLOPT_NOSIGNAL, 1L);
    curl_easy_setopt(curl, CURLOPT_USERAGENT, "VoidSystems/3.0");
    curl_easy_setopt(curl, CURLOPT_TCP_NODELAY, 1L);
    curl_easy_setopt(curl, CURLOPT_TCP_KEEPALIVE, 1L);
    curl_easy_setopt(curl, CURLOPT_TCP_KEEPIDLE, 10L);
    curl_easy_setopt(curl, CURLOPT_TCP_KEEPINTVL, 2L);
#ifdef CURLOPT_TCP_KEEPCNT
    curl_easy_setopt(curl, CURLOPT_TCP_KEEPCNT, 3L);
#endif
    curl_easy_setopt(curl, CURLOPT_SOCKOPTFUNCTION, curl_socket_tune_callback);
    curl_easy_setopt(curl, CURLOPT_DNS_CACHE_TIMEOUT, dns_cache_timeout_sec_);
    curl_easy_setopt(curl, CURLOPT_MAXCONNECTS, 5L);
    curl_easy_setopt(curl, CURLOPT_FRESH_CONNECT, 0L);
    curl_easy_setopt(curl, CURLOPT_FORBID_REUSE, 0L);
    curl_easy_setopt(curl, CURLOPT_SSL_SESSIONID_CACHE, 1L);
    curl_easy_setopt(curl, CURLOPT_HTTP_VERSION, CURL_HTTP_VERSION_2TLS);
#ifdef CURLOPT_TCP_FASTOPEN
    curl_easy_setopt(curl, CURLOPT_TCP_FASTOPEN, 1L);
#endif
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYPEER, 1L);
    curl_easy_setopt(curl, CURLOPT_SSL_VERIFYHOST, 2L);
    curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT_MS, 1500L);
    curl_easy_setopt(curl, CURLOPT_TIMEOUT_MS, 5000L);
    if (!proxy_url_.empty()) {
        // MFT-122: optional egress proxy/static-IP mechanism. curl_easy_reset()
        // above discards the constructor's own settings on every call, so this
        // must be re-applied here rather than once at construction.
        curl_easy_setopt(curl, CURLOPT_PROXY, proxy_url_.c_str());
    }
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, write_callback);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &response_body);
    curl_easy_setopt(curl, CURLOPT_ERRORBUFFER, error_buffer);

    curl_slist* resolve_entries = nullptr;
    if (pre_resolve_dns_) {
        if (const auto parsed = parse_http_url(url)) {
            if (auto resolved = DnsCache::resolve_ipv4(
                    parsed->host, parsed->port, std::chrono::seconds(dns_cache_timeout_sec_))) {
                resolve_entries = curl_slist_append(resolve_entries, resolved->curl_resolve_entry().c_str());
                curl_easy_setopt(curl, CURLOPT_RESOLVE, resolve_entries);
            }
        }
    }

    if (method == "POST") {
        curl_easy_setopt(curl, CURLOPT_POST, 1L);
    } else if (method == "PUT" || method == "DELETE") {
        curl_easy_setopt(curl, CURLOPT_CUSTOMREQUEST, method.c_str());
    }
    if (!body.empty() || method == "POST" || method == "PUT") {
        curl_easy_setopt(curl, CURLOPT_POSTFIELDS, body.c_str());
        curl_easy_setopt(curl, CURLOPT_POSTFIELDSIZE, static_cast<long>(body.size()));
    }

    curl_slist* headers = nullptr;
    headers = curl_slist_append(headers, "Accept: application/json");
    if (!content_type.empty()) {
        headers = curl_slist_append(headers, ("Content-Type: " + content_type).c_str());
    }
    if (!bearer_token.empty()) {
        headers = curl_slist_append(headers, ("Authorization: Bearer " + bearer_token).c_str());
    }
    for (const auto& header : extra_headers) headers = curl_slist_append(headers, header.c_str());
    curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers);

    const CURLcode rc = curl_easy_perform(curl);
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &response.status);
    curl_slist_free_all(headers);
    if (resolve_entries) curl_slist_free_all(resolve_entries);
    response.body = std::move(response_body);
    if (rc != CURLE_OK) {
        response.error = error_buffer[0] != '\0' ? error_buffer : curl_easy_strerror(rc);
    }
    return response;
}

std::string UpstoxHttpClient::absolute_url(const std::string& path) const {
    if (path.rfind("http://", 0) == 0 || path.rfind("https://", 0) == 0) return path;
    if (path.empty()) return base_url_;
    if (path.front() == '/') return base_url_ + path;
    return base_url_ + "/" + path;
}

} // namespace hft::prod
