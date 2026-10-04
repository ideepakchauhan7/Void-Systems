#!/usr/bin/env python3
"""A8 -- post-earnings-announcement drift, 12-cell pre-declared grid.

Grid declared in source before any backtest runs; every cell emits a candidate
document whether it wins or loses. `--dry-run` prints it without touching the
lake or the calendar.

  holding       5  21  60 sessions      a week, a month, a quarter
  construction  signed                  same stake per event: does DIRECTION persist
                graded                  stake the surprise: does MAGNITUDE inform
  leg           neutral                 dollar-neutral, needs SLB borrow
                longonly                implementable, carries market beta

WHY THIS HYPOTHESIS AND NOT ANOTHER

Twelve studies and 107 cells have died in exactly three ways: the cost floor
(A1, A3, A3b, 31 per-session cells), the sample-size gate (A2, A2b, A11 --
structurally unreachable at monthly or weekly cadence), and out-of-sample
inversion (A4b). PEAD is the only untested hypothesis that is immune to the first
two by construction.

  Cost: the drift runs days to weeks, so a 22.70 bps delivery round trip is paid
  once per event rather than once per session. The >10 bps rule was written for
  short holds and does not bind here -- which is also gate defect #3, so the
  net-edge figure below must be read against the holding period, never beside
  A3's +9.14 over one session.

  Sample size: Move 4 measured roughly 75,000 events over the lake's span against
  MIN_OBSERVATIONS = 100. A2 needed ~17 years of monthly rebalances to reach 100
  and could not get there; this clears it by three orders of magnitude.

EQUAL STAKES, FIXED AT ENTRY

Every event gets the same rupee stake (scaled by the surprise, in the `graded`
cells) and holds it unchanged until it expires. Turnover happens on entry and on
exit and nowhere else.

Both halves of that were arrived at by getting them wrong first, and both errors
are worth recording because neither announces itself:

  Rescaling the live book to a constant gross every session is the obvious
  construction and it is ruinous here. No desk resizes four hundred delivery
  positions because one new event fired, and charging 22.70 bps on the whole book
  every session is thousands of basis points a year of drag the modelling incurs
  and the strategy does not.

  The first fix -- give each reaction session's cohort a fixed budget to divide
  among its members -- avoided that and introduced something worse. A company
  reporting on a quiet day then received up to a hundred times the stake of one
  reporting at the peak of a season, so the size of every bet was set by how many
  OTHER companies happened to file that day. It inflated the measured edge per
  round trip by more than an order of magnitude: the `signed` cells came back at
  +2,200 to +5,500 bps, which is the only reason it was caught. Documents from
  that run were discarded rather than kept as trials, because they are a defect
  rather than a hypothesis.

The book's gross floats: near `gross_notional` at the peak of a reporting season,
far below it in the weeks between. That is what the strategy does, and the idle
capital is charged for honestly, because the Sharpe is measured against the whole
book either way.

What it is NOT immune to is everything else, and two are worth naming before the
run rather than after:

  Gate 8. A long-only drift book selects from the liquid universe and must beat
  an equal-weighted hold of it. That comparison is deliberately harsh here,
  because an event book sits in cash whenever no event is live while the
  benchmark is always invested. The honest number goes to the gate; the
  exposure-matched version is recorded beside it as a diagnostic, not as an
  appeal.

  Point-in-time. The instrument master carries no delisted names, so a company
  that announced badly and then died is absent from the panel entirely. For a
  strategy whose short leg exists to hold exactly those names, that absence
  starves the leg that should work best. `point_in_time_data` stays False.

THE PREDICTION, RECORDED BEFORE THE RUN

Move 1c showed the value of writing this down first. The expectation here:

  * A gross effect should be detectable. PEAD is among the most replicated
    anomalies in the literature and India is not a market where it has been
    arbitraged flat.
  * The `longonly` cells will post the largest headline returns and mean the
    least, exactly as in A2 -- they carry full market beta over a bull sample,
    which is what gate 8 exists to charge them for.
  * The binding question is whether the drift outruns 22.70 bps of delivery cost
    plus spread, paid once per event. At a 21-session hold that needs roughly 30
    bps of drift to clear the gate, which is within the range the literature
    reports and not comfortably so.
  * `h5` is the cell most likely to fail on cost and `h60` the one most likely to
    fail on the drift having stopped. If anything works it should be `h21`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_LAKE_ROOT,
    DEFAULT_SLIPPAGE_BPS,
    TRADING_DAYS_PER_YEAR,
    build_evidence_document,
    capacity_inr,
    period_returns,
    run_purged_walk_forward,
    write_evidence_document,
)
from data.research.benchmarks import (  # noqa: E402
    equal_weight_universe_returns,
    selection_excess,
)
from data.research.earnings_calendar import DEFAULT_CALENDAR_ROOT, load_events  # noqa: E402
from data.research.earnings_signal import (  # noqa: E402
    CONSTRUCTIONS,
    HOLDING_SESSIONS,
    LEGS,
    MAX_SESSION_MOVE,
    SURPRISE_VOL_SESSIONS,
    EarningsParams,
    calendar_coverage_end,
    concurrent_names,
    drift_profile,
    drop_impossible_names,
    earnings_positions,
    make_earnings_signal,
    reaction_sessions,
    restrict_to_universe,
    surprise_scores,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.liquid_universe import (  # noqa: E402
    UniverseParams,
    build_notional_panel,
    load_panel,
    save_panel,
    select_universe,
)
from data.research.momentum_study import (  # noqa: E402
    load_closes,
    load_closes_pit,
    pit_isin_aliases,
    pit_notional_panel,
)
from data.research.overnight_study import priced_universe_fingerprint, universe_fingerprint  # noqa: E402

GRID: list[tuple[int, str, str]] = [
    (holding, construction, leg)
    for holding in HOLDING_SESSIONS
    for construction in CONSTRUCTIONS
    for leg in LEGS
]

EMBARGO_BARS = 5
N_SPLITS = 5

# Documents already in research/data/analytics/ when this study was declared. Recorded so
# the trial count in the deflated Sharpe is auditable rather than asserted.
PRIOR_TRIALS = 90


def warmup_sessions(holding: int) -> int:
    """Enough history for the trailing surprise volatility AND for an event that
    fired just before the test window to still be held into it.

    Without the second term the book would start every test window empty and the
    first month of each split would measure nothing -- a live strategy standing
    at test_start plainly holds whatever it entered last week.
    """
    return SURPRISE_VOL_SESSIONS + holding + 5


def contiguous_runs(index: pd.DatetimeIndex, sessions: pd.DatetimeIndex) -> list[list[pd.Timestamp]]:
    """Split a set of test sessions into runs that are consecutive in the panel.

    The walk-forward test windows are separated by embargo gaps. A benchmark
    return computed across such a gap would cover weeks the strategy was not
    scored over, so each run is benchmarked on its own and the results are
    concatenated.
    """
    positions = {stamp: i for i, stamp in enumerate(sessions)}
    ordered = sorted(index, key=lambda stamp: positions.get(stamp, -1))
    runs: list[list[pd.Timestamp]] = []
    for stamp in ordered:
        if stamp not in positions:
            continue
        if runs and positions[stamp] == positions[runs[-1][-1]] + 1:
            runs[-1].append(stamp)
        else:
            runs.append([stamp])
    return [run for run in runs if len(run) > 1]


def net_exposure_fraction(positions: pd.DataFrame) -> float:
    """Mean |net| exposure as a fraction of mean gross, over exposed sessions.

    Reported rather than asserted. Equal stakes make a long/short book neutral
    only to the extent that good and bad news arrive in similar numbers, which is
    an empirical question about the sample, not a property of the construction --
    so the claim that a cell is neutral has to carry its own measurement.
    """
    gross = positions.abs().sum(axis=1)
    net = positions.sum(axis=1).abs()
    exposed = gross > 0.0
    if not exposed.any():
        return 0.0
    return float(net[exposed].mean() / gross[exposed].mean())


def _excess_while_exposed(book: pd.Series, benchmark: pd.Series) -> tuple[float | None, float | None]:
    """Book minus benchmark over the sessions the book was not flat.

    An event book is in cash between reporting seasons and the benchmark never
    is, so scoring them over every session charges the strategy for the days it
    was not playing. This asks the question gate 8 is actually for -- did the
    SELECTION beat a passive hold -- and the always-invested figure is reported
    beside it so poor deployment cannot hide behind a good headline.
    """
    joined = pd.concat({"book": book, "benchmark": benchmark}, axis=1).dropna()
    live = joined[joined["book"] != 0.0]
    if live.empty:
        return None, None
    excess = selection_excess(live["book"], live["benchmark"],
                              years=len(live) / TRADING_DAYS_PER_YEAR)
    return (round(excess.excess_annual * 10000.0, 1),
            round(excess.t_stat, 3) if np.isfinite(excess.t_stat) else None)


def universe_benchmark(
    outcome_pnl: pd.Series,
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    *,
    capital: float,
    params: EarningsParams,
    net_fraction: float | None = None,
) -> dict[str, Any]:
    """Gate 8: does the book beat an equal-weighted hold of its own universe?

    A long/short book has no passive-hold comparison -- it is not selecting from
    the universe, it is trading one half of it against the other -- so those cells
    declare the benchmark inapplicable, with the measured net exposure attached so
    the claim can be checked rather than taken. A long-only book is exactly the
    construction A2c caught inheriting ~860 bps/yr of breadth premium, so it is
    measured.
    """
    if params.leg == "neutral":
        measured = ("" if net_fraction is None
                    else f"; measured mean net exposure {net_fraction:.1%} of gross")
        return {
            "applicable": False,
            "reason": ("long/short: good and bad news are staked equally and traded "
                       "against each other, so the book holds no directional claim on "
                       "the universe and a passive hold of it is not the comparison"
                       + measured),
            "net_exposure_fraction_of_gross": (None if net_fraction is None
                                               else round(net_fraction, 4)),
        }
    if outcome_pnl.empty:
        return {"applicable": True, "excess_annual_bps": None, "t_stat": None,
                "reason": "no test PnL to benchmark"}

    book = outcome_pnl / capital
    runs = contiguous_runs(pd.DatetimeIndex(outcome_pnl.index), closes.index)
    benchmark = pd.concat(
        [equal_weight_universe_returns(closes, membership, run) for run in runs]
    ) if runs else pd.Series(dtype=float)

    excess = selection_excess(book, benchmark, years=len(book) / TRADING_DAYS_PER_YEAR)
    exposed = float((book != 0.0).mean())
    matched_excess, matched_t = _excess_while_exposed(book, benchmark)
    return {
        "applicable": True,
        "benchmark": "equal-weighted hold of the point-in-time liquid universe",
        "book_annual_bps": round(excess.book_annual * 10000.0, 1),
        "benchmark_annual_bps": round(excess.benchmark_annual * 10000.0, 1),
        "excess_annual_bps": round(excess.excess_annual * 10000.0, 1),
        "t_stat": round(excess.t_stat, 3) if np.isfinite(excess.t_stat) else None,
        "n_periods": excess.n_periods,
        # The caveat, recorded beside the number rather than argued in place of
        # it: an event book is flat whenever no event is live, and the benchmark
        # never is. This says how much of the comparison is that.
        "book_exposed_fraction": round(exposed, 3),
        "note": ("the benchmark is invested every session and the book only while an "
                 "event window is live; the excess above is NOT exposure-adjusted"),
        # A diagnostic, deliberately NOT what the gate reads. Restricting both
        # series to the sessions the book actually held something asks whether the
        # selection earns its keep while deployed, which is a different question
        # from whether the strategy beats a passive hold -- and the gate is right
        # to ask the second one. Recorded so the size of the exposure effect is
        # visible rather than argued.
        "excess_annual_bps_while_exposed": matched_excess,
        "t_stat_while_exposed": matched_t,
    }


def era_stability(
    events: pd.DataFrame,
    closes: pd.DataFrame,
    holding: int,
) -> dict[str, Any]:
    """Does the drift exist in BOTH halves of the sample, or only in one?

    Measured on the drift profile rather than on a backtest, for two reasons. It
    is cheap -- no walk-forward, so a twelve-cell grid does not become
    thirty-six. And it is the better question: the gate asks whether the EFFECT
    survives a change of era, not whether one particular book construction
    happened to capture it in both.

    The horizon measured is the cell's own holding period, because an effect that
    is stable at five sessions and absent at sixty does not support a
    sixty-session book.
    """
    if events.empty or len(closes.index) < 4:
        return {"applicable": True, "reason": "no events to measure"}

    boundary = closes.index[len(closes.index) // 2]
    out: dict[str, Any] = {
        "applicable": True,
        "statistic": (f"good-minus-bad abnormal-return spread at the cell's own {holding}-session "
                      "horizon, measured on each half of the sample"),
        "boundary": str(boundary.date()),
    }
    for era, frame in (("early", closes.loc[:boundary]), ("late", closes.loc[boundary:])):
        window = events[events["session"].isin(frame.index)]
        profile = drift_profile(window, frame, horizons=(holding,))
        row = profile.loc[holding]
        out[era] = {
            "spread_bps": round(float(row["spread_bps"]), 1) if np.isfinite(row["spread_bps"]) else None,
            "median_spread_bps": (round(float(row["median_spread_bps"]), 1)
                                  if np.isfinite(row["median_spread_bps"]) else None),
            "t_stat": round(float(row["t_stat"]), 3) if np.isfinite(row["t_stat"]) else None,
            "n_events": int(row["n_good"] + row["n_bad"]),
            "sessions": int(frame.shape[0]),
        }
    return out


def run_cell(
    params: EarningsParams,
    *,
    closes: pd.DataFrame,
    frames: dict[str, Any],
    membership: pd.DataFrame,
    events: pd.DataFrame,
    capital: float,
    slippage_bps: float,
    n_splits: int,
    excluded_names: int,
    price_source: str = "lake",
) -> dict[str, Any]:
    outcome = run_purged_walk_forward(
        closes,
        make_earnings_signal(events, params),
        capital=capital,
        n_splits=n_splits,
        holding_bars=params.holding_sessions,
        embargo_bars=EMBARGO_BARS,
        instrument_class=InstrumentClass.EQUITY_DELIVERY,
        slippage_bps=slippage_bps,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        warmup_bars=warmup_sessions(params.holding_sessions),
        per_instrument_trades=True,
    )

    # Capacity is bounded by the thinnest leg the book actually touches, so it is
    # measured over names that had a tradable event rather than over the lake.
    # Capacity is bounded by the THINNEST leg, so the set it is measured over
    # decides the number. It must be the names the book could trade NOW: a name
    # that was top-500 liquid in 2017 and has since collapsed is still an
    # ever-member, and its full-sample median notional describes a period the
    # strategy would not have held it. Measured over ever-members this came back
    # at INR 654 against INR 39,104 over current ones -- the same trap A2 hit and
    # recorded, reintroduced here.
    current = membership.iloc[-1]
    tradable = {name for name in membership.columns[current.to_numpy()]}
    traded = [name for name in events["column"].unique()
              if name in frames and name in tradable]
    positions = earnings_positions(closes, events, params)
    breadth = concurrent_names(positions)
    net_fraction = net_exposure_fraction(positions)

    # What gate 6 must divide the book across. Capacity is the notional ONE leg
    # absorbs, so the number that matters is the typical stake actually placed --
    # measured from the realised positions rather than inferred from a slot count,
    # because the two differ whenever the season is heavier than the book was
    # sized for.
    stakes = positions.to_numpy()
    stakes = np.abs(stakes[stakes != 0.0])
    typical_stake = float(np.median(stakes)) if stakes.size else 0.0
    legs = int(round(capital / typical_stake)) if typical_stake > 0.0 else None

    document = build_evidence_document(
        alpha_name=params.label,
        outcome=outcome,
        frames={name: frames[name] for name in traded},
        capital=capital,
        signal_series=None,
        interval_minutes=375.0,
        # True only on the point-in-time price source: pit_panel.py is
        # survivorship-free (the bhavcopy archive keeps delisted names) and
        # corporate-action adjusted, and A8 scores a market-adjusted return over a
        # trailing volatility so it touches no absolute price level. On the lake
        # source this stays False -- the lake has no delisted name and gate 5 is
        # correctly unmet.
        point_in_time_data=(price_source == "pit"),
        bars_per_year=TRADING_DAYS_PER_YEAR,
        # A round trip here is ONE earnings event in one company -- a genuinely
        # separate decision about a separate firm, unlike A2's monthly rebalance
        # where 557 names moved on a single signal and "rebalances" was the honest
        # unit. The clustering caveat is recorded in the study block below.
        observation_basis="trades",
        instruments_held=legs,
        universe_benchmark=universe_benchmark(
            outcome.test_net_pnl, closes, membership, capital=capital, params=params,
            net_fraction=net_fraction,
        ),
        era_stability=era_stability(events, closes, params.holding_sessions),
        # Gate defect #16: the deflated Sharpe counts distinct decision dates
        # (`independent_observations`), so its Sharpe and moments are measured on
        # the net book return per decision-date period, not per pooled round trip.
        deflation_series=period_returns(outcome.test_net_pnl, capital,
                                        outcome.test_rebalance_dates)["ret"],
        deflation_basis="net book return per decision-date period, out of sample",
    )

    # The drift horizon IS the holding period, by construction: the study varies
    # the hold and the grid is the decay measurement. Reporting it as a fitted
    # half-life would assert a decay curve the design never estimated.
    document["signal_half_life_minutes"] = float(params.holding_sessions * 375.0)

    document["study"] = {
        "study": "A8 post-earnings-announcement drift, event-driven",
        "grid_cells_declared": len(GRID),
        "prior_trials_this_programme": PRIOR_TRIALS,
        "holding_sessions": params.holding_sessions,
        "construction": params.construction,
        "leg": params.leg,
        "instrument_class": InstrumentClass.EQUITY_DELIVERY.value,
        "surprise_measure": ("market-adjusted announcement-session return, standardised by "
                             "the name's own trailing 60-session abnormal-return volatility "
                             "shifted one session"),
        "surprise_is_not_sue": ("no analyst consensus or reported EPS is available to this "
                                "desk; this tests under-reaction to the market's own "
                                "reaction, and is not comparable to SUE-sorted literature"),
        "entry": ("close of the reaction session, so the announcement jump is earned by "
                  "nobody in this book -- the backtester earns a position set at t from "
                  "bar t+1"),
        "book_construction": ("equal rupee stake per event (scaled by the surprise in the "
                              "graded cells), fixed at entry and held to expiry; turnover "
                              "occurs at entry and exit only, never as a daily rescale of "
                              "the live book. Sized from the 95th percentile of concurrent "
                              "live events over the TRAINING window, so the book is full at "
                              "a peak season and partly in cash between them"),
        "mean_net_exposure_fraction": round(net_fraction, 4),
        "typical_leg_notional_inr": round(typical_stake, 2),
        "events_total": int(len(events)),
        "events_after_close": int(events["after_close"].sum()) if "after_close" in events else None,
        "event_names": int(events["column"].nunique()),
        "universe_source": "data.research.liquid_universe (point-in-time)",
        "price_source": price_source,
        "price_source_detail": (
            "pit_panel.py -- survivorship-free bhavcopy prices, corporate-action "
            "adjusted, validated return-for-return against the Upstox lake"
            if price_source == "pit"
            else "Upstox daily lake -- back-adjusted, but built from the live "
                 "instrument master so no delisted name is present"
        ),
        "excluded_impossible_print_names": excluded_names,
        "impossible_print_threshold": MAX_SESSION_MOVE,
        "universe_fingerprint": priced_universe_fingerprint(closes),
        "panel_columns_fingerprint": universe_fingerprint(list(closes.columns)),
        "universe_members_ever": int(membership.any(axis=0).sum()),
        "sessions": int(closes.shape[0]),
        "first_session": str(closes.index[0].date()),
        "last_session": str(closes.index[-1].date()),
        "gross_notional": capital,
        "slippage_bps": slippage_bps,
        "mean_concurrent_names": round(breadth, 1),
        "short_leg_requires_slb": params.leg == "neutral",
        # Stated rather than left to be discovered: events cluster into four
        # reporting seasons, so a few thousand round trips share a few dozen
        # market-wide days. They are separate decisions about separate firms,
        # which is why "trades" is the basis, but they are not independent draws.
        "observation_independence_caveat": ("events cluster into reporting seasons; "
                                            "round trips are separate decisions but share "
                                            "market-wide conditions within a season"),
        "independent_periods_basis": ("the engine's count of distinct decision dates "
                                      "(bars on which the book changed); this is what the "
                                      "deflated Sharpe is given, not the pooled round-trip "
                                      "count"),
        "half_life_basis": ("the holding period itself -- the grid varies the hold and the "
                            "comparison across cells IS the decay measurement; no AR(1) or "
                            "IC curve is fitted"),
    }
    return document


def summarize(documents: Iterable[dict[str, Any]]) -> str:
    header = (f"{'cell':<32}{'trips':>8}{'edge bps':>11}{'test SR':>9}"
              f"{'train SR':>10}{'retain':>8}{'vs univ':>10}")
    lines = [header, "-" * len(header)]
    for document in documents:
        walk_forward = document.get("walk_forward", {})
        train = float(walk_forward.get("train_sharpe") or 0.0)
        test = float(walk_forward.get("test_sharpe") or 0.0)
        retain = f"{test / train:>8.2f}" if train else f"{'n/a':>8}"
        edge = document.get("net_edge_bps")
        benchmark = document.get("universe_benchmark") or {}
        excess = benchmark.get("excess_annual_bps")
        against = f"{excess:+.0f}" if excess is not None else "n/a"
        lines.append(
            f"{document['alpha_name']:<32}"
            f"{document.get('round_trips', 0):>8}"
            f"{(f'{edge:.2f}' if edge is not None else 'n/a'):>11}"
            f"{test:>9.2f}{train:>10.2f}{retain}{against:>10}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--calendar-root", type=Path, default=DEFAULT_CALENDAR_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=50_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--n-splits", type=int, default=N_SPLITS)
    parser.add_argument("--target-size", type=int, default=500)
    parser.add_argument("--panel-cache", type=Path, default=Path("research/data/universe/notional_panel.npz"))
    parser.add_argument(
        "--price-source", choices=("lake", "pit"), default="lake",
        help="lake: Upstox daily lake (no delisted names, gate 5 unmet). "
             "pit: survivorship-free bhavcopy panel from pit_panel.py -- sets "
             "point_in_time_data=True and selects the universe from its turnover.",
    )
    parser.add_argument(
        "--only", default="",
        help="comma-separated cell suffixes (e.g. h5_graded_neutral) to restrict the "
             "grid; empty runs all 12. Use it to re-run one cell without emitting the "
             "other eleven as fresh trials.",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    wanted = {s.strip() for s in args.only.split(",") if s.strip()}
    grid = [
        cell for cell in GRID
        if not wanted or f"h{cell[0]}_{cell[1]}_{cell[2]}" in wanted
    ]
    if wanted and not grid:
        print(f"--only {sorted(wanted)} matched no cell of {[f'h{h}_{c}_{l}' for h, c, l in GRID]}",
              file=sys.stderr)
        return 1

    print(f"A8 declared grid: {len(GRID)} cells, all charged at equity_delivery "
          f"(running {len(grid)}, price source: {args.price_source})")
    for holding, construction, leg in grid:
        print(f"  hold {holding:>3}d  {construction:<9}{leg}")
    if args.dry_run:
        return 0

    events_raw = load_events(args.calendar_root)
    if not events_raw:
        print(f"no earnings calendar under {args.calendar_root}; run "
              f"python3 -m data.research.earnings_calendar", file=sys.stderr)
        return 1

    if args.price_source == "pit":
        # Point-in-time: prices, turnover and the universe all come from the
        # bhavcopy-derived panel, so the ~188 liquid names the Upstox lake never
        # had -- many of them on the bad-news leg that carries most of A8's drift
        # -- are in the book. Events filed under a post-split ISIN are folded onto
        # their entity's single column.
        notional = pit_notional_panel()
        closes, frames = load_closes_pit()
        event_alias = pit_isin_aliases()
    else:
        notional = (load_panel(args.panel_cache) if args.panel_cache.exists()
                    else build_notional_panel(args.lake_root))
        if not notional.empty and not args.panel_cache.exists():
            save_panel(notional, args.panel_cache)
        closes, frames = load_closes(args.lake_root)
        event_alias = {}
    if notional.empty:
        print("no price panel found", file=sys.stderr)
        return 1

    membership = select_universe(notional, UniverseParams(target_size=args.target_size))

    # The lake carries prints NSE could not have traded -- a name sitting at INR
    # 0.15 for six sessions before printing 553.35, another dipping from 153 to
    # 2.85 for one session and back. A8 is the first study here to hold hundreds
    # of names for weeks at a time, so it is the first to be destroyed by them:
    # with these 67 names left in, the 21-session drift spread reads +8,361 bps
    # at t = 1.0 (one outlier, not a finding) against +98 bps at t = 5.7 without.
    closes, corrupt = drop_impossible_names(closes)
    frames = {name: frame for name, frame in frames.items() if name in closes.columns}
    print(f"\nexcluded {len(corrupt)} names carrying an impossible print "
          f"(>{int(MAX_SESSION_MOVE * 100)}% in a session, or a non-positive close)")

    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)

    placed = reaction_sessions(events_raw, closes.index)
    if event_alias:
        # A filing carries whatever ISIN was current that quarter; the pit panel
        # holds one column per company, keyed to its earliest ISIN. Fold the two.
        placed["column"] = placed["column"].map(lambda c: event_alias.get(c, c))

    # The calendar ends before the lake does, and the walk-forward's LAST split
    # is what would sit in the empty tail -- so an unmodified panel would score
    # a flat book out of sample and call it decay. The panel is cut to the
    # calendar's real coverage plus the longest drift window, so the final
    # season's events still get their full hold.
    coverage_end = calendar_coverage_end(placed)
    if coverage_end is not None:
        horizon = max(HOLDING_SESSIONS) + EMBARGO_BARS
        cut = closes.index[closes.index <= coverage_end]
        last = closes.index[min(len(cut) - 1 + horizon, len(closes.index) - 1)]
        lake_end = closes.index[-1]
        closes = closes.loc[:last]
        membership = membership.loc[:last]
        placed = placed[placed["session"] <= last]
        print(f"\ncalendar covers to {coverage_end.date()}; panel cut at {last.date()} "
              f"(+{horizon} sessions of drift window) from a lake ending {lake_end.date()}")

    scored = surprise_scores(placed, closes)
    events = restrict_to_universe(scored, membership)

    print(f"\npanel: {closes.shape[1]} instruments, {closes.shape[0]} sessions "
          f"({closes.index[0].date()} -> {closes.index[-1].date()})")
    print(f"universe: {int(membership.any(axis=0).sum())} names ever a member, "
          f"book INR {args.capital:,.0f}")
    print(f"events: {len(events_raw):,} filed -> {len(placed):,} placed on a session -> "
          f"{len(scored):,} scorable -> {len(events):,} in the liquid universe "
          f"({events['column'].nunique():,} names)")

    # A measurement, not a hypothesis -- no document, no trial spent. Horizon 0
    # is the announcement jump, which this book never earns. If everything is at
    # horizon 0 and nothing after it, there is no drift and any backtest edge is
    # an accounting error rather than a finding.
    profile = drift_profile(events, closes)
    print("\ndrift profile (good minus bad, market-adjusted; horizon 0 is the jump the "
          "book does NOT earn)")
    print(f"{'horizon':>8}{'good bps':>11}{'bad bps':>10}{'spread bps':>13}{'t':>8}")
    for horizon, row in profile.iterrows():
        print(f"{horizon:>8}{row['good_bps']:>11.1f}{row['bad_bps']:>10.1f}"
              f"{row['spread_bps']:>13.1f}{row['t_stat']:>8.2f}")

    documents: list[dict[str, Any]] = []
    for holding, construction, leg in grid:
        params = EarningsParams(
            holding_sessions=holding, construction=construction, leg=leg,
            gross_notional=args.capital,
        )
        document = run_cell(
            params, closes=closes, frames=frames, membership=membership, events=events,
            capital=args.capital, slippage_bps=args.slippage_bps, n_splits=args.n_splits,
            excluded_names=len(corrupt), price_source=args.price_source,
        )
        edge = document.get("net_edge_bps")
        print(f"  ran {params.label:<32} trips={document.get('round_trips', 0):>6} "
              f"edge={(f'{edge:+.2f}' if edge is not None else 'n/a'):>9} bps")
        write_evidence_document(document, out_dir=args.out_dir)
        documents.append(document)

    print("\n" + summarize(documents))
    current = membership.iloc[-1]
    traded = [name for name in events["column"].unique()
              if name in frames and bool(current.get(name, False))]
    caps = sorted(capacity_inr({name: frames[name]}) for name in traded)
    print(f"\nper-name capacity INR {caps[0]:,.0f} thinnest / INR {caps[len(caps)//2]:,.0f} "
          f"median, over the {len(traded)} names that had an event and are members today")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
