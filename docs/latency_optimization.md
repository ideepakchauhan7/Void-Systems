# VOID SYSTEMS Latency Optimization Report

## Source-Level Changes

### Compiler and Linker
- What: Release builds now use `-O3`, `-DNDEBUG`, loop unrolling, frame-pointer omission, section splitting, and linker garbage collection. LTO and PGO are available through CMake options.
- Why: Removes dead code, tightens hot loops, and lowers branch/frame overhead without disabling exceptions or RTTI globally.
- Measured gain: `risk_check_ns` improved from 3445 ns to 2335 ns on the local perf benchmark. `upstox_payload_ns` measured 584 ns before and 591 ns after, within local noise.

### Socket Tuning
- What: Added `core/connectivity/NetworkConfig.hpp` and wired it into Upstox WebSocket, Upstox REST, and the localhost internal API sockets.
- Why: Applies `TCP_NODELAY`, `TCP_QUICKACK`, keepalive, larger buffers, busy poll, packet priority, low-delay TOS, and optional incoming CPU hints.
- Measured gain: Requires target host NIC/kernel counters. `ops/scripts/network_optimize.sh` and `ops/cloud/latency_benchmark.sh` produce the measurement set.

### Runtime Process Tuning
- What: Added startup `mlockall(MCL_CURRENT|MCL_FUTURE)`, stack page pre-touch, and optional SCHED_FIFO priority when CPU pinning is configured.
- Why: Prevents page faults and scheduler jitter during active paper/live sessions.
- Measured gain: Local smoke startup passed; RT/lock effect must be measured on the target Ubuntu host after `ops/scripts/os_optimize.sh --apply`.

### Fast-Path Primitives
- What: Added cache-line aligned SPSC queue, lock-free memory pool, branch hints, prefetch helpers, TSC clock, SoA instrument layout, shared-memory state, and flat-array `FastOrderBook`.
- Why: Removes false sharing, heap allocation, map lookups, and expensive timestamp calls from benchmarked hot paths.
- Measured gain: `latency_regression` p99 results: tick parse 16 ns, order book update 29 ns, signal calculation 40 ns, memory pool 25 ns, full pipeline 16 ns.

### Python Agent Path
- What: Added persistent `httpx.AsyncClient` pooling, request dedupe, optional msgpack, SSE event consumption, uvloop install, and dedicated process helpers.
- Why: Avoids opening a new TCP connection per agent request and reduces polling latency where agents use event streams.
- Measured gain: Python modules compile. Runtime gain should be measured with the orchestrator against a running internal API using `agents/shared/fast_api_client.py`.

## Current Local Benchmarks

```text
perf_bench:
spsc_ns=1 book_update_ns=32 risk_check_ns=2335 upstox_payload_ns=591

latency_regression:
tick_parse_p99_ns=16
orderbook_update_p99_ns=29
signal_calculation_p99_ns=40
spsc_avg_ns=4 throughput_msg_sec=205933881
memory_pool_p99_ns=25
full_pipeline_p99_ns=16
```

## Target Host Procedure

1. Apply OS tuning on Ubuntu 24:
   `sudo ops/scripts/os_optimize.sh --apply`
2. Apply NIC tuning:
   `sudo VOID_SYSTEMS_NIC=eth0 ops/scripts/network_optimize.sh --apply`
3. Reboot to activate GRUB isolation and C-state settings.
4. Rebuild with native CPU tuning:
   `cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_SIMD=ON -DHFT_ENABLE_LTO=ON`
5. Run:
   `cmake --build build -j2 && ./build/prod_core_tests && ./build/latency_regression`
6. Run cloud/network benchmark:
   `ops/cloud/latency_benchmark.sh`
