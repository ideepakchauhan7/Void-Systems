#!/usr/bin/env python3
"""A3b -- does the gap-fade survive a delayed entry, or is it the opening print?

A3 found a cross-sectional overnight-gap fade worth +9.14 bps net over 2,720
sessions. Entry was at the 09:15 opening price, which is the single worst moment
in the session to assume a tight spread. If some names print their open at the
bid and others at the ask, the measured "gap" is partly a measurement artifact,
the "reversion" is that artifact disappearing, and none of it is transactable.
Bid-ask bounce at the open manufactures exactly the result A3 reported.

Candles carry no bid or ask, so the spread cannot be measured. But the two
hypotheses predict different SHAPES, and shape is measurable:

  bounce at the print   the edge is gone within minutes, because the thing that
                        reverted was never a tradable price
  liquidity pressure    the edge decays gradually across the session as the
                        pressure is worked off, and a delayed entry still
                        captures most of it

So the test is to enter progressively later and watch the decay profile. A cliff
between 09:15 and 09:20 is the artifact; a slope is the effect.

THE GRID (5 entry times x 2 constructions = 10 cells), declared before running.

  entry   09:15  the A3 entry, reproduced on this universe as the control
          09:20  09:30  09:45  10:00
  build   zscore    uses the whole cross-section
          quintile  the construction that won in A3

THE CONTROL MATTERS MORE THAN THE TREATMENTS

This runs on the minute lake, which holds 8 names over 1,155 sessions against
A3's 50 names over 2,720. That is a thinner, shorter, and weaker test. A 09:15
cell is therefore included so the delayed entries are compared against the same
universe rather than against A3's number -- without it, any drop could just be
the universe changing. Read the SHAPE across entry times, not the levels, and do
not compare these levels to A3's +9.14.

The signal and the entry move together: at entry time T the strategy ranks on
close[t-1] -> price(T), which is what a desk running this later in the session
would actually see. Both are known at T, so nothing here reads the future.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_LAKE_ROOT,
    DEFAULT_SLIPPAGE_BPS,
    build_evidence_document,
    capacity_inr,
    load_bars,
    run_purged_walk_forward,
    write_evidence_document,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.overnight_signal import (  # noqa: E402
    BARS_PER_YEAR,
    SESSION_CLOSE,
    SESSION_OPEN,
)
from data.research.overnight_study import resolve_universe  # noqa: E402
from data.research.reversal_signal import ReversalParams, make_reversal_signal  # noqa: E402

ENTRY_TIMES = (time(9, 15), time(9, 20), time(9, 30), time(9, 45), time(10, 0))
CONSTRUCTIONS = ("zscore", "quintile")

GRID: list[tuple[time, str]] = [
    (entry, construction) for entry in ENTRY_TIMES for construction in CONSTRUCTIONS
]

# 8 names is what the minute lake holds. Requiring all of them keeps the
# cross-section consistent across cells so the comparison is like for like.
MIN_NAMES = 8

HOLDING_BARS = 1
EMBARGO_BARS = 2
N_SPLITS = 5
WARMUP_BARS = 0

def _label(entry: time) -> str:
    return entry.strftime("%H%M")


def _t_stat(values: pd.Series) -> float:
    """t-statistic of the mean, or NaN where it is not estimable.

    A near-zero standard deviation divides out to an enormous t, and an enormous
    t is exactly the number that survives review because it looks decisive --
    the same trap `annualized_sharpe` guards against in the backtester. The
    threshold is scaled to the magnitude of the data rather than tested against
    zero, because a constant series has a standard deviation around 1e-17 rather
    than exactly 0.
    """
    n = len(values)
    if n < 2:
        return float("nan")
    mean = float(values.mean())
    std = float(values.std(ddof=1))
    scale = max(abs(mean), float(values.abs().max()), 1e-300)
    if not np.isfinite(std) or std <= 1e-12 * scale:
        return float("nan")
    return mean / (std / np.sqrt(n))


def entry_and_exit_prices(
    minute_frames: dict[str, pd.DataFrame],
    entry: time,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per-session entry and exit price panels, indexed by session date.

    Entry is the OPEN of the one-minute bar stamped `entry` -- the first trade at
    that minute, which is what a market order sent then would touch. At 09:15
    that is exactly the session open the daily bars carry, so the control cell
    reproduces A3's entry rather than approximating it.

    Exit is the close of the session's last bar.
    """
    entries: dict[str, pd.Series] = {}
    exits: dict[str, pd.Series] = {}
    for name, frame in minute_frames.items():
        if frame.empty:
            continue
        # at_time works on the index's underlying integers. Building
        # frame.index.time instead allocates an object array of ~431k
        # datetime.time values per instrument, per entry time tested.
        at_entry = frame.at_time(entry)["open"]
        if at_entry.empty:
            continue
        entries[name] = pd.Series(at_entry.to_numpy(), index=at_entry.index.normalize())

        exits[name] = frame.groupby(frame.index.normalize())["close"].last()

    if not entries:
        return pd.DataFrame(), pd.DataFrame()
    entry_panel = pd.DataFrame(entries).sort_index()
    exit_panel = pd.DataFrame(exits).sort_index().reindex(columns=entry_panel.columns)
    return entry_panel, exit_panel


def interleave_entry_exit(entry_panel: pd.DataFrame, exit_panel: pd.DataFrame) -> pd.DataFrame:
    """Two rows per session -- entry then exit -- in the shape the engine expects.

    The rows are stamped 09:15 and 15:30 whatever the real entry time was. Those
    stamps are SLOT LABELS, not clock times: `decision_rows` and `is_open_row`
    identify the entry row by them, and re-labelling would mean forking that
    machinery for no gain. The price on the entry row is always the price at the
    entry time actually being tested.
    """
    sessions = entry_panel.index.intersection(exit_panel.index)
    if sessions.empty:
        return pd.DataFrame()
    entry_rows = entry_panel.loc[sessions].set_axis(
        sessions + pd.Timedelta(hours=SESSION_OPEN.hour, minutes=SESSION_OPEN.minute)
    )
    exit_rows = exit_panel.loc[sessions].set_axis(
        sessions + pd.Timedelta(hours=SESSION_CLOSE.hour, minutes=SESSION_CLOSE.minute)
    )
    panel = pd.concat([entry_rows, exit_rows]).sort_index()
    panel = panel.replace([np.inf, -np.inf], np.nan)
    panel = panel[panel.notna().sum(axis=1) >= MIN_NAMES]
    stamps = panel.index.normalize()
    return panel[np.asarray(stamps.map(stamps.value_counts()) == 2)]


def hold_minutes(entry: time) -> float:
    start = entry.hour * 60 + entry.minute
    end = SESSION_CLOSE.hour * 60 + SESSION_CLOSE.minute
    return float(end - start)


@dataclass
class CellResult:
    entry: time
    construction: str
    document: dict[str, Any]


def edge_attribution(minute_frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Where inside the session the gap-fade's return actually accrues.

    Forms the A3 book at 09:15 from the overnight gap, then measures the
    equal-weighted long-minus-short return over successive slices of the session.
    This is the diagnostic the backtests are testing formally: if essentially all
    of it lands in the first minutes, the effect is the opening print.
    """
    # The final mark is SESSION_CLOSE, not the 15:29 bar's stamp. The price it
    # carries is that bar's CLOSE -- the last trade of the session, struck at
    # ~15:30 -- so labelling it 15:29 would disagree with `hold_minutes`, which
    # measures every hold to 15:30. Same convention in both, or the printed
    # attribution and the reported holding periods quietly describe different
    # windows.
    marks = [time(9, 15), time(9, 20), time(9, 30), time(9, 45), time(10, 0), SESSION_CLOSE]
    prices: dict[time, pd.DataFrame] = {}
    for mark in marks[:-1]:
        panel, _ = entry_and_exit_prices(minute_frames, mark)
        prices[mark] = panel
    closes = pd.DataFrame(
        {n: f.groupby(f.index.normalize())["close"].last() for n, f in minute_frames.items()}
    ).sort_index()
    prices[SESSION_CLOSE] = closes

    open_panel = prices[time(9, 15)]
    prior_close = closes.shift(1)
    gap = (open_panel / prior_close.reindex(open_panel.index) - 1.0).dropna(how="any")

    # Long the biggest losers, short the biggest winners, equal weight per side.
    ranks = gap.rank(axis=1)
    n = gap.shape[1]
    long_side = ranks.le(2)
    short_side = ranks.ge(n - 1)

    rows = []
    for start, end in zip(marks[:-1], marks[1:]):
        a = prices[start].reindex(gap.index)
        b = prices[end].reindex(gap.index)
        segment = (b / a - 1.0)
        spread = (
            segment.where(long_side).mean(axis=1) - segment.where(short_side).mean(axis=1)
        ).dropna()
        rows.append(
            {
                "slice": f"{start.strftime('%H:%M')} -> {end.strftime('%H:%M')}",
                # hold_minutes(SESSION_CLOSE) is 0, so this is uniform across
                # every slice including the last one.
                "minutes": hold_minutes(start) - hold_minutes(end),
                "mean_bps": float(spread.mean() * 1e4) if len(spread) else float("nan"),
                "t_stat": _t_stat(spread),
                "sessions": len(spread),
            }
        )
    return pd.DataFrame(rows)


def run_cell(
    entry: time,
    construction: str,
    *,
    frames: dict[str, Any],
    panel: pd.DataFrame,
    capital: float,
    slippage_bps: float,
    n_splits: int,
) -> dict[str, Any]:
    params = ReversalParams(
        signal="overnight",
        construction=construction,
        gross_notional=capital,
        min_names=MIN_NAMES,
    )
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
        alpha_name=f"a3b_entry{_label(entry)}_{construction}",
        outcome=outcome,
        frames=frames,
        capital=capital,
        signal_series=None,
        interval_minutes=hold_minutes(entry),
        point_in_time_data=False,
        bars_per_year=BARS_PER_YEAR,
    )
    document["study"] = {
        "study": "A3b entry-timing test for the overnight gap fade",
        "grid_cells_declared": len(GRID),
        "entry_time": entry.strftime("%H:%M"),
        "hold_minutes": hold_minutes(entry),
        "construction": construction,
        "instruments": panel.shape[1],
        "sessions": int(panel.shape[0] // 2),
        "first_session": str(panel.index[0].date()),
        "last_session": str(panel.index[-1].date()),
        "gross_notional": capital,
        "slippage_bps": slippage_bps,
        "caveat": (
            "8-name minute-bar universe over 1,155 sessions; weaker than A3's 50 names "
            "over 2,720. Compare cells to the 09:15 control, never to A3's levels."
        ),
    }
    return document


def summarize(results: Iterable[CellResult]) -> str:
    header = f"{'entry':<8}{'build':<11}{'trades':>8}{'edge bps':>11}{'test SR':>10}{'train SR':>10}"
    lines = [header, "-" * len(header)]
    for result in results:
        walk_forward = result.document.get("walk_forward", {})
        edge = result.document.get("net_edge_bps")
        lines.append(
            f"{result.entry.strftime('%H:%M'):<8}{result.construction:<11}"
            f"{result.document.get('n_observations', 0):>8}"
            f"{(f'{edge:.2f}' if edge is not None else 'n/a'):>11}"
            f"{float(walk_forward.get('test_sharpe') or 0.0):>10.2f}"
            f"{float(walk_forward.get('train_sharpe') or 0.0):>10.2f}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=50_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--n-splits", type=int, default=N_SPLITS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    print(f"A3b declared grid: {len(GRID)} cells")
    for entry, construction in GRID:
        print(f"  entry {entry.strftime('%H:%M')}  {construction}")
    if args.dry_run:
        print(f"\nuniverse: {len(resolve_universe(args.lake_root, 'minutes', 'NSE_EQ'))} names with minute bars")
        return 0

    keys = resolve_universe(args.lake_root, "minutes", "NSE_EQ")
    frames = load_bars(keys, lake_root=args.lake_root, unit="minutes", interval=1)
    print(f"\nloaded {len(frames)} instruments from the minute lake")

    print("\nWhere the 09:15 book's edge accrues inside the session:")
    attribution = edge_attribution(frames)
    print(f"  {'slice':<20}{'mean bps':>10}{'t':>8}{'sessions':>10}")
    for _, row in attribution.iterrows():
        print(f"  {row['slice']:<20}{row['mean_bps']:>10.2f}{row['t_stat']:>8.2f}{int(row['sessions']):>10}")

    results: list[CellResult] = []
    for entry, construction in GRID:
        entry_panel, exit_panel = entry_and_exit_prices(frames, entry)
        panel = interleave_entry_exit(entry_panel, exit_panel)
        if panel.empty:
            print(f"\nentry {entry}: no sessions; skipped", file=sys.stderr)
            continue
        if not results:
            print(
                f"\npanel: {panel.shape[1]} instruments, {panel.shape[0] // 2} sessions "
                f"({panel.index[0].date()} -> {panel.index[-1].date()}), "
                f"per-name capacity INR {capacity_inr(frames):,.0f}"
            )
        document = run_cell(
            entry, construction,
            frames=frames, panel=panel, capital=args.capital,
            slippage_bps=args.slippage_bps, n_splits=args.n_splits,
        )
        write_evidence_document(document, out_dir=args.out_dir)
        results.append(CellResult(entry, construction, document))

    if results:
        print("\n" + summarize(results))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
