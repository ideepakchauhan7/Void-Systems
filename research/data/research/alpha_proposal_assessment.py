"""Link frozen alpha proposals to VOID's deterministic backtest and ranker evidence.

This module deliberately does not evaluate proposal expressions. A family-specific
research runner must produce an ordinary ``bar_backtester`` evidence document and
run the existing candidate ranker first. This boundary verifies that the resulting
artifacts identify the exact frozen proposal and that the ranker used clean data.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path


ANALYTICS_ROOT = Path("research/data/analytics")
SCHEMA_VERSION = 1


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _valid_batch(batch: object) -> bool:
    if (not isinstance(batch, dict) or batch.get("schema_version") != SCHEMA_VERSION
            or not isinstance(batch.get("proposals"), list)
            or len(batch["proposals"]) > 10
            or batch.get("proposal_count") != len(batch["proposals"])):
        return False
    supplied = batch.get("batch_hash")
    payload = {key: value for key, value in batch.items() if key != "batch_hash"}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return isinstance(supplied, str) and hashlib.sha256(canonical.encode("utf-8")).hexdigest() == supplied


def _under_analytics(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def _proposal_row(proposal: dict, batch: dict, artifacts: dict,
                  *, data_quality: dict, analytics_root: Path) -> dict:
    proposal_id = proposal["proposal_id"]
    base = {"proposal_id": proposal_id, "expression": proposal["expression"],
            "batch_hash": batch["batch_hash"]}
    if data_quality.get("classification") != "RESEARCH_CLEAN" or data_quality.get("alpha_allowed") is not True:
        return {**base, "status": "BLOCKED_DATA_QUALITY",
                "reason": "Current platform data quality is not RESEARCH_CLEAN with alpha_allowed=true."}

    pair = artifacts.get(proposal_id)
    if not isinstance(pair, dict) or not pair.get("evidence_path") or not pair.get("ranker_report_path"):
        return {**base, "status": "PENDING_BACKTEST_AND_RANKER",
                "reason": "A family-specific deterministic backtest and candidate-ranker report are required."}

    evidence_path = Path(pair["evidence_path"])
    ranker_path = Path(pair["ranker_report_path"])
    if not _under_analytics(evidence_path, analytics_root) or not evidence_path.is_file():
        return {**base, "status": "BLOCKED_INVALID_EVIDENCE_PATH",
                "reason": "Backtest evidence must exist under the approved research analytics directory."}
    evidence = _read_json(evidence_path)
    provenance = evidence.get("proposal_provenance") if isinstance(evidence, dict) else None
    expected_expression_hash = hashlib.sha256(proposal["expression"].encode("utf-8")).hexdigest()
    if (not isinstance(evidence, dict) or evidence.get("engine") != "data.research.bar_backtester"
            or evidence.get("alpha_name") != proposal_id
            or not isinstance(provenance, dict)
            or provenance.get("batch_hash") != batch["batch_hash"]
            or provenance.get("proposal_id") != proposal_id
            or provenance.get("expression_sha256") != expected_expression_hash):
        return {**base, "status": "BLOCKED_EVIDENCE_MISMATCH",
                "reason": "Evidence must be a bar_backtester result linked to this exact proposal, expression, and frozen batch."}
    if not ranker_path.is_file():
        return {**base, "status": "PENDING_RANKER",
                "reason": "Candidate-ranker report is missing."}
    ranked = _read_json(ranker_path)
    if isinstance(ranked, dict) and ranked.get("status") == "BLOCKED_DATA_QUALITY":
        return {**base, "status": "BLOCKED_DATA_QUALITY",
                "reason": "The deterministic candidate ranker reports a data-quality block."}
    if not isinstance(ranked, list):
        return {**base, "status": "BLOCKED_INVALID_RANKER_REPORT",
                "reason": "Candidate-ranker report is missing or malformed."}
    row = next((item for item in ranked if isinstance(item, dict)
                and item.get("alpha_name") == proposal_id), None)
    if not row or Path(str(row.get("source", ""))).resolve() != evidence_path.resolve():
        return {**base, "status": "BLOCKED_RANKER_EVIDENCE_MISMATCH",
                "reason": "Ranker report does not contain this proposal's exact evidence document."}
    if row.get("source_sha256") != _sha256(evidence_path):
        return {**base, "status": "BLOCKED_RANKER_EVIDENCE_MISMATCH",
                "reason": "Ranker report must attest to the exact current evidence SHA-256."}
    if (row.get("data_quality", {}).get("global_platform", {}).get("classification") != "RESEARCH_CLEAN"
            or row.get("data_quality", {}).get("global_platform", {}).get("alpha_allowed") is not True):
        return {**base, "status": "BLOCKED_DATA_QUALITY",
                "reason": "The candidate-ranker row does not attest to RESEARCH_CLEAN platform quality."}

    recommendation = row.get("recommendation")
    status = ("PAPER_ELIGIBLE_REQUIRES_REVIEW" if recommendation == "PAPER_TRADE"
              else "REJECTED" if recommendation == "REJECT" else "MORE_RESEARCH")
    return {**base, "status": status, "ranker_recommendation": recommendation,
            "evidence_path": str(evidence_path), "evidence_sha256": _sha256(evidence_path),
            "ranker_report_path": str(ranker_path), "ranker_report_sha256": _sha256(ranker_path),
            "failed_gates": row.get("failed_gates", []),
            "requires_your_approval": True}


def assess_frozen_batch(*, batch_path: str | Path, data_quality_path: str | Path,
                        artifacts: dict[str, dict] | None = None,
                        output_path: str | Path,
                        analytics_root: str | Path = ANALYTICS_ROOT) -> dict:
    """Create an auditable assessment manifest from actual backtest/ranker artifacts.

    This function does not run a backtest, promote a strategy, or place orders.
    Missing or stale DQ, malformed batch hashes, and unlinked results fail closed.
    """
    batch_file = Path(batch_path)
    batch = _read_json(batch_file)
    if not _valid_batch(batch):
        raise ValueError("proposal batch is malformed or its content hash does not match")
    quality = _read_json(Path(data_quality_path))
    quality = quality if isinstance(quality, dict) else {}
    root = Path(analytics_root)
    results = [_proposal_row(proposal, batch, artifacts or {}, data_quality=quality,
                             analytics_root=root)
               for proposal in batch.get("proposals", [])]
    complete = bool(results) and all(row["status"] not in {
        "PENDING_BACKTEST_AND_RANKER", "PENDING_RANKER"} for row in results)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "batch_id": batch["batch_id"],
        "family": batch["family"],
        "batch_hash": batch["batch_hash"],
        "data_quality_path": str(data_quality_path),
        "data_quality_sha256": _sha256(Path(data_quality_path)) if Path(data_quality_path).is_file() else None,
        "status": "ASSESSMENT_RECORDED" if complete else "ASSESSMENT_INCOMPLETE",
        "promotion_allowed": False,
        "results": results,
    }
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return payload
