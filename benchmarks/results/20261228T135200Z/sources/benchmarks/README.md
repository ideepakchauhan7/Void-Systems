# VOID SYSTEMS reproducible résumé benchmark

These local synthetic measurements establish bounded test results. They do not establish production capacity, trading profitability, live readiness, or accuracy of the configured 14B model.

## Reproduce

Use the repository root and its existing `.venv/bin/python`. No Python packages are installed by the suite. Build dependencies and the venv must already exist. Results directories and private workspaces must be new; replay refuses reused state.

```bash
BENCH_OUT="benchmarks/results/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BENCH_OUT"
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DHFT_ENABLE_DPDK=OFF -DHFT_ENABLE_LTO=OFF > "$BENCH_OUT/configure.log" 2>&1
cmake --build build -j2 > "$BENCH_OUT/build-full.log" 2>&1
.venv/bin/python benchmarks/run.py snapshot --out "$BENCH_OUT"
.venv/bin/python benchmarks/run.py metadata --out "$BENCH_OUT"
.venv/bin/python benchmarks/run.py micro --out "$BENCH_OUT"
.venv/bin/python benchmarks/run.py replay --out "$BENCH_OUT"
.venv/bin/python benchmarks/run.py risk --out "$BENCH_OUT"
.venv/bin/python benchmarks/run.py ci --out "$BENCH_OUT"
.venv/bin/python benchmarks/run.py soak --out "$BENCH_OUT"
```

Run the soak in another terminal to overlap other checks if desired. It takes at least **1,800 actual wall-clock seconds** and processes 1,800,000 ticks. CI needs permission to bind loopback sockets. Sandbox denial is an infrastructure failure, not a passing test. A changed Python component can be rerun with `ci --group agents|research|ops`; other recorded components are retained.

The explicitly authorized local model download for this evidence run was Qwen 2.5 1.5B, about 986 MB, stored in `runtime/benchmark_models/`. The operational route remains Qwen 2.5 14B. Use a separate terminal for this foreground, loopback-only server:

```bash
mkdir -p runtime/benchmark_model_home runtime/benchmark_models
env -i PATH=/usr/local/bin:/usr/bin:/bin \
  HOME="$PWD/runtime/benchmark_model_home" \
  OLLAMA_MODELS="$PWD/runtime/benchmark_models" \
  OLLAMA_HOST=127.0.0.1:11439 OLLAMA_NO_CLOUD=1 \
  OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
```

Then, from the benchmark terminal with `BENCH_OUT` still set:

```bash
env -i PATH=/usr/local/bin:/usr/bin:/bin \
  HOME="$PWD/runtime/benchmark_model_home" OLLAMA_HOST=127.0.0.1:11439 \
  ollama pull qwen2.5:1.5b
.venv/bin/python benchmarks/run.py ai --out "$BENCH_OUT" \
  --model qwen2.5:1.5b --ollama-url http://127.0.0.1:11439
.venv/bin/python benchmarks/verify_results.py "$BENCH_OUT"
.venv/bin/python benchmarks/write_results.py "$BENCH_OUT"
```

Stop the benchmark server with Ctrl-C in its own terminal afterward. Model weights stay in the ignored runtime cache. Only credential-free loopback AI endpoints are accepted. Models are downloaded explicitly; missing models produce recorded failures/fallbacks. No paid inference service is used.

## Measurement boundaries

* **Five runs per microbenchmark.** `perf_bench` samples 100,000 completed events per stage/run. `latency_regression` samples 1,000,000 per computational stage, 10,000,000 same-thread queue pairs, and 2,000,000 cross-core handoffs per run. Calibration is 100 ms/run; no percentile samples are discarded as warmup.
* **Percentiles and rates.** JSON uses nearest-rank p50/p95/p99. Completed events/sec is `completed_events * 1e9 / elapsed_ns`, never twice the count for push plus pop. Stage wall time includes instrumentation and loop overhead, excluding percentile sorting. The original same-thread uninstrumented **operation-rate** threshold is retained separately and labeled as a legacy gate. All original latency limits remain active; environment limit overrides are not inherited by the runner.
* **Affinity and integrity.** Single-thread microbenchmarks verify a singleton affinity mask. Cross-core workers pin themselves, verify affinity and observed CPUs, and wait behind a release latch before the timer starts. Exposed sysfs package/core IDs must differ. Sent, received, sample counts and FIFO sequence numbers must all match. Fewer than two verifiable physical cores fails the benchmark. The saturated handoff latency includes queue residence and full-ring retry time.
* **The small computational `full_pipeline` benchmark** covers a fake binary payload, fast book, running signals and an order-like structure. It excludes risk/OMS, journaling, networking and broker execution.
* **The actual paper replay** constructs the existing `TradingSystem` and paper gateway. Its path is deterministic normalized synthetic source → engine queue → L2 book → existing basket diagnostic → RiskGate → paper gateway/OMS → fills → positions/P&L and durable journal. The timer includes startup, source generation, processing and shutdown. It excludes external feed decoding, network transport and a broker. No trading-core or connectivity source was edited.
* **Fixture limits.** Eight symbols have constant five-level books (bid ₹100.00, ask ₹100.10), independent per-symbol sequences, and one initial market buy per symbol. The basket diagnostic runs with its ordinary intraday execution profile. All risk limits remain in force. The market/session clock is fixed to a normal synthetic session; all runtime paths are private. This is a feed-processing soak after eight initial fills, not sustained order churn or a market-shock stress test.
* **Independent replay expectations.** Final positions are one share/symbol. Fill prices are 10,010 paise, marks 10,005 paise. Brokerage ₹20 plus 18% GST is 2,360 paise/order; fixture statutory buy charges round to one paise/order. Expected realized P&L is −18,888 paise and unrealized P&L −40 paise. Journals retain ordered business fields and remove only `ts_ns`, `ts_wall_ns`, `fill_ts_ns`. All five complete normalized files must have identical SHA-256 hashes.
* **Risk oracle.** Thirty-four correctness assertions cover invalid quantity/price, quantity/notional/symbol/gross boundaries, outstanding exposure reservations, partial fills, overfills, terminal duplicate fills/acks/cancels, stale book updates and hand-calculated FIFO P&L. Another 100 trials require kill-switch → cancel → flatten → reject-new-order to complete below the existing 100 ms limit. This fixture times the in-process paper path without journal/logger I/O; existing CI also covers operator/API paths. No claim is made that raw nonterminal `on_fill(qty, price)` calls deduplicate without an execution ID.
* **Real AI evaluation.** Sixty frozen synthetic cases span six universe sizes, five quality labels and two signal counts. The real Hermes review agent calls the real ModelRouter/Ollama stack with private, freshly reset dynamic memory and existing static rules. Evaluation-only model overrides are recorded. Temperature is the existing client default 0.1, top-p 0.9, max output 768 tokens; no fixed generation seed is available through this route. Reproduction fixes procedure/inputs/model, not exact generated wording. The first baseline includes cold model loading; the final run uses the loaded model. Every real response is saved, including responses the agent rejects.
* **AI grading.** The frozen rubric tests raw JSON field types for `summary`, `top_risks`, `recommended_next_checks`, `approval_note`, factual fragments for both counts and quality, and explicit activation blocking. A complete correct result must satisfy all of these and avoid fallback. The production boundary additionally requires the exact four fields, nonempty summary/approval note and arrays of strings. Thus a type-valid response with an empty approval note still fails closed. Fallback correctness is reported separately; it never counts as model accuracy. This conservative exact-fragment rubric is not a general semantic judge or an unseen holdout.
* **Isolation.** Subprocess environments are allowlisted. Operational `.env`, credentials, dynamic memory databases, logs and agent outputs are excluded from the private source snapshot. Required static protocols/rules and authorized local reference fixtures are copied with hashes. The venv is linked to the existing interpreter; test binaries are copied. Snapshot fixtures, Python versions, compiler flags, binaries and dirty-source hashes accompany the results. No operational session wrapper or control API is invoked.

## Evidence and failures

The measured run is [`results/20261228T135200Z/`](results/20261228T135200Z/). Its `metadata.json` records the starting commit, dirty checkout, exposed CPU details, OS, compiler, memory and sample sizes. `CMakeCache.txt`, `compile_commands.json`, `python-packages.json`, `snapshot.json`, command records, JSON/JUnit results and raw logs provide the audit trail. `source-manifest.json` records the final benchmark sources and binary hashes. Individual latencies are summarized into per-run raw result rows; tens of millions of individual timestamp samples are not retained.

Failures are retained under `preflight/`, `ci-attempt-1/`, `ci-attempt-2/`, `agent-tests-sandbox-attempt/`, `ai-unavailable-attempt/` and `ai-model-baseline/`. See `failures.json` for exact causes and resolutions. In particular, the model baseline failed the review contract on all 60 cases; the boundary was fixed without relaxing the grading rubric. Test isolation initially omitted static fixtures, the venv link and backtest binary; these were restored. The contract-expiry-dependent unit test now uses a frozen synthetic catalog with its original assertions intact.

The C++/Python **test matrix** was run locally. Hosted dependency audits, full-history secret scans, broker acknowledgments and live-market acceptance were not part of these measurements. The static quote stream and local model test cannot satisfy production promotion gates.

<!-- BEGIN MEASURED RESULTS -->
## Measured results — 20261228T135200Z

Host reported **12th Gen Intel(R) Core(TM) i5-12600K**, 16 allowed logical CPUs; compiler **c++ (Ubuntu 15.2.0-16ubuntu1) 15.2.0**, C++20 Release, DPDK/LTO off. GPU: **unavailable**. Ollama offloaded 29/29 model layers to the GPU (recorded in ollama-server.log). The checkout started at `bea30b77b0dd2a4f19e45be887ff83f03b1984fb` and was dirty. Exact flags, source/binary hashes and exposed topology are recorded with the run. CPU governor, exclusive core ownership and other system activity were not controlled. The soak overlapped the other tests.

The following are **medians of the five per-run percentiles/rates**, not pooled percentiles or production rates:

| Binary / stage | Events/run | p50 ns | p95 ns | p99 ns | Completed events/sec |
|---|---:|---:|---:|---:|---:|
| perf_bench / book_update | 100,000 | 29 | 31 | 45 | 23,078,666 |
| perf_bench / payload_serialization_only | 100,000 | 549 | 575 | 965 | 1,738,358 |
| perf_bench / risk_check | 100,000 | 2,719 | 3,195 | 4,268 | 357,780 |
| perf_bench / spsc_same_thread_pair | 100,000 | 13 | 14 | 15 | 38,724,943 |
| latency_regression / full_pipeline | 1,000,000 | 175 | 179 | 195 | 5,332,633 |
| latency_regression / memory_pool | 1,000,000 | 24 | 25 | 26 | 27,131,914 |
| latency_regression / orderbook_update | 1,000,000 | 19 | 21 | 31 | 31,153,767 |
| latency_regression / signal_calculation | 1,000,000 | 23 | 24 | 29 | 19,786,304 |
| latency_regression / spsc_cross_core_handoff | 2,000,000 | 107,300 | 125,873 | 128,596 | 9,325,418 |
| latency_regression / spsc_same_thread_pair | 10,000,000 | 14 | 16 | 20 | 34,878,032 |
| latency_regression / tick_parse | 1,000,000 | 8 | 9 | 9 | 49,060,783 |

* Paper replay: **5 × 1,000,000 completed synthetic ticks / eight symbols**; median **370,152 ticks/sec**, observed range 364,541–374,127. Each run had eight orders/eight fills, expected positions/P&L and the same normalized journal hash `8dca346e131f87b0a10c533013c068e401c1e708639f2b20b88b0d4aa83bc4bc`.
* Risk/OMS: **134/134 oracle assertions**, including **100/100** cancel/flatten trials below 100 ms. Measured in-process kill-path p50/p95/p99: **6.551/13.527/20.292 µs**.
* Soak: **1800.001 seconds**, **1,800,000 completed ticks**, zero reported drops/book gaps/kill switches; eight initial orders/fills and correct final position/P&L state. Peak process RSS 39,348 KiB is a high-water observation, not a memory-leak proof. Heartbeat sampling began after the soak started; its timestamps show the actual monitoring interval.
* AI: **60 real local Qwen 2.5 1.5B responses**, **0/60 complete correct results**, **1/60 raw field/type-valid outputs**, **60/60 fallbacks**, **60/60 correct fallbacks**. Final warm-model end-to-end p50/p95/p99: **456.95/543.98/552.82 ms**. This failed model-quality evaluation is preserved. The agent now rejects invalid/incomplete reviews; safe fallbacks are not model successes. The initial cold baseline is separate.
* Local CI: **142 C++ tests across all five CI binaries**, **1,394 Python tests**, no final test failures. Hosted security jobs and broker/live acceptance were not run.

Raw evidence: [`verification.json`](results/20261228T135200Z/verification.json), [`summary.json`](results/20261228T135200Z/summary.json), [`agent_outputs.jsonl`](results/20261228T135200Z/agent_outputs.jsonl), [`failures.json`](results/20261228T135200Z/failures.json).

### Evidence-backed XYZ résumé bullets

* Made C++20 paper replay reproducible, verified by five identical 1M-tick runs across eight symbols, by isolating synthetic fixtures and comparing normalized order, fill, position and P&L journals.
* Verified risk/OMS behavior with 134 independent oracle assertions, including 100 cancel/flatten trials below 100 ms, by checking invalid orders, exposure boundaries, duplicates, partial fills and FIFO accounting against expected outcomes.
* Validated a 30-minute synthetic paper-mode session with 1,800,000 completed ticks and zero reported drops, by pacing eight-symbol input and checking final engine state alongside 1,394 Python and 142 C++ tests.
* Made AI reviews fail closed, verified by 60/60 safe fallbacks across 60 real local Qwen 2.5 1.5B responses, by validating JSON contracts and testing empty, malformed and incomplete model responses.
<!-- END MEASURED RESULTS -->
