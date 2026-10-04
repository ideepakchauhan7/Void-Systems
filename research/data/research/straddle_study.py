#!/usr/bin/env python3
"""A11 -- variance risk premium via short ATM straddles, 9-cell grid.

  entry     5, 3, 1 sessions before expiry
  strike    ATM, one strike below, one strike above
  exit      expiry

Model-free by construction. P&L is the change in the straddle's own quoted
premium between entry and exit -- no Black-Scholes, no implied-vol solve, no
settlement model. Whatever the options were worth is what the market said they
were worth.

WHY THIS IS NOT RUN THROUGH THE BAR BACKTESTER

`run_backtest` derives the cost basis and the per-trade denominator from the same
`target_notional`. For equities those coincide. For an option they must not: cost
is charged on PREMIUM turnover while edge has to be denominated in UNDERLYING
notional, or the >10 bps gate becomes meaningless in the way A2 exposed -- a
straddle earning 10% of a 2%-of-notional premium would report 1,000 bps and
clear the gate without saying anything about whether the desk can be paid.
Forcing an option into position semantics built for shares is the same error
CLAUDE.md warns against when it forbids bridging candles into the tick-replay
format, so the arithmetic is done here explicitly and the shared cost model is
called directly.

WHAT THE COST ACTUALLY IS

Statutory cost on the option leg is tiny per unit of exposure: a straddle at 2%
premium round-trips for 0.48 bps of notional against 3.53 for cash intraday. The
binding cost is the SPREAD. An at-the-money index option quotes tens of basis
points wide *on premium*, against the 2 bps `DEFAULT_SLIPPAGE_BPS` assumes for
equities, so slippage here is swept across a realistic option range rather than
assumed -- the same discipline A3b forced after the opening-print result.

WHAT THIS CANNOT ESTABLISH

Twenty-three months holds ~100 expiries, and purged walk-forward scores the
second half, so about fifty land in the test window against a required hundred.
The sample-size gate fails structurally, exactly as it did for A2, and for the
same reason: a short window cannot support a strategy that trades weekly. The
economics are still worth measuring -- whether short volatility pays at all in
this market is a fact the desk does not currently have -- but no cell here can
be promoted on this data no matter what it shows.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.black_scholes import (  # noqa: E402
    DEFAULT_RATE,
    implied_vol_from_straddle,
    lot_quantised_delta,
    straddle_delta,
    whole_lots,
)
from data.research.india_costs import InstrumentClass, one_side  # noqa: E402

OPTIONS_ROOT = Path("research/data/lake/normalized/options")

ENTRY_OFFSETS = (5, 3, 1)      # sessions before expiry
STRIKE_OFFSETS = (0, -1, 1)    # strikes away from at-the-money
GRID = [(e, s) for e in ENTRY_OFFSETS for s in STRIKE_OFFSETS]

# Option spreads are the binding cost and nothing in candle data measures them.
# Swept, in basis points of PREMIUM per side.
SLIPPAGE_SWEEP_BPS = (10.0, 25.0, 50.0, 100.0)
DEFAULT_OPTION_SLIPPAGE_BPS = 25.0
# The hedge leg trades index futures, where 2 bps a side is the desk's
# standing assumption for liquid instruments.
DEFAULT_FUTURES_SLIPPAGE_BPS = 2.0


FUTURES_KEY = "NSE_FUT_Nifty_50"


@dataclass(frozen=True)
class Straddle:
    expiry: str
    entry_date: str
    exit_date: str
    strike: float
    spot_at_entry: float
    entry_premium: float
    exit_premium: float
    # Session-by-session premium between entry and exit. A hedge has to be
    # recomputed as spot moves, so the whole path is needed, not the endpoints.
    path: tuple[tuple[str, float], ...] = ()
    lot_size: int = 0


def load_chain(root: Path = OPTIONS_ROOT) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for path in sorted(root.glob("expiry=*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    frame["ts"] = pd.to_datetime(frame["ts"])
    return frame


def build_straddles(chain: pd.DataFrame, entry_offset: int, strike_offset: int) -> list[Straddle]:
    """One short straddle per expiry, entered `entry_offset` sessions before it.

    The strike is chosen from the spot on the ENTRY session -- the backfill
    recorded it -- never from where the index finished. Choosing the strike that
    ended up nearest settlement would be picking the option with hindsight, which
    for a short-vol study is the difference between measuring a premium and
    measuring the past.
    """
    straddles: list[Straddle] = []
    for expiry, group in chain.groupby("expiry"):
        sessions = sorted(group["ts"].unique())
        if len(sessions) < 2:
            continue
        # The backfill starts each expiry's history at offset 5; index from the end.
        if entry_offset > len(sessions) - 1:
            continue
        entry_ts = sessions[-(entry_offset + 1)]
        exit_ts = sessions[-1]

        spot = float(group["spot_at_entry"].iloc[0])
        strikes = sorted(group["strike"].unique())
        nearest = min(range(len(strikes)), key=lambda i: abs(strikes[i] - spot))
        target = nearest + strike_offset
        if not 0 <= target < len(strikes):
            continue
        strike = strikes[target]

        legs = group[group["strike"] == strike]
        entry_legs = legs[legs["ts"] == entry_ts]
        exit_legs = legs[legs["ts"] == exit_ts]
        if set(entry_legs["option_type"]) != {"CE", "PE"} or set(exit_legs["option_type"]) != {"CE", "PE"}:
            continue

        entry_premium = float(entry_legs["close"].sum())
        exit_premium = float(exit_legs["close"].sum())
        if entry_premium <= 0.0:
            continue
        held = legs[(legs["ts"] >= entry_ts) & (legs["ts"] <= exit_ts)]
        path = tuple(
            (str(ts.date()), float(group_by_ts["close"].sum()))
            for ts, group_by_ts in held.groupby("ts")
            if set(group_by_ts["option_type"]) == {"CE", "PE"}
        )
        lot = int(group["lot_size"].iloc[0]) if "lot_size" in group else 0
        straddles.append(Straddle(
            expiry=str(expiry), entry_date=str(entry_ts.date()), exit_date=str(exit_ts.date()),
            strike=float(strike), spot_at_entry=spot,
            entry_premium=entry_premium, exit_premium=exit_premium, path=path, lot_size=lot))
    return straddles


def evaluate(
    straddles: list[Straddle],
    *,
    gross_notional: float,
    slippage_bps: float,
) -> pd.DataFrame:
    """Per-straddle P&L in basis points of UNDERLYING notional.

    Sized so each trade carries `gross_notional` of underlying exposure, which is
    what makes the result comparable to A1's and A3's figures and to the >10 bps
    rule. Denominating in premium instead would inflate every number by the
    reciprocal of moneyness and mean nothing.
    """
    rows = []
    for s in straddles:
        units = gross_notional / s.spot_at_entry          # underlying units covered
        premium_in = s.entry_premium * units
        premium_out = s.exit_premium * units

        # Short: collect at entry, pay to close. Statutory cost is on premium
        # turnover on both legs, plus a spread charge per side.
        cost = (
            one_side(premium_in, sell_side=True, instrument_class=InstrumentClass.EQUITY_OPTIONS).total
            + one_side(premium_out, sell_side=False, instrument_class=InstrumentClass.EQUITY_OPTIONS).total
            + (premium_in + premium_out) * slippage_bps / 10000.0
        )
        gross = premium_in - premium_out
        rows.append({
            "expiry": s.expiry, "entry_date": s.entry_date,
            "strike": s.strike, "spot": s.spot_at_entry,
            "premium_pct_of_spot": s.entry_premium / s.spot_at_entry,
            "gross_bps": gross / gross_notional * 1e4,
            "cost_bps": cost / gross_notional * 1e4,
            "net_bps": (gross - cost) / gross_notional * 1e4,
        })
    return pd.DataFrame(rows).sort_values("entry_date").reset_index(drop=True)


def load_spot_and_futures(lake_root: Path = Path("research/data/lake/normalized/market_data")):
    """Index closes for the delta calculation, futures returns for the hedge P&L.

    Two different series on purpose. Delta needs spot against strike, and the
    index is the thing the option is written on. The hedge is executed in
    futures, so its P&L must come from what a futures position actually earned --
    basis and roll included, which is exactly what the rolled continuous series
    was built to carry.
    """
    from data.research.bar_backtester import load_bars, resample_to_daily

    index = resample_to_daily(
        load_bars(["NSE_INDEX_Nifty_50"], lake_root=lake_root, unit="minutes", interval=1)
    )["NSE_INDEX_Nifty_50"]["close"]
    index.index = index.index.tz_localize(None).normalize()

    futures = load_bars([FUTURES_KEY], lake_root=lake_root, unit="days", interval=1)[FUTURES_KEY]
    fut_returns = futures["close"].pct_change(fill_method=None)
    fut_returns.index = fut_returns.index.tz_localize(None).normalize()
    return index, fut_returns


def evaluate_hedged(
    straddles: list[Straddle],
    spot: pd.Series,
    futures_returns: pd.Series,
    *,
    gross_notional: float,
    slippage_bps: float,
    rate: float = DEFAULT_RATE,
) -> pd.DataFrame:
    """Short straddle, delta-hedged daily in futures.

    A11 could not detect a variance risk premium because an unhedged straddle
    carries directional risk that swamps it -- the t-statistics sat near zero
    whatever the sign. Hedging removes that risk and is the only way this data
    can answer the question it was gathered for.

    The cost of doing so is that the result stops being model-free. Every delta
    comes from a Black-Scholes implied volatility backed out of the quoted
    straddle, so the hedge inherits the model's assumptions -- most obviously
    that one volatility describes every strike. A session whose implied vol
    cannot be solved is skipped rather than hedged at a guessed delta: a wrong
    delta is worse than no hedge, because it turns a variance bet into a
    directional one.
    """
    rows = []
    for s in straddles:
        if len(s.path) < 2:
            continue
        # P3 (2026-10-05): the book is whole lots inside gross_notional and the
        # hedge is whole lots too. A straddle with no recorded lot size is not
        # traded rather than sized fractionally.
        lots = whole_lots(gross_notional, s.spot_at_entry, s.lot_size)
        if lots == 0:
            continue
        units = float(lots * s.lot_size)
        book = units * s.spot_at_entry
        expiry_ts = pd.Timestamp(s.expiry)

        # The straddle's own P&L uses the full path and needs no model at all.
        # Only the HEDGE needs a delta, so a session whose implied vol cannot be
        # solved -- the expiry session always, where time value is gone -- costs
        # a hedge leg rather than the whole trade. Dropping the trade instead
        # silently deleted every one-session cell.
        dates = [pd.Timestamp(d) for d, _ in s.path]
        premiums = [p for _, p in s.path]
        straddle_pnl = -(premiums[-1] - premiums[0]) * units

        deltas: dict[pd.Timestamp, float] = {}
        for date, premium in zip(dates, premiums):
            if date not in spot.index:
                continue
            underlying = float(spot.loc[date])
            years = max((expiry_ts - date).days, 0) / 365.0
            vol = implied_vol_from_straddle(premium, underlying, s.strike, years, rate)
            if vol is None:
                continue
            deltas[date] = lot_quantised_delta(
                straddle_delta(underlying, s.strike, years, vol, rate), units, s.lot_size)
        if not deltas:
            continue

        hedge_pnl = 0.0
        hedge_cost = 0.0
        previous_delta = 0.0
        for i in range(len(dates) - 1):
            date, next_date = dates[i], dates[i + 1]
            delta = deltas.get(date, previous_delta)   # hold the last known hedge
            if date in spot.index:
                level = float(spot.loc[date])
                fut_return = float(futures_returns.get(next_date, 0.0))
                if not np.isfinite(fut_return):
                    fut_return = 0.0
                hedge_pnl += delta * units * level * fut_return

                traded = abs(delta - previous_delta) * units * level
                if traded > 0:
                    hedge_cost += one_side(
                        traded, sell_side=delta < previous_delta,
                        instrument_class=InstrumentClass.EQUITY_FUTURES).total
                    hedge_cost += traded * DEFAULT_FUTURES_SLIPPAGE_BPS / 10000.0
            previous_delta = delta

        last_level = float(spot.loc[dates[-1]]) if dates[-1] in spot.index else s.spot_at_entry
        final = abs(previous_delta) * units * last_level
        if final > 0:
            hedge_cost += one_side(final, sell_side=previous_delta > 0,
                                   instrument_class=InstrumentClass.EQUITY_FUTURES).total
            hedge_cost += final * DEFAULT_FUTURES_SLIPPAGE_BPS / 10000.0

        premium_in = premiums[0] * units
        premium_out = premiums[-1] * units
        option_cost = (
            one_side(premium_in, sell_side=True, instrument_class=InstrumentClass.EQUITY_OPTIONS).total
            + one_side(premium_out, sell_side=False, instrument_class=InstrumentClass.EQUITY_OPTIONS).total
            + (premium_in + premium_out) * slippage_bps / 10000.0
        )
        gross = straddle_pnl + hedge_pnl
        cost = option_cost + hedge_cost
        rows.append({
            "expiry": s.expiry, "entry_date": s.entry_date, "strike": s.strike,
            "spot": s.spot_at_entry,
            "premium_pct_of_spot": premiums[0] / s.spot_at_entry,
            "rehedges": len(deltas), "lots": lots,
            "straddle_bps": straddle_pnl / book * 1e4,
            "hedge_bps": hedge_pnl / book * 1e4,
            "gross_bps": gross / book * 1e4,
            "cost_bps": cost / book * 1e4,
            "net_bps": (gross - cost) / book * 1e4,
        })
    if not rows:
        return pd.DataFrame(columns=["expiry", "entry_date", "net_bps"])
    return pd.DataFrame(rows).sort_values("entry_date").reset_index(drop=True)


def walk_forward(results: pd.DataFrame, n_splits: int = 5) -> dict[str, float]:
    """Chronological split; nothing is fitted, so this measures regime stability."""
    if len(results) < n_splits * 2:
        return {"train_mean_bps": 0.0, "test_mean_bps": 0.0, "test_n": 0}
    half = len(results) // 2
    train, test = results.iloc[:half], results.iloc[half:]
    return {
        "train_mean_bps": float(train["net_bps"].mean()),
        "test_mean_bps": float(test["net_bps"].mean()),
        "test_n": int(len(test)),
    }


def t_stat(values: pd.Series) -> float:
    if len(values) < 2:
        return float("nan")
    spread = float(values.std(ddof=1))
    if spread <= 0.0:
        return float("nan")
    return float(values.mean() / (spread / np.sqrt(len(values))))


def summarize(rows: Iterable[dict[str, Any]]) -> str:
    header = (f"{'cell':<22}{'trades':>7}{'prem%':>8}{'gross':>10}{'cost':>9}"
              f"{'net bps':>10}{'t':>7}{'train':>9}{'test':>9}")
    lines = [header, "-" * len(header)]
    for r in rows:
        lines.append(
            f"{r['cell']:<22}{r['n']:>7}{r['premium_pct']*100:>7.2f}%"
            f"{r['gross_bps']:>10.1f}{r['cost_bps']:>9.1f}{r['net_bps']:>10.1f}"
            f"{r['t_stat']:>7.2f}{r['train_bps']:>9.1f}{r['test_bps']:>9.1f}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--options-root", type=Path, default=OPTIONS_ROOT)
    parser.add_argument("--capital", type=float, default=50_000_000.0)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_OPTION_SLIPPAGE_BPS)
    parser.add_argument("--sweep", action="store_true", help="Sweep option slippage instead of one run.")
    parser.add_argument("--hedged", action="store_true", help="Delta-hedge daily in futures (A11b).")
    args = parser.parse_args(argv)

    chain = load_chain(args.options_root)
    if chain.empty:
        print("no options lake found; run data.research.options_backfill first", file=sys.stderr)
        return 1
    print(f"chain: {chain['expiry'].nunique()} expiries, {chain['instrument_key'].nunique()} contracts, "
          f"{len(chain)} bars ({chain['expiry'].min()} .. {chain['expiry'].max()})")
    print(f"grid: {len(GRID)} cells declared; option slippage {args.slippage_bps:.0f} bps/side of premium\n")

    spot = fut = None
    if args.hedged:
        spot, fut = load_spot_and_futures()
        print(f"hedging with {FUTURES_KEY}: {len(fut.dropna())} sessions of returns\n")

    rows = []
    for entry_offset, strike_offset in GRID:
        straddles = build_straddles(chain, entry_offset, strike_offset)
        if not straddles:
            continue
        if args.hedged:
            results = evaluate_hedged(straddles, spot, fut, gross_notional=args.capital,
                                      slippage_bps=args.slippage_bps)
        else:
            results = evaluate(straddles, gross_notional=args.capital, slippage_bps=args.slippage_bps)
        if results.empty:
            continue
        wf = walk_forward(results)
        rows.append({
            "cell": f"a11{'b' if args.hedged else ''}_e{entry_offset}_k{strike_offset:+d}",
            "n": len(results),
            "premium_pct": float(results["premium_pct_of_spot"].mean()),
            "gross_bps": float(results["gross_bps"].mean()),
            "cost_bps": float(results["cost_bps"].mean()),
            "net_bps": float(results["net_bps"].mean()),
            "t_stat": t_stat(results["net_bps"]),
            "train_bps": wf["train_mean_bps"],
            "test_bps": wf["test_mean_bps"],
            "test_n": wf["test_n"],
        })

    print(summarize(rows))

    if args.sweep:
        print("\nslippage sweep on the ATM cells (bps/side of premium):")
        print(f"  {'cell':<22}" + "".join(f"{s:>10.0f}" for s in SLIPPAGE_SWEEP_BPS))
        for entry_offset in ENTRY_OFFSETS:
            straddles = build_straddles(chain, entry_offset, 0)
            cells = []
            for slip in SLIPPAGE_SWEEP_BPS:
                r = evaluate(straddles, gross_notional=args.capital, slippage_bps=slip)
                cells.append(float(r["net_bps"].mean()))
            print(f"  a11_e{entry_offset}_k+0{'':<12}" + "".join(f"{c:>10.1f}" for c in cells))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
