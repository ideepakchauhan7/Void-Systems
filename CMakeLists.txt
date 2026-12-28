cmake_minimum_required(VERSION 3.20)
project(VoidSystemsInstitutional VERSION 3.0.0 LANGUAGES CXX C)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release CACHE STRING "Build type" FORCE)
endif()

option(HFT_ENABLE_DPDK "Enable DPDK-specific production flags" OFF)
option(HFT_ENABLE_LTO "Enable link-time optimization" OFF)
option(HFT_ENABLE_SIMD "Enable architecture-specific SIMD flags" OFF)
option(HFT_ENABLE_LOW_LATENCY_FLAGS "Enable aggressive non-semantic low-latency compiler/linker flags" ON)
option(HFT_ENABLE_PGO_GENERATE "Build with profile generation instrumentation" OFF)
option(HFT_ENABLE_PGO_USE "Build with profile-guided optimization data" OFF)

find_package(PkgConfig REQUIRED)
find_package(Threads REQUIRED)
find_package(Boost 1.70 REQUIRED COMPONENTS thread)  # Boost.System is header-only since 1.69; its CMake package is gone from 1.89
find_package(OpenSSL REQUIRED)
find_package(ZLIB REQUIRED)
find_package(CURL REQUIRED)
pkg_check_modules(PROTOBUF REQUIRED protobuf)
pkg_check_modules(JSON REQUIRED nlohmann_json)

add_library(void_systems_common INTERFACE)
target_include_directories(void_systems_common INTERFACE
    ${CMAKE_SOURCE_DIR}
    ${CMAKE_SOURCE_DIR}/markets/connectivity/feeds
    ${Boost_INCLUDE_DIRS}
    ${OPENSSL_INCLUDE_DIR}
    ${PROTOBUF_INCLUDE_DIRS}
)
target_compile_features(void_systems_common INTERFACE cxx_std_20)
target_compile_options(void_systems_common INTERFACE -Wall -Wextra -Wpedantic)
target_link_libraries(void_systems_common INTERFACE ZLIB::ZLIB)

if(CMAKE_BUILD_TYPE STREQUAL "Release" AND HFT_ENABLE_LOW_LATENCY_FLAGS)
    target_compile_options(void_systems_common INTERFACE
        -O3
        -DNDEBUG
        -funroll-loops
        -fomit-frame-pointer
        -fdata-sections
        -ffunction-sections
    )
    target_link_options(void_systems_common INTERFACE -Wl,--gc-sections)
endif()

if(HFT_ENABLE_SIMD)
    target_compile_options(void_systems_common INTERFACE -march=native -mtune=native)
endif()

if(HFT_ENABLE_LTO)
    include(CheckIPOSupported)
    check_ipo_supported(RESULT ipo_supported OUTPUT ipo_error)
    if(ipo_supported)
        set(CMAKE_INTERPROCEDURAL_OPTIMIZATION TRUE)
    else()
        message(WARNING "LTO requested but unsupported: ${ipo_error}")
    endif()
endif()

if(HFT_ENABLE_PGO_GENERATE)
    target_compile_options(void_systems_common INTERFACE -fprofile-generate)
    target_link_options(void_systems_common INTERFACE -fprofile-generate)
endif()

if(HFT_ENABLE_PGO_USE)
    target_compile_options(void_systems_common INTERFACE -fprofile-use -fprofile-correction)
    target_link_options(void_systems_common INTERFACE -fprofile-use -fprofile-correction)
endif()

add_executable(trading_engine
    apps/trading-core/engine/main.cpp
    apps/trading-core/startup/StartupValidator.cpp
    markets/connectivity/feeds/UpstoxFeedHandler.cpp
    markets/connectivity/feeds/FastFeedHandler.cpp
    markets/connectivity/feeds/upstox_live_feed.cpp
    markets/connectivity/feeds/marketDataFeedv3.pb.cc
    markets/connectivity/gateway/UpstoxOrderGateway.cpp
    markets/connectivity/gateway/FastOrderGateway.cpp
    markets/connectivity/upstox/UpstoxAuth.cpp
    markets/connectivity/upstox/UpstoxHttpClient.cpp
    research/data/reference_data/UpstoxInstrumentMaster.cpp
)
target_link_libraries(trading_engine
    void_systems_common
    ${Boost_LIBRARIES}
    ${OPENSSL_LIBRARIES}
    ${PROTOBUF_LIBRARIES}
    CURL::libcurl
    Threads::Threads
)

add_executable(trading_firm
    apps/trading-core/engine/main.cpp
    apps/trading-core/startup/StartupValidator.cpp
    markets/connectivity/feeds/UpstoxFeedHandler.cpp
    markets/connectivity/feeds/FastFeedHandler.cpp
    markets/connectivity/feeds/upstox_live_feed.cpp
    markets/connectivity/feeds/marketDataFeedv3.pb.cc
    markets/connectivity/gateway/UpstoxOrderGateway.cpp
    markets/connectivity/gateway/FastOrderGateway.cpp
    markets/connectivity/upstox/UpstoxAuth.cpp
    markets/connectivity/upstox/UpstoxHttpClient.cpp
    research/data/reference_data/UpstoxInstrumentMaster.cpp
)
target_link_libraries(trading_firm
    void_systems_common
    ${Boost_LIBRARIES}
    ${OPENSSL_LIBRARIES}
    ${PROTOBUF_LIBRARIES}
    CURL::libcurl
    Threads::Threads
)

add_executable(prod_core_tests
    tests/unit/prod_core_tests.cpp
    apps/trading-core/startup/StartupValidator.cpp
    markets/connectivity/feeds/UpstoxFeedHandler.cpp
    markets/connectivity/feeds/FastFeedHandler.cpp
    markets/connectivity/feeds/upstox_live_feed.cpp
    markets/connectivity/feeds/marketDataFeedv3.pb.cc
    markets/connectivity/gateway/UpstoxOrderGateway.cpp
    markets/connectivity/gateway/FastOrderGateway.cpp
    markets/connectivity/upstox/UpstoxAuth.cpp
    markets/connectivity/upstox/UpstoxHttpClient.cpp
    research/data/reference_data/UpstoxInstrumentMaster.cpp
)
target_link_libraries(prod_core_tests
    void_systems_common
    ${Boost_LIBRARIES}
    ${OPENSSL_LIBRARIES}
    ${PROTOBUF_LIBRARIES}
    CURL::libcurl
    Threads::Threads
)

add_executable(perf_bench
    tests/perf/perf_bench.cpp
    markets/connectivity/gateway/UpstoxOrderGateway.cpp
    markets/connectivity/gateway/FastOrderGateway.cpp
    markets/connectivity/upstox/UpstoxAuth.cpp
    markets/connectivity/upstox/UpstoxHttpClient.cpp
    research/data/reference_data/UpstoxInstrumentMaster.cpp
)
target_link_libraries(perf_bench
    void_systems_common
    ${OPENSSL_LIBRARIES}
    CURL::libcurl
    Threads::Threads
)

add_executable(latency_regression
    tests/perf/latency_regression.cpp
)
target_link_libraries(latency_regression
    void_systems_common
    Threads::Threads
)

add_executable(latency_monitor
    core/metrics/LatencyMonitor.cpp
)
target_compile_definitions(latency_monitor PRIVATE VOID_SYSTEMS_LATENCY_MONITOR_MAIN=1)
target_link_libraries(latency_monitor
    void_systems_common
    Threads::Threads
)

add_executable(backtest_runner
    research/backtesting/backtester/main.cpp
)
target_link_libraries(backtest_runner
    void_systems_common
    Threads::Threads
)

add_executable(optimizer_runner
    research/backtesting/optimizer/main.cpp
)
target_link_libraries(optimizer_runner
    void_systems_common
    Threads::Threads
)

# Reusable quantitative components. These are NOT strategies -- they are the
# cost, sizing, regime, fair-value, and flow primitives that mid-frequency
# strategies are built from. The strategy implementations that used to live
# alongside them were removed in the mid-frequency rebase.
add_library(quant_components
    markets/strategies/stat_arb/execution/SlippageModel.cpp
    markets/strategies/stat_arb/execution/PositionSizer.cpp
    markets/strategies/stat_arb/regime/RegimeFilter.cpp
    markets/strategies/stat_arb/basis_arb/FairValueCalculator.cpp
    markets/strategies/stat_arb/intraday_mr/VWAPEngine.cpp
    markets/strategies/stat_arb/intraday_mr/OrderFlowAnalyzer.cpp
)
target_link_libraries(quant_components
    void_systems_common
    Threads::Threads
)

target_link_libraries(trading_engine quant_components)
target_link_libraries(trading_firm quant_components)
target_link_libraries(prod_core_tests quant_components)
target_link_libraries(backtest_runner quant_components)
target_link_libraries(optimizer_runner quant_components)

add_executable(test_fair_value_calc tests/unit/test_fair_value_calc.cpp)
target_link_libraries(test_fair_value_calc quant_components)

add_executable(test_regime_filter tests/unit/test_regime_filter.cpp)
target_link_libraries(test_regime_filter quant_components)

add_executable(test_slippage_model tests/unit/test_slippage_model.cpp)
target_link_libraries(test_slippage_model quant_components)

# Header-only; links void_systems_common only for include paths and warning flags.
add_executable(test_india_transaction_costs tests/unit/test_india_transaction_costs.cpp)
target_link_libraries(test_india_transaction_costs void_systems_common)

# ---- GoogleTest ------------------------------------------------------------
# A pinned release fetched at configure time and checked against its hash.
# GoogleTest is not installed on the build hosts, and fetching keeps dev, CI and
# Docker on the same version without a system package.
include(FetchContent)
FetchContent_Declare(googletest
    URL https://github.com/google/googletest/releases/download/v1.15.2/googletest-1.15.2.tar.gz
    URL_HASH SHA256=7b42b4d6ed48810c5362c265a17faebe90dc2373c885e5216439d37927f02926
    DOWNLOAD_EXTRACT_TIMESTAMP TRUE
)
set(BUILD_GMOCK OFF CACHE BOOL "" FORCE)
set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(googletest)

enable_testing()
include(GoogleTest)
foreach(test_target prod_core_tests test_fair_value_calc test_regime_filter
                    test_slippage_model test_india_transaction_costs)
    target_link_libraries(${test_target} GTest::gtest_main)
    # The tests read repo files by relative path (holiday calendar, fixtures),
    # so ctest runs them from the source root, as CI always has. PRE_TEST lists
    # the tests when ctest runs rather than executing every binary at build time.
    gtest_discover_tests(${test_target}
        WORKING_DIRECTORY ${CMAKE_SOURCE_DIR}
        DISCOVERY_MODE PRE_TEST)
endforeach()

install(TARGETS trading_engine trading_firm backtest_runner optimizer_runner RUNTIME DESTINATION bin)

# Offline benchmark evidence: identical engine headers and link flags, synthetic input only.
add_executable(benchmark_paper_replay benchmarks/paper_replay.cpp
    markets/connectivity/gateway/UpstoxOrderGateway.cpp
    markets/connectivity/gateway/FastOrderGateway.cpp
    markets/connectivity/upstox/UpstoxAuth.cpp
    markets/connectivity/upstox/UpstoxHttpClient.cpp
    research/data/reference_data/UpstoxInstrumentMaster.cpp)
target_link_libraries(benchmark_paper_replay void_systems_common ${OPENSSL_LIBRARIES} CURL::libcurl Threads::Threads)
add_executable(benchmark_risk_oms benchmarks/risk_oms.cpp)
target_link_libraries(benchmark_risk_oms void_systems_common Threads::Threads)
