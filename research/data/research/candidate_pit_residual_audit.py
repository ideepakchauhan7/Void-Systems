#!/usr/bin/env python3
"""Resolve only evidenced residuals in the frozen candidate PIT replay."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import date
from pathlib import Path

from agents.shared.utils import read_json, write_json
from data.research.bhavcopy_backfill import DEFAULT_ROOT, parse, raw_path, stored_days
from data.research.momentum_net_validation import validation_cost


DEFAULT_PROTOCOL = Path("intelligence/agents/reports/candidate_pit_quality_20260919/residual_protocol.json")
DEFAULT_OUT = Path("intelligence/agents/reports/candidate_pit_quality_20260919/residual_audit.json")


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _rows(day: date, isin: str, series: str) -> list[dict]:
    return [row for row in parse(raw_path(DEFAULT_ROOT, day).read_bytes(), day, series=(series,))
            if row["isin"] == isin]


def _post_window_sale(position: dict, rule: dict, fees: dict) -> dict:
    end = date.fromisoformat(rule["evidence_end"])
    terminal = _rows(end, rule["isin"], rule["series"])
    if len(terminal) != 1:
        raise ValueError(f"Expected one terminal {rule['series']} row for {rule['instrument']}")
    terminal_row = terminal[0]
    shares = position["marked_value_inr"] / terminal_row["close"]
    if not math.isclose(shares, round(shares), abs_tol=1e-7):
        raise ValueError(f"Terminal mark does not resolve to whole shares: {rule['instrument']}")
    shares = round(shares)
    settlement_end = date.fromisoformat(rule["settlement_through"])
    for day in stored_days(DEFAULT_ROOT):
        if not end < day <= settlement_end:
            continue
        rows = _rows(day, rule["isin"], rule["series"])
        if len(rows) != 1:
            continue
        row = rows[0]
        capacity = math.floor(min(terminal_row["volume"], row["volume"]) * rule["participation"])
        if (capacity < shares or not row["low"] <= row["close"] <= row["high"]
                or row["close"] <= row["low"] * (1 + 1e-8)):
            continue
        gross = shares * row["close"]
        cost = validation_cost(gross, True, rule["slippage_bps"] + rule["extra_bps"], fees)
        return {
            "status": "RESOLVED_POST_WINDOW_BE_EXIT", "instrument": rule["instrument"],
            "shares": shares, "date": day.isoformat(), "raw_close": row["close"],
            "gross_inr": gross, "cost_inr": cost, "net_receivable_inr": gross - cost,
            "capacity_shares": capacity, "lag_volume": terminal_row["volume"],
            "volume": row["volume"], "archive": str(raw_path(DEFAULT_ROOT, day)),
            "archive_sha256": sha256(raw_path(DEFAULT_ROOT, day)),
        }
    raise ValueError(f"No evidenced post-window exit for {rule['instrument']}")


def _megh_gap_resolved(protocol: dict, successor: dict) -> bool:
    rule = protocol["megh_blackout"]
    events = [row for row in successor.get("transitions", [])
              if row.get("conversion_group") == rule["conversion_group"]]
    if len(events) != 2 or any(row.get("source") != rule["instrument"] for row in events):
        return False
    if any(row.get("source_lock_date") != rule["ex_date"] or row.get("record_date") != rule["record_date"]
           for row in events):
        return False
    actions = [json.loads(line) for line in Path(rule["nse_action_path"]).read_text().splitlines()]
    return any(row.get("isin") == rule["isin"] and row.get("exDate") == rule["nse_ex_date"]
               and row.get("recDate") == rule["nse_record_date"] for row in actions)


def resolve_audit(audit: dict, *, book: str, protocol: dict, successor: dict, fees: dict) -> dict:
    missing_days = int(audit.get("held_missing_price_name_days", 0))
    missing_names = set(audit.get("missing_price_names", []))
    resolutions = []
    if (missing_days == 1 and missing_names == {protocol["megh_blackout"]["instrument"]}
            and _megh_gap_resolved(protocol, successor)):
        resolutions.append({"status": "RESOLVED_SUCCESSOR_BLACKOUT", **protocol["megh_blackout"]})
        missing_days, missing_names = 0, set()

    fractional = set(audit.get("fractional_entitlement_names", []))
    unresolved, positions = 0.0, []
    for position in audit.get("final_unliquidated_positions", []):
        instrument = position["instrument"]
        if instrument in fractional:
            resolutions.append({"status": "RESOLVED_ZERO_RECOVERY_FRACTION", **position})
        elif instrument in protocol["post_window_exits"]:
            resolutions.append(_post_window_sale(position, protocol["post_window_exits"][instrument], fees))
        else:
            unresolved += float(position["marked_value_inr"])
            positions.append(position)

    jp = protocol["jpassociat"]
    if book in jp.get("books", protocol["books"]):
        jp_sales = [sale for sale in audit.get("BE_sales", []) if sale.get("instrument") == jp["instrument"]]
        if not jp_sales:
            raise ValueError(f"Frozen replay does not contain the required {jp['instrument']} exit")
        resolutions.append({"status": "ALREADY_RESOLVED_BE_EXIT", "instrument": jp["instrument"],
                            "sales": jp_sales})
    return {
        "status": "COMPLETE", "book": book,
        "unresolved_held_missing_price_name_days": missing_days,
        "unresolved_missing_price_names": sorted(missing_names),
        "unresolved_unliquidated_mark_inr": unresolved,
        "unresolved_unliquidated_positions": positions,
        "resolutions": resolutions,
    }


def run(protocol_path: Path = DEFAULT_PROTOCOL, out_path: Path = DEFAULT_OUT) -> dict:
    protocol = read_json(protocol_path, {})
    execution_path = Path(protocol["execution_results_path"])
    successor_path = Path(protocol["successor_protocol_path"])
    fees_path = Path(protocol["fees_path"])
    execution, successor, fees = read_json(execution_path, {}), read_json(successor_path, {}), read_json(fees_path, {})
    scenario = execution.get("scenarios", {}).get(protocol["scenario"], {})
    candidates = {book: resolve_audit(row["audit"], book=book, protocol=protocol,
                                      successor=successor, fees=fees)
                  for book, row in scenario.items() if book in protocol["books"]}
    report = {
        "status": "COMPLETE", "promotion_allowed": False,
        "protocol_path": str(protocol_path), "protocol_sha256": sha256(protocol_path),
        "execution_results_path": str(execution_path), "execution_results_sha256": sha256(execution_path),
        "successor_protocol_path": str(successor_path), "successor_protocol_sha256": sha256(successor_path),
        "scenario": protocol["scenario"], "candidates": candidates,
        "holder_specific_unresolved": protocol["holder_specific_unresolved"],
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
