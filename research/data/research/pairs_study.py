#!/usr/bin/env python3
"""A4 -- same-sector pairs on the NIFTY 50 daily panel, 27-cell grid.

  screen     1%  5%  none      Engle-Granger significance, refit per split
  lookback   20  60  120       sessions in the rolling z-score window
  entry_z    1.5  2.0  2.5     standard deviations to enter on

WHY THIS MODULE EXISTS AT ALL

A4 was run in an earlier session and CLAUDE.md records its result -- including
`noscreen_lb20_z20` at +11.52 bps over 2,229 round trips, 5/7 gates and
`MORE_RESEARCH`, the only candidate in this repo ever to clear `REJECT`. But the
study that produced it was never committed: `pairs_signal.py` holds the signal
and the screen, and nothing holds the grid, the sector map, or the evidence
documents. **That result was therefore not reproducible**, which for the repo's
best candidate is the worst place to have a gap.

The numbers this produces will not match the recorded ones exactly. The earlier
run used 58 same-sector pairs and the grouping below yields a different count,
because the grouping itself was never written down. Treat the figures here as
the reproducible ones and the earlier note as superseded.

THE HALF-LIFE GATE, WHICH WAS THE OTHER HALF OF THE GAP

A4 failed `signal_half_life` because the portfolio path did not compute one --
the field was absent, and the ranker reads an absent field as a failure. That
was a missing measurement being scored as a failed test, which are different
things. `portfolio_half_life_bars` now measures it properly: each traded pair
tested on its own with the Dickey-Fuller guard, the book's figure the median
over the pairs that demonstrably revert, and None if fewer than half of them do.

Note this can make things WORSE, and that is correct. A `noscreen` cell trades
every declared pair whether or not its spread is stationary; if most are random
walks the honest answer is that the book has no reversion horizon, and the gate
should fail for that reason rather than for a blank field.

SECTORS ARE A PRIOR, AND THEY ARE DECLARED HERE RATHER THAN SEARCHED

Screening all C(50,2) = 1,225 pairs and keeping the best is how spurious
cointegration gets discovered. Restricting to same-sector pairs is what makes
the search small and defensible, and the grouping below is the standard NSE
sector classification written down once, before any backtest runs.
"""

from __future__ import annotations

import argparse
import itertools
import sys
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_LAKE_ROOT,
    DEFAULT_SLIPPAGE_BPS,
    TRADING_DAYS_PER_YEAR,
    build_evidence_document,
    capacity_inr,
    load_bars,
    run_portfolio_walk_forward,
    write_evidence_document,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.overnight_study import (  # noqa: E402
    load_universe_file,
    priced_universe_fingerprint,
    universe_fingerprint,
)
from data.research.pairs_signal import (  # noqa: E402
    PairsParams,
    make_pairs_signal,
    portfolio_half_life_bars,
    screen_cointegrated_pairs,
)

# Standard NSE sector classification for the 50-name daily universe, declared
# before any backtest runs. Names with no same-sector peer in this universe
# (BEL, INDIGO, BHARTIARTL, ETERNAL) generate no pairs and are simply absent.
SECTORS: dict[str, tuple[str, ...]] = {
    "banks": ("HDFCBANK", "ICICIBANK", "SBIN", "AXISBANK", "KOTAKBANK"),
    "finserv": ("BAJFINANCE", "BAJAJFINSV", "SHRIRAMFIN", "JIOFIN", "HDFCLIFE", "SBILIFE"),
    "it": ("TCS", "INFY", "HCLTECH", "WIPRO", "TECHM"),
    "auto": ("MARUTI", "M&M", "EICHERMOT", "BAJAJ-AUTO", "TMPV"),
    "pharma": ("SUNPHARMA", "CIPLA", "DRREDDY", "APOLLOHOSP", "MAXHEALTH"),
    "metals": ("TATASTEEL", "JSWSTEEL", "HINDALCO"),
    "consumer": ("HINDUNILVR", "ITC", "NESTLEIND", "TATACONSUM", "TITAN", "TRENT"),
    "energy": ("RELIANCE", "ONGC", "COALINDIA"),
    "power": ("NTPC", "POWERGRID"),
    "materials": ("ULTRACEMCO", "GRASIM", "ASIANPAINT"),
    "infra": ("LT", "ADANIPORTS", "ADANIENT"),
}

SCREENS: tuple[float | None, ...] = (0.01, 0.05, None)
LOOKBACKS: tuple[int, ...] = (20, 60, 120)
ENTRY_Z: tuple[float, ...] = (1.5, 2.0, 2.5)

GRID: list[tuple[float | None, int, float]] = [
    (screen, lookback, entry)
    for screen in SCREENS
    for lookback in LOOKBACKS
    for entry in ENTRY_Z
]

# A session is kept if at least this many of the fifty names printed. Guards
# against a stray date that only one instrument carries, without letting a late
# listing truncate the panel.
MIN_NAMES_PER_SESSION = 20

# A pair is held for days to weeks, so training must stop well before the test
# window opens or a training label reaches across the boundary.
HOLDING_BARS = 20
EMBARGO_BARS = 5
N_SPLITS = 5

# A1 through A2c, every cell of every grid, excluding A4's own earlier
# unreproducible run. Carried into each document so the deflated Sharpe is
# corrected against the honest count.
PRIOR_TRIALS = 79


def label_for(screen: float | None, lookback: int, entry: float) -> str:
    tag = "noscreen" if screen is None else f"screen{int(screen * 100)}"
    return f"a4pairs_{tag}_lb{lookback}_z{int(entry * 10)}"


def sector_pairs(available: set[str], symbol_of: dict[str, str]) -> list[tuple[str, str]]:
    """Every within-sector combination whose both legs are in the panel.

    Built from the declared groups rather than from correlations measured in the
    data -- the whole point of the sector prior is that it is chosen without
    looking at how the spreads behaved.
    """
    key_of = {symbol: key for key, symbol in symbol_of.items()}
    pairs: list[tuple[str, str]] = []
    for members in SECTORS.values():
        present = [key_of[s] for s in members if s in key_of and key_of[s] in available]
        pairs.extend(itertools.combinations(sorted(present), 2))
    return pairs


def run_cell(
    screen: float | None,
    lookback: int,
    entry: float,
    *,
    closes: pd.DataFrame,
    frames: dict[str, Any],
    pairs: list[tuple[str, str]],
    capital: float,
    slippage_bps: float,
    n_splits: int,
) -> dict[str, Any]:
    params = PairsParams(
        lookback_bars=lookback, entry_z=entry,
        exit_z=0.5, stop_z=4.0, gross_notional=capital,
    )

    def screen_fn(train_frame: pd.DataFrame) -> list[tuple[str, str]]:
        if screen is None:
            return pairs
        return screen_cointegrated_pairs(train_frame, pairs, significance=screen)

    outcome = run_portfolio_walk_forward(
        closes,
        pairs,
        lambda left, right: make_pairs_signal(left, right, params),
        capital=capital,
        screen_fn=screen_fn,
        n_splits=n_splits,
        holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS,
        warmup_bars=lookback + 5,
        instrument_class=InstrumentClass.EQUITY_DELIVERY,
        slippage_bps=slippage_bps,
        bars_per_year=TRADING_DAYS_PER_YEAR,
    )

    # The half-life is measured over the pairs the book ACTUALLY TRADED, not the
    # declared universe. A 1% screen that admits four pairs must be judged on
    # those four; scoring it on all eighty-three would describe a book that was
    # never run.
    traded = [tuple(unit.split("|", 1)) for unit in outcome.active_units]
    traded = [(left, right) for left, right in traded if left and right]
    half_life_bars, half_life_detail = portfolio_half_life_bars(closes, traded or pairs)

    document = build_evidence_document(
        alpha_name=label_for(screen, lookback, entry),
        outcome=outcome,
        frames=frames,
        capital=capital,
        signal_series=None,
        interval_minutes=375.0,
        point_in_time_data=False,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        observation_basis="trades",
    )
    if half_life_bars is not None:
        document["signal_half_life_minutes"] = float(half_life_bars * 375.0)

    document["study"] = {
        "study": "A4 same-sector pairs, NIFTY 50 daily panel",
        "grid_cells_declared": len(GRID),
        "prior_trials_this_programme": PRIOR_TRIALS,
        "screen_significance": screen,
        "lookback_sessions": lookback,
        "entry_z": entry,
        "exit_z": params.exit_z,
        "stop_z": params.stop_z,
        "instrument_class": InstrumentClass.EQUITY_DELIVERY.value,
        "declared_pairs": len(pairs),
        "pairs_traded": len(traded),
        "sector_groups": {name: list(members) for name, members in SECTORS.items()},
        "universe_fingerprint": priced_universe_fingerprint(closes),
        "panel_columns_fingerprint": universe_fingerprint(list(closes.columns)),
        "sessions": int(closes.shape[0]),
        "first_session": str(closes.index[0].date()),
        "last_session": str(closes.index[-1].date()),
        "gross_notional": capital,
        "slippage_bps": slippage_bps,
        "half_life_sessions": half_life_bars,
        "supersedes": "the earlier uncommitted A4 run recorded in CLAUDE.md, "
                      "whose sector grouping was never written down",
        **half_life_detail,
    }
    return document


def summarize(documents: Iterable[dict[str, Any]]) -> str:
    header = (f"{'cell':<30}{'pairs':>7}{'trips':>7}{'edge bps':>10}"
              f"{'test SR':>9}{'retain':>8}{'half-life':>11}{'stat frac':>10}")
    lines = [header, "-" * len(header)]
    for document in documents:
        walk_forward = document.get("walk_forward", {})
        train = float(walk_forward.get("train_sharpe") or 0.0)
        test = float(walk_forward.get("test_sharpe") or 0.0)
        study = document["study"]
        half = study.get("half_life_sessions")
        edge = document.get("net_edge_bps")
        edge_text = f"{edge:.2f}" if edge is not None else "n/a"
        lines.append(
            f"{document['alpha_name']:<30}"
            f"{study['pairs_traded']:>7}"
            f"{document.get('round_trips', 0):>7}"
            f"{edge_text:>10}"
            f"{test:>9.2f}"
            f"{(f'{test / train:.2f}' if train else 'n/a'):>8}"
            f"{(f'{half:.1f}' if half is not None else 'none'):>11}"
            f"{study['stationary_fraction']:>10.2f}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--universe-file", type=Path,
                        default=Path("research/data/universe/nifty50_daily_universe.txt"))
    parser.add_argument("--capital", type=float, default=50_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--n-splits", type=int, default=N_SPLITS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    instruments = load_universe_file(args.universe_file)
    symbol_of = _symbols_for(instruments)
    pairs = sector_pairs(set(instruments), symbol_of)

    print(f"A4 declared grid: {len(GRID)} cells over {len(pairs)} same-sector pairs")
    for name, members in SECTORS.items():
        present = [s for s in members if s in symbol_of.values()]
        if len(present) >= 2:
            print(f"  {name:<11}{len(present)} names -> {len(present) * (len(present) - 1) // 2} pairs")
    if args.dry_run:
        return 0

    frames = load_bars(instruments, lake_root=args.lake_root, unit="days", interval=1)
    closes = pd.DataFrame(
        {name: frame["close"] for name, frame in frames.items() if not frame.empty}
    ).sort_index()
    if closes.index.tz is not None:
        closes.index = closes.index.tz_localize(None)
    # OUTER join, deliberately. `align_closes` inner-joins because a pair can
    # only act on bars where both its legs traded -- true for ONE pair, and
    # ruinous for a fifty-name panel: JIOFIN listed 2023-08-21, and requiring
    # every name to be present truncates 2,725 sessions to 752 for every pair,
    # including the ones with eleven years of common history. Each pair's
    # backtest sees only its own two columns, and a bar where either leg is
    # missing yields a non-finite z-score, which `positions_from_zscore` already
    # treats as flat.
    closes = closes[closes.notna().sum(axis=1) >= MIN_NAMES_PER_SESSION]
    if closes.empty:
        print("no daily bars for the declared universe", file=sys.stderr)
        return 1

    pairs = [(l, r) for l, r in pairs if l in closes.columns and r in closes.columns]
    print(f"\npanel: {closes.shape[1]} names, {closes.shape[0]} sessions "
          f"({closes.index[0].date()} -> {closes.index[-1].date()}), {len(pairs)} pairs")

    documents: list[dict[str, Any]] = []
    for screen, lookback, entry in GRID:
        document = run_cell(
            screen, lookback, entry, closes=closes, frames=frames, pairs=pairs,
            capital=args.capital, slippage_bps=args.slippage_bps, n_splits=args.n_splits,
        )
        study = document["study"]
        print(f"  ran {document['alpha_name']:<30}"
              f"traded {study['pairs_traded']:>3} pairs, "
              f"{study['pairs_with_demonstrable_half_life']:>3} reverting")
        write_evidence_document(document, out_dir=args.out_dir)
        documents.append(document)

    print("\n" + summarize(documents))
    print(f"\ncapacity INR {capacity_inr(frames):,.0f} (thinnest of {len(frames)} names)")
    return 0


def _symbols_for(instrument_keys: list[str]) -> dict[str, str]:
    """Instrument key -> trading symbol, from the instrument master.

    Needed because the universe file holds ISIN-based keys while the sector
    groups are written in symbols, which is the only form a human can check.
    """
    import json

    path = Path("research/data/reference_data/instruments.json")
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    rows = payload if isinstance(payload, list) else next(iter(payload.values()))
    by_isin = {
        row["isin"]: row["symbol"]
        for row in rows
        if row.get("segment") == "NSE_EQ" and row.get("type") == "EQ" and row.get("isin")
    }
    out: dict[str, str] = {}
    for key in instrument_keys:
        symbol = by_isin.get(key.replace("NSE_EQ_", "").replace("NSE_EQ|", ""))
        if symbol:
            out[key] = symbol
    return out


if __name__ == "__main__":
    raise SystemExit(main())
