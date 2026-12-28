"""Verify evidence consistency independently of the measurement loops."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path
import xml.etree.ElementTree as ET


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(Path(path).read_text())


def validate_micro(rows, counts):
    require(len(rows) == len(counts) * 5, "incomplete stage/run matrix")
    seen = set()
    for row in rows:
        key = (row["stage"], row["run"])
        require(key not in seen and row["run"] in range(1, 6), "duplicate or invalid run")
        seen.add(key)
        expected = counts[row["stage"]]
        require(row["completed_events"] == row["samples"] == expected, "completed count mismatch")
        require(0 <= row["p50_ns"] <= row["p95_ns"] <= row["p99_ns"], "invalid percentiles")
        require(row["elapsed_ns"] > 0, "invalid elapsed time")
        rate = row["completed_events"] * 1e9 / row["elapsed_ns"]
        require(abs(row["completed_events_per_sec"] - rate) <= max(1e-6, rate * 1e-12), "throughput inconsistent with completed events")
        if row["stage"] == "spsc_cross_core_handoff":
            require(row["sent"] == row["received"] == expected and row["sequence_mismatches"] == 0, "queue integrity failure")
            require(row["affinity_verified"] and row["producer_cpu"] != row["consumer_cpu"], "unverified thread affinity")
            require((row["producer_package"], row["producer_physical_core"]) !=
                    (row["consumer_package"], row["consumer_physical_core"]), "SMT siblings do not prove cross-core affinity")
    return len(rows)


def verify(out, allow_pending=False):
    result = {"schema": "void-evidence-verification-v1", "checks": {}, "pending": []}
    def command_passed(name):
        require(load(out / (name + ".command.json"))["exit_code"] == 0, name + " command failed")
    perf = load(out / "perf_bench.json")
    latency = load(out / "latency_regression.json")
    validate_micro(perf, dict.fromkeys(["spsc_same_thread_pair", "book_update", "risk_check", "payload_serialization_only"], 100000))
    stages = dict.fromkeys(["tick_parse", "orderbook_update", "signal_calculation", "memory_pool", "full_pipeline"], 1000000)
    stages.update(spsc_same_thread_pair=10000000, spsc_cross_core_handoff=2000000)
    validate_micro(latency, stages)
    command_passed("perf_bench"); command_passed("latency_regression")
    result["checks"]["micro_run_records"] = len(perf) + len(latency)
    hashes = set()
    for i in range(1, 6):
        command_passed(f"replay-{i}")
        path = out / f"replay-{i}"
        r = load(path / "result.json"); normalized = load(path / "normalized.json")
        require(r["correct"] and r["ticks_completed"] == r["ticks_requested"] == 1000000, "replay count/correctness failure")
        require(normalized["orders"] == normalized["fills"] == 8, "replay order path not exercised")
        require(normalized["realized_paise"] == -18888 and normalized["unrealized_paise"] == -40, "replay P&L oracle failure")
        require(normalized["positions"] == {f"SIM_BENCH_{j}": 1 for j in range(8)}, "replay position oracle failure")
        fills = [e for e in normalized["events"] if e["event"] == "fill"]
        require(len(fills) == 8 and {f["client_order_id"] for f in fills} == set(range(1, 9)), "replay duplicate/missing fill")
        require(all(f["fill_qty"] == 1 and f["fill_price"] == 10010 for f in fills), "replay fill oracle failure")
        hashes.add(hashlib.sha256((path / "normalized.json").read_bytes()).hexdigest())
    require(len(hashes) == 1, "nondeterministic normalized replay")
    result["checks"]["replay_normalized_sha256"] = next(iter(hashes))
    risk = load(out / "risk_oms.json")
    command_passed("risk_oms")
    require(risk["total"] == len(risk["cases"]) == 134 and risk["failed"] == 0, "risk cases incomplete")
    require(all(r["passed"] and r["actual"] == r["expected"] for r in risk["cases"]), "risk oracle failure")
    result["checks"]["risk_checks"] = risk["total"]
    ci = load(out / "ci_summary.json")
    require(ci["passed"] and all(r["exit_code"] == 0 for r in ci["commands"]), "CI matrix failed")
    cpp_tests = {}
    for binary in ("prod_core_tests", "test_fair_value_calc", "test_regime_filter", "test_slippage_model", "test_india_transaction_costs"):
        command_passed("ci-cpp-" + binary)
        counts = re.findall(r"\[\s+PASSED\s+\]\s+(\d+)\s+tests?\.", (out / ("ci-cpp-" + binary + ".log")).read_text())
        require(len(counts) == 1 and int(counts[0]) > 0, "missing C++ test count")
        cpp_tests[binary] = int(counts[0])
    result["checks"]["cpp_passed"] = cpp_tests
    python_tests = {}
    for path in sorted(out.glob("ci-python-*.xml")):
        suites = ET.parse(path).getroot().iter("testsuite")
        total = 0
        for suite in suites:
            require(int(suite.get("failures", 0)) == int(suite.get("errors", 0)) == 0, "pytest failures/errors")
            total += int(suite.get("tests", 0)) - int(suite.get("skipped", 0))
        require(total > 0, "empty pytest group")
        python_tests[path.stem] = total
    require(all("ci-python-" + g in python_tests for g in ("research", "agents", "ops")), "missing Python matrix component")
    result["checks"]["python_passed"] = python_tests
    for name in ("agent_summary.json", "soak/result.json"):
        if not (out / name).exists():
            result["pending"].append(name)
    if (out / "agent_summary.json").exists():
        summary = load(out / "agent_summary.json")
        rows = [json.loads(line) for line in (out / "agent_outputs.jsonl").read_text().splitlines()]
        require(len(rows) == summary["scenarios"] == 60, "incomplete AI sample")
        for field, key in [("real_model_outputs", "real_model_output"), ("correct_results", "correct"),
                           ("structured_output_valid", "structured_output_valid"), ("fallbacks", "fallback")]:
            require(sum(bool(r[key]) for r in rows) == summary[field], "AI totals inconsistent")
        if summary["real_model_outputs"] < 60:
            result["pending"].append("60 real model outputs")
        result["checks"]["ai"] = {key: summary[key] for key in ("real_model_outputs", "correct_results", "structured_output_valid", "fallbacks")}
    if (out / "soak/result.json").exists():
        soak = load(out / "soak/result.json")
        require(soak["correct"] and soak["duration_verified"] and soak["elapsed_ns"] >= 1800e9, "soak duration/correctness failure")
        require(soak["ticks_completed"] == soak["ticks_requested"] == 1800000, "soak tick count failure")
        require(soak["dropped_messages"] == soak["book_gaps"] == soak["kill_switches"] == 0, "soak operational failure")
        reference = load(out / "replay-1/normalized.json")
        actual = load(out / "soak/normalized.json")
        reference.pop("messages"); actual.pop("messages")
        require(actual == reference, "soak business state differs from replay oracle")
        if (out / "soak_heartbeat_samples.jsonl").exists():
            observed = [json.loads(line) for line in (out / "soak_heartbeat_samples.jsonl").read_text().splitlines()]
            active = [r for r in observed if not r["completed"]]
            require(active and all(r["age_ns"] is not None and 0 <= r["age_ns"] < 15e9 for r in active), "observed soak heartbeat stale/missing")
            result["checks"]["soak_heartbeat_observations"] = len(observed)
        for path in (out / "soak/logs").glob("*.log"):
            for line in path.read_text().splitlines():
                record = json.loads(line)
                require(record.get("level") not in {"ERROR", "CRITICAL"}, "soak engine logged an error")
        result["checks"]["soak_seconds"] = soak["elapsed_ns"] / 1e9
    require(allow_pending or not result["pending"], "incomplete suite: " + ", ".join(result["pending"]))
    result["complete"] = not result["pending"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--allow-pending", action="store_true")
    args = parser.parse_args()
    result = verify(args.out, args.allow_pending)
    (args.out / "verification.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result, sort_keys=True))
