#!/usr/bin/env python3
"""A4b -- out-of-sample confirmation of A4's surviving cell on a disjoint universe.

ONE cell. No grid, no sweep, no re-tuning. `a4pairs_screen5_lb20_z25` is taken
exactly as A4 declared it -- 5% Engle-Granger screen refit per split, 20-session
z-score window, entry at 2.5 sigma, exit at 0.5, stop at 4.0 -- and applied to
fifty NSE equities that are not in the A4 universe.

WHY THIS IS THE ONLY MOVE LEFT ON THAT CANDIDATE

A4's winner reaches 5/7 and `MORE_RESEARCH`, failing `point_in_time` (genuine)
and `deflated_sharpe`. The second of those cannot be improved by more analysis of
the same fifty names: the deflation exists precisely because 27 configurations
were screened, and re-reading the same data does not undo that. The one thing
that IS evidence rather than another trial is the strategy reproducing on names
it was never searched over.

So the rule here is strict, and breaking it destroys the test: **nothing may be
tuned.** If this cell underperforms on the confirmation universe, that is the
result. Adjusting the entry threshold or the sector grouping until it works would
convert a confirmation into a 28th trial while looking like a 1st.

WHAT WOULD MAKE THIS FAIL, AND WHY THAT IS EXPECTED

Within A4's `screen5` family the net edge rises monotonically as the trade count
falls -- 450 trades at -2.77 bps, 308 at +9.78, and 142 at +55.04. That is the
signature CLAUDE.md warns about in its own words: a large net edge on a small
sample is what noise looks like. The prior going in is that this does not
confirm.

THE SECTOR MAP IS A NEW DECLARATION, AND THAT IS THE WEAK POINT

A4's map covers NIFTY 50 names; a different universe has different industries in
it, so the grouping below is written fresh. That is the one place judgement
enters a test designed to have none, because a grouping chosen after seeing which
names co-move would smuggle the answer in. It is therefore built from obvious
industry membership only, declared here before the run, and names with no clear
peer in this universe (IDEA, HFCL, HSCL, CUPID, LAURUSLABS) are dropped rather
than forced into an approximate bucket.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_LAKE_ROOT,
    DEFAULT_SLIPPAGE_BPS,
    capacity_inr,
    load_bars,
    write_evidence_document,
)
from data.research.overnight_study import load_universe_file  # noqa: E402
from data.research.pairs_study import (  # noqa: E402
    MIN_NAMES_PER_SESSION,
    _symbols_for,
    run_cell,
    sector_pairs,
)
import data.research.pairs_study as pairs_study  # noqa: E402

# The cell under confirmation, copied from A4's declared grid. Not parameters to
# be explored -- the whole design depends on these being fixed.
CONFIRM_SCREEN = 0.05
CONFIRM_LOOKBACK = 20
CONFIRM_ENTRY_Z = 2.5

CONFIRMATION_SECTORS: dict[str, tuple[str, ...]] = {
    "banks": ("CANBK", "BANKBARODA"),
    "finserv": ("BSE", "MCX", "GROWW", "PAYTM", "PFC", "MUTHOOTFIN", "CHOLAFIN", "HDFCAMC"),
    "it": ("COFORGE", "PERSISTENT"),
    "auto": ("TMCV", "ASHOKLEY", "TVSMOTOR", "HEROMOTOCO", "MOTHERSON", "ATHERENERG", "OLAELEC"),
    "metals": ("VEDL", "NATIONALUM", "SAIL", "HINDCOPPER", "HINDZINC"),
    "energy": ("BPCL", "HINDPETRO"),
    "power": ("ADANIPOWER", "ADANIENSOL", "ADANIGREEN", "SUZLON", "WAAREEENER", "POWERINDIA"),
    "defence": ("HAL", "MAZDOCK", "DATAPATTNS"),
    "electricals": ("CGPOWER", "GVT&D", "POLYCAB", "BHEL", "CUMMINSIND"),
    "electronics": ("DIXON", "KAYNES", "NETWEB"),
    "consumer": ("VBL", "SWIGGY"),
}

# A1 through A4, every cell of every grid, this one included.
PRIOR_TRIALS = 106


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--universe-file", type=Path,
                        default=Path("research/data/universe/confirmation50_daily_universe.txt"))
    parser.add_argument("--reference-universe", type=Path,
                        default=Path("research/data/universe/nifty50_daily_universe.txt"))
    parser.add_argument("--capital", type=float, default=50_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--n-splits", type=int, default=5)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    instruments = load_universe_file(args.universe_file)
    reference = set(load_universe_file(args.reference_universe))
    overlap = sorted(set(instruments) & reference)
    if overlap:
        print(f"confirmation universe overlaps the A4 universe on {len(overlap)} names; "
              "the test is not out of sample", file=sys.stderr)
        return 1

    symbol_of = _symbols_for(instruments)
    # Swap in the confirmation grouping for the duration of the run. `run_cell`
    # and `sector_pairs` read the module-level map, and duplicating either just
    # to vary a dictionary would mean the confirmation ran through different code
    # than the thing it is confirming.
    pairs_study.SECTORS = CONFIRMATION_SECTORS
    pairs = sector_pairs(set(instruments), symbol_of)

    print(f"A4b confirmation: 1 cell (screen={CONFIRM_SCREEN}, lookback={CONFIRM_LOOKBACK}, "
          f"entry_z={CONFIRM_ENTRY_Z}) over {len(pairs)} same-sector pairs")
    print(f"universe: {len(instruments)} names, {len(overlap)} shared with A4")
    for name, members in CONFIRMATION_SECTORS.items():
        present = [s for s in members if s in symbol_of.values()]
        if len(present) >= 2:
            print(f"  {name:<12}{len(present)} names -> {len(present) * (len(present) - 1) // 2} pairs")
    missing = [s for members in CONFIRMATION_SECTORS.values() for s in members
               if s not in symbol_of.values()]
    if missing:
        print(f"  declared but absent from the panel: {missing}")
    if args.dry_run:
        return 0

    frames = load_bars(instruments, lake_root=args.lake_root, unit="days", interval=1)
    closes = pd.DataFrame(
        {name: frame["close"] for name, frame in frames.items() if not frame.empty}
    ).sort_index()
    if closes.index.tz is not None:
        closes.index = closes.index.tz_localize(None)
    closes = closes[closes.notna().sum(axis=1) >= MIN_NAMES_PER_SESSION]
    if closes.empty:
        print("no daily bars for the confirmation universe", file=sys.stderr)
        return 1

    pairs = [(l, r) for l, r in pairs if l in closes.columns and r in closes.columns]
    print(f"\npanel: {closes.shape[1]} names, {closes.shape[0]} sessions "
          f"({closes.index[0].date()} -> {closes.index[-1].date()}), {len(pairs)} pairs")

    document = run_cell(
        CONFIRM_SCREEN, CONFIRM_LOOKBACK, CONFIRM_ENTRY_Z,
        closes=closes, frames=frames, pairs=pairs,
        capital=args.capital, slippage_bps=args.slippage_bps, n_splits=args.n_splits,
    )
    document["alpha_name"] = "a4b_confirm_screen5_lb20_z25"
    study = document["study"]
    study.update({
        "study": "A4b out-of-sample confirmation of a4pairs_screen5_lb20_z25",
        "grid_cells_declared": 1,
        "prior_trials_this_programme": PRIOR_TRIALS,
        "confirms": "a4pairs_screen5_lb20_z25",
        "confirmation_design": "same declared cell, disjoint universe, nothing tuned",
        "reference_universe_overlap": len(overlap),
        "sector_groups": {k: list(v) for k, v in CONFIRMATION_SECTORS.items()},
        "supersedes": None,
    })

    edge = document.get("net_edge_bps")
    walk = document["walk_forward"]
    print(f"\n  net edge      {edge:+.2f} bps   (A4 reported +55.04 on its own universe)"
          if edge is not None else "\n  net edge      n/a")
    print(f"  round trips   {document.get('round_trips', 0)}   (A4: 142)")
    print(f"  test Sharpe   {walk['test_sharpe']:+.2f}   train {walk['train_sharpe']:+.2f}")
    print(f"  pairs traded  {study['pairs_traded']} of {study['declared_pairs']} declared, "
          f"{study['pairs_with_demonstrable_half_life']} reverting "
          f"(fraction {study['stationary_fraction']:.2f})")
    half = study.get("half_life_sessions")
    print(f"  half-life     {f'{half:.1f} sessions' if half is not None else 'none'}")
    print(f"  capacity      INR {capacity_inr(frames):,.0f}")

    write_evidence_document(document, out_dir=args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
