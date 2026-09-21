// ============================================================================
// File: core/connectivity/NetworkConfig.hpp
// Purpose: Socket and thread tuning helpers for low-latency connectivity.
// ============================================================================

#ifndef EVENT_STREET_CORE_CONNECTIVITY_NETWORKCONFIG_HPP
#define EVENT_STREET_CORE_CONNECTIVITY_NETWORKCONFIG_HPP

#include <algorithm>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <pthread.h>
#include <sched.h>

#if defined(__linux__)
#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/ip.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#endif

namespace hft::prod {

class NetworkConfig {
public:
    static bool configure_latency_socket(int sockfd, int trading_core = -1) noexcept {
        bool ok = true;
#if defined(__linux__)
        ok &= set_int(sockfd, IPPROTO_TCP, TCP_NODELAY, 1);
#ifdef TCP_QUICKACK
        ok &= set_int(sockfd, IPPROTO_TCP, TCP_QUICKACK, 1);
#endif
        ok &= set_int(sockfd, SOL_SOCKET, SO_KEEPALIVE, 1);
        ok &= set_int(sockfd, SOL_SOCKET, SO_RCVBUF, 8 * 1024 * 1024);
        ok &= set_int(sockfd, SOL_SOCKET, SO_SNDBUF, 8 * 1024 * 1024);
#ifdef SO_PRIORITY
        ok &= set_int(sockfd, SOL_SOCKET, SO_PRIORITY, 6);
#endif
#ifdef SO_BUSY_POLL
        ok &= set_int(sockfd, SOL_SOCKET, SO_BUSY_POLL, 50);
#endif
#ifdef IP_TOS
        ok &= set_int(sockfd, IPPROTO_IP, IP_TOS, IPTOS_LOWDELAY | IPTOS_THROUGHPUT);
#endif
#ifdef TCP_KEEPIDLE
        ok &= set_int(sockfd, IPPROTO_TCP, TCP_KEEPIDLE, 10);
#endif
#ifdef TCP_KEEPINTVL
        ok &= set_int(sockfd, IPPROTO_TCP, TCP_KEEPINTVL, 2);
#endif
#ifdef TCP_KEEPCNT
        ok &= set_int(sockfd, IPPROTO_TCP, TCP_KEEPCNT, 3);
#endif
        if (trading_core >= 0) ok &= pin_socket_to_core(sockfd, trading_core);
#else
        (void)sockfd;
        (void)trading_core;
#endif
        return ok;
    }

    static bool configure_websocket(int sockfd, int trading_core = -1) noexcept {
        bool ok = configure_latency_socket(sockfd, trading_core);
#if defined(__linux__)
#ifdef SO_RCVLOWAT
        ok &= set_int(sockfd, SOL_SOCKET, SO_RCVLOWAT, 1);
#endif
        ok &= set_int(sockfd, SOL_SOCKET, SO_RCVBUF, 8 * 1024 * 1024);
#endif
        return ok;
    }

    static bool configure_rest_socket(int sockfd, int trading_core = -1) noexcept {
        return configure_latency_socket(sockfd, trading_core);
    }

    static bool pin_socket_to_core(int sockfd, int core_id) noexcept {
#if defined(__linux__) && defined(SO_INCOMING_CPU)
        if (core_id < 0) return true;
        return set_int(sockfd, SOL_SOCKET, SO_INCOMING_CPU, core_id);
#else
        (void)sockfd;
        (void)core_id;
        return true;
#endif
    }

    static bool set_realtime_priority(pthread_t thread, int priority) noexcept {
        sched_param sp{};
        sp.sched_priority = std::clamp(priority, 1, 99);
        return pthread_setschedparam(thread, SCHED_FIFO, &sp) == 0;
    }

private:
    static bool set_int(int sockfd, int level, int optname, int value) noexcept {
#if defined(__linux__)
        return ::setsockopt(sockfd, level, optname, &value, sizeof(value)) == 0 || errno == ENOPROTOOPT || errno == EINVAL;
#else
        (void)sockfd;
        (void)level;
        (void)optname;
        (void)value;
        return true;
#endif
    }
};

} // namespace hft::prod

#endif // EVENT_STREET_CORE_CONNECTIVITY_NETWORKCONFIG_HPP
