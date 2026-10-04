#!/usr/bin/env python3
"""Overnight / intraday decomposition study over the daily candle lake.

Runs a PRE-DECLARED grid and emits one candidate document for every cell,
including the cells that lose. That ordering is the point. The desk's pairs work
reported 3 of the 27 configurations it had actually tried, and re-running it
honestly moved the selection-bias benchmark from 0.171 to 0.5295 and reordered
every result -- one candidate fell from P(skill) 0.9865 to 0.2494 on nothing but
the trial count becoming true. So the grid below is fixed in source before a
single backtest runs, and `--dry-run` prints it without touching the lake.

THE GRID (2 venues x 2 segments x 3 rules = 12 cells)

  venue    cash50      the 50 NSE_EQ names in the daily lake, equal notional
           indexproxy  the four NSE indices, as a stand-in for index futures

  segment  overnight   hold from the close to the next open
           intraday    hold from the open to the same close

  rule     uncond      always long the segment
           revert      opposite sign to the segment just ended
           momo        same sign as the segment just ended

WHAT EACH VENUE COSTS, AND WHY IT DIFFERS

Carrying cash equity across the close is a DELIVERY trade under Indian STT, not
an intraday one: 22.70 bps round trip against 4.00. The cash overnight cells are
therefore charged five and a half times what the cash intraday cells pay, for
the same signal. Futures pay 6.10 bps whether or not they are held overnight,
which is the entire reason the index leg is here.

THE INDEX LEG IS A PROXY AND IS NOT TRADABLE AS PRICED

An index is not an instrument. The cells report what index futures WOULD have
earned if futures tracked the index exactly, and they do not: basis moves, the
roll costs money four times a quarter, and neither appears in this data. Treat
those cells as an upper bound that motivates building the rolled continuous
futures series, never as evidence a futures strategy works. Capacity comes back
as zero for them -- an index has no traded volume -- and that gate is left to
fail rather than papered over with the cash basket's liquidity.

Both venues are today's NIFTY 50 and today's index definitions, so
`point_in_time_data` is False for every cell and gate 7 fails throughout. That is
survivorship, it is real, and fixing it is a separate piece of work.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Any, Iterable, Sequence

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_LAKE_ROOT,
    DEFAULT_SLIPPAGE_BPS,
    build_evidence_document,
    capacity_inr,
    load_bars,
    resample_to_daily,
    run_purged_walk_forward,
    signal_half_life_bars,
    write_evidence_document,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.overnight_signal import (  # noqa: E402
    BARS_PER_YEAR,
    DAILY_CYCLE_MINUTES,
    RULES,
    SEGMENTS,
    SegmentParams,
    conditioning_series,
    interleave_open_close,
    make_segment_signal,
    segment_minutes,
)

VENUES = ("cash50", "indexproxy", "indexfut")

# Fixed before any backtest runs. Every cell emits a document; none is dropped
# after the fact.
GRID: list[tuple[str, str, str]] = [
    (venue, segment, rule)
    for venue in VENUES
    for segment in SEGMENTS
    for rule in RULES
]

# Purge one interleaved bar (the label horizon) and embargo two more, which is a
# full session either side of every train/test boundary.
HOLDING_BARS = 1
EMBARGO_BARS = 2
N_SPLITS = 5

# The rules look back exactly one bar, so no warmup prefix is needed -- and
# adding one would be worse than useless here. A warmup row can open a position
# whose entry cost lands outside the scored window while its return lands inside
# it, handing the test window a free entry at every split boundary.
WARMUP_BARS = 0


def resolve_universe(lake_root: Path, unit: str, prefix: str) -> list[str]:
    """Instrument names as the lake stores them, which is what load_bars wants.

    Directory names are already the sanitised form (`NSE_EQ|INE...` written as
    `NSE_EQ_INE...`), and re-sanitising one is a no-op, so they round-trip.

    NOTE this reads whatever the lake currently holds, so a study run through it
    is only reproducible while the lake is unchanged. Widening the daily lake
    from 50 names to 2,442 silently redefined what the cash cells of A1 and A3
    measured -- and dropped the reported capacity to a few rupees, because
    capacity is bounded by the thinnest leg. Pin a study with `--universe-file`
    when its result is meant to be comparable to a recorded one.
    """
    base = lake_root / f"intraday_{unit}_1"
    if not base.exists():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and p.name.startswith(prefix))


def load_universe_file(path: Path) -> list[str]:
    """One instrument name per line; blanks and `#` comments ignored.

    A trailing `#` comment on a line is stripped too, so a universe file can
    carry the trading symbol beside each key. That matters for readability: a
    list of bare ISIN-based keys is unreviewable by a human, and a universe
    nobody can check is how the wrong names get pinned into a study.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    return sorted({s for line in lines if (s := line.split("#", 1)[0].strip())})


def universe_fingerprint(names: Sequence[str]) -> str:
    """Stable short digest of a universe, recorded on every candidate document.

    Two results are only comparable if this matches. Without it, a study rerun
    against a grown lake produces different numbers under the same alpha_name
    and nothing in the artifact says why.
    """
    return hashlib.sha256("\n".join(sorted(names)).encode("utf-8")).hexdigest()[:12]


def priced_universe_fingerprint(panel: pd.DataFrame) -> str:
    """The names priced at least once inside the study window (MFT-208).

    Hashing every panel column instead (the old basis, still recorded as
    `panel_columns_fingerprint`) counted names that only list after the end
    date, so it moved with every new listing and missed nothing it should
    have caught: a different universe could share it.
    """
    return universe_fingerprint(list(panel.columns[panel.notna().any()]))


def instrument_class_for(venue: str, segment: str) -> InstrumentClass:
    if venue in ("indexproxy", "indexfut"):
        return InstrumentClass.EQUITY_FUTURES
    return (
        InstrumentClass.EQUITY_DELIVERY
        if segment == "overnight"
        else InstrumentClass.EQUITY_INTRADAY
    )


def load_venue(
    venue: str,
    *,
    lake_root: Path,
    start: str | None,
    end: str | None,
    universe_file: Path | None = None,
) -> dict[str, Any]:
    """Daily OHLCV frames for a venue, however that venue happens to be stored."""
    if venue == "cash50":
        keys = load_universe_file(universe_file) if universe_file else resolve_universe(lake_root, "days", "NSE_EQ")
        frames = load_bars(keys, lake_root=lake_root, unit="days", interval=1, start=start, end=end)
        return frames
    if venue == "indexfut":
        # Rolled continuous series built by research/data/research/expired_instruments.py
        # from expired contracts. Real tradable prices, with basis and roll in
        # them -- unlike indexproxy, which is the index itself and has neither.
        keys = resolve_universe(lake_root, "days", "NSE_FUT")
        return load_bars(keys, lake_root=lake_root, unit="days", interval=1, start=start, end=end)
    keys = resolve_universe(lake_root, "minutes", "NSE_INDEX")
    minute_frames = load_bars(
        keys, lake_root=lake_root, unit="minutes", interval=1, start=start, end=end
    )
    return resample_to_daily(minute_frames)


def run_cell(
    venue: str,
    segment: str,
    rule: str,
    *,
    frames: dict[str, Any],
    panel,
    capital: float,
    slippage_bps: float,
    n_splits: int,
    cells_in_run: int,
) -> dict[str, Any]:
    params = SegmentParams(segment=segment, rule=rule, gross_notional=capital)
    outcome = run_purged_walk_forward(
        panel,
        make_segment_signal(params),
        capital=capital,
        n_splits=n_splits,
        holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS,
        instrument_class=instrument_class_for(venue, segment),
        slippage_bps=slippage_bps,
        bars_per_year=BARS_PER_YEAR,
        warmup_bars=WARMUP_BARS,
    )

    document = build_evidence_document(
        alpha_name=f"{venue}_{segment}_{rule}",
        outcome=outcome,
        frames=frames,
        capital=capital,
        signal_series=None,
        interval_minutes=segment_minutes(segment),
        point_in_time_data=False,
        bars_per_year=BARS_PER_YEAR,
    )

    # Half-life is computed here rather than by build_evidence_document because
    # the conditioning series is sampled once per SESSION while the panel it came
    # from has two bars per session -- one lag is a full daily cycle, and letting
    # the helper scale it by the segment length would understate it.
    if rule != "uncond":
        lags = signal_half_life_bars(conditioning_series(panel, segment))
        if lags is not None:
            document["signal_half_life_minutes"] = float(lags * DAILY_CYCLE_MINUTES)

    document["study"] = {
        "grid_cells_declared": cells_in_run,
        "venue": venue,
        "segment": segment,
        "rule": rule,
        "instrument_class": instrument_class_for(venue, segment).value,
        "instruments": panel.shape[1],
        "universe_fingerprint": priced_universe_fingerprint(panel),
        "panel_columns_fingerprint": universe_fingerprint(list(panel.columns)),
        "sessions": int(panel.shape[0] // 2),
        "first_session": str(panel.index[0].date()),
        "last_session": str(panel.index[-1].date()),
        "slippage_bps": slippage_bps,
        "execution_assumption": "market-on-close entry for overnight, market-on-open for intraday",
    }
    if venue == "indexproxy":
        document["study"]["caveat"] = (
            "Index used as a futures proxy: no basis, no roll cost, not tradable as priced."
        )
    if venue == "indexfut":
        document["study"]["caveat"] = (
            "Rolled continuous futures from expired contracts, ~23 months only. Tests the same "
            "six hypotheses as the indexproxy cells on real tradable prices; those are kept "
            "rather than retired, so the trial count stays conservative."
        )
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
    parser.add_argument("--capital", type=float, default=1_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--n-splits", type=int, default=N_SPLITS)
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--venue", choices=VENUES, action="append", help="restrict to one venue (repeatable)")
    parser.add_argument(
        "--min-instruments",
        type=int,
        default=20,
        help="drop sessions with fewer listed names than this; a basket trades what exists, "
        "but a handful of names is not a basket (default: 20)",
    )
    parser.add_argument(
        "--universe-file",
        type=Path,
        default=None,
        help="Pin the cash universe to one name per line. Without it the study reads whatever "
             "the lake currently holds, so results are not comparable across backfills.",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the declared grid and universe, touch nothing")
    args = parser.parse_args(argv)

    venues = tuple(args.venue) if args.venue else VENUES
    cells = [cell for cell in GRID if cell[0] in venues]

    print(f"Declared grid: {len(GRID)} cells; running {len(cells)}")
    for venue, segment, rule in cells:
        print(f"  {venue:<12}{segment:<11}{rule:<8}cost={instrument_class_for(venue, segment).value}")

    if args.dry_run:
        for venue in venues:
            unit, prefix = ("days", "NSE_EQ") if venue == "cash50" else ("minutes", "NSE_INDEX")
            names = resolve_universe(args.lake_root, unit, prefix)
            print(f"\n{venue}: {len(names)} instruments from intraday_{unit}_1")
        return 0

    documents: list[dict[str, Any]] = []
    for venue in venues:
        frames = load_venue(venue, lake_root=args.lake_root, start=args.start, end=args.end,
                            universe_file=args.universe_file)
        # The index venue has four names by definition, so a 20-name floor would
        # discard it entirely.
        floor = args.min_instruments if venue == "cash50" else 1
        panel = interleave_open_close(frames, min_instruments=floor)
        if panel.empty:
            print(f"\n{venue}: no aligned sessions in the lake; skipped", file=sys.stderr)
            continue
        print(
            f"\n{venue}: {panel.shape[1]} instruments, {panel.shape[0] // 2} sessions "
            f"({panel.index[0].date()} -> {panel.index[-1].date()}), "
            f"capacity INR {capacity_inr(frames):,.0f}"
        )
        for cell_venue, segment, rule in cells:
            if cell_venue != venue:
                continue
            document = run_cell(
                venue,
                segment,
                rule,
                frames=frames,
                panel=panel,
                capital=args.capital,
                slippage_bps=args.slippage_bps,
                n_splits=args.n_splits,
                cells_in_run=len(cells),
            )
            path = write_evidence_document(document, out_dir=args.out_dir)
            documents.append(document)
            print(f"  wrote {path}")

    if documents:
        print("\n" + summarize(documents))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
