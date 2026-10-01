#!/usr/bin/env python3
"""A19 -- delivery accumulation, ONE declared cell (MFT-195, log 124).

Registered by the Head of Trading (Deepak Chauhan), session chat 2026-09-30,
before any delivery data was read. The cell and the prediction below are the
whole study: no grid, no second window, no alternative direction.

  universe      liquid-500 point in time (a2mom's `select_universe`, target 500),
                a2mom's month-end rebalance calendar
  score         delivery share (sum delivered / sum traded) over the 21 sessions
                ending t-1, minus the same share over the 252 sessions ending
                t-22; >= 15 and >= 180 sessions present. t-1, not t: a day's
                delivery file is published after its own close.
  direction     higher abnormal delivery share -> higher forward selection excess
  book          top quintile, equal weight, long only, INR 5M, delivery costs,
                2 bps slippage, a2mom's walk-forward, embargo and end date;
                scored on net OOS selection excess over the EW universe (#17)

Data: `delivery_backfill.py` (NSE MTO files), mapped symbol -> ISIN through the
same day's bhavcopy, ISIN -> panel column through `pit_panel`'s entity maps.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_SLIPPAGE_BPS,
    InstrumentClass,
    build_evidence_document,
    run_purged_walk_forward,
    write_evidence_document,
)
from data.research.benchmarks import equal_weight_universe_returns, held_period_returns  # noqa: E402
from data.research.bhavcopy_backfill import DEFAULT_ROOT as BHAVCOPY_ROOT  # noqa: E402
from data.research.bhavcopy_backfill import parse as parse_bhavcopy  # noqa: E402
from data.research.bhavcopy_backfill import raw_path as bhavcopy_path  # noqa: E402
from data.research.delivery_backfill import DEFAULT_ROOT as DELIVERY_ROOT  # noqa: E402
from data.research.delivery_backfill import parse as parse_delivery  # noqa: E402
from data.research.delivery_backfill import raw_path as delivery_path  # noqa: E402
from data.research.liquid_universe import UniverseParams, select_universe  # noqa: E402
from data.research.momentum_signal import (  # noqa: E402
    IC_FORWARD_SESSIONS,
    MIN_NAMES,
    MomentumParams,
    drop_dust,
    ic_half_life_sessions,
    information_coefficients,
    longonly_weights,
)
from data.research.momentum_study import (  # noqa: E402
    EMBARGO_BARS,
    EXCESS_BASIS,
    HOLDING_BARS,
    N_SPLITS,
    PIT_PANEL_ROOT,
    TRADING_DAYS_PER_YEAR,
    _pit_entity_maps,
    add_end_date_argument,
    daily_selection_excess,
    load_closes_pit,
    oos_selection_excess,
    pit_notional_panel,
    pit_panel_sha256,
    rebalance_dates,
)
from data.research.momentum_riskadjusted_study import diagnostics, name_overlap, raw_positions  # noqa: E402

ALPHA_NAME = "a19del_21v252_quintile_longonly"
STUDY = "A19 delivery accumulation, monthly rebalance"
CAPITAL = 5_000_000.0
TARGET = 500
CELL = {"recent": 21, "baseline": 252, "min_recent": 15, "min_baseline": 180,
        "construction": "quintile", "leg": "longonly", "lag": 1}
# MFT-202: plus one monthly rebalance interval (21), because each aligned test window
# opens on a rebalance date whose first day carries the previous rebalance's book.
WARMUP_SESSIONS = CELL["recent"] + CELL["baseline"] + CELL["lag"] + 21 + 5


def declared_cell() -> dict:
    """Raise on anything but the registered cell: another value is a second trial."""
    if CELL != {"recent": 21, "baseline": 252, "min_recent": 15, "min_baseline": 180,
                "construction": "quintile", "leg": "longonly", "lag": 1}:
        raise ValueError(f"{CELL} is not the cell registered in log 124")
    return CELL


def delivery_panels(closes: pd.DataFrame, pit_root: Path = PIT_PANEL_ROOT,
                    root: Path = DELIVERY_ROOT) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(traded, delivered) quantities on the price panel's index and columns;
    NaN where a day's file or a name's row is missing."""
    _, isin_alias = _pit_entity_maps(pit_root)
    column_of = {c: i for i, c in enumerate(closes.columns)}
    t = np.full(closes.shape, np.nan)
    d = np.full(closes.shape, np.nan)
    for row, stamp in enumerate(closes.index):
        day = date(stamp.year, stamp.month, stamp.day)
        mto, bhav = delivery_path(root, day), bhavcopy_path(BHAVCOPY_ROOT, day)
        if not mto.exists() or not bhav.exists():
            continue
        isin_of = {r["symbol"]: r["isin"] for r in parse_bhavcopy(bhav.read_bytes(), day)}
        for r in parse_delivery(mto.read_bytes(), series=("EQ",)):
            column = isin_alias.get(f"NSE_EQ_{isin_of.get(r['symbol'], '')}")
            j = column_of.get(column) if column else None
            if j is not None and r["traded"] > 0:
                t[row, j], d[row, j] = r["traded"], r["delivered"]
    return pd.DataFrame(t, closes.index, closes.columns), pd.DataFrame(d, closes.index, closes.columns)


def delivery_scores(traded: pd.DataFrame, delivered: pd.DataFrame, pos: int) -> pd.Series:
    """Abnormal delivery share at row `pos`, from rows <= pos - lag only."""
    c = declared_cell()
    end = pos - c["lag"] + 1                       # exclusive: last row used is pos - lag
    recent = slice(end - c["recent"], end)
    base = slice(end - c["recent"] - c["baseline"], end - c["recent"])
    if base.start < 0:
        return pd.Series(np.nan, index=traded.columns)
    tr, dr = traded.iloc[recent], delivered.iloc[recent]
    tb, db = traded.iloc[base], delivered.iloc[base]
    ok = (tr.notna().sum() >= c["min_recent"]) & (tb.notna().sum() >= c["min_baseline"])
    score = dr.sum() / tr.sum() - db.sum() / tb.sum()
    return score.where(ok & np.isfinite(score))


def delivery_signal(closes, membership, rebalances, traded, delivered) -> pd.DataFrame:
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    rows = {}
    for day in rebalances:
        if day not in closes.index:
            continue
        pos = closes.index.get_loc(day)
        live = (eligible.loc[day] & closes.loc[day].notna()).reindex(traded.columns).fillna(False)
        rows[day] = delivery_scores(traded, delivered, pos).where(live)
    return pd.DataFrame(rows).T.reindex(columns=closes.columns) if rows else \
        pd.DataFrame(columns=closes.columns, dtype=float)


def delivery_positions(closes, membership, rebalances, gross, traded, delivered) -> pd.DataFrame:
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    signal = delivery_signal(closes, membership, rebalances, traded, delivered)
    for day in signal.index:
        weights = drop_dust(longonly_weights(signal.loc[day], CELL["construction"], min_names=MIN_NAMES), 1e-4)
        if weights.abs().sum() > 0.0:
            positions.loc[day] = weights.reindex(closes.columns).fillna(0.0) * gross
    held = positions.loc[positions.index.isin(rebalances)]
    return held.reindex(closes.index).ffill().fillna(0.0)


def make_signal(membership, rebalances, gross, traded, delivered):
    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        window = rebalances[(rebalances >= frame.index[0]) & (rebalances <= frame.index[-1])]
        return delivery_positions(frame, membership, window, gross,
                                  traded.loc[frame.index], delivered.loc[frame.index])
    return signal_fn


def period_excess(closes, membership, rebalances, positions) -> pd.Series:
    """Gross per-rebalance return of a book minus the EW universe, same periods."""
    dates = list(rebalances)
    weights = {d: positions.loc[d][positions.loc[d] != 0.0] / positions.loc[d].abs().sum()
               for d in dates if d in positions.index and positions.loc[d].abs().sum() > 0}
    book = held_period_returns(closes, weights, dates)
    universe = equal_weight_universe_returns(closes, membership, dates)
    return (book - universe).dropna()


def print_prediction() -> None:
    print("PREDICTION ON RECORD (log 124, written before any delivery data was read):")
    print("  1. selection excess -2 to +5 %/yr (central +1.5); universe_benchmark t < 2.0 (70%)")
    print("  2. OOS selection-excess Sharpe/obs -0.05..+0.20, deflated P 0.3..0.85;")
    print("     deflated_sharpe FAILS (>= 75% confident)")
    print("  3. correlation of per-rebalance excess with a2mom's: 0.0..0.3")
    print("  4. REJECT or MORE_RESEARCH most likely")


def demo() -> None:
    """Self-check, no lake: the score uses rows <= pos-1 only, and equals the
    recent minus baseline delivery share."""
    idx = pd.bdate_range("2020-01-01", periods=300)
    traded = pd.DataFrame({"A": 100.0, "B": 100.0}, index=idx)
    delivered = pd.DataFrame({"A": 40.0, "B": 40.0}, index=idx)
    delivered.iloc[-22:-1, 0] = 70.0             # A accumulates over the last 21 usable rows
    delivered.iloc[-1, 1] = 100.0                # B's jump is on day t itself: must be invisible
    s = delivery_scores(traded, delivered, len(idx) - 1)
    assert np.isclose(s["A"], 0.70 - 0.40) and np.isclose(s["B"], 0.0), s
    print("delivery_study demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=CAPITAL)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    add_end_date_argument(parser)
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0
    declared_cell()
    print(f"{ALPHA_NAME}: {CELL}, INR {args.capital:,.0f}")
    print_prediction()
    if args.dry_run:
        return 0

    notional = pit_notional_panel(args.pit_root, end=args.end_date)
    closes, frames = load_closes_pit(args.pit_root, end=args.end_date)
    membership = select_universe(notional, UniverseParams(target_size=TARGET))
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index) if bool(membership.loc[d].any())])
    traded, delivered = delivery_panels(closes, args.pit_root)
    member_cells = membership.to_numpy()
    coverage = float(np.isfinite(traded.to_numpy()[member_cells]).mean()) if member_cells.any() else 0.0
    print(f"\nuniverse {int(membership.any(axis=0).sum())} names, {len(rebalances)} rebalances, "
          f"panel {closes.index[0].date()} .. {closes.index[-1].date()}; delivery coverage of "
          f"member-days {coverage:.1%}")

    outcome = run_purged_walk_forward(
        closes, make_signal(membership, rebalances, args.capital, traded, delivered),
        capital=args.capital, n_splits=N_SPLITS, holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS, instrument_class=InstrumentClass.EQUITY_DELIVERY,
        slippage_bps=DEFAULT_SLIPPAGE_BPS, bars_per_year=TRADING_DAYS_PER_YEAR,
        warmup_bars=WARMUP_SESSIONS, per_instrument_trades=True,
        align_test_starts_to=rebalances,
    )
    positions = delivery_positions(closes, membership, rebalances, args.capital, traded, delivered)
    a2mom = raw_positions(closes, membership, rebalances, args.capital)
    diag = diagnostics(closes, membership, rebalances, args.capital, positions=positions)
    ours, theirs = period_excess(closes, membership, rebalances, positions), \
        period_excess(closes, membership, rebalances, a2mom)
    joined = pd.concat({"a19": ours, "a2mom": theirs}, axis=1).dropna()
    correlation = float(joined.corr().iloc[0, 1]) if len(joined) > 2 else None
    overlap = name_overlap(positions, a2mom, rebalances)
    signal = delivery_signal(closes, membership, rebalances, traded, delivered)
    coefficients = information_coefficients(
        closes, membership, MomentumParams(formation_months=12, skip_months=1, construction="quintile",
                                           leg="longonly", gross_notional=args.capital),
        rebalances, signal=signal)
    half_life, is_lower_bound = ic_half_life_sessions(coefficients)

    current = membership.loc[rebalances[-1]]
    member_frames = {n: frames[n] for n in membership.columns[current.to_numpy()] if n in frames}
    document = build_evidence_document(
        alpha_name=ALPHA_NAME, outcome=outcome, frames=member_frames, capital=args.capital,
        interval_minutes=375.0, point_in_time_data=True, bars_per_year=TRADING_DAYS_PER_YEAR,
        observation_basis="rebalances", instruments_held=diag["instruments_held"],
        universe_benchmark=diag["universe_benchmark"], era_stability=diag["era_stability"],
        deflation_series=oos_selection_excess(outcome, args.capital, closes, membership),
        deflation_basis=EXCESS_BASIS,
        risk_daily_series=daily_selection_excess(outcome, args.capital, closes, membership),
    )
    if half_life is not None:
        document["signal_half_life_minutes"] = float(half_life * 375.0)
    first = signal.dropna(how="all").index.min()
    document["study"] = {
        "study": STUDY, "strategy": STUDY, "cell": CELL, "leg": CELL["leg"],
        "construction": "top quintile by abnormal delivery share (21 sessions to t-1 minus 252 before)",
        "mft": "MFT-195", "approval": "Deepak Chauhan (Head of Trading), session chat 2026-09-30; log 124",
        "first_signal_date": str(first.date()) if pd.notna(first) else None,
        "delivery_coverage_of_member_days": round(coverage, 4),
        "correlation_with_a2mom_excess": round(correlation, 4) if correlation is not None else None,
        "correlation_basis": "gross per-rebalance excess over the EW universe, full sample, both books",
        "name_overlap_with_a2mom": round(overlap, 3) if overlap is not None else None,
        "information_coefficients": {str(int(k)): {"ic": round(float(r["ic"]), 5), "t_stat": round(float(r["t_stat"]), 3),
                                                   "n_dates": int(r["n_dates"])} for k, r in coefficients.iterrows()},
        "ic_forward_sessions": IC_FORWARD_SESSIONS,
        "half_life_sessions": half_life, "half_life_is_lower_bound": is_lower_bound,
        "universe_source": "data.research.liquid_universe on pit_notional_panel (point-in-time)",
        "universe_members_ever": int(membership.any(axis=0).sum()),
        "gross_notional": args.capital, "slippage_bps": DEFAULT_SLIPPAGE_BPS,
        "pit_panel_sha256": pit_panel_sha256(args.pit_root), "panel_end": args.end_date,
    }
    write_evidence_document(document, out_dir=args.out_dir)

    ub, er, ds = diag["universe_benchmark"], diag["era_stability"], document.get("deflation_series") or {}
    print(f"\nfirst signal {document['study']['first_signal_date']}; net edge {document.get('net_edge_bps'):+.2f} bps")
    print(f"selection excess {ub['excess_annual_bps']/100:+.2f}%/yr, t = {ub['t_stat']}")
    print(f"OOS excess sharpe/obs {ds.get('sharpe_per_observation')} over n = {ds.get('n')}")
    print(f"era early t={er['early']['t_stat']} late t={er['late']['t_stat']}")
    print(f"correlation with a2mom {correlation}; name overlap {overlap}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
