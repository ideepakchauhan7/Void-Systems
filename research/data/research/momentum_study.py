#!/usr/bin/env python3
"""A2 -- cross-sectional momentum, monthly rebalance, 12-cell grid.

Grid declared in source before any backtest runs; every cell emits a candidate
document whether it wins or loses. `--dry-run` prints it without touching the
lake.

  lookback      12-1  6-1  3-1     formation months, skipping the most recent
  construction  zscore  quintile
  leg           neutral            dollar-neutral long/short, the clean factor
                longonly           top tail only, the implementable one

WHY THIS IS THE FIRST TEST OF A DIFFERENT COST REGIME

A1, A3 and A3b all pay the statutory floor on every session, which is the regime
where the floor dominates by construction -- and all 31 cells died there. A
monthly book pays 22.70 bps of DELIVERY cost about twelve times a year on
whatever fraction actually turns over. That is the arithmetic this study exists
to test, and it is the last untested regime that does not run into a vendor wall.

THE UNIVERSE IS POINT-IN-TIME, AND THAT IS THE POINT

Membership comes from liquid_universe.py: trailing median notional over 126
sessions, shifted a session so the universe applied from date t used data through
t-1 only, monthly rebalance with hysteresis. 1,162 distinct names are members at
some time against ~557 at any one time.

Running momentum on a static "top 500 by today's liquidity" would have been
worse than not running it: momentum is the strategy survivorship inflates most,
because the selection keeps precisely the names that went on to win. That is
also why the earlier cash cells cannot simply be widened -- a study that globs
the lake gets a different universe every time it is backfilled.

WHAT IS STILL NOT POINT-IN-TIME

The instrument master is a live snapshot with no delisted companies, so a name
that died in 2019 is absent from the lake and unselectable at any date. For
momentum that absence removes the losers that kept losing, which flatters the
long leg and starves the short one. `point_in_time_data` stays False.

OBSERVATIONS ARE COUNTED IN REBALANCES, NOT ROUND TRIPS

A 557-name book rebalancing monthly generates tens of thousands of per-name
round trips backed by ~128 decisions. Feeding the pooled trip count to
MIN_OBSERVATIONS would be exactly the inflation that gate exists to catch, so
every cell reports observation_basis="rebalances". The round-trip count is still
recorded, and net_edge_bps is still denominated per round trip because that is
the unit the >10 bps cost rule uses.
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
    load_bars,
    period_returns,
    run_purged_walk_forward,
    write_evidence_document,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.liquid_universe import (  # noqa: E402
    UniverseParams,
    build_notional_panel,
    load_panel,
    rebalance_dates,
    save_panel,
    select_universe,
)
from data.research.benchmarks import (  # noqa: E402
    equal_weight_universe_returns,
    held_period_returns,
    selection_excess,
)
from data.research.momentum_signal import (  # noqa: E402
    CONSTRUCTIONS,
    LEGS,
    LOOKBACKS,
    SESSIONS_PER_MONTH,
    IC_FORWARD_SESSIONS,
    MomentumParams,
    ic_half_life_sessions,
    information_coefficients,
    make_momentum_signal,
    momentum_positions,
)
from data.research.overnight_study import priced_universe_fingerprint, universe_fingerprint  # noqa: E402

GRID: list[tuple[tuple[int, int], str, str]] = [
    (lookback, construction, leg)
    for lookback in LOOKBACKS
    for construction in CONSTRUCTIONS
    for leg in LEGS
]

# A position decided at a rebalance is held about a month, so training must stop
# a month before the test window opens or the label reaches across the boundary.
HOLDING_BARS = SESSIONS_PER_MONTH
EMBARGO_BARS = 5
N_SPLITS = 5

# Unlike the segment studies, this signal needs a long history before it produces
# anything: the 12-1 formation window alone is 273 sessions. Without a warmup the
# first year of every test window would be flat. The boundary-cost concern that
# ruled warmup out there is immaterial here, because the book rebalances monthly
# rather than every bar.
# MFT-202: a test window opens on a rebalance date (`align_test_starts_to`), and
# that first day's P&L is the PREVIOUS rebalance's book, so the warmup must reach a
# full formation + skip before that earlier rebalance. Formation + 5 sessions left
# fold starts flat until the next month-end while the benchmark was charged.
WARMUP_SESSIONS = (12 + 1 + 1) * SESSIONS_PER_MONTH + 5


def load_closes(lake_root: Path, min_names_per_date: int = 20) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Daily closes for every equity in the lake, outer-joined.

    Outer for the same reason the segment panels are: a name that had not listed
    yet is NaN rather than a reason to discard the session. Membership decides
    what is actually held.
    """
    base = lake_root / "intraday_days_1"
    names = sorted(p.name for p in base.iterdir() if p.is_dir() and p.name.startswith("NSE_EQ"))
    frames = load_bars(names, lake_root=lake_root, unit="days", interval=1)
    closes = pd.DataFrame(
        {name: frame["close"] for name, frame in frames.items() if not frame.empty}
    ).sort_index()
    closes.index = closes.index.tz_localize(None) if closes.index.tz is not None else closes.index
    return closes[closes.notna().sum(axis=1) >= min_names_per_date], frames


# ---------------------------------------------------------------------------
# point-in-time price source
# ---------------------------------------------------------------------------
#
# `load_closes` above reads the Upstox lake, which is built from the LIVE
# instrument master and therefore holds no delisted name -- the single reason
# every study in this programme has failed gate 5. `pit_panel.py` builds a
# survivorship-free, corporate-action-adjusted daily panel from the NSE bhavcopy
# archive and validates it return-for-return against the lake; these helpers let
# a study consume it in place of the lake with no other change.
#
# The panel is keyed one column per ENTITY (a company's continuous history across
# any ISIN changes), named `SYMBOL:first_isin`. The studies key on the lake's
# `NSE_EQ_<isin>` directory names and the earnings calendar joins on the ISIN in
# each filing, so every column is relabelled `NSE_EQ_<first_isin>` and a
# `NSE_EQ_<any_isin> -> NSE_EQ_<first_isin>` alias is exposed for callers to fold
# an event filed under a later ISIN onto its entity. One column per entity, not
# one per ISIN, so a split does not double-weight the cross-sectional mean.

PIT_PANEL_ROOT = Path("research/data/lake/reference/pit_panel")


def _pit_entity_maps(pit_root: Path) -> tuple[dict[str, str], dict[str, str]]:
    """`(entity_id -> NSE_EQ_<first_isin>, NSE_EQ_<any_isin> -> NSE_EQ_<first_isin>)`.

    The alias keeps the FIRST entity seen for an ISIN, so the handful of ISINs
    that a reassigned ticker shares between two companies resolve deterministically
    rather than by dict order.
    """
    rows = [
        json.loads(line)
        for line in (pit_root / "entities.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    entity_to_column: dict[str, str] = {}
    isin_alias: dict[str, str] = {}
    for row in rows:
        entity_id = str(row["entity_id"])
        first_isin = entity_id.split(":", 1)[1]
        column = f"NSE_EQ_{first_isin}"
        entity_to_column[entity_id] = column
        for isin in row.get("isins") or [first_isin]:
            isin_alias.setdefault(f"NSE_EQ_{isin}", column)
    return entity_to_column, isin_alias


def pit_isin_aliases(pit_root: Path = PIT_PANEL_ROOT) -> dict[str, str]:
    """`NSE_EQ_<any_isin> -> NSE_EQ_<entity_first_isin>` for folding filings that
    carry a post-split ISIN onto the entity's single panel column."""
    return _pit_entity_maps(pit_root)[1]


def _relabel_entities(panel: pd.DataFrame, entity_to_column: dict[str, str]) -> pd.DataFrame:
    """Rename entity columns to `NSE_EQ_<first_isin>`, merging any collision by
    first non-null (only the ~7 reassigned-ticker ISINs can collide)."""
    renamed = panel.rename(columns=entity_to_column)
    if renamed.columns.has_duplicates:
        renamed = renamed.T.groupby(level=0).first().T
    return renamed


def load_closes_pit(
    pit_root: Path = PIT_PANEL_ROOT, min_names_per_date: int = 20, end: Any = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The `(closes, frames)` pair `load_closes` returns, from the point-in-time
    panel instead of the lake.

    `closes` is back-adjusted daily closes, outer-joined, one column per entity
    named `NSE_EQ_<first_isin>`. `frames[name]` carries `close` (the same series)
    and a synthetic `volume` set to `turnover / close`, so that
    `per_leg_capacity_inr`'s `close * volume` reconstructs the real rupee turnover
    the bhavcopy archive records -- turnover is deliberately NOT corporate-action
    adjusted, and reconstructing it this way keeps the capacity figure honest
    while the price series stays adjusted for returns.
    """
    entity_to_column, _ = _pit_entity_maps(pit_root)
    closes = _relabel_entities(load_panel(pit_root / "adjusted_close.npz"), entity_to_column).sort_index()
    turnover = _relabel_entities(load_panel(pit_root / "turnover.npz"), entity_to_column)
    closes.index = closes.index.tz_localize(None) if closes.index.tz is not None else closes.index
    turnover = turnover.reindex(index=closes.index, columns=closes.columns)

    closes = closes[closes.notna().sum(axis=1) >= min_names_per_date]
    if end is not None:
        closes = closes[closes.index <= pd.Timestamp(end)]
    turnover = turnover.loc[closes.index]

    frames: dict[str, Any] = {}
    for name in closes.columns:
        close = closes[name].dropna()
        if close.empty:
            continue
        traded = turnover[name].reindex(close.index)
        volume = (traded / close.where(close > 0.0)).fillna(0.0)
        frames[name] = pd.DataFrame(
            {"open": close, "high": close, "low": close, "close": close, "volume": volume}
        )
    return closes, frames


def pit_notional_panel(
    pit_root: Path = PIT_PANEL_ROOT, min_names_per_date: int = 20, end: Any = None,
) -> pd.DataFrame:
    """A drop-in for `liquid_universe.load_panel(notional_panel.npz)`: traded
    rupee notional per session per name, from the point-in-time turnover panel,
    columns `NSE_EQ_<first_isin>`. `select_universe` reads `notna()` as "traded
    that session", which the bhavcopy turnover panel already encodes."""
    entity_to_column, _ = _pit_entity_maps(pit_root)
    turnover = load_panel(pit_root / "turnover.npz").rename(columns=entity_to_column)
    if turnover.columns.has_duplicates:
        turnover = turnover.T.groupby(level=0).sum(min_count=1).T
    turnover = turnover.sort_index()
    turnover.index = pd.to_datetime(turnover.index)
    if end is not None:
        turnover = turnover[turnover.index <= pd.Timestamp(end)]
    return turnover[turnover.notna().sum(axis=1) >= min_names_per_date]


# The last session a research run may read by default (MFT-165). The a2mom
# forward holdout is frozen from 2026-09-17; a study reading past it trains and
# tests on the only untouched data the programme has. Pass --end-date to
# reproduce a recorded run (the 2026-09-16 A2 documents end 2026-09-04).
RESEARCH_PANEL_END = "2026-09-16"


def add_end_date_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--end-date", default=RESEARCH_PANEL_END,
                        help="last session read from the PIT panel (default: the day before "
                             "the a2mom forward-holdout cutoff)")


def oos_selection_excess(outcome: Any, capital: float, closes: pd.DataFrame,
                         membership: pd.DataFrame) -> pd.Series:
    """Gate defect #17: a long-only book's NET return per out-of-sample rebalance
    period minus an equal-weighted hold of its own universe over the same bars.

    Its total return is ~0.95 correlated with that universe (a2mom, beta 1.09),
    so deflating the total return scores the universe, not the selection. The
    universe is charged no cost, which makes the excess conservative.
    """
    periods = period_returns(outcome.test_net_pnl, capital, outcome.test_rebalance_dates)
    excess: dict[pd.Timestamp, float] = {}
    for start, end, ret in periods.itertuples(index=False):
        universe = equal_weight_universe_returns(closes, membership, [start, end])
        if not universe.empty and np.isfinite(universe.iloc[0]):
            excess[start] = float(ret) - float(universe.iloc[0])
    return pd.Series(excess, dtype=float)


def daily_selection_excess(outcome: Any, capital: float, closes: pd.DataFrame,
                           membership: pd.DataFrame) -> pd.Series:
    """MFT-168/170: `oos_selection_excess` day by day, for the drawdown gate.

    Additive on fixed capital: the book's daily net P&L / capital, minus the
    universe bought equal-weight at each rebalance and held, whose daily P&L is
    sum_i w_i * (P_i(t) - P_i(t-1)) / P_i(start). Each period sums exactly to
    its `oos_selection_excess` value, so the gated path and the deflated series
    cannot disagree.
    """
    periods = period_returns(outcome.test_net_pnl, capital, outcome.test_rebalance_dates)
    book = outcome.test_net_pnl / capital
    parts: list[pd.Series] = []
    for start, end, _ in periods.itertuples(index=False):
        if start not in membership.index or start not in closes.index:
            continue
        members = [name for name in membership.columns[membership.loc[start].to_numpy()]
                   if name in closes.columns]
        first, last = closes.loc[start, members], closes.loc[end, members]
        usable = first.index[(first > 0.0) & np.isfinite(first) & np.isfinite(last)]
        if usable.empty:
            continue
        window = closes.loc[start:end, usable].ffill()
        universe = (window.diff().iloc[1:] / window.iloc[0]).mean(axis=1)
        days = book[(book.index > start) & (book.index <= end)]
        parts.append(days - universe.reindex(days.index).fillna(0.0))
    return pd.concat(parts) if parts else pd.Series(dtype=float)


def pit_panel_sha256(pit_root: Path = PIT_PANEL_ROOT) -> str:
    """One hash over the PIT panel files a study read. The panel is rebuilt by
    the weekday forward refresh and has changed history before (log, 2026-09-19:
    a2mom's early era moved 77.0 -> 76.7 bps/mo), so a document must say which
    panel it ran on (MFT-132 note, MFT-165)."""
    digest = hashlib.sha256()
    for name in ("adjusted_close.npz", "turnover.npz", "entities.jsonl"):
        digest.update((Path(pit_root) / name).read_bytes())
    return digest.hexdigest()


EXCESS_BASIS = ("net selection excess over an equal-weighted hold of the book's own "
                "universe, per rebalance period, out of sample")


def book_diagnostics(
    params: "MomentumParams",
    *,
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
) -> dict[str, Any]:
    """`instruments_held`, `universe_benchmark` and `era_stability` for one cell.

    Three gates went unanswered when A2 first ran, and all three are answerable
    from machinery that exists: `benchmarks.py` (built by A2c, which measured that
    ~860 bps/yr of A2b's "alpha" was an inherited breadth premium) and a plain
    split of the rebalance calendar.

    The benchmark question only has meaning for a LONG-ONLY book. A dollar-neutral
    book holds no net exposure to its universe, so "did it beat holding the
    universe" is not a question about it -- declared inapplicable with the reason,
    exactly as A8's neutral cells do, never left silent.
    """
    positions = momentum_positions(closes, membership, rebalances, params)
    dates = [d for d in rebalances if d in positions.index and d in closes.index]
    weights = {d: positions.loc[d][positions.loc[d] != 0.0] for d in dates}
    weights = {d: w for d, w in weights.items() if not w.empty}
    dates = [d for d in dates if d in weights]

    held = [len(w) for w in weights.values()]
    book = held_period_returns(closes, weights, dates)
    universe = equal_weight_universe_returns(closes, membership, dates)
    years = ((dates[-1] - dates[0]).days / 365.25) if len(dates) > 1 else 0.0

    out: dict[str, Any] = {
        "instruments_held": int(np.median(held)) if held else None,
        "instruments_held_min": int(min(held)) if held else None,
        "instruments_held_max": int(max(held)) if held else None,
    }

    if params.leg == "longonly":
        excess = selection_excess(book, universe, years=years)
        out["universe_benchmark"] = {
            "applicable": True,
            "benchmark": "equal-weighted hold of the book's own point-in-time universe, "
                         "rebalanced on the strategy's own dates",
            "book_annual_bps": round(excess.book_annual * 1e4, 1),
            "benchmark_annual_bps": round(excess.benchmark_annual * 1e4, 1),
            "excess_annual_bps": round(excess.excess_annual * 1e4, 1),
            "t_stat": round(excess.t_stat, 3),
            "n_periods": excess.n_periods,
        }
        series, statistic = (book - universe).dropna(), "monthly selection excess over the equal-weighted universe"
    else:
        out["universe_benchmark"] = {
            "applicable": False,
            "reason": "dollar-neutral long/short book: it carries no net exposure to its "
                      "universe, so a passive hold of that universe is not its alternative",
        }
        series, statistic = book.dropna(), "monthly book return (dollar-neutral, no benchmark)"

    # Gate 9: both halves the same sign, and the WEAKER must stand alone at
    # |t| >= 2.0. Split by period COUNT rather than by calendar midpoint, so the
    # two halves carry equal evidence rather than equal time.
    def era(chunk: pd.Series) -> dict[str, Any]:
        if len(chunk) < 2 or not np.isfinite(chunk.std(ddof=1)) or chunk.std(ddof=1) <= 0.0:
            return {"t_stat": None, "mean_bps": None, "n_periods": len(chunk)}
        t = float(chunk.mean() / (chunk.std(ddof=1) / np.sqrt(len(chunk))))
        return {"t_stat": round(t, 3), "mean_bps": round(float(chunk.mean()) * 1e4, 1),
                "n_periods": len(chunk)}

    half = len(series) // 2
    out["era_stability"] = {
        "applicable": True,
        "statistic": statistic,
        "early": era(series.iloc[:half]),
        "late": era(series.iloc[half:]),
        "boundary": str(series.index[half].date()) if half < len(series) else None,
    }
    return out


def run_cell(
    params: MomentumParams,
    *,
    closes: pd.DataFrame,
    frames: dict[str, Any],
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    capital: float,
    slippage_bps: float,
    n_splits: int,
    coefficients: dict[int, float],
    diagnostics: dict[str, Any] | None = None,
    point_in_time: bool = False,
) -> dict[str, Any]:
    outcome = run_purged_walk_forward(
        closes,
        make_momentum_signal(membership, rebalances, params),
        capital=capital,
        n_splits=n_splits,
        holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS,
        instrument_class=InstrumentClass.EQUITY_DELIVERY,
        slippage_bps=slippage_bps,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        warmup_bars=WARMUP_SESSIONS,
        per_instrument_trades=True,
        align_test_starts_to=rebalances,
    )
    excess = (oos_selection_excess(outcome, capital, closes, membership)
              if params.leg == "longonly" else None)

    # Capacity is bounded by the THINNEST leg, so handing it every name in the
    # lake would report the thinnest microcap -- a few rupees -- for a strategy
    # that never touches it. Only names the universe actually admits count.
    # Names admitted at the LAST rebalance, not every name ever admitted. A name
    # that was liquid in 2017 and collapsed since is still an ever-member, and
    # its full-sample median notional (INR 65k for the thinnest) describes a
    # period the strategy would not have held it. Capacity is what could be
    # traded now.
    current = membership.loc[rebalances[-1]] if len(rebalances) else membership.iloc[-1]
    member_frames = {name: frames[name] for name in membership.columns[current.to_numpy()]
                     if name in frames}
    document = build_evidence_document(
        alpha_name=params.label,
        outcome=outcome,
        frames=member_frames,
        capital=capital,
        signal_series=None,
        # One bar is one session; a monthly hold is ~21 of them.
        interval_minutes=375.0,
        point_in_time_data=point_in_time,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        observation_basis="rebalances",
        instruments_held=(diagnostics or {}).get("instruments_held"),
        universe_benchmark=(diagnostics or {}).get("universe_benchmark"),
        era_stability=(diagnostics or {}).get("era_stability"),
        deflation_series=excess,
        deflation_basis=EXCESS_BASIS if excess is not None else None,
        risk_daily_series=(daily_selection_excess(outcome, capital, closes, membership)
                           if excess is not None else None),
    )
    half_life_sessions, is_lower_bound = ic_half_life_sessions(coefficients)
    if half_life_sessions is not None:
        document["signal_half_life_minutes"] = float(half_life_sessions * 375.0)

    document["study"] = {
        "study": "A2 cross-sectional momentum, monthly rebalance",
        "grid_cells_declared": len(GRID),
        "prior_trials_this_programme": 31,
        "formation_months": params.formation_months,
        "skip_months": params.skip_months,
        "construction": params.construction,
        "leg": params.leg,
        "instrument_class": InstrumentClass.EQUITY_DELIVERY.value,
        "universe_source": "data.research.liquid_universe (point-in-time)",
        "universe_fingerprint": priced_universe_fingerprint(closes),
        "panel_columns_fingerprint": universe_fingerprint(list(closes.columns)),
        "universe_members_ever": int(membership.any(axis=0).sum()),
        "sessions": int(closes.shape[0]),
        "first_session": str(closes.index[0].date()),
        "last_session": str(closes.index[-1].date()),
        "gross_notional": capital,
        "slippage_bps": slippage_bps,
        "short_leg_requires_slb": params.leg == "neutral",
        # The IC curve is recorded in full so the half-life can be re-read, and
        # so a flat or negative curve is visible rather than hidden behind a
        # single number.
        "information_coefficients": {
            str(int(lag)): {
                "ic": round(float(row["ic"]), 5),
                "t_stat": round(float(row["t_stat"]), 3),
                "n_dates": int(row["n_dates"]),
            }
            for lag, row in coefficients.iterrows()
        },
        "ic_forward_sessions": IC_FORWARD_SESSIONS,
        "half_life_sessions": half_life_sessions,
        "half_life_is_lower_bound": is_lower_bound,
        "half_life_basis": "decay of the signal-to-forward-return rank correlation",
    }
    return document


def summarize(documents: Iterable[dict[str, Any]]) -> str:
    header = (f"{'cell':<34}{'rebal':>7}{'trips':>8}{'edge bps':>11}"
              f"{'test SR':>10}{'train SR':>10}{'retain':>9}")
    lines = [header, "-" * len(header)]
    for document in documents:
        walk_forward = document.get("walk_forward", {})
        train = float(walk_forward.get("train_sharpe") or 0.0)
        test = float(walk_forward.get("test_sharpe") or 0.0)
        retain = f"{test / train:>9.2f}" if train else f"{'n/a':>9}"
        edge = document.get("net_edge_bps")
        lines.append(
            f"{document['alpha_name']:<34}"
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
    parser.add_argument("--panel-cache", type=Path, default=Path("research/data/universe/notional_panel.npz"))
    parser.add_argument("--price-source", choices=("lake", "pit"), default="lake",
                        help="lake = Upstox candles (no delisted names); pit = the "
                             "survivorship-free pit_panel. Only 'pit' may assert "
                             "point_in_time_data.")
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--dry-run", action="store_true")
    add_end_date_argument(parser)
    args = parser.parse_args(argv)

    print(f"A2 declared grid: {len(GRID)} cells, all charged at equity_delivery")
    for (formation, skip), construction, leg in GRID:
        print(f"  {formation}-{skip}m  {construction:<10}{leg}")
    if args.dry_run:
        return 0

    pit = args.price_source == "pit"
    if pit:
        # Prices AND universe from the same survivorship-free panel. Taking the
        # universe from one source and prices from another would rank names the
        # price panel cannot hold.
        notional = pit_notional_panel(args.pit_root, end=args.end_date)
    else:
        notional = (
            load_panel(args.panel_cache) if args.panel_cache.exists()
            else build_notional_panel(args.lake_root)
        )
        if not args.panel_cache.exists() and not notional.empty:
            save_panel(notional, args.panel_cache)
    if notional.empty:
        print("no price panel found", file=sys.stderr)
        return 1

    membership = select_universe(notional, UniverseParams(target_size=args.target_size))
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                   if bool(membership.loc[d].any())])
    closes, frames = (load_closes_pit(args.pit_root, end=args.end_date) if pit
                      else load_closes(args.lake_root))
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)

    print(f"\npanel: {closes.shape[1]} instruments, {closes.shape[0]} sessions "
          f"({closes.index[0].date()} -> {closes.index[-1].date()})")
    print(f"universe: {int(membership.any(axis=0).sum())} names ever a member, "
          f"{len(rebalances)} rebalances, book INR {args.capital:,.0f}, "
          f"prices={args.price_source}")

    panel_hash = pit_panel_sha256(args.pit_root) if pit else None
    documents: list[dict[str, Any]] = []
    for lookback, construction, leg in GRID:
        params = MomentumParams(
            formation_months=lookback[0], skip_months=lookback[1],
            construction=construction, leg=leg, gross_notional=args.capital,
        )
        coefficients = information_coefficients(closes, membership, params, rebalances)
        diagnostics = book_diagnostics(params, closes=closes, membership=membership,
                                       rebalances=rebalances)
        document = run_cell(
            params, closes=closes, frames=frames, membership=membership,
            rebalances=rebalances, capital=args.capital,
            slippage_bps=args.slippage_bps, n_splits=args.n_splits,
            coefficients=coefficients, diagnostics=diagnostics, point_in_time=pit,
        )
        half_life, bound = ic_half_life_sessions(coefficients)
        ic0 = float(coefficients["ic"].iloc[0]); t0 = float(coefficients["t_stat"].iloc[0])
        shown = "none" if half_life is None else f"{half_life:.0f}{'+' if bound else ''}"
        print(f"  ran {params.label:<34} IC(lag 0)={ic0:+.4f} t={t0:+5.2f}  half-life={shown}")
        if pit:
            document["study"].update(pit_panel_sha256=panel_hash, panel_end=args.end_date)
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
