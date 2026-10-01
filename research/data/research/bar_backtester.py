"""Vectorized bar-level research backtester over the historical candle lake.

Nothing in this repo could read the 5.16M-bar lake before this module. The C++
backtest_runner consumes tick/L2 replay files, and the Python backtest_runner
computed metrics from `sample_trades` handed to it inside the proposal. Neither
touches candles, so the lake was a dead end and the research gates had nothing
to judge.

This is deliberately NOT the same-path C++ engine, and should not be bridged into
it by synthesizing L2 books from OHLC -- that invents microstructure the data does
not contain. The intended split is the standard one:

  stage 1 (here)  fast vectorized screening over bars, with purged walk-forward
                  CV, producing the evidence alpha_candidate_ranker.py demands
  stage 2 (C++)   survivors re-run through the same-path engine for execution
                  and risk realism before paper trading

Costs come from research/data/research/india_costs.py, which mirrors the C++ header and is
cross-checked against it in tests, so a research edge is priced exactly as the
live engine would charge it.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping, Sequence
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from data.research.india_costs import InstrumentClass, one_side


IST = ZoneInfo("Asia/Kolkata")

DEFAULT_LAKE_ROOT = Path("research/data/lake/normalized/market_data")
TRADING_MINUTES_PER_DAY = 375
TRADING_DAYS_PER_YEAR = 252

# Applied to every rupee of turnover on top of statutory costs. Candles carry no
# bid/ask, so the spread cannot be measured from this data -- this stands in for
# half-spread plus impact and matches config.yaml's backtest_slippage_bps.
DEFAULT_SLIPPAGE_BPS = 2.0

# Fraction of an instrument's median daily traded notional the desk assumes it can
# take without moving the price. Capacity is reported, never used to size.
DEFAULT_PARTICIPATION_CAP = 0.01


# ---------------------------------------------------------------------------
# Lake loading
# ---------------------------------------------------------------------------


def _safe_key(instrument_key: str) -> str:
    return instrument_key.replace("|", "_").replace(" ", "_")


def _parse_lake_ts(ts: pd.Series) -> pd.Series:
    """UTC timestamps from the lake's ISO strings, identical to the ISO8601 parse.

    The generic ISO8601 parser costs ~0.9 s per 433k-bar instrument and was the
    largest single cost of a load. Every lake stamp is `YYYY-MM-DDTHH:MM:SS+05:30`,
    so when -- and only when -- every value has exactly that shape, the fixed
    offset is applied arithmetically (~15x faster). Anything else falls back.
    """
    if ts.dtype != object and not pd.api.types.is_string_dtype(ts):
        return pd.to_datetime(ts, format="ISO8601", utc=True)
    text = ts.astype(str)
    if len(text) and (text.str.len() == 25).all() and text.str.endswith("+05:30").all() \
            and (text.str.slice(10, 11) == "T").all():
        naive = pd.to_datetime(text.str.slice(0, 19), format="%Y-%m-%dT%H:%M:%S")
        return (naive - pd.Timedelta(hours=5, minutes=30)).dt.tz_localize("UTC")
    return pd.to_datetime(ts, format="ISO8601", utc=True)


def load_bars(
    instruments: Sequence[str],
    *,
    lake_root: Path = DEFAULT_LAKE_ROOT,
    unit: str = "minutes",
    interval: int = 1,
    start: str | None = None,
    end: str | None = None,
) -> dict[str, pd.DataFrame]:
    """Loads per-instrument OHLCV frames indexed by IST timestamp, sorted ascending.

    The backfill writes newest-first within a month file, and one instrument may
    span many files, so ordering is never assumed.
    """
    frames: dict[str, pd.DataFrame] = {}
    for instrument in instruments:
        base = lake_root / f"intraday_{unit}_{interval}" / _safe_key(instrument)
        # Parquet files stay frames rather than being exploded into row dicts:
        # measured, parquet decode is ~3% of load time and the dict round trip
        # was most of the rest. File order is kept, so the output is identical.
        parts: list[pd.DataFrame] = []
        for path in sorted(base.rglob("*")) if base.exists() else []:
            if path.suffix == ".jsonl":
                rows: list[dict[str, Any]] = []
                with path.open(encoding="utf-8") as handle:
                    for line in handle:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rows.append(json.loads(line))
                        except Exception:
                            continue
                if rows:
                    parts.append(pd.DataFrame.from_records(rows))
            elif path.suffix == ".parquet":
                # Deliberately NOT swallowed. The lake is written as .jsonl or
                # .parquet depending on whether the writing interpreter had
                # pyarrow installed, and this repo has environments both ways --
                # so a parquet file read by an interpreter without an engine
                # raises ImportError. Continuing past it returns an EMPTY frame
                # for an instrument whose data is sitting on disk, which is the
                # worst possible failure: a study then runs on a silently missing
                # leg and reports a number rather than an error.
                try:
                    parts.append(pd.read_parquet(path))
                except Exception as error:
                    raise RuntimeError(
                        f"cannot read {path} for {instrument}: {error}. "
                        "The lake mixes .jsonl and .parquet; install a parquet "
                        "engine or rewrite that instrument as .jsonl."
                    ) from error
        parts = [part for part in parts if not part.empty]
        if not parts:
            frames[instrument] = pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
            continue

        frame = pd.concat(parts, ignore_index=True)
        frame["ts"] = _parse_lake_ts(frame["ts"]).dt.tz_convert(IST)
        frame = (
            frame.set_index("ts")[["open", "high", "low", "close", "volume"]]
            .astype(float)
            .sort_index()
        )
        if unit == "days":
            # The daily backfill chunks by decade and the chunks disagree about
            # how to stamp a daily candle -- the older one uses the session open
            # (09:15), the newer midnight -- and different instruments switch at
            # different dates. Left alone, a panel joined across instruments
            # carries a row per (date, convention) instead of per session: 6,261
            # rows for 2,725 real sessions across the equity lake, with each row
            # holding only the names that happen to share that stamp. A daily bar
            # is one session by definition, so it is normalised here, once, for
            # every consumer rather than in each of them.
            frame.index = frame.index.normalize()
        frame = frame[~frame.index.duplicated(keep="first")]
        if start:
            frame = frame[frame.index >= pd.Timestamp(start, tz=IST)]
        if end:
            frame = frame[frame.index <= pd.Timestamp(end, tz=IST).replace(hour=23, minute=59)]
        frames[instrument] = frame
    return frames


def resample_to_daily(
    frames: dict[str, pd.DataFrame],
    *,
    min_bars_per_day: int = 200,
) -> dict[str, pd.DataFrame]:
    """Aggregates intraday bars into daily OHLCV, one row per session.

    `min_bars_per_day` drops short sessions. Diwali Muhurat yields ~60 one-minute
    bars against a normal 375, and rolling it up produces a "day" whose range and
    volume are a seventh of a real one -- which then distorts any rolling
    volatility, z-score, or ADV computed over it. The historical data quality gate
    reports those dates; this is the corresponding filter on the research side.
    """
    daily: dict[str, pd.DataFrame] = {}
    for name, frame in frames.items():
        if frame.empty:
            daily[name] = frame
            continue
        grouped = frame.groupby(frame.index.date)
        aggregated = grouped.agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
            bars=("close", "size"),
        )
        aggregated = aggregated[aggregated["bars"] >= min_bars_per_day].drop(columns=["bars"])
        aggregated.index = pd.to_datetime(aggregated.index).tz_localize(IST)
        daily[name] = aggregated.sort_index()
    return daily


def resample_intraday(
    frames: dict[str, pd.DataFrame],
    *,
    minutes: int,
) -> dict[str, pd.DataFrame]:
    """Aggregates intraday bars to a coarser intraday interval, within sessions.

    Grouped by `(session date, floored bucket)` rather than `resample(...)` on the
    raw index, and the pairing is the point: a plain resample bins on absolute
    time, so a bucket can span the overnight gap and produce one "bar" whose open
    is 15:29 and whose close is the next morning. That is the daily version's
    entire failure mode transplanted into intraday, and it manufactures a return
    that no position could have held.

    A bucket with no prints is dropped rather than forward-filled -- the panel is
    a record of what traded, and a fabricated bar is worse than a missing one.

    LABEL SEMANTICS, STATED EXPLICITLY BECAUSE A13 GOT THIS WRONG ONCE: a bucket
    is labelled by its FLOOR (start) time, standard left-labelled candle
    convention -- but its `close` is the LAST print inside that bucket, up to
    `minutes - 1` minutes AFTER the label. The bucket labelled "15:15" at
    `minutes=15` covers 15:15-15:29 and its close IS the 15:29 print, not a price
    "at 15:15". A caller wanting a price genuinely before some cutoff must pick
    the PRECEDING bucket, not the one whose label reads earliest before it.

    Sizing note: at the desk's cost floor cash equity supports roughly four round
    trips a session, so 15-minute bars (25 buckets) already offer far more
    decision points than the economics can use. Resampling is therefore not a
    compromise for memory; it is the resolution the strategy can actually trade,
    and it happens to make a 875-name panel fit in RAM as a side effect.
    """
    if minutes <= 0:
        raise ValueError("minutes must be positive")

    out: dict[str, pd.DataFrame] = {}
    for name, frame in frames.items():
        if frame.empty:
            out[name] = frame
            continue
        index = pd.DatetimeIndex(frame.index)
        bucket = index.floor(f"{minutes}min")
        aggregated = frame.groupby([index.normalize(), bucket]).agg(
            open=("open", "first"),
            high=("high", "max"),
            low=("low", "min"),
            close=("close", "last"),
            volume=("volume", "sum"),
        )
        # The session date was only a guard against cross-session buckets; the
        # bucket timestamp alone identifies the bar.
        aggregated.index = pd.DatetimeIndex([b for _, b in aggregated.index])
        out[name] = aggregated.sort_index()
    return out


# ---------------------------------------------------------------------------
# Panel loading: parallel decode and an on-disk cache.
#
# MEASURED, not assumed: on this lake a cold 150-name load takes 5:22 while the
# signal and the five-split walk-forward over the same panel take 0:13. So ~96%
# of a wide intraday study's wall time is parquet decode and resampling, and ~4%
# is arithmetic. That ratio is what decides where speed can come from -- it rules
# out a GPU (the panel is 202 MB and a few GFLOP; the transfer would cost more
# than the compute saves) and it points at the two things below, which attack the
# 96%.
#
# BOTH MUST BE OUTPUT-IDENTICAL TO THE SERIAL PATH. A13 is a pre-declared study;
# if a faster loader returned even a slightly different panel it would be a
# DIFFERENT STUDY than the one declared, which is the failure this repo documents
# most often. `test_parallel_loading_is_bit_identical_to_serial` pins it.
# ---------------------------------------------------------------------------


def _load_one_panel_column(args: tuple) -> tuple[str, pd.Series, pd.Series] | None:
    """One instrument's contribution: (name, closes, daily_notional).

    Module-level and taking a plain tuple because a ProcessPoolExecutor must
    pickle it. Returns None for the same cases the serial loop skips, so the two
    paths agree on which instruments are absent as well as on their values.
    """
    instrument, lake_root, unit, interval, start, end, min_bars, minutes = args
    frame = load_bars([instrument], lake_root=Path(lake_root), unit=unit,
                      interval=interval, start=start, end=end)[instrument]
    if frame.empty or len(frame) < min_bars:
        return None
    stamps = pd.DatetimeIndex(frame.index)
    notional = (frame["close"] * frame["volume"]).groupby(stamps.normalize()).sum()
    if minutes and unit == "minutes" and minutes > interval:
        frame = resample_intraday({instrument: frame}, minutes=minutes)[instrument]
    return instrument, frame["close"], notional


def panel_cache_key(instruments: Sequence[str], *, lake_root: Path, unit: str,
                    interval: int, minutes: int, start, end, min_bars: int) -> str:
    """Fingerprint of everything the panel depends on, INCLUDING the bytes on disk.

    Keyed on each contributing file's (path, size, mtime_ns) rather than on the
    instrument list alone. A cache that did not notice the lake changing is the
    "silently redefined" hazard this repo keeps hitting -- a backfill adding bars
    would leave every study reading a stale panel with nothing saying so.
    """
    import hashlib

    digest = hashlib.sha256()
    digest.update(repr((unit, interval, minutes, start, end, min_bars)).encode())
    root = Path(lake_root)
    for instrument in instruments:
        digest.update(instrument.encode())
        directory = root / f"intraday_{unit}_{interval}" / instrument
        if not directory.is_dir():
            directory = root / instrument
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                stat = path.stat()
                digest.update(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    return digest.hexdigest()[:24]


def load_resampled_panels(
    instruments: Sequence[str],
    *,
    minutes: int,
    lake_root: Path = DEFAULT_LAKE_ROOT,
    unit: str = "minutes",
    interval: int = 1,
    start: str | None = None,
    end: str | None = None,
    min_bars: int = 0,
    workers: int = 1,
    cache_dir: Path | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Wide `(closes, daily_notional)` panels, built one instrument at a time.

    THIS IS THE FUNCTION THAT MAKES A WIDE INTRADAY STUDY POSSIBLE AT ALL, and
    the reason is memory rather than convenience. `load_bars` returns every
    instrument's full OHLCV frame in one dict: measured on this lake, one name is
    432,905 one-minute rows and 20.8 MB, so 875 names is **~18.2 GB** against a
    machine with ~8.8 GB free and no useful swap. It does not complete.

    Here each instrument is loaded, resampled, reduced to the two columns a
    cross-sectional study actually consumes, and dropped before the next is read.
    Peak memory is therefore one instrument's frame plus the accumulating panel,
    not the whole lake -- roughly 750 MB against 203 MB of 15-minute panel.

    Two panels rather than one, because they need different resolutions and
    mixing them is how capacity got mismeasured before:

      * `closes` at the requested interval, which is what returns are computed on.
      * `daily_notional` (close x volume, summed per SESSION) at DAILY resolution,
        which is what `per_leg_capacity_inr` needs. Aggregating notional at the
        bar level would answer a different question -- capacity is about a day's
        traded value, not a bucket's.

    The join is OUTER, deliberately. `align_closes` inner-joins, which is right
    for a pair and ruinous for a wide panel: one thin name missing 11:03 deletes
    11:03 for all 875. A name that had not listed yet, or did not print, stays
    NaN and is never filled -- `align_closes_outer` documents the same contract,
    and `run_backtest` now honours it via `pct_change(fill_method=None)`.
    """
    cache_path = None
    if cache_dir is not None:
        key = panel_cache_key(instruments, lake_root=lake_root, unit=unit,
                              interval=interval, minutes=minutes, start=start,
                              end=end, min_bars=min_bars)
        cache_path = Path(cache_dir) / f"panel_{key}.pkl"
        if cache_path.exists():
            import pickle
            closes_cached, notional_cached = pickle.loads(cache_path.read_bytes())
            return closes_cached, notional_cached

    closes: dict[str, pd.Series] = {}
    notional: dict[str, pd.Series] = {}

    if workers and workers > 1:
        # Results come back out of order, so they are collected and then inserted
        # in the ORIGINAL instrument order. Column order is part of the panel's
        # identity -- `pd.DataFrame(dict)` takes insertion order -- and a panel
        # whose columns are permuted is a different object to every downstream
        # `.iloc`, even though it holds the same data.
        from concurrent.futures import ProcessPoolExecutor

        payload = [(name, str(lake_root), unit, interval, start, end, min_bars, minutes)
                   for name in instruments]
        collected: dict[str, tuple[pd.Series, pd.Series]] = {}
        with ProcessPoolExecutor(max_workers=int(workers)) as pool:
            for result in pool.map(_load_one_panel_column, payload, chunksize=1):
                if result is not None:
                    collected[result[0]] = (result[1], result[2])
        for instrument in instruments:
            if instrument in collected:
                closes[instrument], notional[instrument] = collected[instrument]
    else:
        for instrument in instruments:
            result = _load_one_panel_column(
                (instrument, str(lake_root), unit, interval, start, end, min_bars, minutes))
            if result is None:
                continue
            closes[instrument], notional[instrument] = result[1], result[2]

    if not closes:
        return pd.DataFrame(), pd.DataFrame()
    panels = (pd.DataFrame(closes).sort_index(),
              pd.DataFrame(notional).sort_index())
    if cache_path is not None:
        import pickle
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_bytes(pickle.dumps(panels))
    return panels


def align_closes(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Inner-joins instruments on timestamp. Inner is deliberate: a pair trade can
    only act on bars where every leg actually traded, and forward-filling a missing
    leg would invent prices the strategy could not have transacted at."""
    closes = pd.DataFrame({name: frame["close"] for name, frame in frames.items() if not frame.empty})
    return closes.dropna(how="any").sort_index()


# ---------------------------------------------------------------------------
# Purged walk-forward cross-validation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Split:
    train_start: int
    train_end: int  # exclusive
    test_start: int
    test_end: int   # exclusive

    @property
    def train_size(self) -> int:
        return max(0, self.train_end - self.train_start)

    @property
    def test_size(self) -> int:
        return max(0, self.test_end - self.test_start)


def purged_walk_forward_splits(
    n_samples: int,
    *,
    n_splits: int = 5,
    holding_bars: int = 1,
    embargo_bars: int = 1,
    min_train_bars: int = 1,
    align_to: Sequence[int] | None = None,
) -> list[Split]:
    """Sequential walk-forward splits with a purge-plus-embargo gap.

    Two distinct leaks are being closed, and both are required by the ranker's
    purged_walk_forward gate:

    * PURGE. A training observation at time t carries a label realised over the
      next `holding_bars`. If t + holding_bars reaches into the test window, that
      training row already contains test-period information. Training therefore
      stops `holding_bars` before the test window opens.

    * EMBARGO. Even with labels purged, bars adjacent to the boundary share
      serial correlation with the test window's features. `embargo_bars` widens
      the gap beyond the label overlap.

    Train is always strictly before test, so no split ever learns from the future.
    Splits whose training window would be shorter than `min_train_bars` are
    dropped rather than silently returned undersized.

    `align_to` (bar positions, e.g. a book's rebalance dates) moves every test
    start forward to the first such bar at or after it (MFT-202). A rebalance book
    whose test window opens mid-period scores a stub period, and with too short a
    warmup scores it flat while its benchmark is charged; aligned, each test
    window opens on a decision date. The last edge (the sample end) never moves.
    """
    if n_samples <= 0 or n_splits <= 0:
        return []
    gap = max(0, holding_bars) + max(0, embargo_bars)
    # Reserve the first half of the sample so the earliest split has real training data.
    first_test = max(min_train_bars + gap, n_samples // 2)
    if first_test >= n_samples:
        return []

    edges = np.linspace(first_test, n_samples, n_splits + 1, dtype=int)
    if align_to is not None:
        anchors = np.sort(np.asarray([a for a in align_to if 0 <= a < n_samples], dtype=int))
        for i in range(n_splits):
            k = int(np.searchsorted(anchors, edges[i], side="left"))
            edges[i] = anchors[k] if k < len(anchors) else n_samples
    splits: list[Split] = []
    for i in range(n_splits):
        test_start, test_end = int(edges[i]), int(edges[i + 1])
        if test_end - test_start <= 0:
            continue
        train_end = test_start - gap
        if train_end - 0 < min_train_bars:
            continue
        splits.append(Split(train_start=0, train_end=train_end, test_start=test_start, test_end=test_end))
    return splits


# ---------------------------------------------------------------------------
# Vectorized PnL
# ---------------------------------------------------------------------------


@dataclass
class Trade:
    entry_index: int
    exit_index: int
    entry_notional: float
    net_pnl: float

    @property
    def bps(self) -> float:
        return self.net_pnl / self.entry_notional * 10000.0 if self.entry_notional > 0 else 0.0


@dataclass
class BacktestResult:
    net_pnl: pd.Series
    gross_pnl: pd.Series
    costs: pd.Series
    turnover: pd.Series
    trades: list[Trade] = field(default_factory=list)
    # Net PnL attributed to the instrument that earned or paid it. Needed to
    # measure a round trip per name; `net_pnl` is this summed across columns.
    per_instrument_net_pnl: pd.DataFrame | None = None

    @property
    def total_pnl(self) -> float:
        return float(self.net_pnl.sum())


# Either one class for the whole book, or one per column. A mixed book is not a
# corner case: hedging cash equity with an index future is the standard way to
# strip beta without stock borrow, and the two legs are charged at 22.70 and 6.10
# bps respectively. Pricing both at whichever rate happened to be passed would
# misstate the cost of exactly the construction the hedge exists to make cheap.
CostSpec = InstrumentClass | Mapping[str, InstrumentClass]


def resolve_instrument_classes(
    columns: Sequence[str],
    spec: InstrumentClass | Mapping[str, InstrumentClass],
) -> list[InstrumentClass]:
    """Per-column cost class, from either a single class or an explicit mapping.

    A mapping must name EVERY column. Falling back to a default for an unlisted
    one would silently charge a futures hedge at cash-delivery rates, or the
    reverse, and the resulting number would look entirely plausible -- so the
    omission is raised rather than guessed at.
    """
    if isinstance(spec, InstrumentClass):
        return [spec] * len(columns)
    missing = [column for column in columns if column not in spec]
    if missing:
        raise ValueError(
            f"instrument_class mapping is missing {len(missing)} column(s): {missing[:5]}"
        )
    return [spec[column] for column in columns]


def _cost_of_turnover(
    delta_notional: np.ndarray,
    instrument_classes: Sequence[InstrumentClass],
    slippage_bps: float,
) -> np.ndarray:
    """Statutory cost plus slippage for each rebalance, PER BAR PER INSTRUMENT.

    Vectorising the rupee amounts directly would misprice brokerage, which is
    min(flat, pct) per order rather than a rate, so each non-zero rebalance is
    priced individually. Bars with no turnover -- the vast majority -- are skipped.

    Returns a matrix rather than a per-bar total so cost can be attributed to the
    instrument that incurred it. Summing across instruments reproduces the
    per-bar figure exactly, so nothing about existing results changes; the
    attribution is what lets a round trip be measured per name rather than only
    at book level.

    `instrument_classes` is per column, so a book may mix legs -- cash long
    against a futures hedge -- and each leg is charged at its own statutory rate.
    """
    costs = np.zeros(delta_notional.shape, dtype=float)
    for bar_index, row in enumerate(delta_notional):
        nonzero = np.flatnonzero(row)
        if nonzero.size == 0:
            continue
        for column in nonzero:
            delta = float(row[column])
            notional = abs(delta)
            cost = one_side(
                notional, sell_side=delta < 0.0, instrument_class=instrument_classes[column]
            ).total
            costs[bar_index, column] = cost + notional * slippage_bps / 10000.0
    return costs


def run_backtest(
    closes: pd.DataFrame,
    target_notional: pd.DataFrame,
    *,
    instrument_class: CostSpec = InstrumentClass.EQUITY_INTRADAY,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
) -> BacktestResult:
    """PnL for a target-notional schedule.

    `target_notional[t]` is the signed rupee exposure the strategy wants to HOLD
    after bar t closes. It is therefore earned over bar t+1, never bar t -- using
    a position on the same bar that produced its signal is the most common way a
    bar backtest fabricates an edge.

    `instrument_class` may be a single class for the whole book or a mapping from
    column to class, for a book whose legs are charged differently.
    """
    if closes.empty or target_notional.empty:
        empty = pd.Series(dtype=float)
        return BacktestResult(empty, empty, empty, empty, [])

    aligned = target_notional.reindex(index=closes.index, columns=closes.columns).fillna(0.0)
    # `fill_method=None` is REQUIRED, not stylistic. pandas 2.x defaults to
    # padding the previous close forward, so a NaN bar becomes a real price and
    # the next bar earns a return the market never printed; pandas 3.x defaults
    # to no filling. This repo has BOTH installed -- `python3` is pandas 2.1.4 and
    # `.venv/bin/python` is 3.0.5 -- so without this the same study returns
    # different numbers depending on which interpreter ran it. On a gapped panel
    # 2.1.4 books a +10% move across a missing bar and 3.0.5 books nothing.
    #
    # It also destroys `align_closes_outer`'s contract ("a missing close stays
    # NaN rather than being filled") at the first line of the engine that
    # consumes it, which is why an outer-joined minute panel needs this fixed
    # before it is trustworthy at all.
    returns = closes.pct_change(fill_method=None).fillna(0.0)

    # Shift by one bar: exposure decided at t earns the return realised at t+1.
    held = aligned.shift(1).fillna(0.0)
    gross = (held * returns).sum(axis=1)

    delta = aligned.diff()
    delta.iloc[0] = aligned.iloc[0]
    cost_matrix = pd.DataFrame(
        _cost_of_turnover(
            delta.to_numpy(),
            resolve_instrument_classes(list(closes.columns), instrument_class),
            slippage_bps,
        ),
        index=closes.index,
        columns=closes.columns,
    )
    costs = cost_matrix.sum(axis=1)
    turnover = delta.abs().sum(axis=1)
    net = gross - costs

    return BacktestResult(
        net_pnl=net,
        gross_pnl=gross,
        costs=costs,
        turnover=turnover,
        trades=extract_trades(aligned, net),
        per_instrument_net_pnl=(held * returns) - cost_matrix,
    )


def extract_trades(target_notional: pd.DataFrame, net_pnl: pd.Series) -> list[Trade]:
    """Round trips, defined as flat -> exposed -> flat. Per-trade bps is measured
    against the notional at entry, which is what 'edge per round trip' means."""
    exposure = target_notional.abs().sum(axis=1).to_numpy()
    pnl = net_pnl.to_numpy()
    trades: list[Trade] = []
    entry_index: int | None = None
    entry_notional = 0.0
    for i, value in enumerate(exposure):
        if entry_index is None and value > 0.0:
            entry_index = i
            entry_notional = float(value)
        elif entry_index is not None and value == 0.0:
            trades.append(Trade(entry_index, i, entry_notional, float(pnl[entry_index : i + 1].sum())))
            entry_index = None
    if entry_index is not None:
        trades.append(Trade(entry_index, len(exposure) - 1, entry_notional, float(pnl[entry_index:].sum())))
    return trades


def extract_instrument_trades(
    target_notional: pd.DataFrame,
    per_instrument_net_pnl: pd.DataFrame,
) -> list[Trade]:
    """Round trips measured PER INSTRUMENT and pooled across the book.

    `extract_trades` measures the whole book going flat -> exposed -> flat, which
    is the right unit for a strategy that squares off every session; the segment
    and reversal studies do exactly that, and their trade counts are honest. A
    continuously held book never goes flat, so book-level accounting reports ONE
    trade for eleven years and both the edge per round trip and the sample-size
    gate collapse into nonsense. That is an accounting artifact, not evidence,
    and it is what this function exists to avoid.

    A round trip here is a maximal run of bars in which one name is held at a
    constant sign; it ends when the position closes or reverses. A position
    resized without crossing zero stays one trip, so its costs accumulate inside
    the trip and its bps are measured against the notional at entry -- the same
    denominator `extract_trades` uses.

    Two caveats worth stating rather than discovering later:

    * These are NOT independent observations. A cross-sectional book rebalances
      every name on the same dates against the same signal, so hundreds of
      per-name trips share a handful of underlying decisions. Do not read a
      pooled count of them as statistical independence -- the number of
      rebalances is the honest proxy for that. These measure edge per round
      trip, which is the unit the >10 bps cost rule is denominated in.

    * On a sign reversal, the bar where it flips carries both the closing return
      and the full two-sided cost, and is attributed to the trip being closed.
      The reversed trip therefore starts a bar later and its entry cost sits with
      its predecessor. Reversals are rare in a long-only or slowly-rebalanced
      book; in one that flips signs constantly, prefer `extract_trades`.
    """
    if target_notional.empty or per_instrument_net_pnl.empty:
        return []

    positions = target_notional.to_numpy()
    pnl = (
        per_instrument_net_pnl
        .reindex(index=target_notional.index, columns=target_notional.columns)
        .fillna(0.0)
        .to_numpy()
    )

    trades: list[Trade] = []
    for column in range(positions.shape[1]):
        series = positions[:, column]
        entry_index: int | None = None
        entry_sign = 0.0
        pnl_start = 0
        for i in range(series.shape[0]):
            value = series[i]
            sign = 0.0 if value == 0.0 else (1.0 if value > 0.0 else -1.0)
            if entry_index is None:
                if sign != 0.0:
                    entry_index, entry_sign, pnl_start = i, sign, i
            elif sign != entry_sign:
                trades.append(Trade(
                    entry_index, i,
                    abs(float(series[entry_index])),
                    float(pnl[pnl_start : i + 1, column].sum()),
                ))
                if sign == 0.0:
                    entry_index = None
                else:
                    entry_index, entry_sign, pnl_start = i, sign, i + 1
        if entry_index is not None:
            trades.append(Trade(
                entry_index, series.shape[0] - 1,
                abs(float(series[entry_index])),
                float(pnl[pnl_start:, column].sum()),
            ))
    return trades


def rebalance_dates(target_notional: pd.DataFrame) -> pd.DatetimeIndex:
    """Bars on which the book actually changed -- the honest proxy for how many
    independent decisions a continuously held strategy made.

    Per-name round trips pool across a cross-section that all moves together, so
    they overstate independence. This does not."""
    if target_notional.empty:
        return pd.DatetimeIndex([])
    delta = target_notional.diff()
    delta.iloc[0] = target_notional.iloc[0]
    return pd.DatetimeIndex(target_notional.index[(delta.abs().sum(axis=1) > 0.0).to_numpy()])


def rebalance_count(target_notional: pd.DataFrame) -> int:
    return len(rebalance_dates(target_notional))


def period_returns(net_pnl: pd.Series, capital: float, starts: Sequence[pd.Timestamp]) -> pd.DataFrame:
    """Net book return per holding period: one row per rebalance, the observation
    the deflated Sharpe counts on a rebalance basis (gate defect #16).

    A position decided on bar t earns bar t+1, so a bar's P&L belongs to the
    latest rebalance strictly BEFORE it. Bars before the first rebalance are
    dropped. Columns: start, end (last P&L bar of the period), ret.
    """
    if net_pnl.empty or capital <= 0 or len(starts) == 0:
        return pd.DataFrame(columns=["start", "end", "ret"])
    starts_index = pd.DatetimeIndex(sorted(set(starts)))
    slot = starts_index.searchsorted(pd.DatetimeIndex(net_pnl.index), side="left") - 1
    frame = pd.DataFrame({"slot": slot, "pnl": net_pnl.to_numpy() / capital,
                          "bar": pd.DatetimeIndex(net_pnl.index)})
    frame = frame[frame["slot"] >= 0]
    grouped = frame.groupby("slot").agg(end=("bar", "max"), ret=("pnl", "sum"))
    grouped.insert(0, "start", starts_index[grouped.index.to_numpy()])
    return grouped.reset_index(drop=True)


def deflation_block(series: pd.Series | np.ndarray, basis: str) -> dict[str, Any] | None:
    """The one series the deflated Sharpe is scored on: its per-observation
    Sharpe, count and higher moments all measured on the same draws (gate
    defects #16/#17). None when there are too few observations to measure.

    A dated series also records its draws as `periods` (ISO date -> value), so the
    ranker can measure how correlated a pool's trials are (MFT-204)."""
    periods = None
    if isinstance(series, pd.Series) and isinstance(series.index, pd.DatetimeIndex):
        finite = series[np.isfinite(series.to_numpy(dtype=float))]
        periods = {str(day.date()): float(value) for day, value in finite.items()}
    values = np.asarray(series, dtype=float)
    values = values[np.isfinite(values)]
    if values.size < 4:
        return None
    spread = float(values.std(ddof=1))
    if not np.isfinite(spread) or spread <= 1e-12 * max(float(np.abs(values).max()), 1e-300):
        return None
    block = {
        "basis": basis,
        "n": int(values.size),
        "mean_bps": round(float(values.mean()) * 1e4, 3),
        "std_per_observation": spread,
        "sharpe_per_observation": float(values.mean()) / spread,
        "skewness": sample_skewness(values),
        "kurtosis": sample_kurtosis(values),
    }
    if periods:
        block["periods"] = periods
    return block


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def annualized_sharpe(net_pnl: pd.Series, capital: float, bars_per_year: float) -> float:
    if net_pnl.empty or capital <= 0:
        return 0.0
    returns = net_pnl.to_numpy() / capital
    std = returns.std(ddof=1)
    if not math.isfinite(std):
        return 0.0
    # A constant return series has a standard deviation of ~1e-17 rather than
    # exactly zero in floating point, which divides out to a Sharpe of ~1e17.
    # Testing `std <= 0` does not catch that, and an absurd Sharpe is exactly the
    # number that survives review because it looks like a spectacular result.
    scale = max(abs(float(returns.mean())), float(np.abs(returns).max()), 1e-300)
    if std <= 1e-12 * scale:
        return 0.0
    return float(returns.mean() / std * math.sqrt(bars_per_year))


def max_drawdown(net_pnl: pd.Series) -> float:
    if net_pnl.empty:
        return 0.0
    equity = net_pnl.cumsum().to_numpy()
    return float(np.max(np.maximum.accumulate(equity) - equity))


def profit_factor(trades: list[Trade]) -> float:
    gains = sum(t.net_pnl for t in trades if t.net_pnl > 0)
    losses = abs(sum(t.net_pnl for t in trades if t.net_pnl < 0))
    return float(gains / losses) if losses > 0 else float(gains > 0) * float("inf") if gains else 0.0


# Dickey-Fuller 5% critical value for the t-statistic of (phi - 1) in a
# regression with a constant. Below this, the unit-root null is rejected.
DICKEY_FULLER_5PCT = -2.86


def signal_half_life_bars(series: pd.Series) -> float | None:
    """Half-life of mean reversion from an AR(1) fit: x[t] = a + phi*x[t-1] + e.

    Returns None when the series is not DEMONSTRABLY mean-reverting, which is
    itself the answer -- a spread that never reverts has no half-life and must
    not be traded as though it did.

    Testing `0 < phi < 1` alone is not enough. A random walk's sampled phi comes
    out at 0.9998, comfortably inside that band, yielding a confident-looking
    half-life of several thousand bars from a series that has no mean to revert
    to. The unit-root null is therefore rejected explicitly with a Dickey-Fuller
    t-statistic before any half-life is reported.
    """
    values = series.dropna().to_numpy()
    if values.size < 30:
        return None
    lagged, current = values[:-1], values[1:]
    centered = lagged - lagged.mean()
    denominator = float((centered**2).sum())
    if not math.isfinite(denominator) or denominator <= 0:
        return None

    phi = float((centered * (current - current.mean())).sum() / denominator)
    if not (0.0 < phi < 1.0):
        return None

    intercept = float(current.mean() - phi * lagged.mean())
    residuals = current - (intercept + phi * lagged)
    degrees_of_freedom = residuals.size - 2
    if degrees_of_freedom <= 0:
        return None
    residual_variance = float((residuals**2).sum() / degrees_of_freedom)
    if residual_variance <= 0:
        return None

    standard_error = math.sqrt(residual_variance / denominator)
    if standard_error <= 0:
        return None
    if (phi - 1.0) / standard_error > DICKEY_FULLER_5PCT:
        return None  # cannot reject a unit root; treat as non-reverting

    return float(-math.log(2.0) / math.log(phi))


# What fraction of a book's legs may be untradable before the book stops being
# itself. The minimum over every leg -- the original rule -- is not a statement
# about the strategy but about its single worst name, and it PENALISES BREADTH:
# a 300-name book is likelier to contain one thin name than a 30-name book, so
# diversifying makes the capacity score worse. That is backwards. A book that
# drops its thinnest decile is still substantially the same book; one that drops
# half of itself is not.
#
# Deliberately a small number. This is the one capacity change that loosens the
# gate rather than tightening it, so it is set where "trim the tail" is defensible
# and no further.
CAPACITY_UNTRADABLE_FRACTION = 0.10


def per_leg_capacity_inr(
    frames: dict[str, pd.DataFrame],
    *,
    participation_cap: float = DEFAULT_PARTICIPATION_CAP,
) -> list[float]:
    """Notional each leg absorbs per round trip, ascending. The raw material for
    every capacity statistic, kept separate so the choice of statistic is visible
    at the call site rather than buried in a min()."""
    per_instrument: list[float] = []
    for frame in frames.values():
        if frame.empty:
            continue
        daily_notional = (frame["close"] * frame["volume"]).groupby(frame.index.date).sum()
        traded = daily_notional[daily_notional > 0]
        if traded.empty:
            continue
        per_instrument.append(float(traded.median()) * participation_cap)
    return sorted(per_instrument)


# A position held for H sessions does not have to be built in one of them. A desk
# works the order over several days, and the notional a leg absorbs scales with
# how many. But it cannot use the whole holding period: it must build, then
# actually HOLD, then unwind, so a third of the window is the working budget for
# each side of the round trip.
#
# Capped, because beyond a couple of trading weeks the signal that justified the
# position has usually moved on -- and because an uncapped rule would hand a
# quarterly strategy a sixty-fold capacity multiple off one line of arithmetic.
#
# Note what this does NOT do: it does not model passive posting. Crediting a
# strategy for resting orders needs fill-rate assumptions this desk cannot
# validate, and the tick-floor work showed spreads are not reliably measurable on
# daily bars either. Slicing over days is arithmetic; passive fills would be
# invention.
MAX_EXECUTION_DAYS = 10


def execution_days(holding_bars: float | None, *, bars_per_session: float = 1.0) -> int:
    """Sessions available to work one side of a round trip.

    `holding_bars` is in PANEL BARS and `bars_per_session` converts it, because
    the two coincide only on a daily panel. `build_evidence_document` passes
    `exit_index - entry_index`, so on a 1-minute panel a two-hour hold arrived
    here as 120 and was read as 120 SESSIONS -- earning the full 10-session
    working window and inflating `capacity_inr` tenfold, in the direction that
    flatters. The default of 1.0 is the daily case, so no recorded result moves
    unless its study is re-run on an intraday panel.
    """
    if not holding_bars or holding_bars <= 0:
        return 1
    per_session = max(1.0, float(bars_per_session))
    holding_sessions = float(holding_bars) / per_session
    return max(1, min(int(holding_sessions // 3), MAX_EXECUTION_DAYS))


def capacity_inr(
    frames: dict[str, pd.DataFrame],
    *,
    participation_cap: float = DEFAULT_PARTICIPATION_CAP,
    untradable_fraction: float = 0.0,
    execution_days: int = 1,
) -> float:
    """Notional the strategy could take per round trip before it is a material
    share of volume.

    `execution_days` is how many sessions one side of the round trip may be worked
    over, which multiplies what a leg absorbs. It defaults to 1 -- the original
    single-session assumption -- so no recorded result moves unless a study passes
    it.

    `untradable_fraction` is the share of legs allowed to be unfillable before the
    figure is taken -- 0.0 reproduces the original rule exactly, the minimum over
    every leg, which is what a pair needs because a pair is only as tradable as
    its least liquid side. A broad cross-sectional book is a different object and
    is measured at CAPACITY_UNTRADABLE_FRACTION, because bounding three hundred
    names by the worst of them describes the worst name and not the book.

    Every recorded result predates this parameter and is unaffected: the default
    is the old behaviour.
    """
    per_instrument = per_leg_capacity_inr(frames, participation_cap=participation_cap)
    if not per_instrument:
        return 0.0
    index = min(int(len(per_instrument) * untradable_fraction), len(per_instrument) - 1)
    return per_instrument[index] * max(1, int(execution_days))


def sample_skewness(values: np.ndarray) -> float:
    if values.size < 3:
        return 0.0
    mean, variance = values.mean(), values.var()
    if variance <= 0:
        return 0.0
    return float(((values - mean) ** 3).mean() / variance**1.5)


def sample_kurtosis(values: np.ndarray) -> float:
    if values.size < 4:
        return 3.0
    mean, variance = values.mean(), values.var()
    if variance <= 0:
        return 3.0
    return float(((values - mean) ** 4).mean() / variance**2)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

SignalFn = Callable[[pd.DataFrame, pd.DataFrame | None], pd.DataFrame]


@dataclass
class WalkForwardOutcome:
    train_sharpe: float
    test_sharpe: float
    n_splits: int
    embargo_bars: int
    holding_bars: int
    test_trades: list[Trade]
    test_net_pnl: pd.Series
    # Bars on which the book changed, pooled over the test windows. Unlike a
    # pooled per-name trade count this does not overstate independence.
    test_rebalances: int = 0
    # The bars those rebalances happened on, so the book's return can be measured
    # per decision rather than per bar (gate defect #16).
    test_rebalance_dates: list[pd.Timestamp] = field(default_factory=list)
    # Annualised test Sharpe for each split, in chronological order. A diagnostic
    # rather than a gate: the splits only ever cover the SECOND HALF of the
    # sample, because `purged_walk_forward_splits` reserves the first half so the
    # earliest split has real training data. Stability across these is stability
    # WITHIN the tested era, which is worth seeing and is not the same question
    # as whether the effect existed in the era that was only ever trained on.
    split_test_sharpes: list[float] = field(default_factory=list)
    # For a book assembled from independently screened units -- a portfolio of
    # pairs -- the units that were actually active in at least one test window.
    # Recorded because a diagnostic computed over the DECLARED universe rather
    # than the traded one describes a book that was never run: a screen that
    # admits five pairs of fifty-eight must be judged on those five.
    active_units: list[str] = field(default_factory=list)
    test_fill_notional: float | None = None
    test_total_costs: float | None = None
    slippage_bps: float | None = None
    instrument_classes: list[str] = field(default_factory=list)


def run_purged_walk_forward(
    closes: pd.DataFrame,
    signal_fn: SignalFn,
    *,
    capital: float,
    n_splits: int = 5,
    holding_bars: int = 60,
    embargo_bars: int = 30,
    holding_sessions: float | None = None,
    embargo_sessions: float | None = None,
    instrument_class: CostSpec = InstrumentClass.EQUITY_INTRADAY,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    bars_per_year: float = TRADING_MINUTES_PER_DAY * TRADING_DAYS_PER_YEAR,
    warmup_bars: int = 0,
    per_instrument_trades: bool = False,
    align_test_starts_to: Sequence[pd.Timestamp] | None = None,
) -> WalkForwardOutcome:
    """Fits the signal on each training window and evaluates it out of sample.

    `align_test_starts_to` (dates, normally the book's rebalance dates) opens every
    test window on one of them; see `purged_walk_forward_splits(align_to=...)`.

    `per_instrument_trades` switches round-trip accounting from book level to
    per name. Leave it off for a strategy that squares off every bar, where the
    book genuinely goes flat; turn it on for one that is continuously held, where
    book-level accounting would report a single trade for the whole sample. See
    `extract_instrument_trades` for what the pooled count does and does not mean.

    `signal_fn(full_frame, train_frame)` receives the training slice separately so
    parameters are estimated from training data ONLY; passing the whole frame and
    trusting the callee not to peek is how lookahead gets in.

    `warmup_bars` prepends bars immediately before the test window so rolling
    statistics are already spun up when evaluation starts. Without it, a signal
    whose lookback exceeds the test window silently produces no positions at all
    -- and a live strategy standing at test_start would plainly have those prior
    bars. PnL is still scored only over the test window; the warmup prefix feeds
    rolling state and nothing else, and parameters remain fit on training data.

    THE PURGE IS COUNTED IN BARS, AND THE UNIT IS NOT OBVIOUS AT THE CALL SITE.
    `holding_bars=60, embargo_bars=30` is 90 sessions on a daily panel and 90
    MINUTES on a 1-minute one -- which does not span a single overnight, so a
    training label realising next session leaks straight into the test window.
    Silent, and in the direction that flatters. `holding_sessions` /
    `embargo_sessions` let the caller state the intent and have the PANEL supply
    the conversion, which is correct at any resolution and survives resampling.
    """
    if holding_sessions is not None or embargo_sessions is not None:
        if (holding_sessions is not None and holding_bars != 60) or \
           (embargo_sessions is not None and embargo_bars != 30):
            raise ValueError(
                "declare the purge in bars or in sessions, never both -- an "
                "ambiguous unit here is a silently wrong answer")
        from data.research.intraday_panel import session_purge_bars
        holding_bars, embargo_bars = session_purge_bars(
            closes.index,
            holding_sessions=holding_sessions if holding_sessions is not None else 1.0,
            embargo_sessions=embargo_sessions if embargo_sessions is not None else 1.0)

    anchors = None
    if align_test_starts_to is not None:
        positions = closes.index.get_indexer(pd.DatetimeIndex(align_test_starts_to))
        anchors = [int(p) for p in positions if p >= 0]
    splits = purged_walk_forward_splits(
        len(closes), n_splits=n_splits, holding_bars=holding_bars, embargo_bars=embargo_bars,
        align_to=anchors,
    )
    train_sharpes: list[float] = []
    split_sharpes: list[float] = []
    test_pnls: list[pd.Series] = []
    test_fill_notional = test_total_costs = 0.0
    test_trades: list[Trade] = []
    test_rebalances = 0
    test_rebalance_dates: list[pd.Timestamp] = []

    for split in splits:
        train_frame = closes.iloc[split.train_start : split.train_end]
        test_frame = closes.iloc[split.test_start : split.test_end]
        if train_frame.empty or test_frame.empty:
            continue

        train_positions = signal_fn(train_frame, train_frame)
        train_result = run_backtest(
            train_frame, train_positions, instrument_class=instrument_class, slippage_bps=slippage_bps
        )
        train_sharpes.append(annualized_sharpe(train_result.net_pnl, capital, bars_per_year))

        warmup_start = max(0, split.test_start - max(0, warmup_bars))
        evaluation_frame = closes.iloc[warmup_start : split.test_end]
        test_positions = signal_fn(evaluation_frame, train_frame)
        evaluation_result = run_backtest(
            evaluation_frame, test_positions, instrument_class=instrument_class, slippage_bps=slippage_bps
        )
        # Score only the test window; the warmup prefix existed to spin up
        # rolling state, and counting its PnL would double-count bars that the
        # previous split already evaluated.
        scored = evaluation_result.net_pnl.loc[test_frame.index]
        test_fill_notional += float(evaluation_result.turnover.loc[test_frame.index].sum())
        test_total_costs += float(evaluation_result.costs.loc[test_frame.index].sum())
        test_pnls.append(scored)
        split_sharpes.append(annualized_sharpe(scored, capital, bars_per_year))
        scored_positions = (
            test_positions.reindex(index=evaluation_frame.index, columns=evaluation_frame.columns)
            .fillna(0.0)
            .loc[test_frame.index]
        )
        changed = rebalance_dates(scored_positions)
        test_rebalances += len(changed)
        test_rebalance_dates.extend(changed)
        if per_instrument_trades and evaluation_result.per_instrument_net_pnl is not None:
            test_trades.extend(
                extract_instrument_trades(
                    scored_positions,
                    evaluation_result.per_instrument_net_pnl.loc[test_frame.index],
                )
            )
        else:
            test_trades.extend(extract_trades(scored_positions, scored))

    combined = pd.concat(test_pnls) if test_pnls else pd.Series(dtype=float)
    return WalkForwardOutcome(
        train_sharpe=float(np.mean(train_sharpes)) if train_sharpes else 0.0,
        test_sharpe=annualized_sharpe(combined, capital, bars_per_year),
        n_splits=len(splits),
        embargo_bars=embargo_bars,
        holding_bars=holding_bars,
        test_trades=test_trades,
        test_net_pnl=combined,
        test_fill_notional=test_fill_notional,
        test_total_costs=test_total_costs,
        slippage_bps=slippage_bps,
        instrument_classes=sorted({c.value for c in resolve_instrument_classes(list(closes.columns), instrument_class)}),
        test_rebalances=test_rebalances,
        test_rebalance_dates=test_rebalance_dates,
        split_test_sharpes=split_sharpes,
    )


PairScreenFn = Callable[[pd.DataFrame], list[tuple[str, str]]]
PairSignalFactory = Callable[[str, str], SignalFn]


def run_portfolio_walk_forward(
    closes: pd.DataFrame,
    pairs: Sequence[tuple[str, str]],
    signal_factory: PairSignalFactory,
    *,
    capital: float,
    screen_fn: PairScreenFn | None = None,
    n_splits: int = 5,
    holding_bars: int = 10,
    embargo_bars: int = 5,
    warmup_bars: int = 0,
    instrument_class: CostSpec = InstrumentClass.EQUITY_INTRADAY,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    bars_per_year: float = TRADING_DAYS_PER_YEAR,
) -> WalkForwardOutcome:
    """Evaluates a BOOK of pairs as a single strategy rather than one candidate
    per pair.

    This is the difference between spending the multiple-testing budget and
    squandering it. Six pairs screened individually is six trials, each with a
    handful of round trips, and the deflated Sharpe rightly demands a very high
    bar of the best one. The same six traded by a single fixed rule is ONE trial
    whose observations pool, which raises the sample size and lowers the
    selection-bias benchmark at the same time.

    `screen_fn` is applied to each split's TRAINING slice, so the book is rebuilt
    from information available at that time and pairs that stop cointegrating drop
    out on the next refit.

    Capital is divided among the pairs active in a split, holding total gross
    exposure constant rather than scaling it with the number of pairs. Legs are
    run per pair without netting a symbol that appears in several pairs, which
    overstates turnover and therefore cost -- deliberately the conservative
    direction, and noted rather than silently assumed away.
    """
    splits = purged_walk_forward_splits(
        len(closes), n_splits=n_splits, holding_bars=holding_bars, embargo_bars=embargo_bars
    )
    train_sharpes: list[float] = []
    split_sharpes: list[float] = []
    test_pnls: list[pd.Series] = []
    test_fill_notional = test_total_costs = 0.0
    test_trades: list[Trade] = []
    active_units: list[str] = []

    for split in splits:
        train_frame = closes.iloc[split.train_start : split.train_end]
        test_frame = closes.iloc[split.test_start : split.test_end]
        if train_frame.empty or test_frame.empty:
            continue

        active = list(screen_fn(train_frame)) if screen_fn is not None else list(pairs)
        for left, right in active:
            unit = f"{left}|{right}"
            if unit not in active_units:
                active_units.append(unit)
        if not active:
            # No pair qualifies: the book is flat for this window, which is a
            # legitimate outcome and must contribute zero PnL rather than be skipped.
            test_pnls.append(pd.Series(0.0, index=test_frame.index))
            continue

        per_pair_capital = capital / len(active)
        warmup_start = max(0, split.test_start - max(0, warmup_bars))
        evaluation_frame = closes.iloc[warmup_start : split.test_end]

        split_train_pnl = pd.Series(0.0, index=train_frame.index)
        split_test_pnl = pd.Series(0.0, index=test_frame.index)

        for left, right in active:
            signal_fn = signal_factory(left, right)
            columns = [left, right]

            train_positions = signal_fn(train_frame[columns], train_frame[columns]) * (
                per_pair_capital / capital
            )
            train_result = run_backtest(
                train_frame[columns], train_positions,
                instrument_class=instrument_class, slippage_bps=slippage_bps,
            )
            split_train_pnl = split_train_pnl.add(train_result.net_pnl, fill_value=0.0)

            evaluation_positions = signal_fn(
                evaluation_frame[columns], train_frame[columns]
            ) * (per_pair_capital / capital)
            evaluation_result = run_backtest(
                evaluation_frame[columns], evaluation_positions,
                instrument_class=instrument_class, slippage_bps=slippage_bps,
            )
            scored = evaluation_result.net_pnl.loc[test_frame.index]
            test_fill_notional += float(evaluation_result.turnover.loc[test_frame.index].sum())
            test_total_costs += float(evaluation_result.costs.loc[test_frame.index].sum())
            split_test_pnl = split_test_pnl.add(scored, fill_value=0.0)

            # Round trips are counted PER PAIR and pooled. A book of six pairs is
            # rarely flat in aggregate, so measuring portfolio-level flat-to-flat
            # would collapse a whole split into one enormous "trade".
            test_trades.extend(
                extract_trades(
                    evaluation_positions.reindex(
                        index=evaluation_frame.index, columns=columns
                    ).fillna(0.0).loc[test_frame.index],
                    scored,
                )
            )

        train_sharpes.append(annualized_sharpe(split_train_pnl, capital, bars_per_year))
        test_pnls.append(split_test_pnl)

    combined = pd.concat(test_pnls) if test_pnls else pd.Series(dtype=float)
    return WalkForwardOutcome(
        train_sharpe=float(np.mean(train_sharpes)) if train_sharpes else 0.0,
        test_sharpe=annualized_sharpe(combined, capital, bars_per_year),
        n_splits=len(splits),
        embargo_bars=embargo_bars,
        holding_bars=holding_bars,
        test_trades=test_trades,
        test_net_pnl=combined,
        test_fill_notional=test_fill_notional,
        test_total_costs=test_total_costs,
        slippage_bps=slippage_bps,
        instrument_classes=sorted({c.value for c in resolve_instrument_classes(list(closes.columns), instrument_class)}),
        active_units=active_units,
    )


def risk_block(book_pnl: pd.Series, capital: float, basis: str, product: str | None,
               daily_series: pd.Series | None = None) -> dict[str, Any] | None:
    """Approved MFT-168 limits, daily additive fractions of tested capital."""
    if capital <= 0 or book_pnl.empty:
        return None
    book = book_pnl.groupby(pd.DatetimeIndex(book_pnl.index).normalize()).sum() / capital
    relative = "selection excess" in basis.lower()
    if relative and daily_series is None:
        return None  # Only the study knows its universe path; silence must fail.
    series = daily_series if relative else book
    if (series.empty or not series.index.is_unique or not np.isfinite(series).all()
            or not series.index.isin(book.index).all()):
        return None
    equity = series.cumsum()
    peak = equity.cummax().clip(lower=0.0)
    drawdown = peak - equity
    underwater = drawdown > 0
    durations = underwater.groupby((~underwater).cumsum()).sum()
    book_drawdown = book.cumsum().cummax().clip(lower=0.0) - book.cumsum()
    locked = (book_drawdown >= .25) | (book <= -.07)
    trailing = series.rolling(252, min_periods=252).sum()
    return {
        "series_basis": basis, "book_class": "relative" if relative else "absolute",
        "capital_inr": float(capital), "product": product,
        "worst_trailing_252_frac": float(trailing.min()) if trailing.notna().any() else None,
        "max_drawdown_frac": float(drawdown.max()),
        "worst_session_frac": float(book.min()),
        "longest_underwater_sessions": int(durations.max()),
        "cvar_5pct": float(series[series <= series.quantile(.05)].mean()),
        "book_lock_events": int((locked & ~locked.shift(1, fill_value=False)).sum()),
    }


def build_evidence_document(
    *,
    alpha_name: str,
    outcome: WalkForwardOutcome,
    frames: dict[str, pd.DataFrame],
    capital: float,
    signal_series: pd.Series | None = None,
    interval_minutes: float = 1.0,
    point_in_time_data: bool = False,
    bars_per_year: float = TRADING_MINUTES_PER_DAY * TRADING_DAYS_PER_YEAR,
    observation_basis: str = "trades",
    instruments_held: int | None = None,
    universe_benchmark: dict[str, Any] | None = None,
    independent_observations: int | None = None,
    era_stability: dict[str, Any] | None = None,
    min_position_inr: float | None = None,
    deflation_series: pd.Series | None = None,
    deflation_basis: str | None = None,
    risk_daily_series: pd.Series | None = None,
    risk_product: str | None = None,
) -> dict[str, Any]:
    """Emits exactly the schema alpha_candidate_ranker.py consumes.

    `deflation_series` is the per-observation series the deflated Sharpe is
    scored on (gate defects #16/#17). A rebalance-basis book defaults to its net
    return per rebalance period; a long-only book should pass its selection
    excess over its own universe instead, because its total return is mostly the
    universe it holds.

    Every field here is demanded by a gate that already exists. `point_in_time_data`
    is an explicit caller assertion and defaults to False: Upstox candles are
    back-adjusted, so a strategy keyed to absolute price levels carries lookahead
    even though a returns-based one does not. Only the strategy author can say
    which it is.

    `min_position_inr` is the smallest position the INSTRUMENT can express, which
    gate `position_granularity` tests as a floor under the per-leg stake (gate
    defect #12). Left None it is DERIVED as one share at the median close across
    the book's legs, which is correct for every cash-equity study here. A study
    trading anything with a lot -- single-stock futures, index futures, options --
    must pass it explicitly as lot_size x price, because one share is then a
    fiction: the cheapest NSE single-stock-futures lot is ~INR 3.0 lakh against a
    median share price near INR 629, a factor of ~480.
    """
    trades = outcome.test_trades

    # One share at the median close, unless the caller declares the real unit.
    # Median rather than mean: a book of 135 names with one INR 48,000 stock is
    # described by its middle, and the mean would let a single dear name claim the
    # whole book is coarse.
    if min_position_inr is None:
        unit_prices = [
            float(frame["close"].dropna().median())
            for frame in frames.values()
            if "close" in frame and frame["close"].notna().any()
        ]
        unit_prices = [price for price in unit_prices if np.isfinite(price) and price > 0.0]
        min_position_inr = float(np.median(unit_prices)) if unit_prices else None
        min_position_basis = "one share at the median close across the book's legs"
    else:
        min_position_basis = "caller-declared (lot-based instrument)"
    trade_bps = np.array([t.bps for t in trades], dtype=float)
    holding_bars = np.array([t.exit_index - t.entry_index for t in trades], dtype=float)

    if observation_basis not in ("trades", "rebalances"):
        raise ValueError("observation_basis must be 'trades' or 'rebalances'")

    # Which count the sample-size gate sees is a judgement about INDEPENDENCE,
    # so it is made explicitly at the call site rather than inferred. A book that
    # squares off every bar makes one decision per round trip and "trades" is
    # right. A cross-sectional book rebalances hundreds of names against one
    # signal on the same dates; pooling those per-name trips would hand the gate
    # tens of thousands of "observations" backed by a few hundred decisions,
    # which is precisely the inflation MIN_OBSERVATIONS exists to catch.
    observations = len(trades) if observation_basis == "trades" else outcome.test_rebalances

    half_life_bars = signal_half_life_bars(signal_series) if signal_series is not None else None
    # How much calendar time the out-of-sample evidence covers. The sample-size
    # gate needs this as well as the count: seventy monthly decisions spread over
    # five years is real evidence and five thousand trades inside one month is
    # not, and a count-only rule passes the second while failing the first.
    # Sessions available to work one side of a round trip. A five-session hold
    # gets one -- there is nowhere to slice it -- so nothing about a short-hold
    # strategy's capacity moves.
    # Measured off the panel rather than assumed: a daily index yields 1 bar per
    # session and a 1-minute index ~375, so the same call is correct for both and
    # no caller has to remember which unit it is in.
    from data.research.intraday_panel import bars_per_session as _bars_per_session

    panel_bars_per_session = 1.0
    if not outcome.test_net_pnl.empty:
        measured = _bars_per_session(outcome.test_net_pnl.index)
        if measured > 0:
            panel_bars_per_session = float(measured)
    working_days = execution_days(
        float(holding_bars.mean()) if holding_bars.size else None,
        bars_per_session=panel_bars_per_session)

    span_years = None
    if not outcome.test_net_pnl.empty:
        index = pd.DatetimeIndex(outcome.test_net_pnl.index)
        span_years = float((index.max() - index.min()).days) / 365.25

    # How many genuinely independent decisions those observations represent.
    # Pooled per-name round trips are not independent draws -- a cross-sectional
    # book moves hundreds of names on one signal on one date, and an event book's
    # trades cluster into reporting seasons -- while the deflated Sharpe grows
    # more confident with whatever count it is handed.
    #
    # The default is the number of BARS on which the book actually changed, which
    # is the count of distinct decision dates. It is the same quantity
    # `extract_instrument_trades` already names as the honest proxy for
    # independence, it is bounded above by the trade count, and it needs nothing
    # new measured. A study may override it where it knows better, but not
    # downward on a hunch: asserting a smaller number is as unfounded as trusting
    # a larger one.
    independent = independent_observations or outcome.test_rebalances or None

    # Gate defect #16: the Sharpe, its count and its higher moments must describe
    # ONE series. Before this, a rebalance-basis book took its Sharpe from the
    # book's P&L and its skew/kurtosis from pooled per-name round trips --
    # a2mom stored skew +1.66 where its monthly book returns read -0.41.
    if deflation_series is None and observation_basis == "rebalances" and outcome.test_rebalance_dates:
        periods = period_returns(outcome.test_net_pnl, capital, outcome.test_rebalance_dates)
        # Dated by period start, as the long-only excess series is, so the pool's
        # trials can be aligned for their correlation (MFT-213).
        deflation_series = periods.set_index("start")["ret"]
        deflation_basis = "net book return per rebalance period, out of sample"
    deflation = (deflation_block(deflation_series, deflation_basis or "declared by the study")
                 if deflation_series is not None else None)
    if deflation is not None:
        skewness, kurtosis = deflation["skewness"], deflation["kurtosis"]
        moments_basis = deflation["basis"]
    else:
        skewness = sample_skewness(trade_bps) if trade_bps.size else 0.0
        kurtosis = sample_kurtosis(trade_bps) if trade_bps.size else 3.0
        moments_basis = "per round trip"

    document: dict[str, Any] = {
        "alpha_name": alpha_name,
        "generated_at": datetime.now(IST).isoformat(),
        "engine": "data.research.bar_backtester",
        "sharpe_ratio": outcome.test_sharpe,
        "n_observations": observations,
        "observation_basis": observation_basis,
        "independent_observations": int(independent) if independent else None,
        "test_span_years": round(span_years, 2) if span_years is not None else None,
        "round_trips": len(trades),
        "rebalances": outcome.test_rebalances,
        "total_pnl": float(outcome.test_net_pnl.sum()) if not outcome.test_net_pnl.empty else 0.0,
        "max_drawdown": max_drawdown(outcome.test_net_pnl),
        "profit_factor": profit_factor(trades),
        "return_skewness": skewness,
        "return_kurtosis": kurtosis,
        "return_moments_basis": moments_basis,
        "deflation_series": deflation,
        # Both figures, always. `capacity_inr` stays the strict minimum so every
        # recorded result remains comparable and nothing is quietly rescored;
        # `capacity_trimmed_inr` is the same measurement with the thinnest decile
        # of legs allowed to be undeliverable, which is the statistic a broad book
        # should be judged on. The gate prefers the second when the book reports
        # enough legs for a decile to mean anything.
        "capacity_inr": capacity_inr(frames, execution_days=working_days),
        "capacity_trimmed_inr": capacity_inr(
            frames, untradable_fraction=CAPACITY_UNTRADABLE_FRACTION,
            execution_days=working_days),
        "capacity_untradable_fraction": CAPACITY_UNTRADABLE_FRACTION,
        "capacity_legs_measured": len(per_leg_capacity_inr(frames)),
        "capacity_execution_days": working_days,
        "min_position_inr": min_position_inr,
        "min_position_basis": min_position_basis,
        # The book the capacity figure must be judged against. `capacity_inr` is
        # the notional ONE leg absorbs per round trip, so a diversified book needs
        # it to cover gross/instruments_held rather than gross itself -- and
        # without the instrument count the gate has no way to tell an untradable
        # strategy from a broad one. Reported so it does not have to guess.
        "gross_notional": float(capital),
        "instruments_held": int(instruments_held) if instruments_held else None,
        # Whether the book beats an equal-weighted hold of its own universe.
        # A2c measured that omitting this benchmark was worth ~860 bps/yr of false
        # alpha in A2b -- the book was scored against NIFTY 50 while holding 500
        # names equally, so a size-and-breadth premium it merely inherited was
        # reported as selection. An explicit caller assertion, like
        # point_in_time_data: only the study author knows whether a passive hold
        # of the universe is the right comparison for the construction.
        "universe_benchmark": universe_benchmark,
        # Whether the effect exists in BOTH halves of the sample, or only in one.
        # A8b measured what its absence costs: five purged splits all inside
        # 2015-2025 returned 1.736 retention while the pre-2020 half of the sample
        # carried a drift indistinguishable from zero. The walk-forward cannot ask
        # this, because it reserves the first half of the sample for training and
        # never tests it -- so the study has to say, and silence fails.
        "era_stability": era_stability,
        "split_test_sharpes": [round(float(s), 4) for s in outcome.split_test_sharpes],
        "point_in_time_data": bool(point_in_time_data),
        "walk_forward": {
            "train_sharpe": outcome.train_sharpe,
            "test_sharpe": outcome.test_sharpe,
            "overfit": bool(outcome.train_sharpe and outcome.test_sharpe < 0.7 * outcome.train_sharpe),
            "purged": True,
            "embargo_bars": outcome.embargo_bars,
            "n_splits": outcome.n_splits,
        },
    }
    # Notional-weighted, not a plain mean of per-trade bps. Each trade's bps is
    # PnL divided by ITS OWN entry notional, so a book whose positions vary in
    # size -- anything weighted continuously rather than equally -- lets a
    # near-zero position produce an enormous ratio and drag the mean with it. A
    # momentum book weighted by z-score puts INR 0.26 into a name near the
    # cross-sectional mean; dividing its PnL by that is meaningless. Total PnL
    # per rupee committed is the quantity the >10 bps cost rule actually means.
    #
    # For a book that stakes the same notional on every round trip -- the
    # segment and reversal studies -- the two are identical, so no recorded
    # result moves.
    total_entry_notional = float(sum(t.entry_notional for t in trades))
    if trades and total_entry_notional > 0.0:
        document["net_edge_bps"] = (
            float(sum(t.net_pnl for t in trades)) / total_entry_notional * 10000.0
        )
    product = risk_product or (
        "delivery" if outcome.instrument_classes == [InstrumentClass.EQUITY_DELIVERY.value]
        else "intraday" if outcome.instrument_classes else None)
    basis = deflation["basis"] if deflation else "net book return per session, out of sample"
    document["risk"] = risk_block(outcome.test_net_pnl, capital, basis, product, risk_daily_series)
    fills, costs, slippage = outcome.test_fill_notional, outcome.test_total_costs, outcome.slippage_bps
    if (fills is not None and costs is not None and slippage is not None
            and total_entry_notional > 0 and capital > 0 and deflation):
        slip_cost = fills * slippage / 10000.0
        document["cost_sensitivity"] = {
            "slippage_bps_per_side": slippage,
            "fill_per_entry_notional": fills / total_entry_notional,
            "fill_turnover_per_observation": fills / capital / deflation["n"],
            "statutory_bps_per_round_trip": (costs - slip_cost) / total_entry_notional * 10000.0,
            "slippage_bps_per_round_trip": slip_cost / total_entry_notional * 10000.0,
            "instrument_class": outcome.instrument_classes,
        }
    if holding_bars.size:
        document["holding_period_minutes"] = float(holding_bars.mean() * interval_minutes)
    if half_life_bars is not None:
        document["signal_half_life_minutes"] = float(half_life_bars * interval_minutes)
    return document


def write_evidence_document(document: dict[str, Any], *, out_dir: Path = Path("research/data/analytics")) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    date_key = datetime.now(IST).strftime("%Y%m%d")
    path = out_dir / f"backtest_{document['alpha_name']}_{date_key}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(document, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path
