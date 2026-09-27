"""A2d's surviving cell, re-run on names it was never searched over.

`a2mom_12m1_quintile_longonly` passes all ten gates and is the first PAPER_TRADE
recommendation this programme has produced. It should not be believed yet, for
one reason recorded in CLAUDE.md: **A4 reached 5/7, was the best thing in the
repo, and its confirmation inverted the sign** (+55.04 -> -57.62 bps). Ten of ten
means what A4's five of seven meant until the same test is run here.

ONE CELL, NOTHING TUNED, and that is enforced rather than intended:

* `declared_cell()` raises unless the configuration is one A2 actually declared,
  so a cell invented for the confirmation cannot wear a parent's label.
* The universe is names ranked beyond the top 500 at EVERY rebalance -- never a
  member, so genuinely untouched by A2, rather than merely absent on the last
  date. `assert_disjoint()` is a hard failure, not a warning.
* The document records `study.confirms`, so gate defect #11's lineage pooling
  scores it against A2's own twelve trials and its 0.707 benchmark. A
  confirmation is not an independent hypothesis and must not inherit the 0.0
  benchmark a one-trial family would carry.

WHAT THIS TEST CAN AND CANNOT SETTLE. A2's twelve cells were searched over
PARAMETERS (3 formation windows x 2 constructions x 2 legs), never over names, so
a universe swap does not re-draw the thing that was selected -- the same argument
`earnings_confirmation_study` makes about A8. What it DOES re-draw is the data the
parameters are scored on, and that is enough for the specific question that
matters here.

THE PREDICTION, RECORDED BEFORE THE RUN (Move 1c's rule: a null is only
informative if the expectation was written down first).

The parent's `era_stability` pass is the SINGLE outlier among six long-only
cells. Every other one runs strong-early and weak-late -- 12m1_zscore 3.02/1.75,
6m1_quintile 2.63/1.48, 3m1_quintile 2.59/1.23, 6m1_zscore 2.95/1.01, 3m1_zscore
1.97/0.96 -- and only `12m1_quintile` has late above early (2.12/2.59). Gate 9
carries no multiple-testing correction, so that is either the twelve-month
quintile pair being genuinely the robust one, or the cell where noise landed well.

So the ERA SPLIT is the discriminator, not the headline edge:

* **Excess replicates AND both eras clear 2.0** -> the gate-9-outlier reading
  becomes very hard to sustain, and a promotion decision is a real question.
* **Excess replicates AND era stability fails** -> the effect is real and the
  parent's gate-9 pass was a noise draw. That closes promotion honestly and is
  the outcome this module expects, on the base rate alone.
* **Excess inverts** -> A4b again, and momentum is finished here.

Expected verdict: the excess positive but weaker, era stability FAILING. Stated
plainly so that a pass is informative rather than a surprise to be explained away.

    python3 -m data.research.momentum_confirmation_study --demo    # self-check
    python3 -m data.research.momentum_confirmation_study
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import write_evidence_document  # noqa: E402
from data.research.liquid_universe import UniverseParams, select_universe  # noqa: E402
from data.research.momentum_signal import MomentumParams  # noqa: E402
from data.research.momentum_study import (  # noqa: E402
    GRID,
    PIT_PANEL_ROOT,
    book_diagnostics,
    information_coefficients,
    load_closes_pit,
    add_end_date_argument,
    pit_panel_sha256,
    pit_notional_panel,
    rebalance_dates,
    run_cell,
)

# The cell under confirmation -- A2d's only 10/10.
CONFIRM = (12, 1, "quintile", "longonly")

# A2's own universe. Names inside it at ANY rebalance are excluded.
PARENT_TARGET = 500

# The band the confirmation universe is drawn from. Wide enough to leave a real
# cross-section after the parent's names are removed: a momentum quintile over
# eighty names is not a cross-section.
DISJOINT_TARGET = 1500

# The desk's book. The parent was confirmed at this size and capacity is
# book-dependent, so the confirmation must use the same one or it is testing a
# different strategy.
CAPITAL = 5_000_000.0


def declared_cell(gross_notional: float) -> MomentumParams:
    """A2d's surviving cell. Raises if it was never one of A2's declared cells."""
    formation, skip, construction, leg = CONFIRM
    if ((formation, skip), construction, leg) not in GRID:
        raise ValueError(
            f"{CONFIRM} is not one of A2's {len(GRID)} declared cells; a configuration "
            "invented for a confirmation would be a 13th trial wearing a 1st's label")
    return MomentumParams(formation_months=formation, skip_months=skip,
                          construction=construction, leg=leg,
                          gross_notional=gross_notional)


def disjoint_membership(notional: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """`(confirmation membership, parent membership)`.

    A name is admitted only if it is in the top `DISJOINT_TARGET` on that date AND
    was never in the parent's top `PARENT_TARGET` on ANY date. "Never a member" is
    the point: a name that left A2's universe in 2019 still had its momentum
    scored there, and including it would re-use data the parent already saw.
    """
    parent = select_universe(notional, UniverseParams(target_size=PARENT_TARGET))
    wide = select_universe(notional, UniverseParams(target_size=DISJOINT_TARGET))
    ever_parent = parent.any(axis=0)
    keep = [name for name in wide.columns if not bool(ever_parent.get(name, False))]
    return wide[keep], parent


def assert_disjoint(confirmation: pd.DataFrame, parent: pd.DataFrame) -> int:
    """Hard failure on any overlap. A confirmation that shares names with its
    parent is not a confirmation, and this must not be a warning someone reads
    past -- A4b's overlap check is a hard error for exactly this reason."""
    shared = sorted(set(confirmation.columns[confirmation.any(axis=0)])
                    & set(parent.columns[parent.any(axis=0)]))
    if shared:
        raise SystemExit(f"{len(shared)} names appear in BOTH universes "
                         f"(e.g. {shared[:5]}); the confirmation is not disjoint")
    return int(confirmation.any(axis=0).sum())


def report(document: dict[str, Any], parent_excess: float, parent_t: float) -> str:
    benchmark = document.get("universe_benchmark") or {}
    era = document.get("era_stability") or {}
    early, late = era.get("early") or {}, era.get("late") or {}
    early_t, late_t = early.get("t_stat"), late.get("t_stat")
    weaker = min(abs(early_t or 0.0), abs(late_t or 0.0))
    same_sign = (early.get("mean_bps") or 0.0) * (late.get("mean_bps") or 0.0) > 0.0

    lines = [
        f"cell                 {document['alpha_name']} (confirms A2d's 10/10 cell)",
        f"universe             {document['study']['universe_members_ever']} names NEVER in A2's top {PARENT_TARGET}",
        f"round trips          {document.get('round_trips')}   rebalances {document.get('rebalances')}",
        f"net edge             {document.get('net_edge_bps'):+.2f} bps per round trip",
        "",
        f"SELECTION EXCESS over an equal-weighted hold of its OWN universe:",
        f"  confirmation       {benchmark.get('excess_annual_bps', float('nan'))/100:+.2f}%/yr  "
        f"t = {benchmark.get('t_stat')}",
        f"  parent (A2d)       {parent_excess:+.2f}%/yr  t = {parent_t}",
        "",
        f"ERA SPLIT of the monthly selection excess -- THE DISCRIMINATOR:",
        f"  early              {early.get('mean_bps')} bps/month  t = {early_t}",
        f"  late               {late.get('mean_bps')} bps/month  t = {late_t}",
        f"  gate 9             {'PASS' if same_sign and weaker >= 2.0 else 'FAIL'}"
        f"  (both same sign, weaker |t| >= 2.0)",
    ]
    return "\n".join(lines)


def demo() -> None:
    """Self-check. Pins the two rules that make this a confirmation rather than a
    thirteenth trial; no lake, no network."""
    # A cell A2 never declared must be refused.
    global CONFIRM
    original = CONFIRM
    try:
        CONFIRM = (9, 1, "quintile", "longonly")
        raised = False
        try:
            declared_cell(CAPITAL)
        except ValueError:
            raised = True
        assert raised, "an undeclared cell must raise, or 'nothing was tuned' is unenforced"
    finally:
        CONFIRM = original
    assert declared_cell(CAPITAL).label == "a2mom_12m1_quintile_longonly"

    # Overlap must be a hard failure, and "never a member" must mean EVER, not
    # merely on the last date -- a name that left the parent universe in 2019
    # still had its momentum scored there.
    index = pd.date_range("2020-01-01", periods=3)
    parent = pd.DataFrame({"A": [True, False, False], "B": [False, False, False]}, index=index)
    overlapping = pd.DataFrame({"A": [False, True, True]}, index=index)
    try:
        assert_disjoint(overlapping, parent)
        raise AssertionError("a name the parent held on ANY date must fail the overlap check")
    except SystemExit:
        pass
    assert assert_disjoint(pd.DataFrame({"B": [True, True, True]}, index=index), parent) == 1
    print("momentum_confirmation_study demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=CAPITAL)
    parser.add_argument("--parent-excess", type=float, default=10.06)
    parser.add_argument("--parent-t", type=float, default=3.243)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    add_end_date_argument(parser)
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0

    params = declared_cell(args.capital)
    print(f"confirming {params.label} on names A2 never searched\n"
          f"prediction on record: excess positive but weaker, era stability FAILING")
    if args.dry_run:
        return 0

    notional = pit_notional_panel(args.pit_root, end=args.end_date)
    membership, parent = disjoint_membership(notional)
    closes, frames = load_closes_pit(args.pit_root, end=args.end_date)
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    parent = parent.reindex(index=closes.index, columns=closes.columns).fillna(False)
    names = assert_disjoint(membership, parent)

    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                   if bool(membership.loc[d].any())])
    print(f"confirmation universe: {names} names never in A2's top {PARENT_TARGET}, "
          f"{len(rebalances)} rebalances, book INR {args.capital:,.0f}")

    coefficients = information_coefficients(closes, membership, params, rebalances)
    diagnostics = book_diagnostics(params, closes=closes, membership=membership,
                                   rebalances=rebalances)
    document = run_cell(params, closes=closes, frames=frames, membership=membership,
                        rebalances=rebalances, capital=args.capital,
                        slippage_bps=2.0, n_splits=5, coefficients=coefficients,
                        diagnostics=diagnostics, point_in_time=True)
    document["alpha_name"] = f"a2conf_{params.label}"
    document["study"]["study"] = "A2 cross-sectional momentum, monthly rebalance"
    document["study"]["confirms"] = params.label
    document["study"]["confirmation_universe"] = (
        f"{names} names ranked beyond the top {PARENT_TARGET} at every rebalance")
    document["study"].update(pit_panel_sha256=pit_panel_sha256(args.pit_root), panel_end=args.end_date)
    write_evidence_document(document, out_dir=args.out_dir)
    print("\n" + report(document, args.parent_excess, args.parent_t))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
