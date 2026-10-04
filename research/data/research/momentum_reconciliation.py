"""Frozen momentum diagnostic: BE valuation and held entitlement inventory.

Run from repo root: PYTHONPATH=research:intelligence .venv/bin/python
-m data.research.momentum_reconciliation. Never writes production panels/signals.
"""
from __future__ import annotations

import json
import argparse
import csv
import io
import math
import re
import resource
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from agents.shared.utils import read_json, write_json
from data.research.bar_backtester import load_bars, purged_walk_forward_splits
from data.research.bhavcopy_backfill import DEFAULT_ROOT as BHAV_ROOT, raw_path
from data.research.corporate_actions import DEFAULT_ROOT as ACTION_ROOT
from data.research.liquid_universe import UniverseParams, load_panel, rebalance_dates, select_universe
from data.research.momentum_net_validation import (
    DEFAULT_OUT, DEFAULT_LAKE_ROOT, EMBARGO_BARS, HOLDING_BARS, N_SPLITS,
    PIT_PANEL_ROOT, add_archive_end_argument, chain_actions, digest, load_closes_pit, paired_metrics, pit_isin_aliases,
    pit_notional_panel, raw_panel, raw_positions, replay, risk_adjusted_positions,
)
from data.research.momentum_study import add_end_date_argument
from data.research.pit_panel import Entity, adjustment_factors

PANEL_FACTORS = "panel_factors.json"


def write_panel_factors(root: Path, pit_root: Path) -> dict:
    """MFT-212 stage 0: the factors that priced the panel, from a rebuild that must
    reproduce it cell for cell.

    The package panel adds implied demerger/arrangement/rights, abbreviated-split
    and ETF-split factors that the action list alone does not give, so the
    valuation basis would otherwise reject every name they touch. The rebuild
    peaks near 6 GB, above the 3 GB cap of the other stages, so it runs alone.
    """
    from data.research.pit_panel import build
    closes, _, _, factors = build()
    stored = load_panel(pit_root / "adjusted_close.npz")
    pd.testing.assert_frame_equal(closes.sort_index(axis=1), stored.sort_index(axis=1),
                                  check_exact=True, check_freq=False, check_names=False,
                                  check_index_type=False)  # the npz round trip stores us, not s
    report = {"pit_root": str(pit_root), "rebuild_matches_stored_panel": True,
              "input_sha256": {str(p): digest(p) for p in sorted(pit_root.iterdir()) if p.is_file()},
              "factors": {entity: [[str(day), factor] for day, factor in events]
                          for entity, events in sorted(factors.items())}}
    write_json(root / PANEL_FACTORS, report)
    return report


def dividend_rupees(subject: str) -> float | None:
    """Only explicit single rupee-per-share amounts; ambiguity is not a zero."""
    if "dividend" not in subject.lower() or re.search(r"cancel|revis|withdraw|percent|%", subject, re.I):
        return None
    # Mixed bonus/split subjects contain other rupee amounts; reject for review.
    if re.search(r"bonus|split|rights|face value", subject, re.I):
        return None
    values = re.findall(r"(?:Rs\.?|Re\.?|INR|₹)\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/-)?\s*per\s+(?:equity\s+)?share", subject, re.I)
    if len(values) != 1:
        return None
    return float(values[0])


def valuation_overlay(closes, raw, be, factors):
    """Require an EQ-verified basis before using any BE valuation for a name."""
    if not all(closes.index.equals(x.index) and closes.columns.equals(x.columns) for x in (raw, be)):
        raise ValueError("Exactly aligned price panels required")
    adjusted = closes.copy()
    valid_basis, rejected, counts = {}, {}, {}
    for name in closes.columns:
        events = factors.get(name)
        if events is None:
            rejected[name] = "ambiguous entity mapping"
            continue
        scale = np.ones(len(closes))
        for ex_date, factor in events:
            scale[closes.index < pd.Timestamp(ex_date)] *= factor
        observed = closes[name].notna() & raw[name].notna() & (raw[name] > 0)
        if not observed.any() or not np.allclose(
            closes.loc[observed, name] / raw.loc[observed, name], scale[observed], rtol=1e-9, atol=1e-12
        ):
            rejected[name] = "reconstructed factor disagrees with EQ basis"
            continue
        valid_basis[name] = events
        use = closes[name].isna() & np.isfinite(be[name]) & (be[name] > 0)
        adjusted.loc[use, name] = be.loc[use, name] * scale[use]
        if use.any():
            counts[name] = int(use.sum())
    return adjusted, valid_basis, {"filled_BE_cells": sum(counts.values()),
        "names_with_BE_marks": len(counts), "filled_cells_by_name": counts,
        "rejected_basis": rejected, "BE_fills_allowed": False}


def entitlement_summary(records):
    dividends = [r for r in records if "dividend" in r["subject"].lower()]
    multiplicity = Counter((r["instrument"], r["ex_date"]) for r in dividends)
    total = 0.0
    statuses = Counter()
    for row in records:
        if "dividend" not in row["subject"].lower():
            row["resolution"] = "NON_DIVIDEND_REVIEW"
            continue
        shares, amount = row["pre_ex_shares"], dividend_rupees(row["subject"])
        if multiplicity[(row["instrument"], row["ex_date"])] != 1:
            status = "AMBIGUOUS_MULTIPLE_RECORDS"
        elif shares is None or abs(shares - round(shares)) > 1e-5:
            status = "UNRESOLVED_SHARE_ENTITLEMENT"
        elif amount is None:
            status = "UNPARSED_OR_AMBIGUOUS_AMOUNT"
        else:
            status = "AMOUNT_ONLY_PAYMENT_UNVERIFIED"
            row["indicative_gross_dividend_inr"] = round(shares) * amount
            total += row["indicative_gross_dividend_inr"]
        row["resolution"] = status
        statuses[status] += 1
    return {"dividend_records": len(dividends), "status_counts": dict(statuses),
        "indicative_gross_dividend_inr": total, "cash_or_NAV_credited_inr": 0.0,
        "note": "Not total return: payments, tax and record-date settled holdings unverified."}


def prepare_successor_events(protocol, closes, basis):
    """Resolve a frozen issuer protocol into replay coordinates and PIT scales."""
    if protocol.get("promotion_allowed") is not False:
        raise ValueError("Successor protocol must remain diagnostic-only")
    events = []
    for row in protocol.get("transitions", []):
        source, successor = row["source"], row["successor"]
        record = pd.Timestamp(row["record_date"])
        source_lock = pd.Timestamp(row.get("source_lock_date", row["record_date"]))
        release = pd.Timestamp(row["release_date"])
        if source not in basis or successor not in basis:
            raise ValueError(f"Unverified adjustment basis for {row['event_id']}")
        if (source not in closes or successor not in closes or source_lock not in closes.index
                or record not in closes.index or release not in closes.index):
            raise ValueError(f"Successor event is outside the PIT panel: {row['event_id']}")
        if source_lock > record or release < record or not np.isfinite(closes.at[release, successor]):
            raise ValueError(f"Invalid release evidence for {row['event_id']}")
        scale = lambda name, day: math.prod(f for ex_date, f in basis[name] if day < pd.Timestamp(ex_date))
        events.append({**row,
            "record_index": int(closes.index.get_loc(source_lock)),
            "release_index": int(closes.index.get_loc(release)),
            "source_index": int(closes.columns.get_loc(source)),
            "successor_index": int(closes.columns.get_loc(successor)),
            "source_scale": scale(source, source_lock),
            "successor_scale": scale(successor, release)})
    if len(events) != len(protocol.get("transitions", [])) or len({e["event_id"] for e in events}) != len(events):
        raise ValueError("Every successor transition requires a unique event id")
    return events


def vendor_exceptions(closes, actions):
    out = []
    for symbol, isin in (("AKG", "INE00Y801016"), ("RELIANCE", "INE002A01018"), ("GEOJITFSL", "INE007B01023")):
        name = "NSE_EQ_" + isin
        bars = load_bars([name], lake_root=DEFAULT_LAKE_ROOT, unit="days", interval=1)[name]
        vendor = bars.close.copy()
        vendor.index = pd.DatetimeIndex(vendor.index).tz_localize(None).normalize()
        vendor = vendor[~vendor.index.duplicated(keep="first")]
        common = closes[name].dropna().index.intersection(vendor.index)
        pair = pd.DataFrame({"pit": closes.loc[common, name], "vendor": vendor.loc[common]})
        ret = pair.pct_change(fill_method=None)
        for day in ret.index[(ret.pit - ret.vendor).abs() > .005]:
            previous = common[common.get_loc(day) - 1]
            matches = [a for a in actions if a.isin == isin and previous.date() < a.ex_date <= day.date()]
            evidence = []
            for observed_day in (previous, day):
                path = raw_path(BHAV_ROOT, observed_day.date())
                with zipfile.ZipFile(io.BytesIO(path.read_bytes())) as archive:
                    rows = list(csv.DictReader(io.StringIO(archive.read(archive.namelist()[0]).decode())))
                rows = [row for row in rows if row.get("ISIN") == isin and row.get("SERIES", row.get("SctySrs")) == "EQ"]
                if len(rows) == 1:
                    row = rows[0]
                    evidence.append({"date": str(observed_day.date()), "archive": str(path), "sha256": digest(path),
                        "exchange_close": float(row.get("CLOSE", row.get("ClsPric"))),
                        "exchange_last": float(row.get("LAST", row.get("LastPric"))),
                        "vendor_close": float(vendor.loc[observed_day])})
            status = "ENTITLEMENT_BASIS_DIFFERENCE_REVIEW" if any(a.kind in ("rights", "demerger", "arrangement") for a in matches) else "UNEXPLAINED_SOURCE_DISAGREEMENT"
            if not matches and len(evidence) == 2 and all(math.isclose(e["exchange_last"], e["vendor_close"], abs_tol=1e-8) for e in evidence):
                status = "VENDOR_LAST_VERSUS_EXCHANGE_CLOSE_CONFIRMED"
            out.append({"symbol": symbol, "instrument": name, "date": str(day.date()),
                "previous_common_date": str(previous.date()), "pit_return": float(ret.loc[day, "pit"]),
                "vendor_return": float(ret.loc[day, "vendor"]),
                "actions": [{"kind": a.kind, "subject": a.subject} for a in matches],
                "status": status, "source_rows": evidence})
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--be-exits", action="store_true", help="Separate conditional BE exit diagnostic")
    parser.add_argument("--dividends", action="store_true", help="BE replay plus conservative gross-dividend receivables")
    parser.add_argument("--volatility-overlay", action="store_true", help="Fixed portfolio-volatility overlay diagnostic")
    # MFT-179: the chain can be re-derived on another stage-1 directory and panel.
    # Defaults are the 20260917 chain; --end-date defaults to the day before the
    # a2mom holdout cutoff, as in every A2 study (MFT-165).
    parser.add_argument("--validation-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    add_end_date_argument(parser)
    add_archive_end_argument(parser)
    parser.add_argument("--write", action="store_true",
                        help="Write the valuation ledgers of a fresh directory instead of asserting saved ones")
    parser.add_argument("--panel-factors", action="store_true",
                        help="Stage 0 (MFT-212): write the panel's own factors; run before stage 1")
    args = parser.parse_args()
    root, pit_root = args.validation_dir, args.pit_root
    if args.panel_factors:
        report = write_panel_factors(root, pit_root)
        print(f"{len(report['factors'])} entities with factors; rebuild matches the stored panel")
        return
    out, successor_out = root / "reconciliation", root / "reconciliation" / "successors"
    resource.setrlimit(resource.RLIMIT_AS, (3 * 1024**3, 3 * 1024**3))
    protocol = read_json(out / "protocol.json")
    if protocol.get("promotion_allowed") is not False:
        raise ValueError("Frozen diagnostic protocol required")
    original = read_json(root / "validation.json")
    fees = read_json(root / "protocol.json")
    assert digest(root / "protocol.json") == protocol["parent_protocol_sha256"]
    for path, expected in original["input_sha256"].items():
        assert digest(Path(path)) == expected, path
    print("Loading unchanged signal panel and exchange series", flush=True)
    closes, frames = load_closes_pit(pit_root, end=args.end_date)
    del frames
    series = tuple(original["raw_price_audit"]["series"])  # as stage 1 read them (MFT-212)
    raw, eq_audit = raw_panel(closes, series=series, pit_root=pit_root,
                              archive_end=args.archive_end, execution_series=("EQ",))
    be, be_audit = raw_panel(closes, series=("BE",), pit_root=pit_root, archive_end=args.archive_end)
    assert eq_audit["archive_content_sha256"] == original["raw_price_audit"]["archive_content_sha256"]
    assert eq_audit["archive_content_sha256"] == be_audit["archive_content_sha256"]
    actions = chain_actions()
    entities = []
    for line in (pit_root / "entities.jsonl").read_text().splitlines():
        row = json.loads(line)
        row["first_date"], row["last_date"] = date.fromisoformat(row["first_date"]), date.fromisoformat(row["last_date"])
        entities.append(Entity(**row))
    if (root / PANEL_FACTORS).exists():
        saved = read_json(root / PANEL_FACTORS)
        assert saved["input_sha256"] == original["input_sha256"], "stage 0 read another panel"
        native_factors = {entity: [(date.fromisoformat(day), factor) for day, factor in events]
                          for entity, events in saved["factors"].items()}
    else:  # a pre-package chain: the action list was the panel's whole factor set
        native_factors = adjustment_factors(actions, entities)
    names = Counter("NSE_EQ_" + e.entity_id.split(":")[1] for e in entities)
    factors = {"NSE_EQ_" + e.entity_id.split(":")[1]: native_factors.get(e.entity_id, [])
               for e in entities if names["NSE_EQ_" + e.entity_id.split(":")[1]] == 1}
    marked, basis, overlay_audit = valuation_overlay(closes, raw, be, factors)
    del be
    successor_protocol = read_json(out / "successor_protocol.json")
    successor_events = prepare_successor_events(successor_protocol, marked, basis)
    successor_out.mkdir(parents=True, exist_ok=True)
    aliases = pit_isin_aliases(pit_root)
    kinds, details = {}, {}
    for a in actions:
        name, day = aliases.get("NSE_EQ_" + a.isin), pd.Timestamp(a.ex_date)
        if name not in closes.columns or day not in closes.index:
            continue
        key = (int(closes.index.get_loc(day)), int(closes.columns.get_loc(name)))
        kinds.setdefault(key, []).append(a.kind)
        factor = math.prod(f for d, f in basis[name] if d >= a.ex_date) if name in basis else None
        details.setdefault(key, []).append({"symbol": a.symbol, "ex_date": str(a.ex_date),
            "kind": a.kind, "subject": a.subject, "pre_ex_adjustment_factor": factor})
    for rows in details.values():
        dividend_rows = [row for row in rows if "dividend" in row["subject"].lower()]
        if len(dividend_rows) == 1:
            amount = dividend_rupees(dividend_rows[0]["subject"])
            if amount is not None:
                dividend_rows[0]["gross_dividend_per_share"] = amount
    turnover = pit_notional_panel(pit_root, end=args.end_date).reindex_like(closes)
    membership = select_universe(turnover, UniverseParams(target_size=500))
    dates = rebalance_dates(closes.index)
    dates = dates[dates.to_period("M") < closes.index[-1].to_period("M")]
    capital = fees["capital_inr"]
    weights = {label: factory(closes, membership, dates, capital).loc[dates] / capital
               for label, factory in (("raw", raw_positions), ("risk_adjusted", risk_adjusted_positions))}
    bench = membership.loc[dates].where(closes.loc[dates].notna(), False).astype(float)
    weights["benchmark"] = bench.div(bench.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    start = purged_walk_forward_splits(len(closes), n_splits=N_SPLITS,
        holding_bars=HOLDING_BARS, embargo_bars=EMBARGO_BARS)[0].test_start
    if args.volatility_overlay:
        if root != DEFAULT_OUT:
            raise ValueError("The volatility overlay runs on the 20260917 chain only")
        from data.research.momentum_volatility_overlay import run_study
        run_study(marked, raw, weights, basis, kinds, details, successor_events, start, fees, eq_audit)
        return
    if args.be_exits or args.dividends:
        from data.research.momentum_be_exit_study import run_study
        run_study(marked, raw, weights, basis, kinds, details, successor_events, start, fees, eq_audit,
                  dividend_delay_calendar_days=30 if args.dividends else None,
                  root=root, pit_root=pit_root, archive_end=args.archive_end)
        return
    report = {"status": "BLOCKED_DIAGNOSTIC_ONLY", "promotion_allowed": False,
        "protocol_sha256": digest(out / "protocol.json"),
        "successor_protocol_sha256": digest(out / "successor_protocol.json"),
        "EQ_archive": eq_audit, "BE_archive": be_audit,
        "overlay": overlay_audit, "vendor_exceptions": vendor_exceptions(closes, actions),
        "scenarios": {}, "baseline_ledgers_reproduced": 0, "valuation_ledgers_reproduced": 0}
    for scenario in fees["scenarios"]:
        name = scenario["name"]
        print("Reconciling " + name, flush=True)
        books, audits = {}, {}
        for label, decisions in weights.items():
            kwargs = dict(start=start, capital=capital, delay=scenario["execution_delay_sessions"],
                          slip_bps=scenario["slippage_bps_per_side"], fees=fees)
            baseline, _ = replay(closes, raw, decisions, **kwargs)
            saved = pd.read_csv(root / f"{name}_{label}_daily.csv", index_col="date", parse_dates=True)
            pd.testing.assert_frame_equal(baseline, saved, check_freq=False, rtol=1e-12, atol=1e-7)
            report["baseline_ledgers_reproduced"] += 1
            valuation, _ = replay(marked, raw, decisions, action_kinds=kinds, action_details=details, **kwargs)
            if args.write:
                valuation.to_csv(out / f"{name}_{label}_daily.csv")
            else:
                saved_valuation = pd.read_csv(out / f"{name}_{label}_daily.csv", index_col="date", parse_dates=True)
                pd.testing.assert_frame_equal(valuation, saved_valuation, check_freq=False, rtol=1e-12, atol=1e-7)
                report["valuation_ledgers_reproduced"] += 1
            book, audit = replay(marked, raw, decisions, action_kinds=kinds, action_details=details,
                                 successor_events=successor_events, **kwargs)
            audit.pop("trade_notional_by_cell")
            records = audit.pop("held_action_records")
            audit["entitlements"] = entitlement_summary(records)
            write_json(successor_out / f"{name}_{label}_entitlements.json", records)
            book.to_csv(successor_out / f"{name}_{label}_daily.csv")
            books[label], audits[label] = book, audit
        report["scenarios"][name] = {label: {"metrics": paired_metrics(book, books["benchmark"], capital), "audit": audits[label]}
                                     for label, book in books.items()}
        write_json(successor_out / "successor_reconciliation.json", report)
    report["source_sha256"] = {str(p): digest(p) for p in (Path(__file__), Path("research/data/research/momentum_net_validation.py"),
        Path("research/data/research/pit_panel.py"), Path("research/data/research/corporate_actions.py"))}
    report["actions_sha256"] = {str(p): digest(p) for p in sorted((ACTION_ROOT / "raw").glob("*.jsonl"))}
    report["pit_root"], report["end_date"] = str(pit_root), str(args.end_date)
    report["archive_end"] = str(args.archive_end) if args.archive_end else None
    report["peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    json.dumps(report, allow_nan=False)
    write_json(successor_out / "successor_reconciliation.json", report)
    print(json.dumps({"status": report["status"], "report": str(successor_out / "successor_reconciliation.json"),
                      "valuation_ledgers_written" if args.write else "valuation_ledgers_reproduced":
                      9 if args.write else report["valuation_ledgers_reproduced"],
                      "peak_rss_mib": report["peak_rss_mib"]}))


if __name__ == "__main__":
    main()
