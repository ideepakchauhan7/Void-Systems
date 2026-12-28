"""Write measured tables and résumé claims only from complete verified evidence."""
import json
from pathlib import Path
import statistics
import sys
if __package__:
    from .verify_results import verify
else:
    from verify_results import verify


def load(path):
    return json.loads(path.read_text())


def replace_section(path, start, end, body):
    text = path.read_text()
    section = start + "\n" + body.rstrip() + "\n" + end
    if start in text:
        before, rest = text.split(start, 1)
        _, after = rest.split(end, 1)
        text = before + section + after
    else:
        text = text.rstrip() + "\n\n" + section + "\n"
    path.write_text(text)


def main(out):
    verification = verify(out)
    root = Path(__file__).resolve().parents[1]
    metadata = load(out / "metadata.json")
    cpu_line = next((line.split(":", 1)[1].strip() for line in metadata["cpu"].splitlines() if line.startswith("Model name:")), "see metadata")
    offload = metadata.get("model_gpu_offload", "GPU offload details not recorded")
    replay = [load(out / f"replay-{i}/result.json") for i in range(1, 6)]
    soak = load(out / "soak/result.json")
    agent = load(out / "agent_summary.json")
    risk = json.loads((out / "risk_oms.log").read_text().splitlines()[0])
    python_total = sum(verification["checks"]["python_passed"].values())
    cpp_total = sum(verification["checks"]["cpp_passed"].values())
    rate = statistics.median(r["completed_events_per_sec"] for r in replay)
    summary = {"verification": verification, "replay_median_completed_ticks_per_sec": rate,
               "soak": soak, "agent": agent, "risk_latency": risk,
               "cpp_tests_passed": cpp_total, "python_tests_passed": python_total}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    table = ["| Binary / stage | Events/run | p50 ns | p95 ns | p99 ns | Completed events/sec |",
             "|---|---:|---:|---:|---:|---:|"]
    for name in ("perf_bench", "latency_regression"):
        rows = load(out / (name + ".json"))
        for stage in sorted({r["stage"] for r in rows}):
            selected = [r for r in rows if r["stage"] == stage]
            med = lambda key: statistics.median(r[key] for r in selected)
            table.append(f"| {name} / {stage} | {selected[0]['completed_events']:,} | {med('p50_ns'):,.0f} | {med('p95_ns'):,.0f} | {med('p99_ns'):,.0f} | {med('completed_events_per_sec'):,.0f} |")
    link = out.relative_to(root / "benchmarks").as_posix()
    measured = f"""## Measured results — {out.name}

Host reported **{cpu_line}**, {len(metadata['affinity'])} allowed logical CPUs; compiler **{metadata['compiler'].splitlines()[0]}**, C++20 Release, DPDK/LTO off. GPU: **{metadata.get('gpu_inventory', 'see ollama-server.log')}**. {offload}. The checkout started at `{metadata['commit']}` and was dirty. Exact flags, source/binary hashes and exposed topology are recorded with the run. CPU governor, exclusive core ownership and other system activity were not controlled. The soak overlapped the other tests.

The following are **medians of the five per-run percentiles/rates**, not pooled percentiles or production rates:

{chr(10).join(table)}

* Paper replay: **5 × 1,000,000 completed synthetic ticks / eight symbols**; median **{rate:,.0f} ticks/sec**, observed range {min(r['completed_events_per_sec'] for r in replay):,.0f}–{max(r['completed_events_per_sec'] for r in replay):,.0f}. Each run had eight orders/eight fills, expected positions/P&L and the same normalized journal hash `{verification['checks']['replay_normalized_sha256']}`.
* Risk/OMS: **134/134 oracle assertions**, including **100/100** cancel/flatten trials below 100 ms. Measured in-process kill-path p50/p95/p99: **{risk['p50_ns']/1000:.3f}/{risk['p95_ns']/1000:.3f}/{risk['p99_ns']/1000:.3f} µs**.
* Soak: **{soak['elapsed_ns']/1e9:.3f} seconds**, **{soak['ticks_completed']:,} completed ticks**, zero reported drops/book gaps/kill switches; eight initial orders/fills and correct final position/P&L state. Peak process RSS {soak['max_rss_kib']:,} KiB is a high-water observation, not a memory-leak proof. Heartbeat sampling began after the soak started; its timestamps show the actual monitoring interval.
* AI: **60 real local Qwen 2.5 1.5B responses**, **{agent['correct_results']}/60 complete correct results**, **{agent['structured_output_valid']}/60 raw field/type-valid outputs**, **{agent['fallbacks']}/60 fallbacks**, **{agent['correct_fallbacks']}/60 correct fallbacks**. Final warm-model end-to-end p50/p95/p99: **{agent['p50_ns']/1e6:.2f}/{agent['p95_ns']/1e6:.2f}/{agent['p99_ns']/1e6:.2f} ms**. This failed model-quality evaluation is preserved. The agent now rejects invalid/incomplete reviews; safe fallbacks are not model successes. The initial cold baseline is separate.
* Local CI: **{cpp_total} C++ tests across all five CI binaries**, **{python_total:,} Python tests**, no final test failures. Hosted security jobs and broker/live acceptance were not run.

Raw evidence: [`verification.json`]({link}/verification.json), [`summary.json`]({link}/summary.json), [`agent_outputs.jsonl`]({link}/agent_outputs.jsonl), [`failures.json`]({link}/failures.json).

### Evidence-backed XYZ résumé bullets

* Made C++20 paper replay reproducible, verified by five identical 1M-tick runs across eight symbols, by isolating synthetic fixtures and comparing normalized order, fill, position and P&L journals.
* Verified risk/OMS behavior with 134 independent oracle assertions, including 100 cancel/flatten trials below 100 ms, by checking invalid orders, exposure boundaries, duplicates, partial fills and FIFO accounting against expected outcomes.
* Validated a 30-minute synthetic paper-mode session with {soak['ticks_completed']:,} completed ticks and zero reported drops, by pacing eight-symbol input and checking final engine state alongside {python_total:,} Python and {cpp_total} C++ tests.
* Made AI reviews fail closed, verified by {agent['correct_fallbacks']}/{agent['fallbacks']} safe fallbacks across {agent['scenarios']} real local Qwen 2.5 1.5B responses, by validating JSON contracts and testing empty, malformed and incomplete model responses.
"""
    replace_section(root / "benchmarks/README.md", "<!-- BEGIN MEASURED RESULTS -->", "<!-- END MEASURED RESULTS -->", measured)
    root_body = f"""## Measured benchmark results

The local 1.5B AI model failed all 60 complete-review checks; these results support a fail-closed validation claim, not an AI-accuracy claim.

| Check | Observed result |
|---|---|
| Deterministic paper replay | Five 1M-tick / eight-symbol runs; identical normalized orders, fills, positions and P&L; median {rate:,.0f} completed synthetic ticks/sec |
| Risk/OMS | 134/134 oracle assertions; 100 kill/cancel/flatten trials below 100 ms |
| Paper soak | {soak['elapsed_ns']/1e9:.3f}s; {soak['ticks_completed']:,} ticks; zero reported drops |
| Real local AI | 60 responses; {agent['correct_results']} complete correct reviews; {agent['structured_output_valid']} field/type-valid output; {agent['correct_fallbacks']} safe fallbacks |
| Local CI | {cpp_total} C++ tests and {python_total:,} Python tests passed |

These are local synthetic measurements with eight initial fills, not production capacity or live-readiness evidence. Hardware, compiler flags, five-run p50/p95/p99 tables, limitations, commands, raw JSON, failed attempts and XYZ résumé bullets are in [benchmarks/README.md](benchmarks/README.md).
"""
    replace_section(root / "README.md", "<!-- BEGIN RESUME BENCHMARK RESULTS -->", "<!-- END RESUME BENCHMARK RESULTS -->", root_body)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
