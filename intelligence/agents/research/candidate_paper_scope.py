#!/usr/bin/env python3
"""Per-candidate NSE_EQ paper scope for a promotable cash-equity candidate (MFT-137).

`paper_universe_tuner.py` builds the diagnostic scope from
`instrument_universe_agent`'s F&O defaults, so it cannot hold the names a
long-only cash-delivery book trades. This builds a SEPARATE file from the
candidate's own point-in-time universe -- the same `pit_notional_panel ->
select_universe` path `momentum_study.py` ran -- and never touches
`paper_strategy_scope.json`.

Universe: the whole liquid-500 membership at the last COMPLETED monthly
rebalance on or before `--as-of` (default: the candidate document's
`last_session`). Whole universe on purpose: MFT-134 has not decided whether the
paper sessions trade rebalance names, a replay basket or something else, and
every one of those is a subset of this.

Keys: each PIT entity resolves to a live `NSE_EQ|<ISIN>` key through the
instrument master, trying its ISINs newest first (a split changes the ISIN).
A name that does not resolve is listed, never dropped.

Data quality: the candidate-scoped PIT assessment, re-verified against the exact
evidence document by the ranker's own check -- not the global live-tick run.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from agents.research.alpha_candidate_ranker import (
    CANDIDATE_DATA_QUALITY_PATH,
    CandidateEvidence,
    candidate_scoped_promotion_allowed,
)
from data.research.liquid_universe import UniverseParams, rebalance_dates, select_universe
from data.research.momentum_study import PIT_PANEL_ROOT, load_closes_pit, pit_notional_panel
from data.research.overnight_study import universe_fingerprint

IST = ZoneInfo("Asia/Kolkata")
INSTRUMENT_MASTER_PATH = Path("research/data/reference_data/instruments.json")
DIAGNOSTIC_SCOPE_PATH = Path("intelligence/agents/signals/paper_strategy_scope.json")
DEFAULT_CANDIDATE = "a2mom_12m1_quintile_longonly"


def scope_path(candidate: str) -> Path:
    return Path(f"intelligence/agents/signals/paper_strategy_scope_{candidate}.json")


def last_completed_membership(
    notional: pd.DataFrame, as_of: pd.Timestamp, params: UniverseParams
) -> tuple[pd.Timestamp, list[str]]:
    """Members at the last rebalance on or before `as_of` that is a real month-end.

    `rebalance_dates` takes each month's last AVAILABLE session, so the panel's
    final partial month yields a false month-end. A date counts only when the
    panel's next session falls in a later month.
    """
    mask = select_universe(notional, params)
    index = notional.index
    for date in reversed(rebalance_dates(index)):
        if date > as_of or not mask.loc[date].any():
            continue
        later = index[index > date]
        if len(later) and later[0].to_period("M") != date.to_period("M"):
            return date, sorted(mask.columns[mask.loc[date].to_numpy()])
    raise ValueError(f"no completed rebalance on or before {as_of.date()}")


def entity_isins(pit_root: Path) -> dict[str, dict[str, Any]]:
    """`NSE_EQ_<first_isin>` -> symbol and ISINs, newest first."""
    out: dict[str, dict[str, Any]] = {}
    for line in (pit_root / "entities.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        first_isin = str(row["entity_id"]).split(":", 1)[1]
        entry = out.setdefault(f"NSE_EQ_{first_isin}", {"symbol": row.get("symbol"), "isins": []})
        for isin in reversed(row.get("isins") or [first_isin]):
            if isin not in entry["isins"]:
                entry["isins"].append(isin)
    return out


def nse_eq_isins(master_path: Path) -> tuple[set[str], str | None]:
    payload = json.loads(master_path.read_text(encoding="utf-8"))
    rows = payload.get("instruments", []) if isinstance(payload, dict) else payload
    isins = {str(r["isin"]) for r in rows if r.get("segment") == "NSE_EQ" and r.get("isin")}
    ts_ns = payload.get("ts_ns") if isinstance(payload, dict) else None
    as_of = datetime.fromtimestamp(int(ts_ns) / 1e9, IST).date().isoformat() if ts_ns else None
    return isins, as_of


def build_scope(
    candidate: str = DEFAULT_CANDIDATE,
    *,
    pit_root: Path = PIT_PANEL_ROOT,
    master_path: Path = INSTRUMENT_MASTER_PATH,
    quality_path: Path = CANDIDATE_DATA_QUALITY_PATH,
    as_of: str | None = None,
) -> dict[str, Any]:
    quality = json.loads(quality_path.read_text(encoding="utf-8"))
    row = quality.get("candidates", {}).get(candidate)
    if not isinstance(row, dict):
        raise ValueError(f"{candidate} has no candidate-scoped PIT assessment in {quality_path}")
    evidence_path = str(row["evidence_path"])
    study = json.loads(Path(evidence_path).read_text(encoding="utf-8"))["study"]
    dq_allowed, _ = candidate_scoped_promotion_allowed(
        CandidateEvidence(name=candidate, source=evidence_path), quality)

    as_of_ts = pd.Timestamp(as_of or study["last_session"])
    params = UniverseParams()
    membership_date, members = last_completed_membership(pit_notional_panel(pit_root), as_of_ts, params)

    # Fingerprinted exactly as momentum_study does: every entity the price panel
    # held up to as_of. Equal to the candidate's only when as_of is its last_session.
    closes, _ = load_closes_pit(pit_root)
    closes = closes.loc[:as_of_ts]
    fingerprint = universe_fingerprint(list(closes.columns[closes.notna().any()]))

    entities = entity_isins(pit_root)
    live_isins, master_as_of = nse_eq_isins(master_path)
    resolved, unresolved = [], []
    for column in members:
        entity = entities.get(column, {"symbol": None, "isins": [column.removeprefix("NSE_EQ_")]})
        isin = next((i for i in entity["isins"] if i in live_isins), None)
        if isin:
            resolved.append({"pit_column": column, "symbol": entity["symbol"], "instrument_key": f"NSE_EQ|{isin}"})
        else:
            unresolved.append({"pit_column": column, "symbol": entity["symbol"], "isins": entity["isins"]})

    keys = sorted({r["instrument_key"] for r in resolved})
    return {
        "candidate": candidate,
        "date": datetime.now(IST).date().isoformat(),
        "generated_at": datetime.now(IST).isoformat(),
        "source": "pit_panel -> liquid_universe.select_universe (point-in-time)",
        "evidence_path": evidence_path,
        "as_of": str(as_of_ts.date()),
        "membership_date": str(membership_date.date()),
        "universe_params": vars(params),
        "universe_fingerprint": fingerprint,
        "candidate_universe_fingerprint": study.get("universe_fingerprint"),
        "fingerprint_matches_candidate": fingerprint == study.get("universe_fingerprint"),
        "member_count": len(members),
        "instrument_count": len(keys),
        "instrument_keys": keys,
        "by_segment": {"NSE_EQ": len(keys)} if keys else {},
        "unresolved_count": len(unresolved),
        "unresolved": unresolved,
        "members": resolved,
        "instrument_master": {"path": str(master_path), "as_of": master_as_of},
        "policy": {
            "mode": "paper_only",
            "data_quality_source": str(quality_path),
            "data_quality_classification": row.get("classification"),
            "data_quality_date": (quality.get("approval") or {}).get("date"),
            "data_quality_activation_allowed": bool(dq_allowed),
            "global_platform_quality": (quality.get("global_platform_quality") or {}).get("classification"),
            "global_platform_quality_remains_binding": quality.get("global_platform_quality_remains_binding"),
            "diagnostic_scope_untouched": str(DIAGNOSTIC_SCOPE_PATH),
            "no_live_execution_change": True,
        },
        # A scope is not a registration: MFT-022 still needs an approved pack.
        "requires_review": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--candidate", default=DEFAULT_CANDIDATE)
    parser.add_argument("--as-of", help="YYYY-MM-DD; default is the candidate document's last_session")
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)
    payload = build_scope(args.candidate, as_of=args.as_of)
    summary = {k: payload[k] for k in ("membership_date", "member_count", "instrument_count", "unresolved_count",
                                       "universe_fingerprint", "fingerprint_matches_candidate")}
    summary["data_quality_activation_allowed"] = payload["policy"]["data_quality_activation_allowed"]
    if not args.no_write:
        out = scope_path(args.candidate)
        out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        summary["path"] = str(out)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
