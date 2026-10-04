#!/usr/bin/env python3
"""A3 -- cross-sectional short-term reversal, intraday segment, 9-cell grid.

Grid declared in source before any backtest runs, and every cell emits a
candidate document whether it wins or loses. `--dry-run` prints it without
touching the lake.

  signal        overnight   the gap from last close to this open
                ret1d       previous session's close-to-close return
                ret5d       previous five sessions' return, through last close

  construction  zscore      weight proportional to the demeaned z of the signal
                rank        weight proportional to demeaned cross-sectional rank
                quintile    long the worst 20%, short the best 20%, flat between

  held          open -> close, every session, flat overnight

WHY THIS IS A DISTINCT HYPOTHESIS AND NOT A SLICE OF A1

A1 rejected twelve cells. Mining a rejected grid for a survivor is how a desk
talks itself into noise, so it matters that A3 was a catalogue entry with its
own economic prior before A1 ran, not a subset carved out afterwards. What A1
legitimately contributed is a cost fact -- the intraday segment costs 4.00 bps
and the overnight one 22.70 -- and that fact chose the holding period here.

It also means the trial count carries. These nine cells sit on top of A1's
twelve, and the multiple-testing correction should be read across all of them
rather than restarted at nine.

THE HALF-LIFE GATE, AND WHY IT NEEDS A DIFFERENT SERIES HERE

A1's `revert` cells failed gate 5 because an AR(1) half-life cannot exist for a
return series -- its autocorrelation is negative, so there is no exponential
decay to fit. That is a category error, not a finding. The series whose decay
actually matters for reversal is the cross-sectional RELATIVE LOG PRICE: the
premise is that a name's price against its peers is stationary and pulls back.
That series can legitimately have a half-life, and it is what gets measured.

COSTS AND SHORTS

Charged at EQUITY_INTRADAY, which is correct only because every position is
squared off before the close -- the same fact that lets the short leg exist
without stock borrow. Run at a realistic book by default: A1 showed that a small
test book pays up to 6.6 bps of avoidable per-order brokerage, because brokerage
is min(Rs 20, 0.03%) per order and the flat fee only bites above Rs 66,667 an
order. Researching this at Rs 1M would manufacture a cost problem that a real
book does not have.

The universe is still today's NIFTY 50, so `point_in_time_data` is False for
every cell -- and survivorship bites a cross-sectional strategy harder than a
directional one, because the names that would have been the persistent losers
are the ones missing.
"""

from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path
from typing import Any, Iterable

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_LAKE_ROOT,
    DEFAULT_SLIPPAGE_BPS,
    build_evidence_document,
    capacity_inr,
    load_bars,
    run_purged_walk_forward,
    signal_half_life_bars,
    write_evidence_document,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.overnight_signal import (  # noqa: E402
    BARS_PER_YEAR,
    DAILY_CYCLE_MINUTES,
    interleave_open_close,
    segment_minutes,
)
from data.research.overnight_study import (  # noqa: E402
    load_universe_file,
    resolve_universe,
    priced_universe_fingerprint,
    universe_fingerprint,
)
from data.research.reversal_signal import (  # noqa: E402
    CONSTRUCTIONS,
    SIGNALS,
    ReversalParams,
    make_reversal_signal,
    relative_log_price,
)

GRID: list[tuple[str, str]] = [
    (signal, construction) for signal in SIGNALS for construction in CONSTRUCTIONS
]

HOLDING_BARS = 1
EMBARGO_BARS = 2
N_SPLITS = 5
# As in A1: a warmup prefix can open a position whose entry cost lands outside
# the scored window while its return lands inside it. The cost of going without
# is that the first few sessions of each test window produce no position, which
# is ~25 sessions out of 1,360.
WARMUP_BARS = 0


def median_half_life_minutes(panel) -> float | None:
    """Median per-name half-life of the cross-sectional relative log price.

    Median rather than mean because names for which the unit-root null cannot be
    rejected return None, and a mean over the survivors would quietly report the
    half-life of only the names that happened to be stationary.
    """
    relative = relative_log_price(panel)
    lives = [
        life
        for column in relative.columns
        if (life := signal_half_life_bars(relative[column].dropna())) is not None
    ]
    if len(lives) < max(1, relative.shape[1] // 2):
        # Fewer than half the names show demonstrable reversion: there is no
        # cross-sectional half-life to report, and claiming one would be a guess.
        return None
    return float(statistics.median(lives) * DAILY_CYCLE_MINUTES)


def run_cell(
    signal: str,
    construction: str,
    *,
    frames: dict[str, Any],
    panel,
    capital: float,
    slippage_bps: float,
    n_splits: int,
    half_life_minutes: float | None,
) -> dict[str, Any]:
    params = ReversalParams(signal=signal, construction=construction, gross_notional=capital)
    outcome = run_purged_walk_forward(
        panel,
        make_reversal_signal(params),
        capital=capital,
        n_splits=n_splits,
        holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS,
        instrument_class=InstrumentClass.EQUITY_INTRADAY,
        slippage_bps=slippage_bps,
        bars_per_year=BARS_PER_YEAR,
        warmup_bars=WARMUP_BARS,
    )

    document = build_evidence_document(
        alpha_name=f"a3rev_{signal}_{construction}",
        outcome=outcome,
        frames=frames,
        capital=capital,
        signal_series=None,
        interval_minutes=segment_minutes("intraday"),
        point_in_time_data=False,
        bars_per_year=BARS_PER_YEAR,
    )
    if half_life_minutes is not None:
        document["signal_half_life_minutes"] = half_life_minutes

    document["study"] = {
        "study": "A3 cross-sectional intraday reversal",
        "grid_cells_declared": len(GRID),
        "prior_trials_this_programme": 12,
        "signal": signal,
        "construction": construction,
        "instrument_class": InstrumentClass.EQUITY_INTRADAY.value,
        "instruments": panel.shape[1],
        "universe_fingerprint": priced_universe_fingerprint(panel),
        "panel_columns_fingerprint": universe_fingerprint(list(panel.columns)),
        "sessions": int(panel.shape[0] // 2),
        "first_session": str(panel.index[0].date()),
        "last_session": str(panel.index[-1].date()),
        "gross_notional": capital,
        "slippage_bps": slippage_bps,
        "dollar_neutral": True,
        "execution_assumption": "market-on-open entry, market-on-close exit, squared off daily",
    }
    return document


def summarize(documents: Iterable[dict[str, Any]]) -> str:
    header = f"{'cell':<28}{'trades':>8}{'edge bps':>11}{'test SR':>10}{'train SR':>10}{'retain':>9}"
    lines = [header, "-" * len(header)]
    for document in documents:
        walk_forward = document.get("walk_forward", {})
        train = float(walk_forward.get("train_sharpe") or 0.0)
        test = float(walk_forward.get("test_sharpe") or 0.0)
        retain = f"{test / train:>9.2f}" if train else f"{'n/a':>9}"
        edge = document.get("net_edge_bps")
        lines.append(
            f"{document['alpha_name']:<28}"
            f"{document.get('n_observations', 0):>8}"
            f"{(f'{edge:.2f}' if edge is not None else 'n/a'):>11}"
            f"{test:>10.2f}{train:>10.2f}{retain}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=50_000_000.0, help="gross book (default: 5 crore)")
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--n-splits", type=int, default=N_SPLITS)
    parser.add_argument("--min-instruments", type=int, default=20)
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument(
        "--universe-file",
        type=Path,
        default=None,
        help="Pin the universe to one name per line. Without it the study reads whatever the "
             "lake currently holds, so results are not comparable across backfills -- and on the "
             "full 2,442-name lake the capacity gate is bounded by an untradable microcap.",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    print(f"A3 declared grid: {len(GRID)} cells, all charged at equity_intraday")
    for signal, construction in GRID:
        print(f"  {signal:<12}{construction}")
    if args.dry_run:
        names = resolve_universe(args.lake_root, "days", "NSE_EQ")
        print(f"\ncash50: {len(names)} instruments from intraday_days_1")
        return 0

    keys = (
        load_universe_file(args.universe_file) if args.universe_file
        else resolve_universe(args.lake_root, "days", "NSE_EQ")
    )
    frames = load_bars(keys, lake_root=args.lake_root, unit="days", interval=1, start=args.start, end=args.end)
    panel = interleave_open_close(frames, min_instruments=args.min_instruments)
    if panel.empty:
        print("no sessions in the lake; nothing to run", file=sys.stderr)
        return 1

    half_life = median_half_life_minutes(panel)
    print(
        f"\ncash50: {panel.shape[1]} instruments, {panel.shape[0] // 2} sessions "
        f"({panel.index[0].date()} -> {panel.index[-1].date()}), "
        f"book INR {args.capital:,.0f}, per-name capacity INR {capacity_inr(frames):,.0f}"
    )
    print(
        "relative-log-price half-life: "
        + (f"{half_life:,.0f} min ({half_life / DAILY_CYCLE_MINUTES:.1f} sessions)" if half_life else "none (unit root not rejected for most names)")
    )

    documents: list[dict[str, Any]] = []
    for signal, construction in GRID:
        document = run_cell(
            signal,
            construction,
            frames=frames,
            panel=panel,
            capital=args.capital,
            slippage_bps=args.slippage_bps,
            n_splits=args.n_splits,
            half_life_minutes=half_life,
        )
        path = write_evidence_document(document, out_dir=args.out_dir)
        documents.append(document)
        print(f"  wrote {path}")

    print("\n" + summarize(documents))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
