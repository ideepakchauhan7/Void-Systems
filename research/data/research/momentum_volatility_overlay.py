"""Fixed portfolio-volatility overlay on the reconciled momentum diagnostic."""
from __future__ import annotations

import json
import math
import resource
from pathlib import Path

import numpy as np
import pandas as pd

from agents.shared.utils import read_json, write_json
from data.research.momentum_be_exit_study import DIVIDEND_OUT, load_evidence
from data.research.momentum_net_validation import DEFAULT_OUT, digest, paired_metrics, replay


OUT = DEFAULT_OUT / "reconciliation/volatility_overlay_20260918"


def causal_exposure_schedule(
    base_book: pd.DataFrame,
    decision_dates: pd.DatetimeIndex,
    *,
    capital: float,
    lookback: int = 63,
    target: float = 0.12,
) -> pd.Series:
    """Exposure known before each decision from the unscaled base book only."""
    daily = base_book.equity.pct_change(fill_method=None)
    daily.iloc[0] = base_book.equity.iloc[0] / capital - 1
    exposures = []
    for decision in decision_dates:
        history = daily.loc[daily.index < decision].tail(lookback)
        if len(history) != lookback or not np.isfinite(history.to_numpy()).all():
            exposures.append(0.0)
            continue
        volatility = float(history.std(ddof=1) * math.sqrt(252))
        exposures.append(min(1.0, target / volatility) if math.isfinite(volatility) and volatility > 0 else 0.0)
    return pd.Series(exposures, index=decision_dates, name="exposure")


def _slim_audit(audit: dict) -> dict:
    audit = dict(audit)
    audit.pop("trade_notional_by_cell", None)
    audit.pop("held_action_records", None)
    return audit


def run_study(marked, raw, weights, basis, kinds, details, events, start, fees, eq_audit) -> None:
    protocol = read_json(OUT / "protocol.json")
    if protocol.get("promotion_allowed") is not False:
        raise ValueError("Predeclared diagnostic protocol required")
    params = protocol["parameters"]
    evidence, evidence_audit = load_evidence(marked, basis)
    if evidence_audit["archive_content_sha256"] != eq_audit["archive_content_sha256"]:
        raise ValueError("BE and EQ archives must match")

    protected = [
        OUT / "protocol.json",
        DEFAULT_OUT / "protocol.json",
        DEFAULT_OUT / "reconciliation/successor_protocol.json",
        DIVIDEND_OUT / "protocol.json",
        Path("research/data/research/momentum_net_validation.py"),
        Path("research/data/research/momentum_reconciliation.py"),
        Path("research/data/research/momentum_be_exit_study.py"),
        Path(__file__),
    ]
    fingerprints = {str(path): digest(path) for path in protected}
    result = {
        "status": "BLOCKED_VOLATILITY_OVERLAY_DIAGNOSTIC",
        "promotion_allowed": False,
        "complete": False,
        "input_sha256": fingerprints,
        "evidence": evidence_audit,
        "baseline_ledgers_reproduced": 0,
        "scenarios": {},
    }
    capital = float(fees["capital_inr"])
    lookback = int(params["lookback_sessions"])
    target = float(params["annual_volatility_target"])
    calibration_count = int(params["calibration_decisions"])

    for scenario in protocol["scenarios"]:
        name = scenario["name"]
        print("Volatility overlay: " + name, flush=True)
        kwargs = dict(
            capital=capital,
            delay=int(scenario["execution_delay_sessions"]),
            slip_bps=float(scenario["slippage_bps_per_side"]),
            fees=fees,
            action_kinds=kinds,
            action_details=details,
            successor_events=events,
            be_exit={
                **evidence,
                "participation": float(scenario["be_participation"]),
                "extra_bps": float(scenario["be_extra_bps"]),
            },
            dividend_delay_calendar_days=30,
        )
        full_books = {}
        for label, decisions in weights.items():
            book, _ = replay(marked, raw, decisions, start=start, **kwargs)
            saved = pd.read_csv(DIVIDEND_OUT / f"{name}_{label}_daily.csv", index_col="date", parse_dates=True)
            pd.testing.assert_frame_equal(book, saved, check_freq=False, rtol=1e-12, atol=1e-7)
            full_books[label] = book
            result["baseline_ledgers_reproduced"] += 1

        schedules = {
            label: causal_exposure_schedule(
                full_books[label], weights[label].index, capital=capital, lookback=lookback, target=target
            )
            for label in ("raw", "risk_adjusted")
        }
        eligible = {
            label: schedule.index[(schedule > 0) & (schedule.index > full_books[label].index[0])]
            for label, schedule in schedules.items()
        }
        if any(len(dates) <= calibration_count for dates in eligible.values()):
            raise ValueError("Insufficient eligible decisions for frozen calibration")
        calibration_end = max(dates[calibration_count - 1] for dates in eligible.values())
        later_decisions = weights["raw"].index[weights["raw"].index > calibration_end]
        if later_decisions.empty:
            raise ValueError("No post-calibration evaluation decision")
        evaluation_decision = later_decisions[0]
        evaluation_start = int(marked.index.get_loc(evaluation_decision)) + int(scenario["execution_delay_sessions"])
        if evaluation_start >= len(marked):
            raise ValueError("Evaluation starts outside the panel")
        evaluation_events = [event for event in events if int(event["record_index"]) >= evaluation_start]

        books = {}
        audits = {}
        benchmark, audit = replay(
            marked, raw, weights["benchmark"], start=evaluation_start,
            **{**kwargs, "successor_events": evaluation_events},
        )
        books["benchmark"], audits["benchmark"] = benchmark, _slim_audit(audit)
        scenario_meta = {
            "calibration_end_decision": str(calibration_end.date()),
            "evaluation_decision": str(evaluation_decision.date()),
            "evaluation_first_session": str(marked.index[evaluation_start].date()),
            "lookback_sessions": lookback,
            "target_annual_volatility": target,
            "strategies": {},
        }
        for label in ("raw", "risk_adjusted"):
            calibration_dates = eligible[label][:calibration_count]
            constant = float(schedules[label].loc[calibration_dates].mean())
            dynamic_weights = weights[label].mul(schedules[label], axis=0)
            constant_weights = weights[label] * constant
            scenario_meta["strategies"][label] = {
                "constant_exposure": constant,
                "calibration_first_decision": str(calibration_dates[0].date()),
                "calibration_last_decision": str(calibration_dates[-1].date()),
                "post_calibration_dynamic_exposure": {
                    "mean": float(schedules[label].loc[evaluation_decision:].mean()),
                    "minimum": float(schedules[label].loc[evaluation_decision:].min()),
                    "maximum": float(schedules[label].loc[evaluation_decision:].max()),
                },
            }
            for variant, decisions in (
                ("base", weights[label]),
                ("overlay", dynamic_weights),
                ("constant", constant_weights),
            ):
                key = f"{label}_{variant}"
                book, audit = replay(
                    marked, raw, decisions, start=evaluation_start,
                    **{**kwargs, "successor_events": evaluation_events},
                )
                if book.cash.min() < -1e-6 or not np.isfinite(book.to_numpy()).all():
                    raise AssertionError("Invalid replay ledger")
                books[key], audits[key] = book, _slim_audit(audit)
                book.to_csv(OUT / f"{name}_{key}_daily.csv")

        scenario_result = {"meta": scenario_meta, "books": {}}
        for key, book in books.items():
            if key == "benchmark":
                continue
            base_key = key.rsplit("_", 1)[0] + "_base"
            constant_key = key.rsplit("_", 1)[0] + "_constant"
            scenario_result["books"][key] = {
                "versus_benchmark": paired_metrics(book, benchmark, capital),
                "versus_base": paired_metrics(book, books[base_key], capital),
                "versus_constant": paired_metrics(book, books[constant_key], capital),
                "audit": audits[key],
            }
        scenario_result["benchmark_audit"] = audits["benchmark"]
        result["scenarios"][name] = scenario_result
        write_json(OUT / "results.json", result)

    for path, expected in fingerprints.items():
        if digest(Path(path)) != expected:
            raise AssertionError(path)
    result["complete"] = True
    result["peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    json.dumps(result, allow_nan=False)
    write_json(OUT / "results.json", result)
    print(json.dumps({
        "status": result["status"],
        "report": str(OUT / "results.json"),
        "baseline_ledgers_reproduced": result["baseline_ledgers_reproduced"],
        "peak_rss_mib": result["peak_rss_mib"],
    }))
