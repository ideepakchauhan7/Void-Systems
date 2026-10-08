"""Fail-closed observer for the frozen raw-momentum forward holdout."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from agents.shared.utils import read_json, write_json
from data.research.bhavcopy_backfill import confirmed_closed
from data.research.liquid_universe import UniverseParams, rebalance_dates, select_universe
from data.research.momentum_signal import MomentumParams, momentum_positions
from data.research.momentum_study import PIT_PANEL_ROOT, load_closes_pit, pit_notional_panel
from data.research.forward_ledger import payload_hash, read_rows


IST = ZoneInfo("Asia/Kolkata")
DEFAULT_OUT = Path("intelligence/agents/reports/momentum_forward_holdout_20260918")


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def complete_forward_decisions(index: pd.DatetimeIndex, cutoff: pd.Timestamp) -> pd.DatetimeIndex:
    """Completed month ends after cutoff; the panel's terminal month stays open."""
    if index.empty:
        return pd.DatetimeIndex([])
    decisions = rebalance_dates(index)
    decisions = decisions[decisions.to_period("M") < index[-1].to_period("M")]
    return decisions[decisions > cutoff]


def missing_sessions(index: pd.DatetimeIndex, cutoff: pd.Timestamp, today: date) -> list[str]:
    """Weekdays after cutoff and before the panel's last session that the panel lacks
    and NSE has not confirmed closed. MFT-237: a decision recorded on such a panel
    (2026-09-29 was missing, MFT-235) changed once the session arrived."""
    if index.empty:
        return []
    weekdays = pd.bdate_range(cutoff + pd.Timedelta(days=1), index[-1])
    return [str(day.date()) for day in weekdays.difference(index) if not confirmed_closed(day.date(), today)]


def _record_hash(record: dict) -> str:
    return payload_hash(record)


def _load_ledger(path: Path) -> dict[str, dict]:
    # Preserve the MFT-154 row format; newly approved MFT-181 captures use the
    # shared module's chained rows and timing/accounting contract.
    try:
        return read_rows(path, "decision_date", chained=False)
    except KeyError as error:
        raise ValueError("Malformed forward decision ledger") from error


def run(out_dir: Path = DEFAULT_OUT) -> dict:
    protocol_path = out_dir / "protocol.json"
    protocol = read_json(protocol_path)
    if protocol.get("promotion_allowed") is not False or protocol.get("activation_allowed") is not False:
        raise ValueError("Forward protocol must prohibit promotion and activation")
    for source, expected in protocol["frozen_source_sha256"].items():
        if sha256(Path(source)) != expected:
            raise ValueError(f"Frozen strategy source changed: {source}")

    closes, frames = load_closes_pit()
    del frames
    turnover = pit_notional_panel().reindex_like(closes)
    membership = select_universe(turnover, UniverseParams(target_size=500))
    cutoff = pd.Timestamp(protocol["cutoff"])
    gaps = missing_sessions(closes.index, cutoff, datetime.now(IST).date())
    if gaps:
        raise ValueError(f"PIT panel lacks unconfirmed session(s) {gaps}; nothing is recorded until the refetch fills them")
    decisions = complete_forward_decisions(closes.index, cutoff)
    ledger_path = out_dir / "decisions.jsonl"
    existing = _load_ledger(ledger_path)
    new_records = []

    if not decisions.empty:
        capital = float(protocol["capital_inr"])
        params = MomentumParams(
            formation_months=12,
            skip_months=1,
            construction="quintile",
            leg="longonly",
            gross_notional=capital,
        )
        positions = momentum_positions(closes, membership, decisions, params)
        for decision in decisions:
            prior = existing.get(str(decision.date()))
            weights = positions.loc[decision] / capital
            holdings = [
                {"instrument": str(name), "target_weight": float(weight)}
                for name, weight in weights[weights > 0].items()
            ]
            record = {
                "alpha_name": protocol["alpha_name"],
                "decision_date": str(decision.date()),
                # A decision is made from data through that completed month-end.
                # The panel keeps growing daily; hashing its later endpoint here
                # would make an unchanged historical decision fail on refresh.
                "panel_latest_date_at_observation": str(decision.date()),
                "recorded_at": (prior.get("recorded_at") if prior else datetime.now(IST).isoformat()),
                "holdings_count": len(holdings),
                "gross_target_weight": float(sum(row["target_weight"] for row in holdings)),
                "holdings": holdings,
                "advisory_only": True,
                "orders_emitted": 0,
            }
            payload_hash = _record_hash(record)
            if prior is not None:
                if prior.get("payload_sha256") != payload_hash:
                    raise ValueError(f"Frozen forward decision changed: {record['decision_date']}")
                continue
            record["payload_sha256"] = payload_hash
            new_records.append(record)

    if new_records:
        out_dir.mkdir(parents=True, exist_ok=True)
        with ledger_path.open("a", encoding="utf-8") as handle:
            for record in new_records:
                handle.write(json.dumps(record, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    latest = closes.index[-1] if not closes.empty else None
    post_cutoff_sessions = int((closes.index > cutoff).sum())
    if latest is None or latest <= cutoff:
        status = "WAITING_FOR_POST_CUTOFF_DATA"
    elif decisions.empty:
        status = "ACCUMULATING_FIRST_COMPLETE_MONTH"
    else:
        status = "ACTIVE_ADVISORY_FORWARD_HOLDOUT"
    snapshot = {
        "generated_at": datetime.now(IST).isoformat(),
        "status": status,
        "promotion_allowed": False,
        "activation_allowed": False,
        "alpha_name": protocol["alpha_name"],
        "cutoff": protocol["cutoff"],
        "latest_panel_date": str(latest.date()) if latest is not None else None,
        "post_cutoff_sessions": post_cutoff_sessions,
        "complete_post_cutoff_decisions": len(decisions),
        "previously_recorded_decisions": len(existing),
        "new_decisions_recorded": len(new_records),
        "orders_emitted": 0,
        "source_hashes_verified": True,
        "panel_sha256": {
            str(PIT_PANEL_ROOT / name): sha256(PIT_PANEL_ROOT / name)
            for name in ("adjusted_close.npz", "turnover.npz", "entities.jsonl")
        },
        "next_action": "Refresh the official NSE PIT panel; rerun this observer after a complete post-cutoff month.",
    }
    write_json(out_dir / "status.json", snapshot)
    return snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    print(json.dumps(run(args.out_dir), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
