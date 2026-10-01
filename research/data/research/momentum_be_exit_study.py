"""Conditional BE exits; invoked by momentum_reconciliation --be-exits."""
from __future__ import annotations

import hashlib
import json
import math
import resource
from pathlib import Path

import numpy as np
import pandas as pd

from agents.shared.utils import read_json, write_json
from data.research.bhavcopy_backfill import DEFAULT_ROOT, parse, raw_path, stored_days
from data.research.corporate_actions import DEFAULT_ROOT as ACTION_ROOT
from data.research.momentum_net_validation import DEFAULT_OUT, digest, paired_metrics, replay
from data.research.momentum_study import PIT_PANEL_ROOT, pit_isin_aliases

# Paths inside a validation directory (default: the 20260917 chain, MFT-179).
BE_EXITS = "reconciliation/be_exits_20260918"
DIVIDENDS = "reconciliation/dividends_20260918"
PARENT = "reconciliation/successors"
DIVIDEND_OUT = DEFAULT_OUT / DIVIDENDS  # momentum_volatility_overlay reads the 20260917 chain
# The global inputs that must not change while the replay runs.
PROTECTED_INPUTS = (
    "intelligence/agents/requirements.txt",
    "intelligence/agents/signals/research_historical_data_quality.json",
    "intelligence/agents/signals/research_historical_data_quality_days_1.json",
    "intelligence/agents/proposals/ranked_candidates.json",
    "config.yaml",
)


def load_evidence(closes, basis, pit_root=PIT_PANEL_ROOT, archive_end=None):
    """Keep unique BE rows and lagged EQ/BE volume; never fill missing data."""
    fields = ("close", "low", "high", "volume")
    arrays = {k: np.full(closes.shape, np.nan) for k in fields}
    lag_volume = np.full(closes.shape, np.nan)
    columns = {name: j for j, name in enumerate(closes.columns) if name in basis}
    dates = {d.date(): i for i, d in enumerate(closes.index)}
    aliases = pit_isin_aliases(pit_root)
    fingerprint, duplicates = hashlib.sha256(), 0
    days = [d for d in stored_days(DEFAULT_ROOT) if archive_end is None or d <= archive_end]
    for n, day in enumerate(days):
        payload = raw_path(DEFAULT_ROOT, day).read_bytes()
        fingerprint.update(day.isoformat().encode() + payload)
        if day not in dates:
            continue
        i, seen = dates[day], set()
        for series in ("EQ", "BE"):
            for row in parse(payload, day, series=(series,)):
                name = aliases.get("NSE_EQ_" + row["isin"])
                if name not in columns:
                    continue
                j = columns[name]
                if j in seen:
                    for a in arrays.values():
                        a[i, j] = np.nan
                    if i + 1 < len(closes):
                        lag_volume[i + 1, j] = np.nan
                    duplicates += 1
                    continue
                seen.add(j)
                if i + 1 < len(closes):
                    lag_volume[i + 1, j] = row["volume"]
                if series == "BE":
                    for field in fields:
                        arrays[field][i, j] = row[field]
        if n % 500 == 0:
            print(f"BE execution evidence: {n} archives", flush=True)
    panels = {k: pd.DataFrame(a, index=closes.index, columns=closes.columns, copy=False)
              for k, a in arrays.items()}
    panels["lag_volume"] = pd.DataFrame(
        lag_volume, index=closes.index, columns=closes.columns, copy=False)
    return panels, {"archive_content_sha256": fingerprint.hexdigest(), "duplicate_rows_rejected": duplicates}


def run_study(marked, raw, weights, basis, kinds, details, events, start, fees, eq_audit,
              dividend_delay_calendar_days=None, root=DEFAULT_OUT, pit_root=PIT_PANEL_ROOT, archive_end=None):
    out = root / (DIVIDENDS if dividend_delay_calendar_days is not None else BE_EXITS)
    parent = root / PARENT
    protocol = read_json(out / "protocol.json")
    if protocol.get("promotion_allowed") is not False:
        raise ValueError("Predeclared diagnostic protocol required")
    protected_list = root / "protected_inputs.sha256"
    if not protected_list.exists():  # a fresh chain records its snapshot once
        protected_list.write_text("".join(f"{digest(Path(p))}  {p}\n" for p in PROTECTED_INPUTS))
    protected = [Path(line.split(maxsplit=1)[1]) for line in protected_list.read_text().splitlines()]
    sources = [Path(__file__), Path("research/data/research/momentum_net_validation.py"),
               Path("research/data/research/momentum_reconciliation.py"), Path("research/data/research/india_costs.py")]
    inputs = protected + sources + list(parent.glob("*_daily.csv")) + [
        out / "protocol.json", root / "protocol.json", parent / "successor_reconciliation.json",
        root / "reconciliation/successor_protocol.json"] + [
        p for p in (root / "panel_factors.json",) if p.exists()]
    if dividend_delay_calendar_days is not None:
        inputs += sorted((ACTION_ROOT / "raw").glob("actions_*.jsonl"))
    fingerprints = {str(p): digest(p) for p in inputs}
    evidence, evidence_audit = load_evidence(marked, basis, pit_root, archive_end)
    assert evidence_audit["archive_content_sha256"] == eq_audit["archive_content_sha256"]
    result = {"status": ("BLOCKED_CONDITIONAL_DIVIDEND_DIAGNOSTIC"
                         if dividend_delay_calendar_days is not None
                         else "BLOCKED_CONDITIONAL_EXECUTION_DIAGNOSTIC"),
              "promotion_allowed": False,
              "complete": False, "evidence": evidence_audit, "baseline_ledgers_reproduced": 0,
              "dividend_delay_calendar_days": dividend_delay_calendar_days,
              "scenarios": {}, "input_sha256": fingerprints}
    capital = fees["capital_inr"]
    for scenario in fees["scenarios"]:
        name = scenario["name"]
        kwargs = dict(start=start, capital=capital, delay=scenario["execution_delay_sessions"],
                      slip_bps=scenario["slippage_bps_per_side"], fees=fees, action_kinds=kinds,
                      action_details=details, successor_events=events)
        if dividend_delay_calendar_days is None:
            for label, decisions in weights.items():
                original, _ = replay(marked, raw, decisions, **kwargs)
                saved = pd.read_csv(parent / f"{name}_{label}_daily.csv", index_col="date", parse_dates=True)
                pd.testing.assert_frame_equal(original, saved, check_freq=False, rtol=1e-12, atol=1e-7)
                result["baseline_ledgers_reproduced"] += 1
        for case in protocol["cases"]:
            key = name + "__" + case["name"]
            print("Testing " + key, flush=True)
            books, audits = {}, {}
            for label, decisions in weights.items():
                if dividend_delay_calendar_days is not None:
                    original, _ = replay(marked, raw, decisions, be_exit={**evidence, **case}, **kwargs)
                    saved = pd.read_csv(root / BE_EXITS / f"{key}_{label}_daily.csv", index_col="date", parse_dates=True)
                    pd.testing.assert_frame_equal(original, saved, check_freq=False, rtol=1e-12, atol=1e-7)
                    result["baseline_ledgers_reproduced"] += 1
                book, audit = replay(marked, raw, decisions, be_exit={**evidence, **case},
                                     dividend_delay_calendar_days=dividend_delay_calendar_days, **kwargs)
                assert np.isfinite(book.to_numpy()).all() and book.cash.min() >= -1e-6
                np.testing.assert_allclose(book.pnl.iloc[1:], book.equity.diff().iloc[1:], atol=1e-6)
                assert math.isclose(book.equity.iloc[-1], book.cash.iloc[-1] +
                    audit["final_unliquidated_mark_inr"] + audit["final_BE_receivable_inr"] +
                    audit["final_dividend_receivable_inr"], abs_tol=1e-6)
                for sale in audit["BE_sales"]:
                    assert sale["inventory_age_sessions"] >= 3 and sale["date"] > sale["requested_date"]
                    assert sale["shares"] <= math.floor(min(sale["volume"], sale["lag_volume"]) * case["participation"])
                audit.pop("trade_notional_by_cell")
                audit.pop("held_action_records")
                book.to_csv(out / f"{key}_{label}_daily.csv")
                books[label], audits[label] = book, audit
            result["scenarios"][key] = {}
            for label, book in books.items():
                metrics = paired_metrics(book, books["benchmark"], capital)
                years = (book.index[-1] - book.index[0]).days / 365.25
                metrics["terminal_cash_only_cagr_pct"] = ((book.cash.iloc[-1] / capital) ** (1 / years) - 1) * 100
                result["scenarios"][key][label] = {"metrics": metrics, "audit": audits[label]}
            write_json(out / "results.json", result)
    for path, expected in fingerprints.items():
        assert digest(Path(path)) == expected, path
    result["complete"] = True
    result["peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    json.dumps(result, allow_nan=False)
    write_json(out / "results.json", result)
    print(json.dumps({"report": str(out / "results.json"), "baseline_ledgers_reproduced": result["baseline_ledgers_reproduced"],
                      "peak_rss_mib": result["peak_rss_mib"]}))
