"""Audit next-month ML labels for the frozen A2 point-in-time universe.

Diagnostic only: no model fit, candidate document, ranker change, or orders.
Run from the repo root with PYTHONPATH=research:intelligence .venv/bin/python
-m data.research.ml_momentum_label_audit. Add --resolve to classify missing
endpoints against the existing EQ/BE valuation evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import resource
from collections import Counter
from datetime import date
from pathlib import Path

import pandas as pd

from data.research.liquid_universe import UniverseParams, rebalance_dates, select_universe
from data.research.momentum_study import PIT_PANEL_ROOT, load_closes_pit, pit_notional_panel


PROTOCOL = Path("intelligence/agents/reports/momentum_forward_holdout_20260918/protocol.json")
OUTPUT = Path("intelligence/agents/reports/ml_momentum_label_audit_20260926/audit.json")
ML_PROTOCOL = OUTPUT.with_name("ml_protocol.json")
PANEL_FILES = ("adjusted_close.npz", "turnover.npz", "entities.jsonl")
RESOLUTION = OUTPUT.with_name("resolution.json")
SUCCESSOR_PROTOCOL = Path("intelligence/agents/reports/momentum_validation_20260917/reconciliation/successor_protocol.json")


def _hash(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def audit(closes: pd.DataFrame, membership: pd.DataFrame, cutoff: pd.Timestamp) -> dict:
    if not closes.index.equals(membership.index) or not closes.columns.equals(membership.columns):
        raise ValueError("PIT closes and universe membership must align exactly")
    if closes.empty or closes.index.max() > cutoff:
        raise ValueError("PIT panel must be nonempty and stop at the frozen cutoff")
    # The cutoff month is incomplete; its apparent month end cannot be a label endpoint.
    dates = [
        day for day in rebalance_dates(closes.index)
        if day.to_period("M") < cutoff.to_period("M") and bool(membership.loc[day].any())
    ]
    if len(dates) < 2:
        raise ValueError("Need two complete monthly decisions before the cutoff")
    periods = []
    for start, end in zip(dates[:-1], dates[1:]):
        eligible = membership.loc[start] & closes.loc[start].notna()
        missing = eligible & closes.loc[end].isna()
        periods.append({
            "decision_date": str(start.date()),
            "label_end_date": str(end.date()),
            "eligible_names": int(eligible.sum()),
            "missing_endpoint_closes": int(missing.sum()),
            "missing_instruments": sorted(closes.columns[missing].tolist()),
        })
    missing_total = sum(row["missing_endpoint_closes"] for row in periods)
    return {
        "classification": "DIAGNOSTIC_ONLY_NOT_CERTIFIED_RESEARCH_CLEAN",
        "label_complete": missing_total == 0,
        "model_training_allowed": False,
        "promotion_allowed": False,
        "activation_allowed": False,
        "orders_emitted": 0,
        "cutoff": str(cutoff.date()),
        "target": "next completed month-end adjusted-close return for each eligible stock",
        "universe": "PIT trailing-liquidity top 500 with existing hysteresis",
        "complete_label_periods": len(periods),
        "periods_with_missing_endpoints": sum(row["missing_endpoint_closes"] > 0 for row in periods),
        "missing_endpoint_closes": missing_total,
        "periods": periods,
    }


def run(output: Path = OUTPUT) -> dict:
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    if protocol.get("promotion_allowed") is not False or protocol.get("activation_allowed") is not False:
        raise ValueError("Frozen forward protocol must prohibit promotion and activation")
    for source, expected in protocol["frozen_source_sha256"].items():
        if _hash(Path(source)) != expected:
            raise ValueError(f"Frozen momentum source changed: {source}")
    cutoff = pd.Timestamp(protocol["cutoff"])
    closes, _ = load_closes_pit()
    closes = closes.loc[:cutoff]
    notional = pit_notional_panel().reindex_like(closes)
    membership = select_universe(notional, UniverseParams(target_size=500))
    report = audit(closes, membership, cutoff)
    report["input_sha256"] = {
        str(PROTOCOL): _hash(PROTOCOL),
        **{str(PIT_PANEL_ROOT / name): _hash(PIT_PANEL_ROOT / name) for name in PANEL_FILES},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def resolve(report: dict, output: Path = RESOLUTION) -> dict:
    """Classify, but never fabricate, the missing month-end returns."""
    from data.research.corporate_actions import DEFAULT_ROOT as ACTION_ROOT, load_actions
    from data.research.momentum_net_validation import raw_panel
    from data.research.momentum_reconciliation import valuation_overlay
    from data.research.pit_panel import Entity, adjustment_factors

    resource.setrlimit(resource.RLIMIT_AS, (3 * 1024**3, 3 * 1024**3))
    closes, _ = load_closes_pit()
    closes = closes.loc[:pd.Timestamp(report["cutoff"])]
    raw, eq_audit = raw_panel(closes)
    be, be_audit = raw_panel(closes, series=("BE",))
    if eq_audit["archive_content_sha256"] != be_audit["archive_content_sha256"]:
        raise ValueError("EQ and BE audits read different exchange archives")
    entities = []
    for line in (PIT_PANEL_ROOT / "entities.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        row["first_date"] = date.fromisoformat(row["first_date"])
        row["last_date"] = date.fromisoformat(row["last_date"])
        entities.append(Entity(**row))
    native = adjustment_factors(load_actions(), entities)
    counts = Counter("NSE_EQ_" + entity.entity_id.split(":", 1)[1] for entity in entities)
    factors = {
        "NSE_EQ_" + entity.entity_id.split(":", 1)[1]: native.get(entity.entity_id, [])
        for entity in entities
        if counts["NSE_EQ_" + entity.entity_id.split(":", 1)[1]] == 1
    }
    marked, basis, overlay = valuation_overlay(closes, raw, be, factors)
    successors = json.loads(SUCCESSOR_PROTOCOL.read_text(encoding="utf-8"))["transitions"]
    rows = []
    for period in report["periods"]:
        start, end = pd.Timestamp(period["decision_date"]), pd.Timestamp(period["label_end_date"])
        for name in period["missing_instruments"]:
            be_close = be.at[end, name]
            events = [event["event_id"] for event in successors
                      if event["source"] == name
                      and start < pd.Timestamp(event["record_date"]) <= end]
            if pd.notna(be_close) and be_close > 0 and name in basis and pd.notna(marked.at[end, name]):
                status = "BE_VALUATION_BASIS_VERIFIED"
            elif pd.notna(be_close) and be_close > 0:
                status = "BE_VALUATION_BASIS_UNVERIFIED"
            elif events:
                status = "SUCCESSOR_ENTITLEMENT_REQUIRED"
            else:
                status = "NO_VERIFIED_ENDPOINT_PRICE"
            later = closes[name].loc[end:].first_valid_index() if status != "BE_VALUATION_BASIS_VERIFIED" else None
            rows.append({
                "decision_date": str(start.date()),
                "label_end_date": str(end.date()),
                "instrument": name,
                "status": status,
                "adjusted_be_mark": float(marked.at[end, name]) if status == "BE_VALUATION_BASIS_VERIFIED" else None,
                "next_eq_date": str(later.date()) if later is not None else None,
                "successor_events": events,
            })
    if len(rows) != report["missing_endpoint_closes"]:
        raise ValueError("Resolution must account for every missing endpoint")
    statuses = dict(Counter(row["status"] for row in rows))
    result = {
        "classification": "DIAGNOSTIC_ONLY_NOT_CERTIFIED_RESEARCH_CLEAN",
        "promotion_allowed": False,
        "activation_allowed": False,
        "model_training_allowed": False,
        "orders_emitted": 0,
        "cutoff": report["cutoff"],
        "missing_endpoint_closes": len(rows),
        "status_counts": statuses,
        "unresolved_endpoints": len(rows) - statuses.get("BE_VALUATION_BASIS_VERIFIED", 0),
        "note": "A verified BE trade is a valuation mark, not proof of an executable exit or total return. All non-BE outcomes remain unpriced for the ML target.",
        "exchange_archive_sha256": eq_audit["archive_content_sha256"],
        "input_sha256": {
            str(OUTPUT): _hash(OUTPUT),
            str(ML_PROTOCOL): _hash(ML_PROTOCOL),
            str(SUCCESSOR_PROTOCOL): _hash(SUCCESSOR_PROTOCOL),
            **{str(path): _hash(path) for path in sorted((ACTION_ROOT / "raw").glob("actions_*.jsonl"))},
        },
        "rows": rows,
    }
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def demo() -> None:
    dates = pd.to_datetime(["2026-06-30", "2026-07-31", "2026-08-31", "2026-09-17"])
    closes = pd.DataFrame({"A": [1, 2, None, 4], "B": [1, 2, 3, 4]}, index=dates)
    membership = pd.DataFrame(True, index=dates, columns=closes.columns)
    result = audit(closes, membership, dates[-1])
    assert result["complete_label_periods"] == 2
    assert result["missing_endpoint_closes"] == 1
    assert result["label_complete"] is False
    assert result["model_training_allowed"] is False
    assert result["periods"][-1]["missing_instruments"] == ["A"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--resolve", action="store_true")
    parser.add_argument("--out", type=Path, default=OUTPUT)
    args = parser.parse_args()
    if args.demo:
        demo()
        print("label audit demo passed")
    else:
        report = run(args.out)
        if args.resolve:
            resolved = resolve(report)
            print(json.dumps({key: resolved[key] for key in (
                "missing_endpoint_closes", "status_counts", "unresolved_endpoints",
            )}, indent=2))
            return
        print(json.dumps({key: report[key] for key in (
            "classification", "label_complete", "model_training_allowed", "complete_label_periods",
            "periods_with_missing_endpoints", "missing_endpoint_closes",
        )}, indent=2))


if __name__ == "__main__":
    main()
