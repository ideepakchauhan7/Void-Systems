"""Deterministic scorecard for paired, advisory TradingAgents experiments.

The scorecard summarizes run artifacts; it does not make promotion decisions.
Unknown model cost stays unknown, and fixture artifacts are never counted as
live-model evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping


SCHEMA_VERSION = 1
SOURCE_COMMIT = "8b22d43d01d9ddda5d686d093d5385884622f3de"
CONDITIONS = {"market_only", "bull_bear_review"}
RATINGS = {"Buy", "Overweight", "Hold", "Underweight", "Sell", "REVIEW"}
FAILURES = {"timeout", "schema_failure", "error", "input_rejected"}
AUTHORITY = "review_only_no_orders_or_risk_approval"


class ScorecardInputError(ValueError):
    """Run or reviewer input is malformed or inconsistent."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def _number(value: Any, name: str, *, allow_none: bool = False) -> float | None:
    if value is None and allow_none:
        return None
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise ScorecardInputError(f"{name} must be a finite number" + (" or null" if allow_none else ""))
    if value < 0:
        raise ScorecardInputError(f"{name} must be non-negative")
    return float(value)


def _validate_run(run: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(run, Mapping) or run.get("schema_version") != SCHEMA_VERSION:
        raise ScorecardInputError("each run must be a schema_version=1 object")
    if run.get("source_commit") != SOURCE_COMMIT:
        raise ScorecardInputError("run source_commit does not match pinned TradingAgents revision")
    if run.get("authority") != AUTHORITY:
        raise ScorecardInputError("run is missing the advisory-only authority marker")
    if run.get("status") != "ADVISORY_REVIEW":
        raise ScorecardInputError("run status must be ADVISORY_REVIEW")
    experiment = run.get("experiment")
    if not isinstance(experiment, Mapping):
        raise ScorecardInputError("run is missing experiment metadata")
    for key in ("run_id", "case_id"):
        if not isinstance(experiment.get(key), str) or not experiment[key].strip():
            raise ScorecardInputError(f"experiment.{key} is required")
    if experiment.get("condition") not in CONDITIONS:
        raise ScorecardInputError("experiment.condition must be market_only or bull_bear_review")
    if experiment.get("outcome_state") not in {"completed", "abstained", "failed", "input_rejected"}:
        raise ScorecardInputError("experiment.outcome_state is invalid")
    failure = experiment.get("failure_type")
    if failure is not None and failure not in FAILURES:
        raise ScorecardInputError("experiment.failure_type is invalid")
    latency_ms = _number(experiment.get("latency_ms"), "experiment.latency_ms", allow_none=True)
    cost = experiment.get("cost")
    if cost is not None:
        if not isinstance(cost, Mapping) or not isinstance(cost.get("currency"), str) or not cost["currency"]:
            raise ScorecardInputError("experiment.cost must include amount and currency")
        if not isinstance(cost.get("basis"), str) or not cost["basis"]:
            raise ScorecardInputError("experiment.cost must include its measurement basis")
        cost = {"amount": _number(cost.get("amount"), "experiment.cost.amount"),
                "currency": cost["currency"], "basis": cost["basis"]}
    rating = run.get("rating")
    if rating not in RATINGS:
        raise ScorecardInputError("run rating is invalid")
    if bool(run.get("abstained")) != (rating == "REVIEW"):
        raise ScorecardInputError("abstained must agree with REVIEW rating")
    snapshot_hash = run.get("snapshot_sha256")
    if snapshot_hash is not None and (not isinstance(snapshot_hash, str) or len(snapshot_hash) != 64 or
                                      any(ch not in "0123456789abcdef" for ch in snapshot_hash.lower())):
        raise ScorecardInputError("snapshot_sha256 must be a SHA-256 hex digest or null")
    models = run.get("models")
    if not isinstance(models, Mapping) or not isinstance(models.get("quick"), str) or not models["quick"] or \
            not isinstance(models.get("deep"), str) or not models["deep"]:
        raise ScorecardInputError("run must identify its quick and deep model versions")
    prompt_version = run.get("prompt_version")
    if not isinstance(prompt_version, str) or not prompt_version.strip():
        raise ScorecardInputError("run must identify its prompt version")
    if not isinstance(run.get("abstained"), bool):
        raise ScorecardInputError("abstained must be a boolean")
    if experiment.get("evidence_mode") not in {"live_model", "test_fixture", "not_run"}:
        raise ScorecardInputError("experiment.evidence_mode is invalid")
    if experiment["evidence_mode"] == "live_model" and (latency_ms is None or snapshot_hash is None):
        raise ScorecardInputError("live-model runs require measured latency and a snapshot hash")
    if experiment["evidence_mode"] == "live_model" and experiment.get("latency_scope") != "graph_construct_and_propagate_wall_time":
        raise ScorecardInputError("live-model runs must declare the measured latency scope")
    if experiment["outcome_state"] == "failed" and failure not in {"timeout", "schema_failure", "error"}:
        raise ScorecardInputError("failed runs require timeout, schema_failure, or error")
    if experiment["outcome_state"] == "input_rejected" and failure != "input_rejected":
        raise ScorecardInputError("input-rejected runs require failure_type=input_rejected")
    return {
        "run_id": experiment["run_id"], "case_id": experiment["case_id"],
        "condition": experiment["condition"], "outcome_state": experiment["outcome_state"],
        "failure_type": failure, "rating": rating, "abstained": rating == "REVIEW",
        "latency_ms": latency_ms, "cost": cost, "snapshot_sha256": snapshot_hash,
        "evidence_mode": experiment["evidence_mode"], "models": dict(models),
        "prompt_version": prompt_version, "source_commit": run["source_commit"],
    }


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    lower = math.floor(position)
    upper = math.ceil(position)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _latency_summary(values: list[float]) -> dict[str, Any]:
    return {
        "n": len(values),
        "mean_ms": statistics.fmean(values) if values else None,
        "p50_ms": _percentile(values, 0.50),
        "p95_ms": _percentile(values, 0.95),
        "max_ms": max(values) if values else None,
    }


def build_scorecard(runs: Iterable[Mapping[str, Any]], reviews: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """Validate run artifacts and produce deterministic paired metrics."""
    normalized = [_validate_run(run) for run in runs]
    if not normalized:
        raise ScorecardInputError("at least one run artifact is required")
    ids = [run["run_id"] for run in normalized]
    if len(ids) != len(set(ids)):
        raise ScorecardInputError("run_id values must be unique")

    run_by_id = {run["run_id"]: run for run in normalized}
    review_rows: list[dict[str, str]] = []
    seen_reviews: set[tuple[str, str]] = set()
    for review in reviews:
        if not isinstance(review, Mapping) or review.get("schema_version") != SCHEMA_VERSION:
            raise ScorecardInputError("each reviewer annotation must be a schema_version=1 object")
        run_id, reviewer_id, rating = review.get("run_id"), review.get("reviewer_id"), review.get("rating")
        if run_id not in run_by_id:
            raise ScorecardInputError("review annotation references an unknown run_id")
        if not isinstance(reviewer_id, str) or not reviewer_id.strip() or rating not in RATINGS:
            raise ScorecardInputError("reviewer_id and valid rating are required")
        key = (run_id, reviewer_id)
        if key in seen_reviews:
            raise ScorecardInputError("duplicate reviewer annotation for a run")
        seen_reviews.add(key)
        review_rows.append({"run_id": run_id, "reviewer_id": reviewer_id, "rating": rating})

    by_case_condition: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for run in normalized:
        slot = by_case_condition[run["case_id"]]
        if run["condition"] in slot:
            raise ScorecardInputError("only one run per case and condition is allowed per scorecard")
        slot[run["condition"]] = run

    paired: list[dict[str, Any]] = []
    for case_id, conditions in sorted(by_case_condition.items()):
        if set(conditions) != CONDITIONS:
            continue
        baseline, debated = conditions["market_only"], conditions["bull_bear_review"]
        if baseline["snapshot_sha256"] != debated["snapshot_sha256"]:
            raise ScorecardInputError(f"paired conditions use different snapshots for case {case_id}")
        if baseline["models"] != debated["models"]:
            raise ScorecardInputError(f"paired conditions use different model versions for case {case_id}")
        if baseline["prompt_version"] != debated["prompt_version"]:
            raise ScorecardInputError(f"paired conditions use different prompt versions for case {case_id}")
        paired.append({
            "case_id": case_id,
            "snapshot_sha256": baseline["snapshot_sha256"],
            "market_only_rating": baseline["rating"],
            "bull_bear_review_rating": debated["rating"],
            "rating_changed": baseline["rating"] != debated["rating"],
            "abstention_changed": baseline["abstained"] != debated["abstained"],
        })

    votes_by_run: dict[str, list[str]] = defaultdict(list)
    for review in review_rows:
        votes_by_run[review["run_id"]].append(review["rating"])
    pairwise_agreements: list[float] = []
    consensus_matches: list[float] = []
    for run in normalized:
        votes = votes_by_run.get(run["run_id"], [])
        if len(votes) >= 2:
            n_pairs = len(votes) * (len(votes) - 1) / 2
            matches = sum(votes[i] == votes[j] for i in range(len(votes)) for j in range(i + 1, len(votes)))
            pairwise_agreements.append(matches / n_pairs)
        if len(votes) >= 2:
            counts = Counter(votes)
            top = max(counts.values())
            consensus = {rating for rating, count in counts.items() if count == top}
            if len(consensus) == 1:
                consensus_matches.append(float(run["rating"] in consensus))

    live_runs = [r for r in normalized if r["evidence_mode"] == "live_model"]
    latencies = [r["latency_ms"] for r in live_runs if r["latency_ms"] is not None]
    priced: dict[str, list[float]] = defaultdict(list)
    for run in live_runs:
        if run["cost"] is not None:
            priced[run["cost"]["currency"]].append(run["cost"]["amount"])
    failure_counts = Counter(r["failure_type"] for r in live_runs if r["failure_type"] is not None)
    cost_known = sum(r["cost"] is not None for r in live_runs)
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "source_commit": SOURCE_COMMIT,
        "status": "MEASURED" if live_runs else "PREPARATION_ONLY",
        "run_count": len(normalized),
        "live_model_run_count": len(live_runs),
        "test_fixture_run_count": sum(r["evidence_mode"] == "test_fixture" for r in normalized),
        "not_run_count": sum(r["evidence_mode"] == "not_run" for r in normalized),
        "paired_case_count": len(paired),
        "pairs": paired,
        "rating_change_rate": (sum(p["rating_changed"] for p in paired) / len(paired)) if paired else None,
        "abstention_change_rate": (sum(p["abstention_changed"] for p in paired) / len(paired)) if paired else None,
        "abstention_rate": (sum(r["abstained"] for r in live_runs) / len(live_runs)) if live_runs else None,
        "failure_counts": {k: failure_counts.get(k, 0) for k in sorted(FAILURES)},
        "timeout_rate": failure_counts.get("timeout", 0) / len(live_runs) if live_runs else None,
        "schema_failure_rate": failure_counts.get("schema_failure", 0) / len(live_runs) if live_runs else None,
        "latency": _latency_summary(latencies),
        "cost": {
            "known_run_count": cost_known,
            "unknown_run_count": len(live_runs) - cost_known,
            "totals_by_currency": {currency: sum(values) for currency, values in sorted(priced.items())},
        },
        "reviewer_agreement": {
            "pairwise_exact_agreement": statistics.fmean(pairwise_agreements) if pairwise_agreements else None,
            "runs_with_multiple_reviewers": len(pairwise_agreements),
            "model_vs_unanimous_or_majority": statistics.fmean(consensus_matches) if consensus_matches else None,
            "runs_with_unambiguous_reviewer_consensus": len(consensus_matches),
            "method": "raw exact-rating agreement; no chance correction",
        },
        "models": sorted({json.dumps(r["models"], sort_keys=True) for r in live_runs}),
        "prompt_versions": sorted({r["prompt_version"] for r in live_runs}),
        "evidence_mode_counts": dict(sorted(Counter(r["evidence_mode"] for r in normalized).items())),
    }
    manifest = {
        "runs": sorted(normalized, key=lambda r: r["run_id"]),
        "reviews": sorted(review_rows, key=lambda r: (r["run_id"], r["reviewer_id"])),
    }
    payload["input_manifest_sha256"] = hashlib.sha256(_canonical(manifest)).hexdigest()
    payload["scorecard_sha256"] = hashlib.sha256(_canonical(payload)).hexdigest()
    return payload


def _read_json_artifacts(root: Path) -> list[dict[str, Any]]:
    artifacts = []
    for path in sorted(root.glob("*.json")):
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ScorecardInputError(f"cannot parse run artifact {path.name}") from exc
        if isinstance(artifact, dict) and "experiment" in artifact:
            artifacts.append(artifact)
    return artifacts


def _read_jsonl(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return []
    rows = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ScorecardInputError(f"invalid JSONL at {path.name}:{line_no}") from exc
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path, help="directory containing adapter JSON artifacts")
    parser.add_argument("--reviews", type=Path, help="optional reviewer annotations JSONL")
    parser.add_argument("--output", required=True, type=Path, help="scorecard JSON output path")
    args = parser.parse_args(argv)
    if not args.run_dir.is_dir():
        parser.error("--run-dir must be an existing directory")
    scorecard = build_scorecard(_read_json_artifacts(args.run_dir), _read_jsonl(args.reviews))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(_canonical(scorecard) + b"\n")
    print(json.dumps({"status": scorecard["status"], "run_count": scorecard["run_count"],
                      "live_model_run_count": scorecard["live_model_run_count"],
                      "paired_case_count": scorecard["paired_case_count"],
                      "output": str(args.output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
