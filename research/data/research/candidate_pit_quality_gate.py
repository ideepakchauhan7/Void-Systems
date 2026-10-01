#!/usr/bin/env python3
"""Candidate-scoped PIT quality evidence; never changes the global quality signal."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from agents.shared.utils import read_json, write_json


IST = ZoneInfo("Asia/Kolkata")
DEFAULT_PROTOCOL = Path("intelligence/agents/reports/candidate_pit_quality_20260919/protocol.json")
DEFAULT_OUT = Path("intelligence/agents/signals/research_candidate_pit_quality.json")
# Each protocol this gate may run, by its exact approval. 2026-09-27 is the
# MFT-165 successor: the same checks pointed at the re-run evidence documents.
APPROVALS = (
    {"name": "Deepak Chauhan", "role": "Founder", "date": "2026-09-19"},
    {"name": "Deepak Chauhan", "role": "Head of Trading", "date": "2026-09-27",
     "record": "docs/mft_readiness/evidence/mft-165-2026-09-27.md"},
    # MFT-179: the successor on the MFT-173/180 fixed panel, evidence at Flattrade rates.
    {"name": "Deepak Chauhan", "role": "Head of Trading", "date": "2026-09-30",
     "record": "docs/mft_readiness/evidence/mft-179-2026-09-30.md"},
)


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _check(name: str, passed: bool, detail: str) -> dict:
    return {"check": name, "passed": bool(passed), "detail": detail}


def _residual_resolution(protocol: dict, spec: dict) -> tuple[dict | None, str]:
    path_value = protocol.get("residual_resolution_path")
    if not path_value:
        return None, "not configured"
    path = Path(path_value)
    report = read_json(path, {})
    protocol_path = Path(str(report.get("protocol_path", "")))
    execution_path = Path(protocol["execution_results_path"])
    successor_path = Path(str(report.get("successor_protocol_path", "")))
    valid = (
        report.get("status") == "COMPLETE"
        and report.get("scenario") == spec["scenario"]
        and protocol_path.is_file()
        and report.get("protocol_sha256") == sha256(protocol_path)
        and report.get("execution_results_path") == str(execution_path)
        and report.get("execution_results_sha256") == sha256(execution_path)
        and successor_path.is_file()
        and report.get("successor_protocol_sha256") == sha256(successor_path)
    )
    row = report.get("candidates", {}).get(spec["book"]) if valid else None
    if not isinstance(row, dict) or row.get("status") != "COMPLETE" or row.get("book") != spec["book"]:
        return None, f"verified={valid}, book={spec['book']!r}, path={path}"
    return row, f"verified=True, book={spec['book']!r}, path={path}"


def evaluate_candidate(spec: dict, protocol: dict) -> dict:
    evidence_path = Path(spec["evidence_path"])
    validation = read_json(Path(protocol["validation_path"]), {})
    validation_verification = read_json(Path(protocol["validation_verification_path"]), {})
    execution = read_json(Path(protocol["execution_results_path"]), {})
    execution_verification = read_json(Path(protocol["execution_verification_path"]), {})
    evidence = read_json(evidence_path, {})
    scenario = execution.get("scenarios", {}).get(spec["scenario"], {})
    audit = scenario.get(spec["book"], {}).get("audit", {}) if isinstance(scenario, dict) else {}
    raw_audit = validation.get("raw_price_audit", {})
    panel = validation.get("panel", {})
    validation_archive_hash = raw_audit.get("archive_content_sha256")
    execution_archive_hash = execution.get("evidence", {}).get("archive_content_sha256")
    execution_root = Path(protocol["execution_results_path"]).resolve().parent
    verified_ledgers = execution_verification.get("ledgers")
    ledger_hashes_match = bool(verified_ledgers) and all(
        isinstance(row, dict)
        and Path(str(row.get("ledger", ""))).resolve().parent == execution_root
        and Path(str(row.get("ledger", ""))).is_file()
        and row.get("sha256") == sha256(Path(row["ledger"]))
        for row in verified_ledgers
    )
    residual, residual_detail = _residual_resolution(protocol, spec)
    missing_days = (residual.get("unresolved_held_missing_price_name_days")
                    if residual is not None else audit.get("held_missing_price_name_days"))
    unresolved_mark = (residual.get("unresolved_unliquidated_mark_inr")
                       if residual is not None else audit.get("final_unliquidated_mark_inr"))

    checks = [
        _check("evidence_exists", evidence_path.is_file(), str(evidence_path)),
        _check("candidate_identity", evidence.get("alpha_name") == spec["alpha_name"],
               f"document={evidence.get('alpha_name')!r}"),
        _check("point_in_time_declared", evidence.get("point_in_time_data") is True,
               f"point_in_time_data={evidence.get('point_in_time_data')!r}"),
        _check("panel_covers_evidence", str(panel.get("last", "")) >= spec["evidence_end"],
               f"panel_last={panel.get('last')!r}, evidence_end={spec['evidence_end']}"),
        _check("panel_dates_unique", panel.get("duplicate_dates") == 0,
               f"duplicate_dates={panel.get('duplicate_dates')!r}"),
        _check("panel_prices_positive", panel.get("nonpositive_prices") == 0,
               f"nonpositive_prices={panel.get('nonpositive_prices')!r}"),
        _check("raw_cells_unambiguous", raw_audit.get("conflicting_cells") == 0,
               f"conflicting_cells={raw_audit.get('conflicting_cells')!r}"),
        _check("adjusted_prices_have_raw_lineage", raw_audit.get("adjusted_without_raw") == 0,
               f"adjusted_without_raw={raw_audit.get('adjusted_without_raw')!r}"),
        _check("validation_accounting_verified", validation_verification.get("status") == "PASS",
               f"status={validation_verification.get('status')!r}"),
        _check("execution_replay_complete", execution.get("complete") is True,
               f"complete={execution.get('complete')!r}"),
        _check("execution_inputs_verified", execution_verification.get("input_hashes_match") is True,
               f"input_hashes_match={execution_verification.get('input_hashes_match')!r}"),
        _check("execution_ledgers_verified_now", ledger_hashes_match,
               f"current ledger hashes match stored verifier={ledger_hashes_match}"),
        _check("archive_lineage_matches", bool(validation_archive_hash)
               and validation_archive_hash == execution_archive_hash,
               f"validation={validation_archive_hash!r}, execution={execution_archive_hash!r}"),
        *([_check("residual_audit_verified", residual is not None, residual_detail)]
          if protocol.get("residual_resolution_path") else []),
        _check("all_held_days_priced", missing_days == 0,
               f"unresolved_held_missing_price_name_days={missing_days!r}"),
        _check("no_unliquidated_mark", unresolved_mark == 0,
               f"unresolved_unliquidated_mark_inr={unresolved_mark!r}"),
    ]
    passed = all(row["passed"] for row in checks)
    return {
        "alpha_name": spec["alpha_name"],
        "classification": "RESEARCH_CLEAN" if passed else "PARTIAL",
        "alpha_allowed": passed,
        "scope": protocol["scope"],
        "evidence_path": str(evidence_path),
        "evidence_sha256": sha256(evidence_path) if evidence_path.is_file() else None,
        "scenario": spec["scenario"],
        "book": spec["book"],
        "checks": checks,
        "reason": "All candidate-scoped PIT checks passed." if passed else
                  "; ".join(row["detail"] for row in checks if not row["passed"]),
    }


def run(protocol_path: Path = DEFAULT_PROTOCOL, out_path: Path = DEFAULT_OUT) -> dict:
    protocol = read_json(protocol_path, {})
    approval = protocol.get("approval", {})
    if approval not in APPROVALS:
        raise ValueError("Exact named approval is required")
    if protocol.get("global_platform_quality_remains_binding") is not True:
        raise ValueError("Protocol must retain the global platform-quality block")

    global_quality = read_json(Path(protocol["global_quality_path"]), {})
    candidates = {
        spec["alpha_name"]: evaluate_candidate(spec, protocol)
        for spec in protocol.get("candidates", [])
    }
    report = {
        "generated_at": datetime.now(IST).isoformat(),
        "scope": protocol["scope"],
        "approval": approval,
        "global_platform_quality_remains_binding": True,
        "global_platform_quality": {
            "classification": global_quality.get("classification", "UNKNOWN"),
            "alpha_allowed": bool(global_quality.get("alpha_allowed", False)),
            "reason": global_quality.get("reason"),
        },
        "protocol_path": str(protocol_path),
        "protocol_sha256": sha256(protocol_path),
        "candidates": candidates,
        "summary": {
            "assessed": len(candidates),
            "research_clean": sum(row["alpha_allowed"] for row in candidates.values()),
            "blocked": sum(not row["alpha_allowed"] for row in candidates.values()),
        },
    }
    write_json(out_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, default=DEFAULT_PROTOCOL)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    print(json.dumps(run(args.protocol, args.out), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
