// ============================================================================
// File: connectivity/upstox/UpstoxHttpClient.hpp
// Purpose: Reused libcurl HTTPS client for Upstox REST calls with keepalive.
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_UPSTOX_HTTP_CLIENT_HPP
#define EVENT_STREET_CONNECTIVITY_UPSTOX_HTTP_CLIENT_HPP

#include <map>
#include <mutex>
#include <string>
#include <vector>

namespace hft::prod {

struct UpstoxHttpResponse {
    long status = 0;
    std::string body;
    std::string error;

    bool ok() const { return status >= 200 && status < 300 && error.empty(); }
};

class UpstoxHttpClient {
public:
    explicit UpstoxHttpClient(std::string base_url,
                              bool pre_resolve_dns = true,
                              long dns_cache_timeout_sec = 600,
                              std::string proxy_url = {});
    UpstoxHttpClient(const UpstoxHttpClient&) = delete;
    UpstoxHttpClient& operator=(const UpstoxHttpClient&) = delete;
    ~UpstoxHttpClient();

    UpstoxHttpResponse get(const std::string& path,
                           const std::string& bearer_token = {},
                           const std::vector<std::string>& extra_headers = {});
    UpstoxHttpResponse del(const std::string& path,
                           const std::string& bearer_token = {},
                           const std::vector<std::string>& extra_headers = {});
    UpstoxHttpResponse post_json(const std::string& path,
                                 const std::string& json,
                                 const std::string& bearer_token = {},
                                 const std::vector<std::string>& extra_headers = {});
    UpstoxHttpResponse put_json(const std::string& path,
                                const std::string& json,
                                const std::string& bearer_token = {},
                                const std::vector<std::string>& extra_headers = {});
    UpstoxHttpResponse post_form(const std::string& absolute_url,
                                 const std::map<std::string, std::string>& form,
                                 const std::vector<std::string>& extra_headers = {});

    static std::string url_encode(std::string_view value);
    static bool pre_resolve_url(const std::string& url, long ttl_sec = 600);
    const std::string& base_url() const { return base_url_; }

private:
    UpstoxHttpResponse request(const std::string& method,
                               const std::string& url,
                               const std::string& body,
                               const std::string& content_type,
                               const std::string& bearer_token,
                               const std::vector<std::string>& extra_headers);

    std::string absolute_url(const std::string& path) const;

    std::string base_url_;
    bool pre_resolve_dns_ = true;
    long dns_cache_timeout_sec_ = 600;
    std::string proxy_url_;
    void* curl_ = nullptr;
    std::mutex mutex_;
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_UPSTOX_HTTP_CLIENT_HPP
