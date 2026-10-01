#!/usr/bin/env python3
"""A13 -- cross-sectional INTRADAY reversal on a wide universe.

ONE PRE-DECLARED CELL. Everything below the "DECLARED CONFIGURATION" heading is
fixed before any data is read, and nothing in it may be changed after seeing a
result. Move 1c and A8b both established that this is what makes a null
informative rather than a surprise to be explained away.

WHY THIS IS THE ONE UNTESTED CLASS

`CLAUDE.md` records that the daily lake holds 2,442 names while the minute lake
held **twelve**, and that A3b -- the only minute-bar study ever run here -- ran on
**eight**. A cross-sectional signal computed over eight names is not a
cross-section; it is a handful of correlated bets wearing a portfolio's clothes.
So no cross-sectional intraday strategy has ever been TESTABLE on this desk. That
is an untested hypothesis, not a negative result, and the 875-name minute lake is
what closes it.

WHAT IS BEING TESTED, AND HOW IT DIFFERS FROM A3

A3 faded the OVERNIGHT GAP and entered at the opening print. It was the only
thing in the programme ever to come out net-positive (+9.14 bps) -- and A3b then
showed the entire effect lives in the first five minutes, where the spread
assumption is least defensible and which candles cannot separate from bid-ask
bounce.

This deliberately does not go near that. The signal is formed from a purely
INTRADAY window that begins well after the open, so the overnight gap is excluded
by construction rather than by argument. The mechanism under test is different
too: not the gap unwinding, but **intraday liquidity pressure** -- a large buyer
pushing a name up during the session, with that pressure reverting once they are
done. Fading it is being paid to provide liquidity, and it is a real documented
effect in other markets.

THE PREDICTION, RECORDED BEFORE THE RUN

**Gross positive but small; net negative. Expected verdict: REJECT.**

Three reasons, and I expect the first to dominate:

1. **The cost floor has killed every per-session strategy this desk has tested.**
   Thirty-one cells died on the 4.00 bps intraday round trip, and the hurdle is
   >10 bps. An intraday reversal over a few hours would have to be unusually
   strong to clear that, and nothing suggests it is.
2. **A3b is evidence against, and it should be read as such.** It tested entries
   at 09:15/09:20/09:30/09:45/10:00 and found no gross edge left after 09:20. A
   mid-session entry is a different signal on a much wider cross-section, so it
   is not the same test -- but it is the nearest thing to one, and it failed.
3. **A3's multi-day reversal cells were uniformly negative** (-4.57 to -6.42 bps),
   so reversal is not a free win at every horizon in this market.

The reason to run it anyway is that width is the variable that was never
available. Ranking the top decile of five hundred names is a different statistical
object from ranking eight, and if the effect exists at all this is the only
configuration in which it could have been seen. Being wrong about the sign would
be the interesting outcome.

WHAT WOULD MAKE THIS INTERESTING RATHER THAN JUST NEGATIVE

A gross edge materially above 10 bps that dies only on cost would say the effect
is real and needs a cheaper instrument, which is a different conclusion from "no
effect". Move 1 measured exactly that situation in MCX. A gross edge near zero
says the class is closed and the desk should stop calling itself mid-frequency.

DECLARED CONFIGURATION -- nothing here may be tuned after seeing a result
========================================================================

    bar interval     15 minutes. NOT a memory compromise: the cost floor supports
                     ~4 round trips a session in cash equity, so 25 buckets
                     already offer more decision points than the economics can
                     use. 1-minute would be a finer grid over the same tradable
                     opportunity set.
    formation        11:00 -> 13:00 return. Purely intraday: it starts long after
                     the open so the overnight gap is excluded by construction,
                     and A3/A3b already own the gap.
    entry            13:00, at that bucket's close, earned from the next bar. A
                     15-minute bucket is labelled by its start (`bar_backtester.
                     resample_intraday`'s left-labelled convention), so this
                     close is really the last print in [13:00, 13:15) -- a
                     uniform ~14-minute shift with no lookahead, since formation
                     and entry shift together.
    exit             15:00. FIXED 2026-09-22: originally declared as "15:15,
                     before the closing auction", but a 15-minute bucket's close
                     is its LAST print, not a price at its label -- the "15:15"
                     bucket's close WAS the 15:29/15:39 closing print this cell
                     was meant to avoid. The 15:00 bucket (close = last print in
                     [15:00, 15:15)) is the one that is genuinely before it. The
                     book is flat by the bell either way, so this is an INTRADAY
                     cost, never delivery.
    construction     "quintile" -- trade the tails, not the whole cross-section.
                     Chosen because it is the construction whose capacity is
                     honest: a z-scored book stakes rupees on names near the mean
                     that no desk would trade.
    direction        -1.0 (reversal: buy what fell, sell what rose).
    universe         the minute lake's own names, the 875 in
                     `research/data/universe/intraday_backfill_universe.txt`. That list is a
                     static recent snapshot, NOT point-in-time: 870 of 875 still print, and
                     127 PIT liquid-500 members since 2022 are missing (MFT-198). Survivorship
                     cannot rescue a gross edge of ~1 bps against a 10 bps hurdle.
    min names        200 live in the cross-section, or the bar is skipped. A
                     cross-sectional signal over a handful of names is not a
                     cross-section, whatever the arithmetic returns.
    cost             EQUITY_INTRADAY plus `DEFAULT_SLIPPAGE_BPS` per side. The
                     slippage figure is an ASSUMPTION -- this desk has no quote
                     data -- so a sweep is reported as a sensitivity, and a result
                     that survives only at the optimistic end is not a result.
    purge/embargo    ONE SESSION each, declared in sessions and converted by the
                     panel. `holding_bars=1` would be fifteen minutes here and
                     would not span a single overnight.

GATES 8 AND 9 FAIL ON SILENCE, so both are answered explicitly:

  * `universe_benchmark`: declared INAPPLICABLE. The book is dollar-neutral by
    construction and flat by the bell, so it holds no directional claim on the
    universe and a passive hold is not the comparison. This is the same
    declaration A8's neutral cells make, and the reason is recorded rather than
    assumed.
  * `era_stability`: measured on both halves of the sample, not asserted. The
    minute lake starts 2022-01, so the halves are roughly 2022-01..2024-04 and
    2024-04..2026-09.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_SLIPPAGE_BPS,
    InstrumentClass,
    build_evidence_document,
    load_resampled_panels,
    run_purged_walk_forward,
    signal_half_life_bars,
    write_evidence_document,
)
from data.research.intraday_panel import rebalance_rows  # noqa: E402
from data.research.reversal_signal import (  # noqa: E402
    TAIL_FRACTION,
    cross_sectional_weights,
    relative_log_price,
)

LAKE_ROOT = Path("research/data/lake/normalized/market_data")
UNIVERSE_FILE = Path("research/data/universe/intraday_backfill_universe.txt")

# --- the declared cell; see the module docstring -----------------------------
ALPHA_NAME = "a13xsrev_15m_1300_quintile"
BAR_MINUTES = 15
FORMATION_START = "11:00"
ENTRY_TIME = "13:00"
EXIT_TIME = "15:00"  # was "15:15" -- see the module docstring's FIXED 2026-09-22 note
CONSTRUCTION = "quintile"
DIRECTION = -1.0
MIN_NAMES = 200
HOLDING_SESSIONS = 1.0
EMBARGO_SESSIONS = 1.0
GROSS_NOTIONAL = 5_000_000.0
SLIPPAGE_SWEEP_BPS = (1.0, 2.0, 4.0, 6.0, 10.0)

# 15-minute bars over a 6.25-hour session, 252 sessions a year.
BARS_PER_SESSION = 25
BARS_PER_YEAR = BARS_PER_SESSION * 252


def universe(path: Path = UNIVERSE_FILE) -> list[str]:
    return [line.strip().replace("|", "_").replace(" ", "_")
            for line in path.read_text().splitlines() if line.strip()]


def formation_returns(closes: pd.DataFrame) -> pd.Series | pd.DataFrame:
    """Return from FORMATION_START to ENTRY_TIME, on the entry bar of each session.

    Both legs are taken from the SAME session, so no value ever crosses the
    overnight gap -- which is the whole point of starting the window at 11:00
    rather than at the open.
    """
    stamps = pd.DatetimeIndex(closes.index)
    at_start = closes[rebalance_rows(closes.index, (FORMATION_START,)).to_numpy()]
    at_entry = closes[rebalance_rows(closes.index, (ENTRY_TIME,)).to_numpy()]
    start_by_session = at_start.set_axis(pd.DatetimeIndex(at_start.index).normalize())
    entry_by_session = at_entry.set_axis(pd.DatetimeIndex(at_entry.index).normalize())
    common = start_by_session.index.intersection(entry_by_session.index)
    out = entry_by_session.loc[common] / start_by_session.loc[common] - 1.0
    return out


def make_signal(closes: pd.DataFrame):
    """`signal_fn(full, train)` for `run_purged_walk_forward`.

    Nothing is estimated from the data, so the training slice is unused -- the
    ranking is a pure function of each session's own formation window. That is
    deliberate: a parameter-free cell cannot be quietly fitted, which is what
    made Move 1c's null readable.
    """
    ret = formation_returns(closes)
    entry_mask = rebalance_rows(closes.index, (ENTRY_TIME,))

    def signal_fn(full: pd.DataFrame, _train: pd.DataFrame) -> pd.DataFrame:
        target = pd.DataFrame(0.0, index=full.index, columns=full.columns)
        live = 0
        for stamp in full.index:
            if not bool(entry_mask.get(stamp, False)):
                continue
            session = pd.Timestamp(stamp).normalize()
            if session not in ret.index:
                continue
            row = ret.loc[session].reindex(full.columns)
            weights = cross_sectional_weights(
                row, CONSTRUCTION, min_names=MIN_NAMES, direction=DIRECTION)
            if weights.abs().sum() == 0.0:
                continue
            target.loc[stamp] = weights * GROSS_NOTIONAL
            live += 1
        # Hold from entry until the exit bucket, then flat. `run_backtest` earns
        # a position set at t over bar t+1, so the exit row carrying zero is what
        # squares the book off before the bell.
        #
        # The forward-fill is grouped BY SESSION, which is what makes an overnight
        # hold structurally impossible rather than merely intended. A global ffill
        # would carry the last session's book into the next one on any day whose
        # exit bar failed to print -- and that silently reprices the whole study
        # from intraday (4.00 bps) to DELIVERY (22.70 bps), a 5.7x error in the
        # flattering direction.
        session_of = pd.DatetimeIndex(target.index).normalize()
        held = target.replace(0.0, np.nan).groupby(session_of).ffill()
        # Flat at the exit bucket and anywhere after it in the session.
        after_exit = np.array([t.time() >= pd.Timestamp(EXIT_TIME).time()
                               for t in pd.DatetimeIndex(held.index)])
        held.loc[after_exit] = 0.0
        return held.fillna(0.0)

    return signal_fn


# ---------------------------------------------------------------------------
# Evidence. Everything below produces the fields the nine gates consume; none of
# it changes the declared cell.
# ---------------------------------------------------------------------------


def holding_returns(closes: pd.DataFrame) -> pd.DataFrame:
    """Return from ENTRY_TIME to EXIT_TIME, indexed by session.

    The outcome the book actually earns, and the counterpart to
    `formation_returns`. Both legs come from the same session, so this never
    crosses the overnight gap either.
    """
    at_entry = closes[rebalance_rows(closes.index, (ENTRY_TIME,)).to_numpy()]
    at_exit = closes[rebalance_rows(closes.index, (EXIT_TIME,)).to_numpy()]
    entry_by_session = at_entry.set_axis(pd.DatetimeIndex(at_entry.index).normalize())
    exit_by_session = at_exit.set_axis(pd.DatetimeIndex(at_exit.index).normalize())
    common = entry_by_session.index.intersection(exit_by_session.index)
    return exit_by_session.loc[common] / entry_by_session.loc[common] - 1.0


def quintile_spread_bps(closes: pd.DataFrame) -> pd.Series:
    """Per-session GROSS bps the declared construction would have earned.

    The effect itself, measured directly rather than by re-running the book --
    which is how A8 measured its own era stability, and it is both cheaper and a
    cleaner question: does the EFFECT survive, not did this one construction
    happen to capture it.
    """
    formation = formation_returns(closes)
    holding = holding_returns(closes)
    sessions = formation.index.intersection(holding.index)
    out: dict[pd.Timestamp, float] = {}
    for session in sessions:
        f = formation.loc[session]
        h = holding.loc[session]
        both = f.notna() & h.notna()
        if int(both.sum()) < MIN_NAMES:
            continue
        f, h = f[both], h[both]
        # The SAME positional cut `cross_sectional_weights` uses for
        # `construction="quintile"`, deliberately not a value-based
        # `rank(pct=True) > 0.8`. The two differ whenever the formation returns
        # tie: the positional rule always fills both tails, the value rule can
        # empty them. Gate 9 has to measure the effect the book actually trades,
        # so this must track that construction rather than resemble it.
        take = max(1, int(round(f.size * TAIL_FRACTION)))
        ordered = f.sort_values()
        bottom, top = h.loc[ordered.index[:take]], h.loc[ordered.index[-take:]]
        if top.empty or bottom.empty:
            continue
        # DIRECTION = -1 means the book is long the losers and short the winners,
        # so its gross return is bottom-minus-top.
        out[session] = DIRECTION * float(top.mean() - bottom.mean()) * 10_000.0
    return pd.Series(out).sort_index()


def _t_stat(values: pd.Series) -> tuple[float, float, int]:
    n = int(values.size)
    if n < 2:
        return 0.0, 0.0, n
    mean = float(values.mean())
    sd = float(values.std(ddof=1))
    if sd <= 0.0:
        return mean, 0.0, n
    return mean, mean / (sd / np.sqrt(n)), n


def era_stability_measure(closes: pd.DataFrame) -> dict:
    """Gate 9. Split the sessions in half by date and measure each half alone.

    Silence fails this gate, so it is measured rather than declared. The halves
    are cut on the SESSION COUNT rather than the calendar midpoint, so each era
    carries the same number of observations and a thin stretch of the lake
    cannot make one era look weak purely by holding fewer decisions.
    """
    spread = quintile_spread_bps(closes)
    if spread.size < 4:
        return {"applicable": True, "statistic": "insufficient sessions to split"}
    midpoint = spread.size // 2
    early, late = spread.iloc[:midpoint], spread.iloc[midpoint:]
    early_mean, early_t, early_n = _t_stat(early)
    late_mean, late_t, late_n = _t_stat(late)
    return {
        "applicable": True,
        "statistic": ("gross quintile spread per session, bps, of the declared "
                      "construction (formation 11:00->13:00, held 13:00->15:00)"),
        "early": {"mean_bps": round(early_mean, 3), "t_stat": round(early_t, 3),
                  "sessions": early_n, "first": str(early.index[0].date()),
                  "last": str(early.index[-1].date())},
        "late": {"mean_bps": round(late_mean, 3), "t_stat": round(late_t, 3),
                 "sessions": late_n, "first": str(late.index[0].date()),
                 "last": str(late.index[-1].date())},
    }


def capacity_frames(notional: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Minimal per-name frames for `capacity_inr`, built from the daily-notional
    panel the loader already returns.

    `per_leg_capacity_inr` needs only the product `close * volume` grouped by
    date, which IS daily notional -- so setting close to 1.0 and volume to the
    measured notional reproduces its arithmetic exactly. This is not an
    approximation; it exists because holding 875 full OHLCV frames in memory is
    the thing `load_resampled_panels` was written to avoid.
    """
    frames: dict[str, pd.DataFrame] = {}
    for name in notional.columns:
        series = notional[name].dropna()
        series = series[series > 0]
        if series.empty:
            continue
        frames[name] = pd.DataFrame(
            {"close": 1.0, "volume": series.to_numpy()},
            index=pd.DatetimeIndex(series.index))
    return frames


def median_half_life_sessions(closes: pd.DataFrame) -> float | None:
    """Median per-name half-life of the cross-sectional relative log price,
    sampled once per session at the entry bar.

    Sampled at the entry bar rather than over every 15-minute bucket because the
    book decides once a session, so a session is the unit whose persistence the
    holding period has to match. CLAUDE.md records that the relative log price is
    the RIGHT series here -- feeding a return series to an AR(1) half-life is a
    category error when the hypothesis is reversal, because reversal implies a
    negative coefficient and no exponential decay exists to find.

    Median rather than mean, and None when fewer than half the names reject the
    unit-root null: a mean over the survivors would report the half-life of only
    the names that happened to be stationary.
    """
    at_entry = closes[rebalance_rows(closes.index, (ENTRY_TIME,)).to_numpy()]
    if at_entry.empty:
        return None
    relative = relative_log_price(at_entry)
    lives = [life for column in relative.columns
             if (life := signal_half_life_bars(relative[column].dropna())) is not None]
    if len(lives) < max(1, relative.shape[1] // 2):
        return None
    return float(np.median(lives))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=LAKE_ROOT)
    parser.add_argument("--universe-file", type=Path, default=UNIVERSE_FILE)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=GROSS_NOTIONAL)
    parser.add_argument("--n-splits", type=int, default=5)
    parser.add_argument("--limit-names", type=int, default=0,
                        help="Load only the first N names. FOR SMOKE TESTS ONLY -- a "
                             "partial universe is a different study than the declared one.")
    parser.add_argument("--workers", type=int, default=4,
                        help="parallel panel decode. Output is bit-identical to "
                             "workers=1 (pinned by test_parallel_loading_is_bit_"
                             "identical_to_serial), so this changes the study's "
                             "RUNTIME and not the study. Default 4 rather than 8: "
                             "each worker holds one instrument's full minute frame, "
                             "and this machine has ~5 GB free.")
    parser.add_argument("--cache-dir", type=Path,
                        default=Path("research/data/lake/cache/panels"),
                        help="reuse the resampled panel across runs; the key "
                             "includes every source file's size and mtime, so a "
                             "backfill invalidates it")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print the declared configuration and exit, touching no data.")
    args = parser.parse_args(argv)

    names = universe(args.universe_file)
    declared = {
        "alpha_name": ALPHA_NAME, "bar_minutes": BAR_MINUTES,
        "formation": f"{FORMATION_START} -> {ENTRY_TIME}", "entry": ENTRY_TIME,
        "exit": EXIT_TIME, "construction": CONSTRUCTION, "direction": DIRECTION,
        "min_names": MIN_NAMES, "universe_size": len(names),
        "purge_sessions": HOLDING_SESSIONS, "embargo_sessions": EMBARGO_SESSIONS,
        "gross_notional": GROSS_NOTIONAL,
        "prediction": "gross positive but small, net negative; expected REJECT",
    }
    if args.dry_run:
        print(json.dumps(declared, indent=2, sort_keys=True))
        return 0

    if args.limit_names:
        names = names[: args.limit_names]
    print(f"loading {len(names)} names at {BAR_MINUTES}-minute ...", flush=True)
    closes, notional = load_resampled_panels(
        names, minutes=BAR_MINUTES, lake_root=args.lake_root, min_bars=1000,
        workers=args.workers,
        cache_dir=None if args.no_cache else args.cache_dir)
    if closes.empty:
        print(json.dumps({"error": "no data loaded"}), file=sys.stderr)
        return 1

    live = closes.notna().sum(axis=1)
    closes = closes[live >= MIN_NAMES]
    print(f"panel {closes.shape[0]:,} bars x {closes.shape[1]} names, "
          f"{closes.index.min()} .. {closes.index.max()}", flush=True)
    if closes.empty:
        print(json.dumps({"error": f"no bar had {MIN_NAMES} live names"}), file=sys.stderr)
        return 1

    signal_fn = make_signal(closes)
    signal_frame = signal_fn(closes, closes)
    outcome = run_purged_walk_forward(
        closes, signal_fn, capital=args.capital, n_splits=args.n_splits,
        holding_sessions=HOLDING_SESSIONS, embargo_sessions=EMBARGO_SESSIONS,
        instrument_class=InstrumentClass.EQUITY_INTRADAY,
        slippage_bps=DEFAULT_SLIPPAGE_BPS, bars_per_year=BARS_PER_YEAR,
        per_instrument_trades=True)

    # Distinct SESSIONS in the test window, not `test_rebalances`. The book
    # changes on two bars a session -- the 13:00 entry and the 15:00 exit -- but
    # the exit is mechanical, fixed in the declaration before any data was seen.
    # Counting it would report two decisions where one was made. This is the one
    # override `build_evidence_document` permits, and it is downward, so it is
    # stated rather than assumed.
    decision_dates = 0
    if not outcome.test_net_pnl.empty:
        decision_dates = int(pd.DatetimeIndex(outcome.test_net_pnl.index).normalize().nunique())

    entry_rows = signal_frame[rebalance_rows(signal_frame.index, (ENTRY_TIME,)).to_numpy()]
    held_per_session = (entry_rows != 0).sum(axis=1)
    instruments_held = int(held_per_session[held_per_session > 0].mean()) if (
        held_per_session > 0).any() else 0

    document = build_evidence_document(
        alpha_name=ALPHA_NAME,
        outcome=outcome,
        frames=capacity_frames(notional),
        capital=args.capital,
        signal_series=None,
        interval_minutes=float(BAR_MINUTES),
        # The UNIVERSE is point-in-time -- 875 names selected on trailing
        # liquidity as of each date -- but the PRICES are not. They come from the
        # Upstox minute lake, which is built from the live instrument master and
        # therefore holds no delisted name. `pit_panel` closes this for daily
        # bars and there is no minute equivalent, so the honest answer is False.
        point_in_time_data=False,
        bars_per_year=BARS_PER_YEAR,
        # Hundreds of names moved on one signal on one date. Pooling per-name
        # trips would hand the sample-size gate tens of thousands of
        # "observations" backed by ~1,100 decisions.
        observation_basis="rebalances",
        instruments_held=instruments_held,
        independent_observations=decision_dates,
        universe_benchmark={
            "applicable": False,
            "reason": ("dollar-neutral by construction and flat by the bell -- each "
                       "side is normalised to half the gross book and the position "
                       "is closed at 15:00, so there is no passive hold of the "
                       "universe to compare against. The gate exists because A2b "
                       "scored a LONG-ONLY book against an index; this book has no "
                       "net exposure to inherit a breadth premium from"),
        },
        era_stability=era_stability_measure(closes),
    )

    half_life = median_half_life_sessions(closes)
    if half_life is not None:
        document["signal_half_life_minutes"] = half_life * BARS_PER_SESSION * BAR_MINUTES

    document["study"] = {
        "study": "A13 cross-sectional intraday reversal, wide universe",
        "grid_cells_declared": 1,
        "prediction_recorded_before_run": (
            "gross positive but small, net negative; expected REJECT"),
        **declared,
        "instruments": int(closes.shape[1]),
        "sessions": int(pd.DatetimeIndex(closes.index).normalize().nunique()),
        "first_session": str(pd.Timestamp(closes.index.min()).date()),
        "last_session": str(pd.Timestamp(closes.index.max()).date()),
        "instrument_class": InstrumentClass.EQUITY_INTRADAY.value,
        "slippage_bps": DEFAULT_SLIPPAGE_BPS,
        "dollar_neutral": True,
        "execution_assumption": (
            "entry at the 13:00 bucket close earned from the next bar, exit at "
            "15:00, squared off every session -- never a delivery trade"),
    }

    path = write_evidence_document(document, out_dir=args.out_dir)
    print(f"\ntest Sharpe {outcome.test_sharpe:+.3f}  train {outcome.train_sharpe:+.3f}  "
          f"rebalances {outcome.test_rebalances}  decisions {decision_dates}")
    edge = document.get("net_edge_bps")
    print(f"net edge {edge:+.3f} bps" if edge is not None else "net edge n/a")
    era = document["era_stability"]
    if "early" in era:
        print(f"era early {era['early']['mean_bps']:+.2f} bps (t={era['early']['t_stat']:+.2f})"
              f"  late {era['late']['mean_bps']:+.2f} bps (t={era['late']['t_stat']:+.2f})")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
