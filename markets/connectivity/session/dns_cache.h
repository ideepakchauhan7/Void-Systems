// ============================================================================
// File: connectivity/session/dns_cache.h
// Purpose: Small process-local DNS cache for pre-resolving exchange endpoints.
// ============================================================================

#ifndef EVENT_STREET_CONNECTIVITY_SESSION_DNS_CACHE_H
#define EVENT_STREET_CONNECTIVITY_SESSION_DNS_CACHE_H

#include "apps/trading-core/engine/types.h"

#include <chrono>
#include <cstring>
#include <mutex>
#include <netdb.h>
#include <optional>
#include <string>
#include <unordered_map>
#include <vector>

#include <arpa/inet.h>
#include <sys/socket.h>

namespace hft::prod {

struct DnsEndpoint {
    std::string host;
    std::string port;
    std::string address;
    int64_t expires_at_ns = 0;

    bool valid(int64_t now = now_ns()) const {
        return !host.empty() && !port.empty() && !address.empty() && expires_at_ns > now;
    }

    std::string curl_resolve_entry() const {
        return host + ":" + port + ":" + address;
    }
};

class DnsCache {
public:
    static std::optional<DnsEndpoint> resolve_ipv4(const std::string& host,
                                                   const std::string& port,
                                                   std::chrono::seconds ttl = std::chrono::seconds(600)) {
        if (host.empty() || port.empty()) return std::nullopt;
        const std::string key = host + ":" + port;
        const int64_t current = now_ns();
        {
            std::lock_guard<std::mutex> lock(mutex());
            auto it = entries().find(key);
            if (it != entries().end() && it->second.valid(current)) return it->second;
        }

        addrinfo hints{};
        hints.ai_family = AF_INET;
        hints.ai_socktype = SOCK_STREAM;
        addrinfo* result = nullptr;
        if (::getaddrinfo(host.c_str(), port.c_str(), &hints, &result) != 0 || result == nullptr) {
            return std::nullopt;
        }

        std::optional<DnsEndpoint> endpoint;
        for (addrinfo* cur = result; cur != nullptr; cur = cur->ai_next) {
            if (cur->ai_family != AF_INET || cur->ai_addr == nullptr) continue;
            char buffer[INET_ADDRSTRLEN]{};
            const auto* addr = reinterpret_cast<const sockaddr_in*>(cur->ai_addr);
            if (::inet_ntop(AF_INET, &addr->sin_addr, buffer, sizeof(buffer)) == nullptr) continue;
            endpoint = DnsEndpoint{host, port, buffer, current + ttl.count() * 1'000'000'000LL};
            break;
        }
        ::freeaddrinfo(result);

        if (endpoint) {
            std::lock_guard<std::mutex> lock(mutex());
            entries()[key] = *endpoint;
        }
        return endpoint;
    }

    static size_t prewarm(const std::vector<std::pair<std::string, std::string>>& endpoints,
                          std::chrono::seconds ttl = std::chrono::seconds(600)) {
        size_t loaded = 0;
        for (const auto& [host, port] : endpoints) {
            if (resolve_ipv4(host, port, ttl)) ++loaded;
        }
        return loaded;
    }

    static void clear() {
        std::lock_guard<std::mutex> lock(mutex());
        entries().clear();
    }

    static size_t size() {
        std::lock_guard<std::mutex> lock(mutex());
        return entries().size();
    }

private:
    static std::unordered_map<std::string, DnsEndpoint>& entries() {
        static std::unordered_map<std::string, DnsEndpoint> value;
        return value;
    }

    static std::mutex& mutex() {
        static std::mutex value;
        return value;
    }
};

} // namespace hft::prod

#endif // EVENT_STREET_CONNECTIVITY_SESSION_DNS_CACHE_H
