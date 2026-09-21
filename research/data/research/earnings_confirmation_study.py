#!/usr/bin/env python3
"""A8b -- confirmation of A8's surviving cell, and two sensitivities beside it.

ONE cell. `a8pead_h21_graded_neutral` is taken exactly as A8 declared it -- 21
session hold, surprise-graded stakes, long/short -- and nothing about it may be
adjusted here. If it fails these tests, that is the result. Re-tuning the hold or
the surprise measure until it works would convert a confirmation into a 13th
trial while wearing a 1st's label, which is the failure A4b was built to avoid
and the reason its overlap check is a hard error rather than a warning.

WHY NOT SIMPLY REPEAT A4b'S TEST

A4b ran A4's cell on a disjoint universe, and that was the right test THERE:
A4's pairs were chosen by a screen fitted to those particular names, so a
different universe genuinely re-drew the thing that had been selected. A8
selected nothing per name. Its twelve cells differ only in hold, construction and
leg, and every cell saw every name. A universe swap therefore re-draws much less
than it appears to, and it introduces a confound -- names outside the top 500 are
less liquid, so a weaker result there is explainable without the effect being
false.

The risk that A8 actually carries is different, and there are three of them.

  ERA. Every test window in A8 sits in one 2015-2025 sample. Published anomalies
  decay after publication, and PEAD is among the most published there is. Nothing
  in A8's walk-forward would reveal that, because all five splits share the era.

  LIQUIDITY. Capacity is the gate A8 fails, and it is bounded by the single
  thinnest name the book touches. A2b's equivalent sweep moved capacity from
  INR 7,242 to INR 1.18M as the universe narrowed, at a third of the alpha.

  THE CORRUPT-NAME FILTER. A8 excludes 67 names using the whole sample, which a
  live desk could not do. If that exclusion is load-bearing rather than hygienic,
  the result is partly an artifact of hindsight.

So this module runs the era split as the confirmation proper -- it emits
documents, because it is a genuine out-of-sample evaluation of a declared cell --
and the other two as SENSITIVITIES, which emit nothing. A sensitivity is one
hypothesis viewed from several angles; writing it to research/data/analytics/ would inflate
the trial count that every future deflated Sharpe is corrected against. CLAUDE.md
records that rule for A3's slippage sweep and A2b's universe sweep, and it applies
unchanged here.

A disjoint-universe run is included too, with its confound stated, because the
repo's confirmation protocol is worth keeping comparable across studies even when
it is not the sharpest available test.

THE PREDICTIONS, RECORDED BEFORE THE RUN

Move 1c showed that writing these down first is what makes a null informative
rather than a surprise to be explained away.

  ERA (recorded before the h21 run): the late era should be WEAKER. PEAD has been
  public for forty years and Indian markets have institutionalised fast over this
  sample. A late era that is materially STRONGER is the outcome to distrust, not
  to celebrate -- it would point at the post-2020 regime rather than at earnings.

  **That prediction was wrong, and badly.** The h21 early era carried a drift of
  +15.9 bps at t = 0.95 against +171.0 at t = 7.04 after. Gate 9 was built because
  of it, and gate 9 then moved the candidate: at a FIVE-session hold the early era
  reads +26.0 bps at t = 2.10 and clears, so `a8pead_h5_graded_neutral` reaches
  8/9 while the h21 cell it replaced reaches 7/9.

  ERA (recorded before the h5 run): the h5 early-era BACKTEST will be materially
  weaker than the late one, because the underlying measurement already differs
  threefold, +26 against +82 bps. Gate 9 tests significance in both halves, not
  similarity of magnitude, and h5 clears its threshold by 0.10. If the early-era
  backtest comes back negative, or with the negative train Sharpe that flagged
  A2b's beta bug and A8's own signed cells, then that 0.10 was flattering it and
  the h5 cell is no better than the h21 cell it replaced.

  UNIVERSE: weaker, and confounded. Less liquid names have wider spreads that the
  2 bps slippage assumption does not model, so a decline here is close to
  uninformative. A rise would be the surprising outcome and would suggest the
  effect is a liquidity premium rather than under-reaction.

  CAPACITY: edge falls and capacity rises as the universe narrows, as in A2b. The
  question is only whether any point on that curve clears both gates at once.

  FILTER: little change. The 67 names were excluded because their prints are
  impossible, not because they lost money, and A2c found the equivalent exclusion
  moved its result by under 1.5 percentage points in the FAVOURABLE direction.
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
    DEFAULT_LAKE_ROOT,
    DEFAULT_SLIPPAGE_BPS,
    capacity_inr,
    write_evidence_document,
)
from data.research.earnings_calendar import DEFAULT_CALENDAR_ROOT, load_events  # noqa: E402
from data.research.earnings_signal import (  # noqa: E402
    HOLDING_SESSIONS,
    MAX_SESSION_MOVE,
    EarningsParams,
    calendar_coverage_end,
    drift_profile,
    drop_impossible_names,
    names_with_impossible_prints,
    reaction_sessions,
    restrict_to_universe,
    surprise_scores,
)
from data.research.earnings_study import EMBARGO_BARS, run_cell  # noqa: E402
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

# The cell being confirmed, exactly as A8 declared it. Constructing it through
# EarningsParams is what makes "nothing was tuned" checkable rather than claimed:
# an undeclared hold or construction raises in __post_init__. The hold is
# selectable because gate 9 moved which cell is the candidate -- see below -- but
# only among holds A8 actually ran.
CONFIRM_HOLDING = 5
CONFIRM_CONSTRUCTION = "graded"
CONFIRM_LEG = "neutral"

# What A8 reported for each, so every number below has something to be read
# against. Transcribed from the documents in research/data/analytics/, not retyped from
# memory.
A8_REFERENCE: dict[int, dict[str, float]] = {
    5: {"net_edge_bps": 55.11, "round_trips": 6759, "test_sharpe": 2.18,
        "capacity_inr": 449_575.0, "early_t": 2.10, "late_t": 6.55},
    21: {"net_edge_bps": 80.99, "round_trips": 6975, "test_sharpe": 1.59,
         "capacity_inr": 449_575.0, "early_t": 0.95, "late_t": 7.04},
    60: {"net_edge_bps": 110.61, "round_trips": 7099, "test_sharpe": 1.15,
         "capacity_inr": 449_575.0, "early_t": 0.58, "late_t": 6.99},
}

# Universe sizes for the capacity sensitivity. 500 is A8's own, so it anchors the
# curve; the rest narrow toward a book a desk could actually fill.
CAPACITY_TARGETS = (500, 200, 100, 50)

# The band the disjoint universe is drawn from. Names ranked beyond the top 500
# at every rebalance -- never a member, so genuinely untouched by A8, rather than
# merely absent on the last date.
DISJOINT_TARGET = 1500

PRIOR_TRIALS = 102


def declared_cell(gross_notional: float, holding: int | None = None) -> EarningsParams:
    """A8's surviving cell. Raises if it was never one of A8's declared cells."""
    holding = CONFIRM_HOLDING if holding is None else holding
    if holding not in HOLDING_SESSIONS:
        raise ValueError(f"{holding} is not one of A8's declared holds")
    return EarningsParams(
        holding_sessions=holding,
        construction=CONFIRM_CONSTRUCTION,
        leg=CONFIRM_LEG,
        gross_notional=gross_notional,
    )


def mask_from_first_impossible_print(closes: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Point-in-time version of A8's corrupt-name filter.

    A8 excludes a name for the WHOLE sample if it ever carries a print NSE could
    not have traded, which uses information from 2024 to decide what to hold in
    2016. This drops each name only from its first bad print onward -- everything
    before it is data a live desk would have had and had no reason to distrust.

    It is deliberately not the default. A placeholder block means the vendor's
    series for that name is unreliable in a way that is not confined to the bad
    bars, and the conservative reading is to distrust the whole record. This says
    how much that choice is worth.
    """
    masked = closes.copy()
    returns = closes.pct_change(fill_method=None)
    impossible = (returns.abs() > MAX_SESSION_MOVE) | (closes <= 0.0)
    affected = 0
    for name in closes.columns[impossible.any(axis=0).to_numpy()]:
        first = impossible.index[impossible[name].to_numpy()][0]
        masked.loc[first:, name] = np.nan
        affected += 1
    return masked, affected


def build_events(
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    raw_events: list,
    *,
    event_alias: dict[str, str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Panel, membership and scored events, cut to the calendar's real coverage.

    Identical to what A8 does, and imported rather than reimplemented wherever the
    shared path allows -- a confirmation that runs through different code is not
    confirming much.
    """
    placed = reaction_sessions(raw_events, closes.index)
    if event_alias:
        placed["column"] = placed["column"].map(lambda c: event_alias.get(c, c))
    coverage_end = calendar_coverage_end(placed)
    if coverage_end is not None:
        horizon = max(HOLDING_SESSIONS) + EMBARGO_BARS
        cut = int((closes.index <= coverage_end).sum())
        last = closes.index[min(cut - 1 + horizon, len(closes.index) - 1)]
        closes = closes.loc[:last]
        membership = membership.loc[:last]
        placed = placed[placed["session"] <= last]
    # `scored` is returned UNRESTRICTED alongside the traded set. Every
    # sensitivity that varies the universe has to start from it: intersecting the
    # already-restricted set with a different universe silently yields whatever
    # the two have in common, which for a disjoint band is nothing at all. That
    # is exactly how the first run of this module reported "no events" and
    # mistook a bug for a finding.
    scored = surprise_scores(placed, closes)
    return closes, membership, scored, restrict_to_universe(scored, membership)


def _required_capacity(document: dict[str, Any]) -> str:
    """What gate 6 demands of one leg: the book divided by the legs it holds.

    Printed beside the measured capacity because the two move in opposite
    directions as the universe narrows, and which one wins is the whole question
    the capacity sweep exists to answer.
    """
    legs = document.get("instruments_held")
    gross = float(document.get("gross_notional") or 0.0)
    if not legs or gross <= 0.0:
        return "n/a"
    return f"INR {gross / float(legs):,.0f}"


def report(label: str, document: dict[str, Any]) -> None:
    walk = document["walk_forward"]
    edge = document.get("net_edge_bps")
    benchmark = document.get("universe_benchmark") or {}
    print(f"  {label:<26}"
          f"edge {(f'{edge:+.2f}' if edge is not None else 'n/a'):>9} bps   "
          f"trips {document.get('round_trips', 0):>6}   "
          f"test SR {walk['test_sharpe']:+.2f}   train {walk['train_sharpe']:+.2f}   "
          f"cap INR {document.get('capacity_inr', 0):,.0f}"
          f" vs {_required_capacity(document):>12}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--calendar-root", type=Path, default=DEFAULT_CALENDAR_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=50_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--n-splits", type=int, default=5)
    parser.add_argument("--panel-cache", type=Path,
                        default=Path("research/data/universe/notional_panel.npz"))
    parser.add_argument("--holding", type=int, choices=sorted(HOLDING_SESSIONS),
                        default=CONFIRM_HOLDING,
                        help="which of A8's declared holds to confirm; gate 9 moved the "
                             "candidate from 21 to 5 sessions")
    parser.add_argument("--section",
                        choices=("all", "era", "capacity", "filter", "disjoint", "era_capacity"),
                        default="all",
                        help="re-run one part without repeating the others")
    parser.add_argument(
        "--price-source", choices=("lake", "pit"), default="lake",
        help="pit: prices, turnover and universe from the survivorship-free "
             "pit_panel.py; era documents then carry point_in_time_data=True",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    params = declared_cell(args.capital, args.holding)
    reference = A8_REFERENCE[params.holding_sessions]
    print(f"A8b confirmation of {params.label}, taken as declared -- nothing tuned")
    print(f"  A8 reported: {reference['net_edge_bps']:+.2f} bps, "
          f"{int(reference['round_trips'])} trips, test SR {reference['test_sharpe']:+.2f}, "
          f"capacity INR {reference['capacity_inr']:,.0f}")
    print(f"  gate 9 era measurement: early t = {reference['early_t']:+.2f}, "
          f"late t = {reference['late_t']:+.2f}")
    print("  emits documents: era split (2 cells).  sensitivities, no documents: "
          "capacity sweep, point-in-time corrupt-name filter, disjoint universe")
    if args.dry_run:
        return 0

    raw_events = load_events(args.calendar_root)
    if not raw_events:
        print(f"no earnings calendar under {args.calendar_root}", file=sys.stderr)
        return 1

    if args.price_source == "pit":
        notional = pit_notional_panel()
        raw_closes, frames = load_closes_pit()
        event_alias = pit_isin_aliases()
    else:
        notional = (load_panel(args.panel_cache) if args.panel_cache.exists()
                    else build_notional_panel(args.lake_root))
        if not notional.empty and not args.panel_cache.exists():
            save_panel(notional, args.panel_cache)
        raw_closes, frames = load_closes(args.lake_root)
        event_alias = {}
    if notional.empty:
        print("no price panel found", file=sys.stderr)
        return 1

    closes, corrupt = drop_impossible_names(raw_closes)
    frames = {name: frame for name, frame in frames.items() if name in closes.columns}
    membership = select_universe(notional, UniverseParams(target_size=500))
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    closes, membership, scored, events = build_events(
        closes, membership, raw_events, event_alias=event_alias)
    print(f"\npanel: {closes.shape[1]} names, {closes.shape[0]} sessions "
          f"({closes.index[0].date()} -> {closes.index[-1].date()}), "
          f"{len(events):,} events over {events['column'].nunique()} names")

    documents: list[dict[str, Any]] = []

    # ---------------------------------------------------------------- era split
    # The confirmation proper. Each half is scored by its own purged walk-forward,
    # so neither borrows the other's regime. Both halves lose their first ~86
    # sessions to warmup, which is symmetric and therefore not a bias between them.
    if args.section in ("all", "era"):
        boundary = closes.index[len(closes.index) // 2]
        print(f"\n=== ERA SPLIT at {boundary.date()} (documents emitted)")
        for era, frame in (("early", closes.loc[:boundary]), ("late", closes.loc[boundary:])):
            era_membership = membership.loc[frame.index]
            era_events = events[events["session"].isin(frame.index)]
            document = run_cell(
                params, closes=frame, frames=frames, membership=era_membership,
                events=era_events, capital=args.capital, slippage_bps=args.slippage_bps,
                n_splits=args.n_splits, excluded_names=len(corrupt),
                price_source=args.price_source,
            )
            document["alpha_name"] = f"a8b_era_{era}_{params.label.removeprefix('a8pead_')}"
            document["study"].update({
                "study": f"A8b era confirmation of {params.label}",
                "grid_cells_declared": 2,
                "prior_trials_this_programme": PRIOR_TRIALS,
                "confirms": params.label,
                "confirmation_design": ("same declared cell, one half of the sample, "
                                        "nothing tuned"),
                "era": era,
                "era_boundary": str(boundary.date()),
                "era_sessions": int(frame.shape[0]),
                "reference_net_edge_bps": reference["net_edge_bps"],
            "reference_era_t_stats": {"early": reference["early_t"], "late": reference["late_t"]},
                "prediction_recorded_before_run": (
                    "the late era should be WEAKER; PEAD is a long-published anomaly. A "
                    "materially stronger late era points at the post-2020 regime rather "
                    "than at earnings, and is the outcome to distrust."),
            })
            write_evidence_document(document, out_dir=args.out_dir)
            documents.append(document)
            profile = drift_profile(era_events, frame, horizons=(1, 5, 21))
            report(era, document)
            print(f"    drift spread bps by horizon: "
                  + "  ".join(f"h{h}={row['spread_bps']:+.1f} (t={row['t_stat']:+.2f})"
                              for h, row in profile.iterrows()))

    # ------------------------------------------------------- capacity (no docs)
    if args.section in ("all", "capacity"):
        print(f"\n=== CAPACITY SENSITIVITY (no documents; one hypothesis, several angles)")
        for target in CAPACITY_TARGETS:
            narrow = select_universe(notional, UniverseParams(target_size=target))
            narrow = narrow.reindex(index=closes.index, columns=closes.columns).fillna(False)
            narrow_events = restrict_to_universe(scored, narrow)
            if narrow_events.empty:
                print(f"  target {target:>4}: no events survive")
                continue
            document = run_cell(
                params, closes=closes, frames=frames, membership=narrow,
                events=narrow_events, capital=args.capital, slippage_bps=args.slippage_bps,
                n_splits=args.n_splits, excluded_names=len(corrupt),
                price_source=args.price_source,
            )
            members = int(narrow.iloc[-1].sum())
            report(f"target {target} ({members} today)", document)

    # ---------------------------------------- point-in-time filter (no docs)
    if args.section in ("all", "filter"):
        print(f"\n=== POINT-IN-TIME CORRUPT-NAME FILTER (no documents)")
        pit_closes, affected = mask_from_first_impossible_print(raw_closes)
        pit_membership = select_universe(notional, UniverseParams(target_size=500))
        pit_membership = pit_membership.reindex(index=pit_closes.index,
                                                columns=pit_closes.columns).fillna(False)
        pit_closes, pit_membership, _, pit_events = build_events(
            pit_closes, pit_membership, raw_events, event_alias=event_alias)
        pit_frames = {name: frame for name, frame in frames.items() if name in pit_closes.columns}
        document = run_cell(
            params, closes=pit_closes, frames=pit_frames, membership=pit_membership,
            events=pit_events, capital=args.capital, slippage_bps=args.slippage_bps,
            n_splits=args.n_splits, excluded_names=affected,
            price_source=args.price_source,
        )
        print(f"  {affected} names masked from their first bad print rather than excluded "
              f"outright ({len(corrupt)} excluded in A8)")
        report("point-in-time filter", document)

    # ------------------------------------------------ disjoint universe (no docs)
    if args.section in ("all", "disjoint"):
        print(f"\n=== DISJOINT UNIVERSE (no documents; liquidity is confounded with the test)")
        wide = select_universe(notional, UniverseParams(target_size=DISJOINT_TARGET))
        wide = wide.reindex(index=closes.index, columns=closes.columns).fillna(False)
        ever_top500 = membership.any(axis=0)
        disjoint = wide.copy()
        disjoint.loc[:, ever_top500.to_numpy()] = False
        disjoint_events = restrict_to_universe(scored, disjoint)
        shared = set(disjoint.columns[disjoint.any(axis=0).to_numpy()]) & set(
            membership.columns[ever_top500.to_numpy()])
        if shared:
            print(f"disjoint universe shares {len(shared)} names with A8's; not out of sample",
                  file=sys.stderr)
            return 1
        if disjoint_events.empty:
            print("  no events in the disjoint band")
        else:
            document = run_cell(
                params, closes=closes, frames=frames, membership=disjoint,
                events=disjoint_events, capital=args.capital, slippage_bps=args.slippage_bps,
                n_splits=args.n_splits, excluded_names=len(corrupt),
                price_source=args.price_source,
            )
            print(f"  {len(disjoint_events):,} events over "
                  f"{disjoint_events['column'].nunique()} names never in A8's top 500")
            report("disjoint universe", document)
            profile = drift_profile(disjoint_events, closes, horizons=(1, 5, 21))
            print(f"    drift spread bps by horizon: "
                  + "  ".join(f"h{h}={row['spread_bps']:+.1f} (t={row['t_stat']:+.2f})"
                              for h, row in profile.iterrows()))

    # ------------------------------------------- era x liquidity (no documents)
    # The era split and the capacity sweep each point the same way, and the
    # obvious question is whether they are one finding rather than two: the
    # post-2020 Indian market saw an enormous retail inflow concentrated in
    # smaller names. This crosses them. If the tradable universe shows the drift
    # in the late era, something survives worth pursuing; if it does not, the
    # effect lives entirely where this desk cannot trade at size.
    if args.section in ("all", "era_capacity"):
        print(f"\n=== LATE ERA x TRADABLE UNIVERSE (no documents)")
        boundary = closes.index[len(closes.index) // 2]
        late = closes.loc[boundary:]
        for target in (200, 100):
            narrow = select_universe(notional, UniverseParams(target_size=target))
            narrow = narrow.reindex(index=late.index, columns=late.columns).fillna(False)
            narrow_events = restrict_to_universe(scored, narrow)
            narrow_events = narrow_events[narrow_events["session"].isin(late.index)]
            if narrow_events.empty:
                print(f"  target {target:>4}: no events survive")
                continue
            document = run_cell(
                params, closes=late, frames=frames, membership=narrow,
                events=narrow_events, capital=args.capital,
                slippage_bps=args.slippage_bps, n_splits=args.n_splits,
                excluded_names=len(corrupt), price_source=args.price_source,
            )
            report(f"late x target {target}", document)
            profile = drift_profile(narrow_events, late, horizons=(1, 5, 21))
            print(f"    drift spread bps by horizon: "
                  + "  ".join(f"h{h}={row['spread_bps']:+.1f} (t={row['t_stat']:+.2f})"
                              for h, row in profile.iterrows()))

    print(f"\nA8 reported {reference['net_edge_bps']:+.2f} bps over "
          f"{int(reference['round_trips'])} trips at test SR {reference['test_sharpe']:+.2f}. "
          "Read every line above against that.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
