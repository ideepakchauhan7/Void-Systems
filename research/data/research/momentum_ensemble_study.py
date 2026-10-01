"""ONE new pre-declared cell inside the EXISTING A2 family: an equal-weighted
ensemble of A2's six long-only cells. This is a further cell within an already-
approved family (MFT-016's own exemption), not a new hypothesis -- no Head of
Trading sign-off is needed, and none was sought.

WHY THIS CELL, AND WHY NOW. A2e (the disjoint-universe confirmation) showed the
selection excess is real and roughly 20% smaller on fresh names, and that the
weakness is concentrated in ERA STABILITY rather than in the excess itself: five
of the six declared long-only cells run strong-early/weak-late, and only
`12m1_quintile` -- the one that happened to get promoted -- does not. That
pattern is the textbook case for diversification: if the six cells' era-timing
quirks are not perfectly correlated, averaging across constructions and
formation windows should cancel some of the idiosyncratic component while
keeping the shared factor exposure, the same logic A4's pairs-portfolio pooling
used to fix a single pair's instability.

THIS IS A DECLARED CELL, NOT A SEARCH. One blend, chosen for a stated reason
before running, not selected from trying several blends and keeping the best --
that would be exactly the post-hoc rescue this file warns about most often (A12's
full-session hold, A8b's late-era x 100 slice). The blend is the simplest
possible one: equal weight across all six already-declared long-only cells, no
tuning.

THE PREDICTION, RECORDED BEFORE THE RUN.

If the early/late pattern in five of six cells is common-factor (a regime effect
shared across formations and constructions -- e.g. all of them front-running the
same post-2021 flows or benefiting from the same market microstructure), the
ensemble will NOT diversify it away and era stability will still fail, at
roughly the same margin as the median individual cell. If it is idiosyncratic to
each construction's specific stock selection, the ensemble's era t-statistics
should both rise toward the strong end of the six, because averaging six
correlated-but-not-identical selections reduces idiosyncratic variance by
roughly sqrt(6) if the six were independent (they are not, so the real gain will
be smaller).

Expected verdict: era stability STILL FAILS, because the shared early-strong
pattern in five of six cells looks like a common factor (the same post-2021
market this file has flagged as flattering every long-only momentum reading) and
diversification does not remove a common factor. If both eras clear 2.0 here,
that is real news and reverses the reading A2e settled.

    python3 -m data.research.momentum_ensemble_study --demo    # self-check
    python3 -m data.research.momentum_ensemble_study
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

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
from data.research.benchmarks import (  # noqa: E402
    equal_weight_universe_returns,
    held_period_returns,
    selection_excess,
)
from data.research.liquid_universe import UniverseParams, select_universe  # noqa: E402
from data.research.momentum_signal import (  # noqa: E402
    MIN_NAMES,
    formation_returns,
    longonly_weights,
)
from data.research.momentum_study import (  # noqa: E402
    EMBARGO_BARS,
    GRID,
    HOLDING_BARS,
    N_SPLITS,
    PIT_PANEL_ROOT,
    TRADING_DAYS_PER_YEAR,
    WARMUP_SESSIONS,
    EXCESS_BASIS,
    add_end_date_argument,
    pit_panel_sha256,
    load_closes_pit,
    daily_selection_excess,
    oos_selection_excess,
    pit_notional_panel,
    rebalance_dates,
)

ALPHA_NAME = "a2ens_longonly_equal"

CAPITAL = 5_000_000.0
PARENT_TARGET = 500

# The six member cells: every (formation, skip, construction) A2 declared with
# leg == "longonly". Read from GRID rather than re-listed, so this cannot
# silently drift from what A2 actually ran.
MEMBER_CELLS = [(lookback, construction) for lookback, construction, leg in GRID
               if leg == "longonly"]


def ensemble_weights(closes_row_by_cell: dict[tuple, pd.Series], min_names: int) -> pd.Series:
    """Equal-weight the six member cells' own weight vectors, then renormalise.

    Each member's weights already sum to 1.0 (`longonly_weights`'s own
    invariant), so summing six of them and dividing by six sums to 1.0 again --
    renormalising is defensive against a member going empty on a thin date, not
    load-bearing on a normal one.
    """
    combined = pd.Series(dtype=float)
    for weights in closes_row_by_cell.values():
        combined = combined.add(weights, fill_value=0.0)
    if combined.empty or combined.sum() <= 0.0:
        return pd.Series(dtype=float)
    return combined / combined.sum()


def ensemble_positions(
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    gross_notional: float,
) -> pd.DataFrame:
    """Target notional per name, held flat between rebalances -- the same
    convention `momentum_signal.momentum_positions` uses, so this document's
    turnover and cost are read the same way every other A2 cell's are."""
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    if closes.empty:
        return positions

    signals = {
        (lookback, construction): formation_returns(closes, lookback[0], lookback[1])
        for lookback, construction in MEMBER_CELLS
    }
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    tradable = closes.notna()

    for date in rebalances:
        per_cell: dict[tuple, pd.Series] = {}
        for (lookback, construction), signal in signals.items():
            if date not in signal.index:
                continue
            candidates = signal.loc[date].where(eligible.loc[date] & tradable.loc[date])
            weights = longonly_weights(candidates, construction, min_names=MIN_NAMES)
            if weights.abs().sum() > 0.0:
                per_cell[(lookback, construction)] = weights
        if not per_cell:
            continue
        blended = ensemble_weights(per_cell, MIN_NAMES)
        if blended.sum() > 0.0:
            positions.loc[date] = blended.reindex(closes.columns).fillna(0.0) * gross_notional

    held = positions.loc[positions.index.isin(rebalances)]
    return held.reindex(closes.index).ffill().fillna(0.0)


def make_ensemble_signal(membership: pd.DataFrame, rebalances: pd.DatetimeIndex, gross: float):
    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        window = rebalances[(rebalances >= frame.index[0]) & (rebalances <= frame.index[-1])]
        return ensemble_positions(frame, membership, window, gross)
    return signal_fn


def diagnostics(
    closes: pd.DataFrame, membership: pd.DataFrame, rebalances: pd.DatetimeIndex, gross: float,
) -> dict[str, Any]:
    """`instruments_held`, `universe_benchmark`, `era_stability` -- the same
    three fields `momentum_study.book_diagnostics` computes for a declared cell,
    built here from precomputed positions rather than a `MomentumParams`."""
    positions = ensemble_positions(closes, membership, rebalances, gross)
    dates = [d for d in rebalances if d in positions.index and d in closes.index]
    weights = {d: positions.loc[d][positions.loc[d] != 0.0] for d in dates}
    weights = {d: w for d, w in weights.items() if not w.empty}
    dates = [d for d in dates if d in weights]

    held = [len(w) for w in weights.values()]
    book = held_period_returns(closes, weights, dates)
    universe = equal_weight_universe_returns(closes, membership, dates)
    years = ((dates[-1] - dates[0]).days / 365.25) if len(dates) > 1 else 0.0

    excess = selection_excess(book, universe, years=years)
    series = (book - universe).dropna()

    def era(chunk: pd.Series) -> dict[str, Any]:
        if len(chunk) < 2 or not np.isfinite(chunk.std(ddof=1)) or chunk.std(ddof=1) <= 0.0:
            return {"t_stat": None, "mean_bps": None, "n_periods": len(chunk)}
        t = float(chunk.mean() / (chunk.std(ddof=1) / np.sqrt(len(chunk))))
        return {"t_stat": round(t, 3), "mean_bps": round(float(chunk.mean()) * 1e4, 1),
                "n_periods": len(chunk)}

    half = len(series) // 2
    return {
        "instruments_held": int(np.median(held)) if held else None,
        "universe_benchmark": {
            "applicable": True,
            "benchmark": "equal-weighted hold of the book's own point-in-time universe, "
                         "rebalanced on the strategy's own dates",
            "book_annual_bps": round(excess.book_annual * 1e4, 1),
            "benchmark_annual_bps": round(excess.benchmark_annual * 1e4, 1),
            "excess_annual_bps": round(excess.excess_annual * 1e4, 1),
            "t_stat": round(excess.t_stat, 3),
            "n_periods": excess.n_periods,
        },
        "era_stability": {
            "applicable": True,
            "statistic": "monthly selection excess over the equal-weighted universe",
            "early": era(series.iloc[:half]),
            "late": era(series.iloc[half:]),
            "boundary": str(series.index[half].date()) if half < len(series) else None,
        },
    }


def demo() -> None:
    """Self-check. No lake, no network. Pins that the blend is an honest average
    of what the members would have held, not a fabricated position."""
    index = pd.date_range("2020-01-01", periods=1)
    a = pd.Series({"X": 0.6, "Y": 0.4})
    b = pd.Series({"X": 0.2, "Y": 0.3, "Z": 0.5})
    blended = ensemble_weights({("a",): a, ("b",): b}, min_names=0)
    # (0.6+0.2, 0.4+0.3, 0+0.5) = (0.8, 0.7, 0.5), sum 2.0 -> normalised
    assert abs(blended["X"] - 0.4) < 1e-9
    assert abs(blended["Y"] - 0.35) < 1e-9
    assert abs(blended["Z"] - 0.25) < 1e-9
    assert abs(blended.sum() - 1.0) < 1e-9

    # A member the blend never allocates to (never a nonzero weight anywhere)
    # must not appear at all, rather than as a false zero that looks measured.
    empty = ensemble_weights({("a",): pd.Series(dtype=float)}, min_names=0)
    assert empty.empty

    # MEMBER_CELLS must be exactly A2's six declared long-only cells, read from
    # GRID rather than duplicated -- if A2's grid changes this must change with
    # it rather than silently going stale.
    assert len(MEMBER_CELLS) == 6
    assert all(leg == "longonly" for _, _, leg in GRID if (_, _) in
              [(lb, c) for lb, c in MEMBER_CELLS])
    print("momentum_ensemble_study demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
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

    print(f"{ALPHA_NAME}: equal-weight ensemble of {len(MEMBER_CELLS)} A2 long-only cells\n"
          f"prediction on record: era stability STILL FAILS -- the early/late pattern in "
          f"five of six member cells looks like a common factor, and diversification does "
          f"not remove a common factor")
    if args.dry_run:
        return 0

    notional = pit_notional_panel(args.pit_root, end=args.end_date)
    membership = select_universe(notional, UniverseParams(target_size=PARENT_TARGET))
    closes, frames = load_closes_pit(args.pit_root, end=args.end_date)
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                   if bool(membership.loc[d].any())])
    print(f"universe: {int(membership.any(axis=0).sum())} names ever a member, "
          f"{len(rebalances)} rebalances, book INR {args.capital:,.0f}")

    outcome = run_purged_walk_forward(
        closes, make_ensemble_signal(membership, rebalances, args.capital),
        capital=args.capital, n_splits=N_SPLITS, holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS, instrument_class=InstrumentClass.EQUITY_DELIVERY,
        slippage_bps=DEFAULT_SLIPPAGE_BPS, bars_per_year=TRADING_DAYS_PER_YEAR,
        warmup_bars=WARMUP_SESSIONS, per_instrument_trades=True,
        align_test_starts_to=rebalances,
    )

    current = membership.loc[rebalances[-1]] if len(rebalances) else membership.iloc[-1]
    member_frames = {name: frames[name] for name in membership.columns[current.to_numpy()]
                     if name in frames}
    diag = diagnostics(closes, membership, rebalances, args.capital)
    document = build_evidence_document(
        alpha_name=ALPHA_NAME, outcome=outcome, frames=member_frames, capital=args.capital,
        interval_minutes=375.0, point_in_time_data=True, bars_per_year=TRADING_DAYS_PER_YEAR,
        observation_basis="rebalances", instruments_held=diag["instruments_held"],
        universe_benchmark=diag["universe_benchmark"], era_stability=diag["era_stability"],
        deflation_series=oos_selection_excess(outcome, args.capital, closes, membership),
        deflation_basis=EXCESS_BASIS,
        risk_daily_series=daily_selection_excess(outcome, args.capital, closes, membership),
    )
    document["study"] = {
        "study": "A2 cross-sectional momentum, monthly rebalance",
        "member_cells": [f"{lb[0]}-{lb[1]}m_{c}_longonly" for lb, c in MEMBER_CELLS],
        "universe_source": "data.research.liquid_universe on pit_notional_panel (point-in-time)",
        "universe_members_ever": int(membership.any(axis=0).sum()),
        "gross_notional": args.capital,
    }
    document["study"].update(pit_panel_sha256=pit_panel_sha256(args.pit_root), panel_end=args.end_date)
    write_evidence_document(document, out_dir=args.out_dir)

    ub, er = diag["universe_benchmark"], diag["era_stability"]
    e, l = er["early"], er["late"]
    weaker = min(abs(e["t_stat"] or 0.0), abs(l["t_stat"] or 0.0))
    same_sign = (e["mean_bps"] or 0.0) * (l["mean_bps"] or 0.0) > 0.0
    print(f"\nnet edge {document.get('net_edge_bps'):+.2f} bps, {document.get('round_trips')} trips, "
          f"{document.get('rebalances')} rebalances")
    print(f"selection excess {ub['excess_annual_bps']/100:+.2f}%/yr, t = {ub['t_stat']}")
    print(f"era: early {e['mean_bps']} bps/mo t={e['t_stat']}  late {l['mean_bps']} bps/mo t={l['t_stat']}")
    print(f"gate 9: {'PASS' if same_sign and weaker >= 2.0 else 'FAIL'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
