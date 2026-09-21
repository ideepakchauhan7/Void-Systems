#!/usr/bin/env python3
"""Move 1c -- ONE declared cell on MCX silver, plus the measurement behind it.

Move 1 measured a cost regime 10.7x better than NIFTY intraday per unit of daily
volatility: silver runs cost/vol 0.0044 against 0.0470. Move 1b built the lake and
found one year is the structural ceiling -- 236 silver sessions, 212 gold, and
the expired-instruments API does not serve MCX at any price.

So this is deliberately small. One cell, not a grid.

WHY A SINGLE CELL AND NOT A GRID

~120 sessions land in the walk-forward test window against MIN_OBSERVATIONS =
100. A nine- or twelve-cell grid on that sample spends multiplicity budget the
data cannot support: the deflated Sharpe would reject the winner on arithmetic
before the data said anything at all. One pre-declared hypothesis is the honest
size of what 236 sessions can answer.

THE DECLARED CELL

Unconditional long the OVERNIGHT segment of MCX silver -- buy the close, sell the
next open, every session, charged at COMMODITY_FUTURES. Chosen before running,
and parameter-free by design: there is no threshold, lookback or z-score to tune,
so there is nothing that could be quietly fitted to 236 sessions.

It is the direct analogue of A1's finding in equities, which is what makes it
worth the one trial: in NSE cash the entire drift of the market accrued overnight
(+13.85 bps, t = +11.47) and the average intraday session was negative. Whether
that survives in a commodity is a real question, because MCX trades to ~23:30 and
therefore covers most of the COMEX session -- silver's "overnight" is a ~9.5-hour
gap that spans a foreign close, not the ~17.75-hour gap an NSE equity carries.

THE PREDICTION, WRITTEN DOWN BEFORE THE RUN

**This test is underpowered and is expected to return no significant result.**
Silver's daily volatility is ~411 bps. A segment return's standard deviation is a
large fraction of that, so over ~120 observations the standard error is on the
order of 20-30 bps and detecting significance would need a mean of roughly 50+
bps per session. No plausible edge is that large. A null is therefore the
expected outcome and is NOT evidence that the effect is absent.

What the run is genuinely for is the **effect size and its interval**, which is
the durable part. A1's lasting contribution was the measurement (+13.85 bps at
t = +11.47), not the twelve cells that all failed on cost. The same applies here,
with the sign unknown in advance: equities have a documented overnight drift and
commodities do not, so this is a measurement rather than a confirmation.

`measure_segments` reports that decomposition for silver and gold with
confidence intervals and emits no candidate document. It is a measurement, not a
hypothesis, and costs no trial budget.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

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
    run_purged_walk_forward,
    write_evidence_document,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.overnight_signal import (  # noqa: E402
    BARS_PER_YEAR,
    OVERNIGHT_SEGMENT_MINUTES,
    SegmentParams,
    interleave_open_close,
    make_segment_signal,
)
from data.research.overnight_study import universe_fingerprint  # noqa: E402

SILVER = "MCX_FUT_SILVER"
GOLD = "MCX_FUT_GOLD"

# The one declared cell. Not a search space.
DECLARED_SEGMENT = "overnight"
DECLARED_RULE = "uncond"
DECLARED_INSTRUMENT = SILVER

HOLDING_BARS = 1
EMBARGO_BARS = 2
N_SPLITS = 3          # fewer splits than usual: 236 sessions cannot support five

# A1..A4b plus Move 1's zero. This is trial 108.
PRIOR_TRIALS = 107


def _overnight_versus_buy_and_hold(measurements: dict[str, Any], name: str) -> dict[str, Any]:
    """Does holding only the overnight segment beat holding the instrument?

    A2c's rule applied to a one-name book: an index is not the benchmark for a
    strategy that selects from a universe, and here the "universe" is the single
    contract. Buy-and-hold earns overnight PLUS intraday, so holding only the
    overnight half gives up exactly the intraday segment -- the excess is minus
    the intraday mean, and its significance is minus the intraday t-statistic.

    Stated rather than assumed away: a segment strategy that merely captures a
    rising instrument is not a strategy, and this is the number that says so.
    """
    intraday = (measurements.get(name) or {}).get("intraday") or {}
    mean = intraday.get("mean_bps")
    t_stat = intraday.get("t_stat")
    if mean is None or t_stat is None:
        return {"applicable": True, "benchmark": "buy-and-hold the same contract",
                "excess_annual_bps": None, "t_stat": None}
    return {
        "applicable": True,
        "benchmark": "buy-and-hold the same contract",
        "excess_annual_bps": round(-float(mean) * TRADING_DAYS_PER_YEAR, 1),
        "t_stat": round(-float(t_stat), 2),
        "note": "overnight-only minus buy-and-hold is exactly minus the intraday segment",
    }


def price_scale(name: str, lake_root: Path) -> float | None:
    """Factor converting the continuous series' synthetic level to rupees.

    `continuous_series` rebuilds levels from returns, so the level is arbitrary
    (silver comes out near 180 from a base of 100 against a real ~229,000). Any
    figure that multiplies price by volume is therefore wrong by that factor --
    `capacity_inr` reported INR 544 for a contract whose real capacity is six
    orders of magnitude larger. `commodity_backfill` writes the scale beside the
    series; without it the honest move is to report no capacity at all rather
    than a number that is wrong by 1,000x.
    """
    path = lake_root / "intraday_days_1" / name / "date=continuous" / "scale.json"
    if not path.exists():
        return None
    try:
        return float(json.loads(path.read_text(encoding="utf-8"))["price_scale"])
    except Exception:
        return None


def measure_segments(prices: pd.DataFrame, name: str) -> dict[str, Any]:
    """Overnight and intraday mean return with a 95% interval, per instrument.

    A measurement, not a hypothesis: it generates no positions and emits no
    candidate document, so it costs nothing against the multiple-testing budget.
    """
    if name not in prices.columns:
        return {"sessions": 0}
    column = prices[name].dropna()
    if column.empty:
        return {"sessions": 0}

    returns = column.pct_change(fill_method=None).dropna() * 10000.0
    # `interleave_open_close` alternates open, close, open, close..., so the
    # return INTO an open row is the overnight segment and the return into a
    # close row is the intraday one.
    is_open = np.array([ts.hour < 12 for ts in returns.index])

    out: dict[str, Any] = {"sessions": int(len(column) // 2)}
    for label, mask in (("overnight", is_open), ("intraday", ~is_open)):
        values = returns.to_numpy()[mask]
        values = values[np.isfinite(values)]
        if values.size < 2:
            out[label] = {"n": int(values.size)}
            continue
        mean = float(values.mean())
        stderr = float(values.std(ddof=1) / math.sqrt(values.size))
        out[label] = {
            "n": int(values.size),
            "mean_bps": round(mean, 2),
            "std_bps": round(float(values.std(ddof=1)), 1),
            "t_stat": round(mean / stderr, 2) if stderr > 0 else None,
            "ci95_bps": [round(mean - 1.96 * stderr, 2), round(mean + 1.96 * stderr, 2)],
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=10_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    print("Move 1c -- ONE declared cell, not a grid")
    print(f"  instrument {DECLARED_INSTRUMENT}, segment {DECLARED_SEGMENT}, "
          f"rule {DECLARED_RULE}, class {InstrumentClass.COMMODITY_FUTURES.value}")
    print("  prediction, recorded before the run: underpowered, expect no "
          "significant result; the effect size and its interval are the point")
    if args.dry_run:
        return 0

    frames = load_bars([SILVER, GOLD], lake_root=args.lake_root, unit="days", interval=1)
    daily = {name: frame for name, frame in frames.items() if not frame.empty}
    if DECLARED_INSTRUMENT not in daily:
        print(f"no bars for {DECLARED_INSTRUMENT}; run commodity_backfill first", file=sys.stderr)
        return 1

    prices = interleave_open_close(daily, min_instruments=1)
    print(f"\npanel: {prices.shape[1]} instruments, {prices.shape[0]} half-sessions "
          f"({prices.index[0].date()} -> {prices.index[-1].date()})")

    print("\n-- measurement (no candidate document, no trial budget) --")
    measurements: dict[str, Any] = {}
    for name in sorted(daily):
        stats = measure_segments(prices, name)
        measurements[name] = stats
        print(f"  {name:<18}{stats['sessions']:>4} sessions")
        for label in ("overnight", "intraday"):
            block = stats.get(label, {})
            if "mean_bps" not in block:
                continue
            low, high = block["ci95_bps"]
            print(f"      {label:<10}{block['mean_bps']:>+9.2f} bps  "
                  f"t={block['t_stat']:>+6.2f}  95% CI [{low:>+8.2f}, {high:>+8.2f}]  "
                  f"n={block['n']}")

    print("\n-- the declared cell --")
    params = SegmentParams(segment=DECLARED_SEGMENT, rule=DECLARED_RULE,
                           gross_notional=args.capital)
    single = prices[[DECLARED_INSTRUMENT]].dropna()
    outcome = run_purged_walk_forward(
        single,
        make_segment_signal(params),
        capital=args.capital,
        n_splits=N_SPLITS,
        holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS,
        instrument_class=InstrumentClass.COMMODITY_FUTURES,
        slippage_bps=args.slippage_bps,
        bars_per_year=BARS_PER_YEAR,
    )

    document = build_evidence_document(
        alpha_name=f"move1c_silver_{DECLARED_SEGMENT}_{DECLARED_RULE}",
        outcome=outcome,
        frames={DECLARED_INSTRUMENT: frames[DECLARED_INSTRUMENT]},
        capital=args.capital,
        signal_series=None,
        interval_minutes=OVERNIGHT_SEGMENT_MINUTES,
        point_in_time_data=False,
        bars_per_year=BARS_PER_YEAR,
        observation_basis="trades",
        # One instrument, so the capacity gate's per-leg test is exact rather
        # than falling back to a fraction-of-book approximation -- and the exact
        # answer is stricter: this book puts the WHOLE gross through one contract.
        instruments_held=1,
        # The own-universe benchmark for a single-instrument segment strategy is
        # holding that instrument outright. Overnight-only versus buy-and-hold
        # differs by exactly the intraday segment, so the excess is minus the
        # intraday mean and carries minus its t-statistic.
        universe_benchmark=_overnight_versus_buy_and_hold(measurements, DECLARED_INSTRUMENT),
    )
    # Correct the capacity, which is otherwise computed from a synthetic level.
    scale = price_scale(DECLARED_INSTRUMENT, args.lake_root)
    raw_capacity = document.get("capacity_inr") or 0.0
    if scale:
        document["capacity_inr"] = raw_capacity * scale
    else:
        document.pop("capacity_inr", None)

    document["study"] = {
        "study": "Move 1c: single declared cell, MCX silver overnight segment",
        "capacity_note": (
            "capacity_inr is rescaled by price_scale because the continuous "
            "series carries synthetic levels; the raw figure would be wrong by "
            "that factor" if scale else
            "capacity_inr omitted: the continuous series carries synthetic price "
            "levels and no scale sidecar was found, so it cannot be measured"
        ),
        "price_scale": scale,
        "capacity_inr_unscaled": raw_capacity,
        "grid_cells_declared": 1,
        "prior_trials_this_programme": PRIOR_TRIALS,
        "instrument": DECLARED_INSTRUMENT,
        "segment": DECLARED_SEGMENT,
        "rule": DECLARED_RULE,
        "instrument_class": InstrumentClass.COMMODITY_FUTURES.value,
        "gross_notional": args.capital,
        "slippage_bps": args.slippage_bps,
        "sessions": int(single.shape[0] // 2),
        "first_session": str(single.index[0].date()),
        "last_session": str(single.index[-1].date()),
        "universe_fingerprint": universe_fingerprint([DECLARED_INSTRUMENT]),
        "history_ceiling": (
            "one year, structural: the public endpoint serves only unexpired "
            "contracts and the expired-instruments API does not cover MCX"
        ),
        "prediction_before_run": (
            "underpowered; a null is expected and is NOT evidence the effect is "
            "absent. Detecting significance over ~120 observations at silver's "
            "~411 bps daily volatility would need a mean near 50 bps per session"
        ),
        "segment_measurement": measurements,
    }
    write_evidence_document(document, out_dir=args.out_dir)

    edge = document.get("net_edge_bps")
    walk = document["walk_forward"]
    print(f"  round trips   {document.get('round_trips', 0)}   "
          f"observations {document['n_observations']}")
    print(f"  net edge      {edge:+.2f} bps" if edge is not None else "  net edge      n/a")
    print(f"  test Sharpe   {walk['test_sharpe']:+.2f}   train {walk['train_sharpe']:+.2f}")
    if document.get("capacity_inr") is not None:
        print(f"  capacity      INR {document['capacity_inr']:,.0f}  "
              f"(raw {raw_capacity:,.0f} x price_scale {scale:,.1f})")
    else:
        print("  capacity      not measurable on a synthetic-level series")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
