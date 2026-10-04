#!/usr/bin/env python3
"""A14 -- betting-against-beta, monthly rebalance, 2-cell declared set.

Hypothesis family #15, approved by Head of Trading (Deepak Chauhan) 2026-09-16.
See CLAUDE.md's 2026-09-16 entry and `bab_signal.py` for the rationale, the
literature (Agarwalla, Jacob, Varma & Vasudevan, IIMA 2014, "Betting Against
Beta in the Indian Market"), and why this and not a fundamental-data factor.

  leg   neutral    dollar-neutral long-low-beta/short-high-beta, the clean factor
        longonly   low-beta names only, the implementable one (needs no SLB)
  construction  rank, only -- see bab_signal.py for why the grid stays this small

POINT-IN-TIME FROM THE START, LEARNING A8's LESSON

A8 ran for months on the Upstox lake before pit_panel.py existed, failed gate 5
throughout, and only reached point_in_time_data=True on a late re-run. This
study uses momentum_study's `load_closes_pit` from the first run: the
survivorship-free, corporate-action-adjusted panel built from the NSE bhavcopy
archive, validated return-for-return against the lake (median max absolute
difference 0.0000 over 40 overlapping names).

THE INDEX IS NOT FROM THE PIT PANEL

NSE_INDEX|Nifty 50 is not an equity that can delist, so the survivorship
problem pit_panel.py exists to fix does not apply to it -- the regular Upstox
lake is the right source, exactly as A2b used it for the same index.

UNIVERSE_BENCHMARK: ONE CELL DECLARES IT INAPPLICABLE, ONE COMPUTES IT

`neutral` is dollar-neutral, so -- like A3's and A13's dollar-neutral books --
there is no passive-hold comparison that means anything; declared inapplicable
with a reason, per the gate's own convention. `longonly` is scored against an
equal-weighted hold of the SAME point-in-time universe on the SAME rebalance
calendar, per A2c's corrected methodology, from the first run -- not bolted on
after an A2b-style mistake.

ERA STABILITY: MEASURED FROM THE FIRST RUN, CHEAPLY

Gate 9 exists because A8 reached 7/8 failing only point_in_time, which would
have promoted it silently on a drift already known to be era-confined. Rather
than wait for that to happen again, `bab_signal.era_ic_stability` measures the
zero-lag rank IC of -beta vs forward return in each chronological half of the
rebalance calendar -- cheap, and it asks whether the underlying relationship
survives a change of era rather than whether one particular backtest did.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bab_signal import (  # noqa: E402
    BABParams,
    LEGS,
    era_ic_stability,
    ic_half_life_sessions,
    information_coefficients,
    make_bab_signal,
)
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
from data.research.benchmarks import equal_weight_universe_returns, held_period_returns, selection_excess  # noqa: E402
from data.research.beta_hedge import BETA_WINDOW_SESSIONS, MIN_BETA_SESSIONS, MAX_ABS_BETA, trailing_betas  # noqa: E402
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.liquid_universe import UniverseParams, rebalance_dates, select_universe  # noqa: E402
from data.research.momentum_signal import SESSIONS_PER_MONTH, longonly_weights  # noqa: E402
from data.research.momentum_study import load_closes_pit, pit_notional_panel  # noqa: E402
from data.research.overnight_study import priced_universe_fingerprint, universe_fingerprint  # noqa: E402

HEDGE_INDEX_KEY = "NSE_INDEX|Nifty 50"

CELLS: list[str] = list(LEGS)

# Same monthly-rebalance split geometry as A2/A2b, so results sit beside them
# on a comparable footing.
HOLDING_BARS = SESSIONS_PER_MONTH
EMBARGO_BARS = 5
N_SPLITS = 5

# Beta needs BETA_WINDOW_SESSIONS of trailing history before it is estimable at
# all (MIN_BETA_SESSIONS of it non-null); a few extra sessions of margin.
WARMUP_SESSIONS = BETA_WINDOW_SESSIONS + 5

# The corpus this study adds a hypothesis family to, as of the approval date
# (CLAUDE.md, 2026-09-16): 107 documents, 14 families.
PRIOR_TRIALS_IN_PROGRAMME = 107


def build_universe_benchmark(
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    betas: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    test_dates: pd.DatetimeIndex,
    *,
    min_names: int,
) -> dict[str, Any]:
    """Excess of the longonly book over an equal-weighted hold of its own
    universe, computed on the exact out-of-sample dates the walk-forward
    actually scored -- per A2c's corrected methodology, gross of cost on both
    sides so the comparison is about selection, not cost drag.
    """
    dates = [d for d in rebalances if d in test_dates]
    if len(dates) < 2:
        return {"applicable": True, "reason": None,
                "excess_annual_bps": None, "t_stat": None,
                "note": "fewer than 2 out-of-sample rebalance dates overlapped the test window"}

    weights_by_date: dict[pd.Timestamp, pd.Series] = {}
    for date in dates:
        if date not in betas.index or date not in membership.index:
            continue
        eligible = membership.loc[date] & closes.loc[date].notna()
        candidates = betas.loc[date].where(eligible)
        weights = longonly_weights(-candidates, "quintile", min_names=min_names)
        if weights.abs().sum() > 0.0:
            weights_by_date[date] = weights[weights != 0.0]

    book_returns = held_period_returns(closes, weights_by_date, dates)
    benchmark_returns = equal_weight_universe_returns(closes, membership, dates)
    years = (dates[-1] - dates[0]).days / 365.25
    excess = selection_excess(book_returns, benchmark_returns, years=years)
    return {
        "applicable": True,
        "reason": None,
        "excess_annual_bps": round(excess.excess_annual * 10000.0, 1),
        "t_stat": round(excess.t_stat, 3) if excess.t_stat == excess.t_stat else None,
        "book_annual_pct": round(excess.book_annual * 100.0, 2),
        "benchmark_annual_pct": round(excess.benchmark_annual * 100.0, 2),
        "n_periods": excess.n_periods,
        "basis": "gross returns (no cost), on the out-of-sample walk-forward test dates only",
    }


def run_cell(
    leg: str,
    *,
    closes: pd.DataFrame,
    frames: dict[str, Any],
    index_close: pd.Series,
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    betas_full_sample: pd.DataFrame,
    capital: float,
    slippage_bps: float,
    n_splits: int,
    coefficients: pd.DataFrame,
    era: dict[str, Any],
) -> dict[str, Any]:
    params = BABParams(leg=leg, gross_notional=capital)
    outcome = run_purged_walk_forward(
        closes,
        make_bab_signal(index_close, membership, rebalances, params),
        capital=capital,
        n_splits=n_splits,
        holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS,
        instrument_class=InstrumentClass.EQUITY_DELIVERY,
        slippage_bps=slippage_bps,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        warmup_bars=WARMUP_SESSIONS,
        per_instrument_trades=True,
    )

    current = membership.loc[rebalances[-1]] if len(rebalances) else membership.iloc[-1]
    member_frames = {name: frames[name] for name in membership.columns[current.to_numpy()]
                     if name in frames}

    if leg == "longonly":
        universe_benchmark = build_universe_benchmark(
            closes, membership, betas_full_sample, rebalances,
            pd.DatetimeIndex(outcome.test_net_pnl.index), min_names=params.min_names,
        )
    else:
        universe_benchmark = {
            "applicable": False,
            "reason": "dollar-neutral book (long low-beta / short high-beta); no "
                      "passive-hold-of-universe comparison is meaningful for a "
                      "market-neutral construction, same reasoning as A3/A13",
        }

    document = build_evidence_document(
        alpha_name=params.label,
        outcome=outcome,
        frames=member_frames,
        capital=capital,
        signal_series=None,
        interval_minutes=375.0,
        point_in_time_data=True,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        observation_basis="rebalances",
        instruments_held=int(current.sum()),
        universe_benchmark=universe_benchmark,
        era_stability=era,
    )
    half_life_sessions, is_lower_bound = ic_half_life_sessions(coefficients)
    if half_life_sessions is not None:
        document["signal_half_life_minutes"] = float(half_life_sessions * 375.0)

    document["study"] = {
        "study": "A14 betting-against-beta, monthly rebalance",
        "hypothesis_family": "A14 betting-against-beta, monthly rebalance",
        "grid_cells_declared": len(CELLS),
        "prior_trials_this_programme": PRIOR_TRIALS_IN_PROGRAMME,
        "literature": "Agarwalla, Jacob, Varma & Vasudevan (IIMA, 2014), "
                      "'Betting Against Beta in the Indian Market'",
        "leg": leg,
        "construction": "rank",
        "instrument_class": InstrumentClass.EQUITY_DELIVERY.value,
        "beta_window_sessions": BETA_WINDOW_SESSIONS,
        "beta_min_sessions": MIN_BETA_SESSIONS,
        "beta_max_abs_discarded": MAX_ABS_BETA,
        "beta_index": HEDGE_INDEX_KEY,
        "universe_source": "data.research.liquid_universe on pit_panel turnover (point-in-time)",
        "price_source": "pit_panel (survivorship-free, corporate-action-adjusted)",
        "universe_fingerprint": priced_universe_fingerprint(closes),
        "panel_columns_fingerprint": universe_fingerprint(list(closes.columns)),
        "universe_members_ever": int(membership.any(axis=0).sum()),
        "sessions": int(closes.shape[0]),
        "first_session": str(closes.index[0].date()),
        "last_session": str(closes.index[-1].date()),
        "gross_notional": capital,
        "slippage_bps": slippage_bps,
        "short_leg_requires_slb": leg == "neutral",
        "information_coefficients": {
            str(int(lag)): {
                "ic": round(float(row["ic"]), 5),
                "t_stat": round(float(row["t_stat"]), 3),
                "n_dates": int(row["n_dates"]),
            }
            for lag, row in coefficients.iterrows()
        },
        "ic_forward_sessions": 21,
        "half_life_sessions": half_life_sessions,
        "half_life_is_lower_bound": is_lower_bound,
        "half_life_basis": "decay of the -beta-to-forward-return rank correlation "
                           "(same construction as A2's momentum half-life)",
    }
    return document


def summarize(documents: Iterable[dict[str, Any]]) -> str:
    header = (f"{'cell':<22}{'rebal':>7}{'trips':>8}{'edge bps':>11}"
              f"{'test SR':>10}{'train SR':>10}{'retain':>9}")
    lines = [header, "-" * len(header)]
    for document in documents:
        walk_forward = document.get("walk_forward", {})
        train = float(walk_forward.get("train_sharpe") or 0.0)
        test = float(walk_forward.get("test_sharpe") or 0.0)
        retain = f"{test / train:>9.2f}" if train else f"{'n/a':>9}"
        edge = document.get("net_edge_bps")
        lines.append(
            f"{document['alpha_name']:<22}"
            f"{document.get('rebalances', 0):>7}"
            f"{document.get('round_trips', 0):>8}"
            f"{(f'{edge:.2f}' if edge is not None else 'n/a'):>11}"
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
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    print(f"A14 declared cells: {len(CELLS)} (leg x rank construction), charged at equity_delivery")
    for leg in CELLS:
        print(f"  rank  {leg}")
    if args.dry_run:
        return 0

    notional = pit_notional_panel()
    if notional.empty:
        print("pit_panel turnover panel is empty; build it before running A14", file=sys.stderr)
        return 1
    membership = select_universe(notional, UniverseParams(target_size=args.target_size))

    closes, frames = load_closes_pit()
    if closes.empty:
        print("pit_panel adjusted-close panel is empty", file=sys.stderr)
        return 1
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                   if bool(membership.loc[d].any())])

    index_frame = load_bars([HEDGE_INDEX_KEY], lake_root=args.lake_root, unit="days", interval=1)[HEDGE_INDEX_KEY]
    if index_frame.empty:
        print(f"no daily bars for {HEDGE_INDEX_KEY}", file=sys.stderr)
        return 1
    index_close = index_frame["close"].copy()
    if index_close.index.tz is not None:
        index_close.index = index_close.index.tz_localize(None)
    index_close = index_close.reindex(closes.index)
    if index_close.isna().mean() > 0.05:
        print(f"index series covers only {(1 - index_close.isna().mean()):.1%} of the pit panel",
              file=sys.stderr)
        return 1

    betas_full_sample = trailing_betas(closes, index_close)

    print(f"\npanel (pit): {closes.shape[1]} entities, {closes.shape[0]} sessions "
          f"({closes.index[0].date()} -> {closes.index[-1].date()})")
    print(f"universe: {int(membership.any(axis=0).sum())} names ever a member, "
          f"{len(rebalances)} rebalances, book INR {args.capital:,.0f}")
    print(f"betas: {BETA_WINDOW_SESSIONS}-session trailing vs {HEDGE_INDEX_KEY}, "
          f"{float(betas_full_sample.notna().sum().sum() / betas_full_sample.size):.1%} of the panel estimable")

    documents: list[dict[str, Any]] = []
    for leg in CELLS:
        coefficients = information_coefficients(closes, index_close, membership, rebalances)
        era = era_ic_stability(closes, index_close, membership, rebalances)
        document = run_cell(
            leg, closes=closes, frames=frames, index_close=index_close,
            membership=membership, rebalances=rebalances,
            betas_full_sample=betas_full_sample, capital=args.capital,
            slippage_bps=args.slippage_bps, n_splits=args.n_splits,
            coefficients=coefficients, era=era,
        )
        half_life, bound = ic_half_life_sessions(coefficients)
        ic0 = float(coefficients["ic"].iloc[0]); t0 = float(coefficients["t_stat"].iloc[0])
        shown = "none" if half_life is None else f"{half_life:.0f}{'+' if bound else ''}"
        print(f"  ran {document['alpha_name']:<22} IC(lag 0)={ic0:+.4f} t={t0:+5.2f}  half-life={shown}")
        write_evidence_document(document, out_dir=args.out_dir)
        documents.append(document)

    print("\n" + summarize(documents))
    current = membership.loc[rebalances[-1]]
    members = [n for n in membership.columns[current.to_numpy()] if n in frames]
    print(f"\nper-name capacity INR {capacity_inr({n: frames[n] for n in members}):,.0f} "
          f"(thinnest of the {len(members)} current members)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
