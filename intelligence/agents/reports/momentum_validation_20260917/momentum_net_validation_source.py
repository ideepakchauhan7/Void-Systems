"""Diagnostic replay of existing momentum; never writes candidate or quality signals.

Run from the repository root with PYTHONPATH=research:intelligence .venv/bin/python
-m data.research.momentum_net_validation. Protocol is recorded before results.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import resource
from pathlib import Path

import numpy as np
import pandas as pd

from agents.shared.utils import read_json, write_json
from data.research.bar_backtester import (
    DEFAULT_LAKE_ROOT, purged_walk_forward_splits, run_purged_walk_forward,
)
from data.research.bhavcopy_backfill import DEFAULT_ROOT, parse, raw_path, stored_days
from data.research.corporate_actions import load_actions
from data.research.india_costs import InstrumentClass, one_side, rates_for
from data.research.liquid_universe import UniverseParams, load_panel, rebalance_dates, select_universe
from data.research.momentum_riskadjusted_study import make_signal, raw_positions, risk_adjusted_positions
from data.research.momentum_signal import MomentumParams, make_momentum_signal
from data.research.momentum_study import (
    EMBARGO_BARS, HOLDING_BARS, N_SPLITS, PIT_PANEL_ROOT, WARMUP_SESSIONS,
    load_closes_pit, pit_isin_aliases, pit_notional_panel,
)
from data.research.pit_panel import validate_against_lake

DEFAULT_OUT = Path("intelligence/agents/reports/momentum_validation_20260917")


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def raw_panel(closes: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Stream raw bhavcopies; collisions are missing, never silently averaged."""
    aliases = pit_isin_aliases()
    columns = {name: i for i, name in enumerate(closes.columns)}
    dates = {d.date(): i for i, d in enumerate(closes.index)}
    values = np.full(closes.shape, np.nan)
    conflicts: set[tuple[int, int]] = set()
    unmatched = 0
    fingerprint = hashlib.sha256()
    days = stored_days(DEFAULT_ROOT)
    for number, day in enumerate(days):
        payload = raw_path(DEFAULT_ROOT, day).read_bytes()
        fingerprint.update(day.isoformat().encode() + payload)
        if day not in dates:
            continue
        i = dates[day]
        for row in parse(payload, day):
            name = aliases.get("NSE_EQ_" + row["isin"])
            if name not in columns:
                unmatched += 1
                continue
            j, price = columns[name], row["close"]
            if not np.isfinite(price) or price <= 0:
                continue
            if np.isfinite(values[i, j]) and values[i, j] != price:
                conflicts.add((i, j))
            values[i, j] = price
        if number % 500 == 0:
            print(f"Raw-price audit: {number}/{len(days)} archives", flush=True)
    for i, j in conflicts:
        values[i, j] = np.nan
    return pd.DataFrame(values, index=closes.index, columns=closes.columns), {
        "archives": len(days), "archive_content_sha256": fingerprint.hexdigest(),
        "conflicting_cells": len(conflicts), "unmapped_rows": unmatched,
        "adjusted_without_raw": int((closes.notna().to_numpy() & ~np.isfinite(values)).sum()),
    }


def validation_cost(notional: float, sell: bool, slip_bps: float, fees: dict) -> float:
    """Canonical cost plus explicit review-only corrections, no production edit."""
    if not math.isfinite(notional) or notional < 0 or not math.isfinite(slip_bps) or slip_bps < 0:
        raise ValueError("Nonnegative finite notional and slippage required")
    if notional == 0:
        return 0.0
    rates = rates_for(InstrumentClass.EQUITY_DELIVERY)
    delta_rate = fees["cash_exchange_rate_current"] - rates.exchange_txn
    delta_rate += fees["residual_ipft_rate_current"]
    added = notional * delta_rate + (fees["delivery_dp_rupees_per_scrip_sell_day"] if sell else 0)
    return (one_side(notional, sell, InstrumentClass.EQUITY_DELIVERY).total
            + added * (1 + fees["gst_rate"]) + notional * slip_bps / 10000)


def replay(
    closes: pd.DataFrame, raw: pd.DataFrame, decisions: pd.DataFrame,
    *, start: int, capital: float, delay: int, slip_bps: float, fees: dict,
    action_kinds: dict[tuple[int, int], list[str]] | None = None,
) -> tuple[pd.DataFrame, dict]:
    """Causal, cash-funded, integer-share entries; missing prices prohibit fills.

    Adjusted units remain constant between rebalances, so splits change actual
    shares without inventing turnover. Cash distributions remain an explicit
    unresolved audit item. A stale mark is valuation only, never a fill price.
    """
    if not closes.index.equals(raw.index) or not closes.columns.equals(raw.columns):
        raise ValueError("Raw and adjusted panels must align exactly")
    if closes.index.has_duplicates or not closes.index.is_monotonic_increasing or closes.columns.has_duplicates:
        raise ValueError("Unique, sorted observations required")
    if not math.isfinite(capital) or capital <= 0 or delay not in (0, 1) or not 0 <= start < len(closes):
        raise ValueError("Invalid replay parameters")
    if not decisions.columns.equals(closes.columns) or decisions.index.has_duplicates:
        raise ValueError("Decisions must have unique dates and matching columns")
    weights = decisions.to_numpy()
    if not np.isfinite(weights).all() or (weights < 0).any() or (weights.sum(axis=1) > 1 + 1e-9).any():
        raise ValueError("Long-only finite unleveraged weights required")
    prices, raw_prices = closes.to_numpy(), raw.to_numpy()
    schedule = {}
    for date, row in decisions.iterrows():
        if date not in closes.index:
            raise ValueError("Decision date outside panel")
        execution = closes.index.get_loc(date) + delay
        if execution < len(closes):
            schedule[int(execution)] = row.to_numpy()
    prior = [i for i in schedule if i <= start]
    if prior:
        schedule[start] = schedule[max(prior)]
    units = np.zeros(closes.shape[1])
    marks = np.zeros_like(units)
    cash, previous = capital, capital
    records, missing_names, fractional_names = [], set(), set()
    action_counts: dict[str, int] = {}
    max_participation_trades = []
    missing_days = blocked_sales = skipped_buys = 0
    costs_total = turnover_total = 0.0
    for i in range(start, len(closes)):
        valid = np.isfinite(prices[i]) & (prices[i] > 0)
        executable = valid & np.isfinite(raw_prices[i]) & (raw_prices[i] > 0)
        held = units > 1e-12
        gap = held & ~valid
        missing_days += int(gap.sum())
        missing_names.update(closes.columns[gap])
        for j in np.flatnonzero(held):
            for kind in (action_kinds or {}).get((i, int(j)), []):
                action_counts[kind] = action_counts.get(kind, 0) + 1
        marks[valid] = prices[i, valid]
        before = cash + float(units @ marks)
        day_cost = day_turnover = 0.0
        day_trades = 0
        if i in schedule or i == len(closes) - 1:
            target_weights = np.zeros_like(units) if i == len(closes) - 1 else schedule[i]
            desired = units.copy()
            # Locked holdings are already invested: do not allocate their mark a
            # second time or cash-starve later names in alphabetical order.
            locked_value = float(units[~executable] @ marks[~executable])
            allocation = max(0.0, before - locked_value) * 0.99
            for j in np.flatnonzero(executable):
                ratio = prices[i, j] / raw_prices[i, j]
                actual_shares = units[j] * ratio
                if abs(actual_shares - round(actual_shares)) > 1e-5:
                    fractional_names.add(str(closes.columns[j]))
                desired_shares = math.floor(allocation * target_weights[j] / raw_prices[i, j])
                desired[j] = desired_shares / ratio
            blocked_sales += int((~executable & held & (target_weights == 0)).sum())
            skipped_buys += int((~executable & (target_weights > 0)).sum())
            for sell in (True, False):
                delta = desired - units
                active = executable & ((delta < -1e-10) if sell else (delta > 1e-10))
                for j in np.flatnonzero(active):
                    ratio = prices[i, j] / raw_prices[i, j]
                    # Corporate fractional entitlements cannot be sold as shares.
                    trade_units = math.floor(abs(delta[j]) * ratio + 1e-9) / ratio
                    amount = trade_units * prices[i, j]
                    fee = validation_cost(amount, sell, slip_bps, fees)
                    if not sell and amount + fee > cash:
                        # Rare cash constraint: shrink to whole raw shares; no borrowing.
                        qty = max(0, math.floor((cash - fee) / raw_prices[i, j]))
                        amount = qty * raw_prices[i, j]
                        fee = validation_cost(amount, sell, slip_bps, fees)
                        trade_units = amount / prices[i, j]
                    if amount <= 0:
                        continue
                    if sell:
                        units[j] -= trade_units
                        cash += amount - fee
                    else:
                        if amount + fee > cash + 1e-7:
                            raise AssertionError("Cash budget exceeded")
                        units[j] += trade_units
                        cash -= amount + fee
                    day_cost += fee
                    day_turnover += amount
                    day_trades += 1
                    max_participation_trades.append((i, int(j), float(amount)))
        if cash < -1e-6:
            raise AssertionError("Negative cash balance")
        equity = cash + float(units @ marks)
        records.append((closes.index[i], equity, equity - previous, day_cost, day_turnover, cash, day_trades))
        previous = equity
        costs_total += day_cost
        turnover_total += day_turnover
    frame = pd.DataFrame(records, columns=["date", "equity", "pnl", "cost", "turnover", "cash", "orders"]).set_index("date")
    unresolved = float(units @ marks)
    unresolved_positions = []
    for j in np.flatnonzero(units > 1e-12):
        observed = np.flatnonzero(np.isfinite(prices[:, j]))
        unresolved_positions.append({"instrument": str(closes.columns[j]),
            "marked_value_inr": float(units[j] * marks[j]),
            "last_price_date": str(closes.index[observed[-1]].date()) if len(observed) else None})
    return frame, {
        "total_cost_inr": costs_total, "turnover_inr": turnover_total,
        "held_missing_price_name_days": missing_days, "missing_price_names": sorted(missing_names),
        "blocked_sale_attempts": blocked_sales, "skipped_buy_attempts": skipped_buys,
        "fractional_entitlement_names": sorted(fractional_names),
        "held_corporate_action_counts": action_counts,
        "final_unliquidated_mark_inr": unresolved,
        "final_unliquidated_positions": sorted(unresolved_positions, key=lambda x: -x["marked_value_inr"]),
        "final_zero_recovery_equity_inr": float(cash),
        "trade_notional_by_cell": max_participation_trades,
    }


def paired_metrics(book: pd.DataFrame, benchmark: pd.DataFrame, capital: float) -> dict:
    if not book.index.equals(benchmark.index):
        raise ValueError("Identical scoring dates required")
    daily = book.equity.pct_change(fill_method=None)
    daily.iloc[0] = book.equity.iloc[0] / capital - 1
    bench_daily = benchmark.equity.pct_change(fill_method=None)
    bench_daily.iloc[0] = benchmark.equity.iloc[0] / capital - 1
    monthly = (1 + daily).groupby(daily.index.to_period("M")).prod() - 1
    bench_monthly = (1 + bench_daily).groupby(bench_daily.index.to_period("M")).prod() - 1
    excess = monthly - bench_monthly
    values = excess.to_numpy()
    rng = np.random.default_rng(17)
    starts = rng.integers(0, len(values), size=(2000, math.ceil(len(values) / 3)))
    indices = ((starts[:, :, None] + np.arange(3)) % len(values)).reshape(2000, -1)[:, :len(values)]
    distribution = values[indices].mean(axis=1) * 12
    years = (book.index[-1] - book.index[0]).days / 365.25
    peak = np.maximum.accumulate(np.r_[capital, book.equity.to_numpy()])[1:]
    sharpe = float(daily.mean() / daily.std(ddof=1) * np.sqrt(252)) if daily.std(ddof=1) > 0 else None
    return {
        "sessions": len(book), "first": str(book.index[0].date()), "last": str(book.index[-1].date()),
        "monthly_observations_including_boundary_stubs": len(monthly),
        "book_cagr_pct": float(((book.equity.iloc[-1] / capital) ** (1 / years) - 1) * 100),
        "benchmark_cagr_pct": float(((benchmark.equity.iloc[-1] / capital) ** (1 / years) - 1) * 100),
        "daily_sharpe_zero_cash_rate": sharpe,
        "max_drawdown_pct_peak_equity": float(np.max(1 - book.equity.to_numpy() / peak) * 100),
        "annualized_mean_monthly_net_excess_pct": float(excess.mean() * 1200),
        "paired_3month_block_bootstrap_95_interval_pct": (np.quantile(distribution, [0.025, 0.975]) * 100).tolist(),
        "monthly_net_excess": {str(k): float(v) for k, v in excess.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_AS, (3 * 1024**3, 3 * 1024**3))
    protocol = read_json(args.out_dir / "protocol.json")
    if not protocol or protocol.get("promotion_allowed") is not False:
        raise ValueError("Review-only protocol must exist before running")
    print("Loading exact PIT inputs", flush=True)
    closes, frames = load_closes_pit()
    del frames
    turnover = pit_notional_panel().reindex(index=closes.index, columns=closes.columns)
    membership = select_universe(turnover, UniverseParams(target_size=500))
    dates = rebalance_dates(closes.index)
    capital = float(protocol["capital_inr"])
    splits = purged_walk_forward_splits(len(closes), n_splits=N_SPLITS, holding_bars=HOLDING_BARS, embargo_bars=EMBARGO_BARS)
    report = {
        "status": "BLOCKED_DIAGNOSTIC_ONLY", "promotion_allowed": False,
        "protocol_sha256": digest(args.out_dir / "protocol.json"),
        "packages": {name: importlib.metadata.version(name) for name in ("numpy", "pandas", "pyarrow", "pytest")},
        "input_sha256": {str(p): digest(p) for p in sorted(PIT_PANEL_ROOT.iterdir()) if p.is_file()},
        "quality_signal": read_json("intelligence/agents/signals/research_historical_data_quality.json"),
        "panel": {"sessions": len(closes), "names": len(closes.columns), "first": str(closes.index[0].date()), "last": str(closes.index[-1].date()),
                  "duplicate_dates": int(closes.index.duplicated().sum()), "nonpositive_prices": int((closes <= 0).sum().sum())},
        "legacy_reproduction": {}, "scenarios": {},
        "limitations": ["Global quality is PARTIAL; this diagnostic cannot certify it.",
                        "Previously examined dates are not an independent holdout.",
                        "Cash dividends, rights and demerger consideration are not modelled.",
                        "Stale marks and fractional corporate entitlements prevent executable-return claims.",
                        "Close prices and assumed 2/4 bps slippage are not measured bid/ask fills.",
                        "Immediate reuse of sell proceeds; broker settlement buying-power rules not validated.",
                        "Contemporary fees applied throughout: not a historical contract-note reconstruction."],
    }
    for label, signal in {
        "raw": make_momentum_signal(membership, dates, MomentumParams(leg="longonly", gross_notional=capital)),
        "risk_adjusted": make_signal(membership, dates, capital),
    }.items():
        print(f"Reproducing existing {label} walk-forward", flush=True)
        result = run_purged_walk_forward(closes, signal, capital=capital, n_splits=N_SPLITS,
            holding_bars=HOLDING_BARS, embargo_bars=EMBARGO_BARS, instrument_class=InstrumentClass.EQUITY_DELIVERY,
            slippage_bps=2, bars_per_year=252, warmup_bars=WARMUP_SESSIONS, per_instrument_trades=True)
        report["legacy_reproduction"][label] = {"test_sharpe": result.test_sharpe, "test_net_pnl": float(result.test_net_pnl.sum()), "split_test_sharpes": result.split_test_sharpes}
        result.test_net_pnl.to_csv(args.out_dir / f"legacy_{label}_daily.csv", header=["net_pnl"])
        write_json(args.out_dir / "validation.json", report)
    print("Cross-checking PIT return lineage", flush=True)
    native = load_panel(PIT_PANEL_ROOT / "adjusted_close.npz")
    report["pit_vs_vendor_sample"] = validate_against_lake(native, DEFAULT_LAKE_ROOT)
    report["panel"]["native_entities"] = len(native.columns)
    report["panel"]["entities_merged_by_legacy_loader"] = len(native.columns) - len(closes.columns)
    del native
    raw, report["raw_price_audit"] = raw_panel(closes)
    # Exclude the terminal partial month from new decision generation.
    decision_dates = dates[dates.to_period("M") < closes.index[-1].to_period("M")]
    weights = {}
    for label, factory in (("raw", raw_positions), ("risk_adjusted", risk_adjusted_positions)):
        positions = factory(closes, membership, decision_dates, capital)
        weights[label] = positions.loc[decision_dates] / capital
        del positions
    bench = membership.loc[decision_dates].where(closes.loc[decision_dates].notna(), False).astype(float)
    weights["benchmark"] = bench.div(bench.sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    action_kinds = {}
    aliases = pit_isin_aliases()
    for action in load_actions():
        date = pd.Timestamp(action.ex_date)
        name = aliases.get("NSE_EQ_" + action.isin)
        if date in closes.index and name in closes.columns:
            key = (int(closes.index.get_loc(date)), int(closes.columns.get_loc(name)))
            action_kinds.setdefault(key, []).append(action.kind)
    for scenario in protocol["scenarios"]:
        print(f"Share-based replay: {scenario['name']}", flush=True)
        books, audits = {}, {}
        for label in ("benchmark", "raw", "risk_adjusted"):
            book, audit = replay(closes, raw, weights[label], start=splits[0].test_start, capital=capital,
                delay=scenario["execution_delay_sessions"], slip_bps=scenario["slippage_bps_per_side"], fees=protocol,
                action_kinds=action_kinds)
            trades = audit.pop("trade_notional_by_cell")
            fractions = [n / float(turnover.iat[i, j]) for i, j, n in trades
                         if np.isfinite(turnover.iat[i, j]) and turnover.iat[i, j] > 0]
            audit["max_realized_daily_turnover_participation"] = max(fractions, default=None)
            audit["orders_above_1pct_realized_daily_turnover"] = sum(f > 0.01 for f in fractions)
            audit["participation_is_ex_post_diagnostic_not_order_sizing"] = True
            audit["orders_without_turnover_measurement"] = len(trades) - len(fractions)
            books[label], audits[label] = book, audit
            book.to_csv(args.out_dir / f"{scenario['name']}_{label}_daily.csv")
        report["scenarios"][scenario["name"]] = {
            label: {"metrics": paired_metrics(book, books["benchmark"], capital), "audit": audits[label]}
            for label, book in books.items()
        }
        write_json(args.out_dir / "validation.json", report)
    report["source_sha256"] = {str(p): digest(p) for p in (
        Path(__file__), Path("research/data/research/india_costs.py"),
        Path("research/data/research/momentum_signal.py"), Path("research/data/research/momentum_riskadjusted_study.py"),
        Path("research/data/research/bar_backtester.py"), Path("research/data/research/liquid_universe.py"),
        Path("research/data/research/momentum_study.py"), Path("research/data/research/corporate_actions.py"))}
    report["peak_rss_mib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    json.dumps(report, allow_nan=False)
    write_json(args.out_dir / "validation.json", report)
    print(json.dumps({"status": report["status"], "report": str(args.out_dir / "validation.json"), "peak_rss_mib": report["peak_rss_mib"]}))


if __name__ == "__main__":
    main()
