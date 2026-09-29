"""Write the two verification files the candidate-scoped PIT gate reads (MFT-179).

Stage 1 (`momentum_net_validation`) and stage 3 (`momentum_reconciliation
--be-exits`) write ledgers and results; the gate trusts them only through a
`verification.json` beside each. The 20260917 chain's two files predate the
repo and had no generator. This writes both from the same checks those files
record, and invents none:

  validation  source and input hashes, protocol hash, legacy Sharpes against the
              candidate documents, the test run, per-ledger accounting, and the
              terminal zero-recovery sensitivity.
  execution   input hashes, successor ledgers reproduced, the test run, and per
              ledger: accounting, order counts and the ledger hash.

Run from the repo root:
    PYTHONPATH=research:intelligence .venv/bin/python -m data.research.momentum_chain_verify \\
        --validation-dir intelligence/agents/reports/momentum_validation_20260929 \\
        --raw-document research/data/analytics/backtest_a2mom_12m1_quintile_longonly_20260929.json \\
        --risk-adjusted-document research/data/analytics/backtest_a2rav_12m1_quintile_longonly_20260929.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from agents.shared.utils import read_json, write_json
from data.research.momentum_be_exit_study import BE_EXITS
from data.research.momentum_net_validation import digest, paired_metrics

LABELS = ("raw", "risk_adjusted", "benchmark")
TEST_FILES = (
    "tests/unit/test_momentum_net_validation.py",
    "tests/unit/test_momentum_signal.py",
    "tests/unit/test_momentum_reconciliation.py",
    "tests/unit/test_candidate_pit_quality_gate.py",
    "tests/unit/test_momentum_chain_verify.py",
)
SENSITIVITY_NOTE = ("Write off all residual marked holdings only at terminal date in both strategy and "
                    "benchmark; excludes omitted distributions and does not establish executable returns.")
EXECUTION_CHECKS = ("finite values, nonnegative cash, PnL/equity, total cost/turnover, "
                    "terminal mark plus unsettled cash, completed successor grants")


def read_ledger(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, index_col="date", parse_dates=True)


def ledger_failures(book: pd.DataFrame, audit: dict, receivables: float = 0.0) -> list[str]:
    """Accounting identities every replay ledger must satisfy; empty means PASS."""
    failures = []
    if not np.isfinite(book.to_numpy(dtype=float)).all():
        failures.append("non-finite value")
    if book.cash.min() < -1e-6:
        failures.append(f"negative cash {book.cash.min():.6f}")
    if not np.allclose(book.pnl.iloc[1:], book.equity.diff().iloc[1:], atol=1e-6, rtol=0):
        failures.append("pnl != change in equity")
    if not math.isclose(book.cost.sum(), audit["total_cost_inr"], rel_tol=1e-9, abs_tol=1e-6):
        failures.append("total cost != audit")
    if not math.isclose(book.turnover.sum(), audit["turnover_inr"], rel_tol=1e-9, abs_tol=1e-6):
        failures.append("turnover != audit")
    terminal = book.cash.iloc[-1] + audit["final_unliquidated_mark_inr"] + receivables
    if not math.isclose(book.equity.iloc[-1], terminal, rel_tol=0, abs_tol=1e-6):
        failures.append("terminal equity != cash + mark + receivables")
    return failures


def run_tests() -> tuple[int, int]:
    """(passed, failed) for the chain's own tests, run in a fresh interpreter."""
    result = subprocess.run([sys.executable, "-m", "pytest", *TEST_FILES, "-q", "-p", "no:cacheprovider"],
                            capture_output=True, text=True, env={**os.environ, "AGENT_TEST_MODE": "true"})
    tail = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    count = lambda word: int(m.group(1)) if (m := re.search(rf"(\d+) {word}", tail)) else 0
    return count("passed"), count("failed") + count("error")


def verify_validation(root: Path, documents: dict[str, Path], tests: tuple[int, int]) -> dict:
    validation, protocol = read_json(root / "validation.json"), read_json(root / "protocol.json")
    capital = float(protocol["capital_inr"])
    hashes = {**validation["source_sha256"], **validation["input_sha256"]}
    mismatched = sorted(p for p, h in hashes.items() if not Path(p).is_file() or digest(Path(p)) != h)
    legacy = {label: (validation["legacy_reproduction"][label]["test_sharpe"],
                      read_json(path)["sharpe_ratio"]) for label, path in documents.items()}
    ledgers, sensitivity, failures = {}, {}, {}
    for scenario in protocol["scenarios"]:
        name = scenario["name"]
        books = {label: read_ledger(root / f"{name}_{label}_daily.csv") for label in LABELS}
        audits = {label: validation["scenarios"][name][label]["audit"] for label in LABELS}
        written_off = {label: book.assign(equity=book.equity.where(
            book.index != book.index[-1], book.equity - audits[label]["final_unliquidated_mark_inr"]))
            for label, book in books.items()}
        for label, book in books.items():
            key = f"{name}_{label}"
            failures[key] = ledger_failures(book, audits[label])
            ledgers[key] = {"sessions": len(book), "accounting_checks": "FAIL" if failures[key] else "PASS",
                            "minimum_cash_inr": float(book.cash.min())}
            metrics = paired_metrics(written_off[label], written_off["benchmark"], capital)
            sensitivity[key] = {k: metrics[k] for k in ("book_cagr_pct", "benchmark_cagr_pct",
                                "max_drawdown_pct_peak_equity", "annualized_mean_monthly_net_excess_pct")}
    passed = (not mismatched and validation["protocol_sha256"] == digest(root / "protocol.json")
              and all(a == b for a, b in legacy.values()) and tests[1] == 0 and tests[0] > 0
              and not any(failures.values()))
    return {
        "status": "PASS" if passed else "FAIL",
        "source_and_input_hashes": "MISMATCH" if mismatched else "MATCH",
        "hash_mismatches": mismatched,
        "protocol_hash": "MATCH" if validation["protocol_sha256"] == digest(root / "protocol.json") else "MISMATCH",
        "legacy_sharpes": "EXACT_MATCH" if all(a == b for a, b in legacy.values()) else "MISMATCH",
        "legacy_sharpe_pairs": {label: {"validation": a, "document": b, "document_path": str(documents[label])}
                                for label, (a, b) in legacy.items()},
        "tests": f"{tests[0]} passed" + (f", {tests[1]} failed" if tests[1] else ""),
        "test_files": list(TEST_FILES),
        "daily_ledgers": ledgers,
        "accounting_failures": {k: v for k, v in failures.items() if v},
        "terminal_zero_recovery_sensitivity": sensitivity,
        "sensitivity_note": SENSITIVITY_NOTE,
        "generator": "research/data/research/momentum_chain_verify.py (MFT-179)",
    }


def verify_execution(root: Path, tests: tuple[int, int]) -> dict:
    out = root / BE_EXITS
    results = read_json(out / "results.json")
    if results.get("complete") is not True:
        raise ValueError(f"{out / 'results.json'} is not complete")
    mismatched = sorted(p for p, h in results["input_sha256"].items()
                        if not Path(p).is_file() or digest(Path(p)) != h)
    ledgers, failures = [], {}
    for key, books in sorted(results["scenarios"].items()):
        for label in sorted(books):
            path = out / f"{key}_{label}_daily.csv"
            audit = books[label]["audit"]
            book = read_ledger(path)
            receivables = audit["final_BE_receivable_inr"] + audit["final_dividend_receivable_inr"]
            problems = ledger_failures(book, audit, receivables)
            if audit.get("pending_successor_events_at_end"):
                problems.append("successor grants pending at end")
            if problems:
                failures[str(path)] = problems
            ledgers.append({"BE_orders": len(audit["BE_sales"]), "ledger": str(path),
                            "orders": int(book.orders.sum()), "sha256": digest(path)})
    if failures:
        raise ValueError(f"Execution ledgers fail accounting: {failures}")
    return {
        "accounting_checks": EXECUTION_CHECKS,
        "baseline_ledgers_reproduced": results["baseline_ledgers_reproduced"],
        "input_hashes_match": not mismatched and tests[1] == 0 and tests[0] > 0,
        "hash_mismatches": mismatched,
        "ledgers": ledgers,
        "tests_passed": tests[0],
        "tests_failed": tests[1],
        "test_files": list(TEST_FILES),
        "generator": "research/data/research/momentum_chain_verify.py (MFT-179)",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--validation-dir", type=Path, required=True)
    parser.add_argument("--raw-document", type=Path, required=True)
    parser.add_argument("--risk-adjusted-document", type=Path, required=True)
    parser.add_argument("--no-write", action="store_true", help="Print only (used to check the old chain)")
    args = parser.parse_args()
    tests = run_tests()
    validation = verify_validation(args.validation_dir, {"raw": args.raw_document,
                                   "risk_adjusted": args.risk_adjusted_document}, tests)
    execution = verify_execution(args.validation_dir, tests)
    if not args.no_write:
        write_json(args.validation_dir / "verification.json", validation)
        write_json(args.validation_dir / BE_EXITS / "verification.json", execution)
    print(json.dumps({"validation_status": validation["status"],
                      "validation_hash_mismatches": validation["hash_mismatches"],
                      "execution_input_hashes_match": execution["input_hashes_match"],
                      "execution_hash_mismatches": execution["hash_mismatches"],
                      "tests": validation["tests"]}, indent=2))
    return 0 if validation["status"] == "PASS" and execution["input_hashes_match"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
