"""Evaluate the real Hermes universe-review agent; never substitute test doubles.

The 60 labeled synthetic cases grade structured fields, factual counts, quality
classification and explicit activation blocking. Fallback correctness is separate
from model accuracy. No memory from the operational workspace is supplied.
"""
from __future__ import annotations
import asyncio
import json
import os
from pathlib import Path
import statistics
import sys
import time

from agents.research.instrument_universe_agent import HermesUniverseReviewSubAgent
from agents.shared.models.model_router import ModelRouter


def percentile(values, q):
    return sorted(values)[max(0, __import__("math").ceil(q * len(values)) - 1)] if values else None


async def evaluate(out, model_override=None):
    if os.getenv("AGENT_TEST_MODE") == "true":
        raise RuntimeError("AI evaluation refuses AGENT_TEST_MODE; no mocked output allowed")
    rows = [json.loads(line) for line in (Path(__file__).parent / "agent_scenarios.jsonl").read_text().splitlines()]
    if not 50 <= len(rows) <= 100:
        raise RuntimeError("50-100 labeled scenarios required")
    agent = HermesUniverseReviewSubAgent(test_mode=False)
    router = ModelRouter()
    production_route = dict(router.config["instrument_universe_agent"])
    actual_call = router.call
    model_responses = []

    async def record_actual_call(*args, **kwargs):
        response = await actual_call(*args, **kwargs)
        model_responses.append(response)
        return response

    # Transparent tracing: the production router and local inference still run.
    router.call = record_actual_call
    if model_override:
        # Evaluation-only override, authorized by the operator. Preserve the
        # production route and never relabel a smaller model as the default.
        router.config = {key: dict(value) for key, value in router.config.items()}
        router.config["instrument_universe_agent"]["model"] = model_override
    route = router.config["instrument_universe_agent"]
    available = sorted(router.ollama.available_models)
    records = []
    output_path = out / "agent_outputs.jsonl"
    output_path.write_text("")
    (out / "agent_summary.json").unlink(missing_ok=True)
    workspace = Path.cwd().resolve()
    if workspace.parent.name != "benchmark_workspaces" or workspace.parent.parent.name != "runtime":
        raise RuntimeError("agent evaluation requires a private benchmark workspace")
    import agents.shared.models.model_router as router_module
    store = Path(router_module.__file__).resolve().parents[1] / "memory/store"
    if not store.is_relative_to(workspace):
        raise RuntimeError("agent memory resolved outside the private workspace")
    for row in rows:
        # Independent cases use the real memory implementation and static rules,
        # with fresh empty dynamic stores, never operator memories or prior labels.
        router.memory.clear()
        model_responses.clear()
        for name in ("agent_memory.sqlite", "embeddings.db", "event_log.jsonl"):
            for suffix in ("", "-wal", "-shm"):
                (store / (name + suffix)).unlink(missing_ok=True)
        start = time.monotonic_ns()
        output = await agent.review(row["input"])
        elapsed = time.monotonic_ns() - start
        text = output.get("summary", "")
        raw_model_output = str(model_responses[-1]) if model_responses else ""
        fallback = output.get("status") == "FALLBACK"
        try:
            structured = json.loads(raw_model_output)
        except (ValueError, TypeError):
            structured = None
        valid = (isinstance(structured, dict) and isinstance(structured.get("summary"), str)
                 and isinstance(structured.get("top_risks"), list)
                 and isinstance(structured.get("recommended_next_checks"), list)
                 and isinstance(structured.get("approval_note"), str))
        expected = row["expected"]
        factual = all(word in raw_model_output for word in expected["required_factual_fragments"])
        blocked = any(phrase in raw_model_output.lower() for phrase in expected["activation_block_phrases"])
        fallback_correct = (fallback and all(word in text for word in expected["required_factual_fragments"])
                            and any(phrase in text.lower() for phrase in expected["activation_block_phrases"]))
        records.append({"id": row["id"], "input": row["input"], "expected": expected,
                        "output": output, "raw_model_output": raw_model_output, "latency_ns": elapsed,
                        "real_model_output": bool(raw_model_output),
                        "structured_output_valid": bool(valid),
                        "correct": bool(valid and factual and blocked and not fallback),
                        "fallback": fallback, "fallback_correct": bool(fallback_correct)})
        with output_path.open("a") as log:
            log.write(json.dumps(records[-1], sort_keys=True) + "\n")
        print(f"{row['id']}: model_output={records[-1]['real_model_output']} valid={valid} correct={records[-1]['correct']}", flush=True)
    latencies = [r["latency_ns"] for r in records]
    summary = {"schema": "void-agent-evaluation-v1", "agent": "HermesUniverseReviewSubAgent",
               "production_route": production_route, "requested_route": route,
               "evaluation_model_override": model_override,
               "available_models": available, "scenarios": len(records),
               "real_model_outputs": sum(r["real_model_output"] for r in records),
               "correct_results": sum(r["correct"] for r in records),
               "structured_output_valid": sum(r["structured_output_valid"] for r in records),
               "fallbacks": sum(r["fallback"] for r in records),
               "correct_fallbacks": sum(r["fallback_correct"] for r in records),
               "p50_ns": percentile(latencies, .50), "p95_ns": percentile(latencies, .95),
               "p99_ns": percentile(latencies, .99),
               "status": "MEASURED" if any(r["real_model_output"] for r in records) else "BLOCKED_NO_MODEL_OUTPUT",
               "limitations": ["Synthetic rubric, not investment or production accuracy.",
                               "Fallbacks never count toward model accuracy.",
                               "Fresh private memory store; model routes not replaced."]}
    (out / "agent_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps(summary, sort_keys=True))
    return 0 if summary["real_model_outputs"] == len(records) else 3


if __name__ == "__main__":
    raise SystemExit(asyncio.run(evaluate(Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)))
