#!/usr/bin/env python3
"""Point-in-time liquid universe selection over the daily candle lake.

The lake now holds 2,442 NSE equities, and most of them are untradable at any
size the desk cares about -- the long tail runs at a median of a few lakh a day
against a large cap's several thousand crore. A research universe has to be
carved out of that, and HOW it is carved decides whether the research means
anything.

TWO WAYS TO GET THIS WRONG, AND WHAT THIS MODULE DOES INSTEAD

* RANKING ON TODAY'S LIQUIDITY. Picking "the 500 most liquid names" once, from
  the end of the sample, and then backtesting them over eleven years is
  survivorship laundering: it selects the names that went on to become liquid.
  Every metric here is TRAILING and re-evaluated at each rebalance, so the
  universe at any date is one the desk could actually have chosen on that date.

* RANKING ON AVERAGE NOTIONAL ALONE. A microcap that printed three times in six
  months, each time in size, has a flattering median and cannot be traded. The
  `min_traded_fraction` filter requires a name to have actually printed on most
  sessions in the lookback, which is also precisely the property whose absence
  drove the daily lake's day_coverage to 0.9674 -- those names do not trade
  every day, and they do not belong in a cross-section.

WHY THERE IS A BUFFER

On this desk universe churn is not free. A name entering or leaving is a round
trip at 4.00 bps intraday or 22.70 delivery, paid on the whole position, for a
reason that has nothing to do with alpha. So membership uses the standard index
hysteresis rule: a name ENTERS at rank <= target, but an incumbent only LEAVES
once it falls past target * (1 + buffer). Membership size floats slightly around
the target as a result, which is the intended behaviour of such a rule rather
than a defect -- weights are normalised cross-sectionally anyway.

The `--report` output quantifies what the buffer buys, in names turned over per
rebalance, so the cost of a wider or narrower band is visible rather than
assumed.

NO-LOOKAHEAD GUARANTEE

Every trailing metric is computed with `.shift(1)` after the rolling window, so
the universe applied from date t is derived from data through t-1 only. Today's
traded notional is not knowable until today's close, and a universe that used it
would be selecting on information it could not have had. This is the single
property most worth protecting here, and it is pinned by a test.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

IST = ZoneInfo("Asia/Kolkata")
DEFAULT_LAKE_ROOT = Path("research/data/lake/normalized/market_data")

# A date on which almost nothing printed is a data artifact, not a session. The
# real sessions all carry the liquid names; a date reachable only by a handful of
# microcaps would add a spurious row to every rolling window.
MIN_NAMES_PER_DATE = 20


@dataclass(frozen=True)
class UniverseParams:
    lookback_sessions: int = 126        # ~six months of trailing history
    min_traded_fraction: float = 0.80   # must have printed on most sessions
    target_size: int = 500
    buffer_fraction: float = 0.20       # incumbent leaves only past target*(1+buffer)
    min_median_notional: float = 0.0    # optional hard floor, INR per day

    def __post_init__(self) -> None:
        if self.lookback_sessions < 2:
            raise ValueError("lookback_sessions must be at least 2")
        if not 0.0 <= self.min_traded_fraction <= 1.0:
            raise ValueError("min_traded_fraction must be in [0, 1]")
        if self.target_size < 1:
            raise ValueError("target_size must be at least 1")
        if self.buffer_fraction < 0.0:
            raise ValueError("buffer_fraction must be non-negative")


# ---------------------------------------------------------------------------
# Panel construction
# ---------------------------------------------------------------------------


def build_notional_panel(
    lake_root: Path = DEFAULT_LAKE_ROOT,
    *,
    unit: str = "days",
    interval: int = 1,
    prefix: str = "NSE_EQ",
    min_names_per_date: int = MIN_NAMES_PER_DATE,
) -> pd.DataFrame:
    """Traded notional (close x volume) per instrument per session.

    Streams the JSONL directly rather than going through `load_bars`, which
    builds a full OHLCV frame per instrument -- 4.3M rows across 2,442 names is
    an order of magnitude more work than this needs.

    A missing cell means the name did not print that session. That is left as
    NaN and never filled: the distinction between "did not trade" and "traded at
    zero" is exactly what the traded-fraction filter reads.

    NOTIONAL IS ACCUMULATED PER SESSION, NOT ASSIGNED (fixed 2026-09-07). The
    key is `ts[:10]`, the calendar date, so on a MINUTE panel all ~375 bars of a
    session land in one slot. Assigning meant the last bar read won and the panel
    held one arbitrary minute's notional in place of the day's -- roughly 1/375th
    of the truth, varying by file order. It is invisible on daily data, where one
    bar per date makes assignment and summation identical, which is why it
    survived: pointed at `unit="minutes"` this returned a plausible and entirely
    wrong liquidity ranking, with nothing to indicate it.
    """
    base = lake_root / f"intraday_{unit}_{interval}"
    if not base.exists():
        return pd.DataFrame()

    columns: dict[str, dict[str, float]] = {}
    for directory in sorted(base.iterdir()):
        if not directory.is_dir() or not directory.name.startswith(prefix):
            continue
        series: dict[str, float] = {}
        for path in directory.rglob("*.jsonl"):
            with path.open(encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                        key = row["ts"][:10]
                        series[key] = series.get(key, 0.0) + float(row["close"]) * float(row["volume"])
                    except Exception:
                        continue
        # Parquet is READ, not skipped. `write_parquet_or_jsonl` picks the format
        # from whether the WRITING interpreter had an engine, so the lake is a mix
        # -- 15,468 parquet files against 14,061 jsonl on the minute lake at the
        # time of writing. Globbing jsonl only made 505 instruments silently
        # absent from the panel while their data sat on disk, which is the same
        # failure `load_bars` raises on. If the engine is missing this still
        # raises rather than returning a short column.
        for path in directory.rglob("*.parquet"):
            try:
                frame = pd.read_parquet(path, columns=["ts", "close", "volume"])
            except Exception as error:
                raise RuntimeError(
                    f"cannot read {path} for {directory.name}: {error}. The lake "
                    "mixes .jsonl and .parquet; install a parquet engine or this "
                    "instrument is silently absent from the liquidity ranking."
                ) from error
            for ts, close, volume in zip(frame["ts"], frame["close"], frame["volume"]):
                try:
                    key = str(ts)[:10]
                    series[key] = series.get(key, 0.0) + float(close) * float(volume)
                except Exception:
                    continue
        if series:
            columns[directory.name] = series

    if not columns:
        return pd.DataFrame()

    panel = pd.DataFrame(columns)
    panel.index = pd.to_datetime(panel.index)
    panel = panel.sort_index()
    return panel[panel.notna().sum(axis=1) >= min_names_per_date]


def save_panel(panel: pd.DataFrame, path: Path) -> Path:
    """Cache to compressed npz -- no parquet engine is installed, and a CSV of
    6.6M float cells is an order of magnitude larger on disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        path,
        values=panel.to_numpy(dtype=float),
        index=panel.index.strftime("%Y-%m-%d").to_numpy().astype("U10"),
        columns=np.asarray(panel.columns, dtype="U40"),
    )
    return path


def load_panel(path: Path) -> pd.DataFrame:
    with np.load(path, allow_pickle=False) as data:
        return pd.DataFrame(
            data["values"],
            index=pd.to_datetime([str(d) for d in data["index"]]),
            columns=[str(c) for c in data["columns"]],
        )


# ---------------------------------------------------------------------------
# Trailing metrics
# ---------------------------------------------------------------------------


def trailing_metrics(
    notional: pd.DataFrame,
    lookback_sessions: int,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Median traded notional and traded-day fraction over the trailing window.

    Both are shifted one session. The window for date t therefore ends at t-1,
    because today's traded notional is not known until today's close and a
    universe selected on it would be using information it could not have had.

    The median skips non-trading days rather than treating them as zero, so it
    describes the size of a typical print; `traded_fraction` carries how often
    those prints happened. Ranking on the median alone would rate a name that
    printed three times in size above one that trades every session.
    """
    present = notional.notna()
    median = notional.rolling(lookback_sessions, min_periods=1).median().shift(1)
    traded = present.rolling(lookback_sessions, min_periods=1).sum().shift(1)
    return median, traded / float(lookback_sessions)


def rebalance_dates(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last available session of each calendar month."""
    if len(index) == 0:
        return pd.DatetimeIndex([])
    frame = pd.Series(index, index=index)
    return pd.DatetimeIndex(frame.groupby(index.to_period("M")).last().to_numpy())


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------


def select_universe(
    notional: pd.DataFrame,
    params: UniverseParams = UniverseParams(),
) -> pd.DataFrame:
    """Boolean membership mask, one row per session, one column per instrument.

    Membership is decided at each month's last session and held until the next,
    which is what a monthly-rebalanced book actually does. Rows before the first
    rebalance are all False rather than dropped, so the mask always aligns to the
    full price panel.
    """
    empty = pd.DataFrame(False, index=notional.index, columns=notional.columns)
    if notional.empty:
        return empty

    median, traded_fraction = trailing_metrics(notional, params.lookback_sessions)
    exit_rank = params.target_size * (1.0 + params.buffer_fraction)

    mask = empty.copy()
    incumbents: set[str] = set()
    for date in rebalance_dates(notional.index):
        scores = median.loc[date]
        eligible = (
            scores.notna()
            & (traded_fraction.loc[date] >= params.min_traded_fraction)
            & (scores >= params.min_median_notional)
        )
        # method="first" so ties resolve deterministically rather than by float
        # noise; a reshuffled universe between runs is untraceable.
        ranks = scores.where(eligible).rank(ascending=False, method="first")

        entering = set(ranks.index[ranks <= params.target_size])
        staying = {
            name for name in incumbents
            if pd.notna(ranks.get(name, np.nan)) and ranks[name] <= exit_rank
        }
        incumbents = entering | staying
        if incumbents:
            mask.loc[date, sorted(incumbents)] = True

    # Hold each month's membership until the next rebalance.
    applied = mask.loc[rebalance_dates(notional.index)]
    return applied.reindex(notional.index).ffill().fillna(False).astype(bool)


def expand_to_panel(mask: pd.DataFrame, panel_index: pd.DatetimeIndex) -> pd.DataFrame:
    """Project a per-session mask onto an interleaved open/close panel index.

    The interleaved panels carry two rows per session, so membership decided
    once per session has to be broadcast to both.
    """
    sessions = pd.DatetimeIndex(panel_index).normalize().tz_localize(None)
    aligned = mask.reindex(sessions).fillna(False).astype(bool)
    aligned.index = panel_index
    return aligned


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def membership_report(mask: pd.DataFrame, notional: pd.DataFrame) -> dict[str, Any]:
    """Size and churn of the selected universe, rebalance by rebalance."""
    dates = [d for d in rebalance_dates(mask.index) if bool(mask.loc[d].any())]
    if not dates:
        return {"rebalances": 0}

    sizes, entries, exits = [], [], []
    previous: set[str] = set()
    for date in dates:
        members = set(mask.columns[mask.loc[date].to_numpy()])
        sizes.append(len(members))
        if previous:
            entries.append(len(members - previous))
            exits.append(len(previous - members))
        previous = members

    ever = mask.any(axis=0)
    return {
        "rebalances": len(dates),
        "first_rebalance": str(dates[0].date()),
        "last_rebalance": str(dates[-1].date()),
        "size_min": int(min(sizes)),
        "size_median": int(np.median(sizes)),
        "size_max": int(max(sizes)),
        "entries_per_rebalance_mean": round(float(np.mean(entries)), 2) if entries else 0.0,
        "exits_per_rebalance_mean": round(float(np.mean(exits)), 2) if exits else 0.0,
        "turnover_fraction_mean": (
            round(float(np.mean(entries)) / float(np.median(sizes)), 4) if entries else 0.0
        ),
        "distinct_names_ever_member": int(ever.sum()),
        "instruments_available": int(notional.shape[1]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--target-size", type=int, default=500)
    parser.add_argument("--lookback-sessions", type=int, default=126)
    parser.add_argument("--min-traded-fraction", type=float, default=0.80)
    parser.add_argument("--buffer-fraction", type=float, default=0.20)
    parser.add_argument("--min-median-notional", type=float, default=0.0)
    parser.add_argument("--panel-cache", type=Path, default=Path("research/data/universe/notional_panel.npz"))
    parser.add_argument("--rebuild-panel", action="store_true", help="Ignore the cache and re-stream the lake.")
    parser.add_argument("--out", type=Path, default=Path("research/data/universe/liquid_universe_latest.json"))
    parser.add_argument("--no-write", action="store_true")
    args = parser.parse_args(argv)

    if args.panel_cache.exists() and not args.rebuild_panel:
        notional = load_panel(args.panel_cache)
        print(f"loaded cached notional panel: {notional.shape[0]} sessions x {notional.shape[1]} instruments")
    else:
        notional = build_notional_panel(args.lake_root)
        if notional.empty:
            print("no daily lake found; nothing to select", file=sys.stderr)
            return 1
        print(f"built notional panel: {notional.shape[0]} sessions x {notional.shape[1]} instruments")
        if not args.no_write:
            print(f"cached to {save_panel(notional, args.panel_cache)}")

    params = UniverseParams(
        lookback_sessions=args.lookback_sessions,
        min_traded_fraction=args.min_traded_fraction,
        target_size=args.target_size,
        buffer_fraction=args.buffer_fraction,
        min_median_notional=args.min_median_notional,
    )
    mask = select_universe(notional, params)
    report = membership_report(mask, notional)

    print(f"\nuniverse: target {params.target_size}, buffer {params.buffer_fraction:.0%}, "
          f"lookback {params.lookback_sessions} sessions, min traded {params.min_traded_fraction:.0%}")
    for key, value in report.items():
        print(f"  {key}: {value}")

    if not args.no_write:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "generated_at": datetime.now(IST).isoformat(),
            "params": asdict(params),
            "report": report,
            "membership_by_rebalance": {
                str(date.date()): sorted(mask.columns[mask.loc[date].to_numpy()])
                for date in rebalance_dates(mask.index)
                if bool(mask.loc[date].any())
            },
        }
        args.out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
