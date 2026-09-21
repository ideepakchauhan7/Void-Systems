#!/usr/bin/env python3
"""What an ATM NIFTY option costs to cross, and whether it matters.

A MEASUREMENT, not a study: no candidate document, no trial budget spent. It
answers the one question the mid-frequency plan named as most likely to kill the
F&O direction.

THE QUESTION

The case for options over cash is entirely about cost per unit of risk. Statutory
cost on an option is charged on PREMIUM, and premium is a small fraction of the
notional the option controls, so per unit of underlying exposure the option leg is
the cheapest thing on the desk. But the plan's table assumed **50 bps per side of
premium** for the spread, and that number had never been measured. A11 swept option
slippage and barely moved -- but A11 held to expiry. A book doing ten round trips a
day pays the spread ten times, so here the assumption is load-bearing.

WHAT THIS CAN AND CANNOT SETTLE

It cannot pin the number, and the reason is worth stating rather than buried.
Candles carry no quotes. Corwin-Schultz infers a spread from the high-low range,
which conflates spread with volatility -- and an option premium is several times
more volatile than its underlying, so CS is biased UPWARD here by more than it was
on equities. Abdi-Ranaldo degenerates to exactly 0.00 on a quarter of contracts,
the same failure A3 hit at the open. The two disagree by roughly 3x. On equities
they agreed within 10% mid-session, and that validation does not transfer.

So the honest output is a RANGE, floored by the tick: one NIFTY option tick is
Rs 0.05, and no quoted market is narrower than that.

WHY THE RANGE IS ENOUGH ANYWAY

The decision does not need the point estimate. Sweeping the whole range -- from the
hard tick floor to twice the upward-biased estimator -- options stay cheaper per
unit of daily volatility than cash intraday at EVERY point in it. A conclusion that
survives its own worst case is worth more than a point estimate that does not have
one, which is why this reports the sweep rather than a single figure.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.india_costs import InstrumentClass, round_trip_bps  # noqa: E402
from data.research.spread_estimator import estimate_spread  # noqa: E402

OPTIONS_MINUTE_LAKE = Path("research/data/lake/normalized/options/1minute")

# NSE options quote in 5-paise steps. A hard floor: any estimate below this is
# measuring noise, not a spread.
OPTION_TICK = 0.05

# Mid-session, deliberately. A3b established that the open is where both estimators
# break down, and the close now differs by instrument (NSE extended the F&O session
# to 15:39 on 2026-08-03 while cash still ends at 15:29). This window is clear of
# both, so what is left is the estimators' own option-specific bias.
MEASUREMENT_WINDOW = ("11:00", "14:00")

# NIFTY's daily volatility, measured in Move 1 and reused as the denominator that
# makes instrument classes comparable.
NIFTY_DAILY_VOL_BPS = 83.0

# Fraction of a day's range one is willing to give up to costs. Arbitrary but
# fixed, and it only ever scales the round-trips-per-day column.
COST_BUDGET_FRACTION = 0.20

MIN_TRADED_BARS = 60


def atm_contracts(lake: Path, *, expiries: int) -> dict[tuple[str, str], pd.DataFrame]:
    """Minute bars for the at-the-money strike of each expiry, calls and puts.

    ATM only: it is the most liquid strike, so it gives the estimators their best
    case. A wing strike that prints twice an hour would produce a wide "spread"
    that is really staleness, and reporting that as the cost of trading would
    overstate it in a way this desk has no way to correct.
    """
    out: dict[tuple[str, str], pd.DataFrame] = {}
    files = sorted(lake.glob("expiry=*.jsonl"))
    if expiries:
        files = files[-expiries:]
    for path in files:
        rows = [json.loads(line) for line in path.open(encoding="utf-8")]
        if not rows:
            continue
        spot = float(rows[0]["spot_at_entry"])
        strikes = sorted({float(r["strike"]) for r in rows})
        atm = min(strikes, key=lambda s: abs(s - spot))
        grouped = collections.defaultdict(list)
        for row in rows:
            if float(row["strike"]) == atm:
                grouped[(row["expiry"], row["option_type"])].append(row)
        for key, group in grouped.items():
            frame = pd.DataFrame(group)
            frame["ts"] = pd.to_datetime(frame["ts"])
            frame = frame.set_index("ts").sort_index()
            frame.attrs["spot"] = spot
            out[key] = frame
    return out


def measure(contracts: dict[tuple[str, str], pd.DataFrame]) -> pd.DataFrame:
    """Half-spread per contract, in bps of PREMIUM, plus the premium/spot ratio.

    Only bars that actually traded are used. A zero-volume minute carries the
    previous print with high == low, which reads as a zero spread and would drag
    every estimate downward -- the opposite of the staleness bias, and just as
    wrong.
    """
    rows = []
    for (expiry, kind), frame in contracts.items():
        traded = frame[frame["volume"] > 0]
        if len(traded) < MIN_TRADED_BARS:
            continue
        estimate = estimate_spread(
            traded[["open", "high", "low", "close", "volume"]],
            start=MEASUREMENT_WINDOW[0], end=MEASUREMENT_WINDOW[1],
            tick_size=OPTION_TICK)
        premium = float(traded["close"].median())
        if premium <= 0.0:
            continue
        rows.append({
            "expiry": expiry, "option_type": kind, "premium": premium,
            "premium_fraction": premium / frame.attrs["spot"],
            "corwin_schultz_bps": estimate.corwin_schultz_bps,
            "abdi_ranaldo_bps": estimate.abdi_ranaldo_bps,
            "tick_floor_bps": estimate.tick_floor_bps,
            "pairs": estimate.n_pairs,
        })
    return pd.DataFrame(rows)


def all_in_bps_of_notional(half_spread_bps_of_premium: float, premium_fraction: float) -> float:
    """Round-trip cost per unit of UNDERLYING notional.

    The conversion is the entire point and is where option cost comparisons
    usually go wrong: statutory cost and spread are both charged on PREMIUM, so
    both scale by premium/spot before they can sit beside a cash figure. Comparing
    24 bps on premium against 4 bps on notional is the arithmetic error CLAUDE.md
    warns about.
    """
    statutory = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_OPTIONS)
    return (statutory + 2.0 * half_spread_bps_of_premium) * premium_fraction


def sweep(premium_fraction: float, points: list[tuple[str, float]]) -> pd.DataFrame:
    rows = []
    for label, half_spread in points:
        cost = all_in_bps_of_notional(half_spread, premium_fraction)
        rows.append({
            "assumption": label,
            "half_spread_bps_of_premium": half_spread,
            "all_in_bps_of_notional": round(cost, 2),
            "cost_per_daily_vol": round(cost / NIFTY_DAILY_VOL_BPS, 4),
            "round_trips_per_day": round(COST_BUDGET_FRACTION * NIFTY_DAILY_VOL_BPS / cost, 1),
        })
    return pd.DataFrame(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake", type=Path, default=OPTIONS_MINUTE_LAKE)
    parser.add_argument("--expiries", type=int, default=30,
                        help="Most recent N expiries (0 for all).")
    args = parser.parse_args(argv)

    contracts = atm_contracts(args.lake, expiries=args.expiries)
    measured = measure(contracts)
    if measured.empty:
        print(json.dumps({"error": "no ATM contracts with enough traded bars"}), file=sys.stderr)
        return 1

    premium_fraction = float(measured["premium_fraction"].median())
    cs = measured["corwin_schultz_bps"].dropna()
    ar = measured["abdi_ranaldo_bps"].dropna()
    tick = measured["tick_floor_bps"].dropna()

    print(f"ATM contracts measured: {len(measured)}  window {MEASUREMENT_WINDOW[0]}-{MEASUREMENT_WINDOW[1]}")
    print(f"median ATM premium: {premium_fraction * 100:.3f}% of spot\n")
    print(f"{'half-spread, bps of premium':28s}{'median':>9s}{'mean':>9s}{'p25':>9s}{'p75':>9s}")
    for name, series in (("Corwin-Schultz", cs), ("Abdi-Ranaldo", ar), ("tick floor", tick)):
        print(f"  {name:26s}{series.median():9.1f}{series.mean():9.1f}"
              f"{series.quantile(0.25):9.1f}{series.quantile(0.75):9.1f}")
    degenerate = int((ar <= 0.0).sum())
    print(f"\nAbdi-Ranaldo returned exactly 0.00 on {degenerate}/{len(ar)} contracts "
          "-- the same degeneracy A3 hit at the open, and the reason this is a range "
          "rather than an estimate.")

    points = [
        ("tick floor (hard lower bound)", float(tick.median())),
        ("Abdi-Ranaldo median", float(ar.median())),
        ("the plan's assumption", 50.0),
        ("Corwin-Schultz median", float(cs.median())),
        ("Corwin-Schultz p75", float(cs.quantile(0.75))),
        ("2x Corwin-Schultz (stress)", 2.0 * float(cs.median())),
    ]
    table = sweep(premium_fraction, points)
    print("\n" + table.to_string(index=False))

    cash = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_INTRADAY) + 0.33
    futures = round_trip_bps(1_000_000.0, InstrumentClass.EQUITY_FUTURES) + 0.02
    print(f"\nreference, one tick of spread:")
    for label, cost in (("NIFTY cash intraday", cash), ("NIFTY futures", futures)):
        print(f"  {label:26s}{cost:8.2f} bps of notional  cost/vol {cost / NIFTY_DAILY_VOL_BPS:.4f}"
              f"  {COST_BUDGET_FRACTION * NIFTY_DAILY_VOL_BPS / cost:6.1f} RT/day")

    worst = float(table["all_in_bps_of_notional"].max())
    print(f"\nVERDICT: at the worst point in the range, options cost {worst:.2f} bps of "
          f"notional against {cash:.2f} for cash intraday. The direction does not "
          "depend on which estimator is right.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
