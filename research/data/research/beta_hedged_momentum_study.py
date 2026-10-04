#!/usr/bin/env python3
"""A2b -- cross-sectional momentum with the market beta hedged out, 12-cell grid.

Grid declared in source before any backtest runs; every cell emits a candidate
document whether it wins or loses. `--dry-run` prints it without touching the
lake.

  lookback      12-1  6-1  3-1     formation months, skipping the most recent
  construction  zscore  quintile
  hedge         beta               short the index at the book's trailing beta
                unit               short the index one-for-one against gross

WHAT THIS TESTS THAT A2 COULD NOT

A2's twelve cells split into two families and neither was readable as a
statement about momentum:

  neutral   the clean factor construction, and unrunnable here. Carrying a cash
            short for weeks needs SLB borrow, thin outside the largest names.
  longonly  implementable, and ranked highest in the grid BECAUSE it carries
            full market beta. Every test window in this sample sits in the
            post-2020 bull market, so its Sharpe is substantially a statement
            about the market, and its walk-forward retention of 1.25-2.00 --
            test Sharpe EXCEEDING train -- is regime, not skill.

Shorting the index future instead of individual names resolves both. No borrow
is needed, and the market component is removed rather than acknowledged in a
footnote, so what is left is closer to the thing the strategy claims to earn.

THE TWO HEDGE MODES ARE A HYPOTHESIS, NOT A SWEEP

A liquid long-only Indian equity book has a beta near one, so `unit` is what a
desk would actually do and `beta` is what the textbook says. Whether the
estimate earns its own error is a question worth one dimension of the grid; it
is not worth three, which is why no window length is swept.

WHY THERE IS NO UNHEDGED CONTROL CELL HERE

A2's six longonly cells already ARE the control, run on the same lake, the same
point-in-time universe and the same splits. Re-running them would add six
documents describing hypotheses this programme has already tested, and the only
effect would be to inflate the trial count that every deflated Sharpe in this
repo is corrected against. They are referenced instead.

READ THE ANNUALISED ALPHA, NOT THE EDGE PER ROUND TRIP

`net_edge_bps` is holding-period-dependent and this book holds for a month, so
the gate-1 figure means as little here as it did in A2 -- and the hedge makes it
worse, because the hedge leg contributes a full gross notional to the
denominator on a roll cadence unrelated to how long a cash name is held. The
number is still recorded, because the gate demands it and hiding it would be
worse. `annualized_net_alpha_bps` in the study block is the figure that answers
"is this worth running", and it is net of every statutory cost on both legs
including the roll.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_LAKE_ROOT,
    DEFAULT_SLIPPAGE_BPS,
    TRADING_DAYS_PER_YEAR,
    build_evidence_document,
    capacity_inr,
    load_bars,
    run_purged_walk_forward,
    write_evidence_document,
)
from data.research.beta_hedge import (  # noqa: E402
    BETA_WINDOW_SESSIONS,
    DEFAULT_BETA,
    HEDGE_COLUMNS,
    HEDGE_MODES,
    MIN_BETA_SESSIONS,
    hedge_notional_schedule,
    hedge_positions,
    trailing_betas,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.liquid_universe import (  # noqa: E402
    UniverseParams,
    build_notional_panel,
    load_panel,
    rebalance_dates,
    save_panel,
    select_universe,
)
from data.research.momentum_signal import (  # noqa: E402
    CONSTRUCTIONS,
    LOOKBACKS,
    SESSIONS_PER_MONTH,
    IC_FORWARD_SESSIONS,
    MomentumParams,
    ic_half_life_sessions,
    information_coefficients,
    momentum_positions,
)
from data.research.momentum_study import load_closes  # noqa: E402
from data.research.overnight_study import priced_universe_fingerprint, universe_fingerprint  # noqa: E402

# The index the hedge is written against. NIFTY 50 futures are the deepest
# equity-index contract on the exchange, so the hedge leg is the one part of this
# book whose capacity is not in question.
HEDGE_INDEX_KEY = "NSE_INDEX|Nifty 50"

GRID: list[tuple[tuple[int, int], str, str]] = [
    (lookback, construction, mode)
    for lookback in LOOKBACKS
    for construction in CONSTRUCTIONS
    for mode in HEDGE_MODES
]

# Same split geometry as A2, so the two are comparable cell for cell.
HOLDING_BARS = SESSIONS_PER_MONTH
EMBARGO_BARS = 5
N_SPLITS = 5
# MFT-202: a test window opens on a rebalance date (`align_test_starts_to`), and
# that first day's P&L is the PREVIOUS rebalance's book, so the warmup must reach a
# full formation + skip before that earlier rebalance. Formation + 5 sessions left
# fold starts flat until the next month-end while the benchmark was charged.
WARMUP_SESSIONS = (12 + 1 + 1) * SESSIONS_PER_MONTH + 5

# A1 through A11b, every cell of every grid. Carried into each document so the
# multiple-testing correction is applied against the honest count rather than
# against this study's twelve.
PRIOR_TRIALS = 67


def label_for(params: MomentumParams, mode: str) -> str:
    return (f"a2bhedge_{params.formation_months}m{params.skip_months}"
            f"_{params.construction}_{mode}")


def make_hedged_signal(
    membership: pd.DataFrame,
    betas: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    params: MomentumParams,
    mode: str,
):
    """Builds a signal_fn: long momentum in cash, short the index in futures.

    Membership, the rebalance calendar and the betas are all captured from
    outside rather than derived from the frame handed in. Each is a property of
    the universe or the market rather than of a split, and re-deriving a
    126-session rolling beta from a short test window would either produce
    nothing at all or produce it from a window a live desk would never have been
    restricted to.

    Nothing is fitted, exactly as in A2: the cross-section is re-ranked from
    scratch at each rebalance and no parameter crosses the train/test boundary,
    so train-versus-test Sharpe measures regime stability rather than overfitting.
    """

    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        cash_columns = [column for column in frame.columns if column not in HEDGE_COLUMNS]
        window = rebalances[(rebalances >= frame.index[0]) & (rebalances <= frame.index[-1])]
        positions = momentum_positions(frame[cash_columns], membership, window, params)
        schedule = hedge_notional_schedule(positions, betas, window, mode=mode)
        hedge = hedge_positions(frame.index, schedule)
        return pd.concat([positions, hedge], axis=1).reindex(columns=frame.columns).fillna(0.0)

    return signal_fn


def annualized_net_alpha_bps(net_pnl: pd.Series, capital: float) -> float:
    """Net PnL per rupee of gross book, per year, in basis points.

    The figure `net_edge_bps` cannot be for a monthly book: it is denominated in
    time rather than in round trips, so it is comparable across holding periods
    and across studies. Sessions are counted from the scored test windows only.
    """
    if net_pnl.empty or capital <= 0.0:
        return 0.0
    years = len(net_pnl) / TRADING_DAYS_PER_YEAR
    if years <= 0.0:
        return 0.0
    return float(net_pnl.sum() / capital / years * 10000.0)


def run_cell(
    params: MomentumParams,
    mode: str,
    *,
    panel: pd.DataFrame,
    frames: dict[str, Any],
    membership: pd.DataFrame,
    betas: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    cost_map: dict[str, InstrumentClass],
    capital: float,
    slippage_bps: float,
    n_splits: int,
    coefficients: pd.DataFrame,
) -> dict[str, Any]:
    outcome = run_purged_walk_forward(
        panel,
        make_hedged_signal(membership, betas, rebalances, params, mode),
        capital=capital,
        n_splits=n_splits,
        holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS,
        instrument_class=cost_map,
        slippage_bps=slippage_bps,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        warmup_bars=WARMUP_SESSIONS,
        per_instrument_trades=True,
        align_test_starts_to=rebalances,
    )

    # Capacity is bounded by the thinnest leg the strategy actually holds, so it
    # is measured over the names admitted at the LAST rebalance. The hedge is
    # excluded deliberately: an index carries no traded volume of its own, so
    # including it would report a capacity of zero for the one leg whose depth is
    # not in doubt.
    current = membership.loc[rebalances[-1]] if len(rebalances) else membership.iloc[-1]
    member_frames = {name: frames[name] for name in membership.columns[current.to_numpy()]
                     if name in frames}

    document = build_evidence_document(
        alpha_name=label_for(params, mode),
        outcome=outcome,
        frames=member_frames,
        capital=capital,
        signal_series=None,
        interval_minutes=375.0,
        point_in_time_data=False,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        observation_basis="rebalances",
    )
    half_life_sessions, is_lower_bound = ic_half_life_sessions(coefficients)
    if half_life_sessions is not None:
        document["signal_half_life_minutes"] = float(half_life_sessions * 375.0)

    cash_columns = [column for column in panel.columns if column not in HEDGE_COLUMNS]
    document["study"] = {
        "study": "A2b beta-hedged cross-sectional momentum, monthly rebalance",
        "grid_cells_declared": len(GRID),
        "prior_trials_this_programme": PRIOR_TRIALS,
        "formation_months": params.formation_months,
        "skip_months": params.skip_months,
        "construction": params.construction,
        "leg": "longonly_hedged",
        "hedge_mode": mode,
        "hedge_index": HEDGE_INDEX_KEY,
        "hedge_instrument_class": InstrumentClass.EQUITY_FUTURES.value,
        "cash_instrument_class": InstrumentClass.EQUITY_DELIVERY.value,
        "hedge_rolls_charged": True,
        "hedge_proxy": "index level, licensed by A1b's matched-window "
                       "proxy-vs-real difference of -0.46 bps with no systematic sign",
        "beta_window_sessions": BETA_WINDOW_SESSIONS,
        "beta_min_sessions": MIN_BETA_SESSIONS,
        "beta_default_when_unestimable": DEFAULT_BETA,
        "universe_source": "data.research.liquid_universe (point-in-time)",
        "universe_fingerprint": priced_universe_fingerprint(panel[cash_columns]),
        "panel_columns_fingerprint": universe_fingerprint(cash_columns),
        "universe_members_ever": int(membership.any(axis=0).sum()),
        "sessions": int(panel.shape[0]),
        "first_session": str(panel.index[0].date()),
        "last_session": str(panel.index[-1].date()),
        "gross_notional": capital,
        "slippage_bps": slippage_bps,
        "short_leg_requires_slb": False,
        "annualized_net_alpha_bps": annualized_net_alpha_bps(outcome.test_net_pnl, capital),
        "control_cells": "A2's longonly cells, same lake and splits, unhedged",
        "information_coefficients": {
            str(int(lag)): {
                "ic": round(float(row["ic"]), 5),
                "t_stat": round(float(row["t_stat"]), 3),
                "n_dates": int(row["n_dates"]),
            }
            for lag, row in coefficients.iterrows()
        },
        "ic_forward_sessions": IC_FORWARD_SESSIONS,
        "half_life_sessions": half_life_sessions,
        "half_life_is_lower_bound": is_lower_bound,
        "half_life_basis": "decay of the signal-to-forward-return rank correlation",
    }
    return document


def summarize(documents: Iterable[dict[str, Any]]) -> str:
    header = (f"{'cell':<36}{'rebal':>7}{'trips':>8}{'alpha bps/y':>13}"
              f"{'test SR':>10}{'train SR':>10}{'retain':>9}")
    lines = [header, "-" * len(header)]
    for document in documents:
        walk_forward = document.get("walk_forward", {})
        train = float(walk_forward.get("train_sharpe") or 0.0)
        test = float(walk_forward.get("test_sharpe") or 0.0)
        retain = f"{test / train:>9.2f}" if train else f"{'n/a':>9}"
        alpha = float(document["study"]["annualized_net_alpha_bps"])
        lines.append(
            f"{document['alpha_name']:<36}"
            f"{document.get('rebalances', 0):>7}"
            f"{document.get('round_trips', 0):>8}"
            f"{alpha:>13.1f}"
            f"{test:>10.2f}{train:>10.2f}{retain}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=50_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--n-splits", type=int, default=N_SPLITS)
    parser.add_argument("--target-size", type=int, default=500)
    parser.add_argument("--panel-cache", type=Path, default=Path("research/data/universe/notional_panel.npz"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--end-date", default=None,
                        help="last session read (default: everything in the lake). Pins a "
                             "re-run to a recorded window once the lake grows (MFT-167)")
    args = parser.parse_args(argv)

    print(f"A2b declared grid: {len(GRID)} cells; cash leg equity_delivery, "
          f"hedge leg equity_futures")
    for (formation, skip), construction, mode in GRID:
        print(f"  {formation}-{skip}m  {construction:<10}hedge={mode}")
    if args.dry_run:
        return 0

    notional = (
        load_panel(args.panel_cache) if args.panel_cache.exists()
        else build_notional_panel(args.lake_root)
    )
    if notional.empty:
        print("no daily lake found", file=sys.stderr)
        return 1
    if not args.panel_cache.exists():
        save_panel(notional, args.panel_cache)

    end = pd.Timestamp(args.end_date) if args.end_date else None
    if end is not None:
        notional = notional[notional.index <= end]
    membership = select_universe(notional, UniverseParams(target_size=args.target_size))
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                   if bool(membership.loc[d].any())])
    closes, frames = load_closes(args.lake_root)
    if end is not None:
        closes = closes[closes.index <= end]
        frames = {name: frame[frame.index.tz_localize(None) <= end] if frame.index.tz is not None
                  else frame[frame.index <= end] for name, frame in frames.items()}
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)

    index_frame = load_bars([HEDGE_INDEX_KEY], lake_root=args.lake_root, unit="days", interval=1)[HEDGE_INDEX_KEY]
    if index_frame.empty:
        print(f"no daily bars for {HEDGE_INDEX_KEY}; backfill it before running A2b", file=sys.stderr)
        return 1
    index_close = index_frame["close"].copy()
    if index_close.index.tz is not None:
        index_close.index = index_close.index.tz_localize(None)
    index_close = index_close.reindex(closes.index)
    if index_close.isna().mean() > 0.01:
        print(f"index series covers only {(1 - index_close.isna().mean()):.1%} of the panel; "
              "the hedge would be absent for the rest", file=sys.stderr)
        return 1

    betas = trailing_betas(closes, index_close)

    # Both hedge columns carry the index level. They differ only in WHEN each is
    # held, which is what turns the roll into visible turnover.
    panel = closes.copy()
    for column in HEDGE_COLUMNS:
        panel[column] = index_close

    cost_map: dict[str, InstrumentClass] = {
        column: (InstrumentClass.EQUITY_FUTURES if column in HEDGE_COLUMNS
                 else InstrumentClass.EQUITY_DELIVERY)
        for column in panel.columns
    }

    print(f"\npanel: {closes.shape[1]} cash names + {len(HEDGE_COLUMNS)} hedge columns, "
          f"{panel.shape[0]} sessions ({panel.index[0].date()} -> {panel.index[-1].date()})")
    print(f"universe: {int(membership.any(axis=0).sum())} names ever a member, "
          f"{len(rebalances)} rebalances, book INR {args.capital:,.0f}")
    print(f"betas: {BETA_WINDOW_SESSIONS}-session trailing vs {HEDGE_INDEX_KEY}, "
          f"{float(betas.notna().sum().sum() / betas.size):.1%} of the panel estimable")

    documents: list[dict[str, Any]] = []
    for lookback, construction, mode in GRID:
        params = MomentumParams(
            formation_months=lookback[0], skip_months=lookback[1],
            construction=construction, leg="longonly", gross_notional=args.capital,
        )
        coefficients = information_coefficients(closes, membership, params, rebalances)
        document = run_cell(
            params, mode, panel=panel, frames=frames, membership=membership,
            betas=betas, rebalances=rebalances, cost_map=cost_map, capital=args.capital,
            slippage_bps=args.slippage_bps, n_splits=args.n_splits,
            coefficients=coefficients,
        )
        alpha = document["study"]["annualized_net_alpha_bps"]
        print(f"  ran {document['alpha_name']:<36} net alpha {alpha:+8.1f} bps/yr  "
              f"test SR {document['walk_forward']['test_sharpe']:+.2f}")
        if end is not None:
            document["study"]["panel_end"] = args.end_date
        write_evidence_document(document, out_dir=args.out_dir)
        documents.append(document)

    print("\n" + summarize(documents))
    current = membership.loc[rebalances[-1]]
    members = [n for n in membership.columns[current.to_numpy()] if n in frames]
    print(f"\ncash-leg capacity INR {capacity_inr({n: frames[n] for n in members}):,.0f} "
          f"(thinnest of the {len(members)} current members; the futures hedge is not the bind)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
