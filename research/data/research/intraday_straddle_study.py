#!/usr/bin/env python3
"""A12 -- the variance risk premium harvested WITHIN a session.

ONE PRE-DECLARED CELL. Not a grid: 23 months is all the expired-options record
holds, and a grid's winner would be rejected by the deflated Sharpe on arithmetic
before the data said anything. Move 1c is the precedent.

WHAT THIS ASKS, AND WHY IT IS NOT A11 AGAIN

A11 shorted ATM straddles held to expiry and found nothing (every t between -1.29
and +0.79). A11b delta-hedged them daily and found the premium IS there -- pooled
gross +4.61 bps of notional at t = +2.35, variance cut 60% -- and then found the
daily hedge cost 6.9-10.0 bps, which is more than the premium. The hedge was
simultaneously what revealed the premium and what consumed it.

A11b left one thing open in writing: "rehedging less often trades cost against
tracking error and there is an optimum, but it would have to more than halve the
cost to matter." This does not test that. It tests the opposite end -- a position
opened and closed inside one session, hedged intraday -- which is the natural
question once minute bars exist, and which no amount of rehedging a multi-day
position answers.

THE PREDICTION, RECORDED BEFORE THE RUN

**Gross close to zero and plausibly negative; net decisively negative.** Two
independent reasons, and I expect the second to dominate:

1. **Scale.** A11b's +4.61 bps accrued over roughly five sessions. If variance
   premium accrued linearly in time, a 4.5-hour slice of a ~120-hour hold earns
   about a twenty-sixth of it -- roughly 0.18 bps of notional -- against a
   straddle round trip that costs 1.3-2.5 bps of notional at the measured spread.
   An order of magnitude short before the hedge is even priced.

2. **It sells the cheap half of the variance.** Option premium prices the whole
   calendar interval, and A1 established that in this market the overnight segment
   carries the drift (+13.85 bps against -6.26 intraday) and, with it, the gap
   risk. A seller who opens at 11:00 and covers at 15:29 bears only intraday
   realised variance -- the quiet part -- but does not KEEP the overnight premium
   either, because it is still in the price when the position is bought back. The
   trade collects a few hours of theta and pays a full round trip for it.

Being wrong about this would be the interesting outcome, and it is why the
prediction is in the source rather than added afterwards. A8b's prediction was
wrong on its headline; that is exactly what made it worth having written down.

CORRECTION, 2026-10-05 (P1, research log 139)

The first run (log 43) hedged with the wrong sign, doubling the straddle's delta
instead of cancelling it, never hedged expiry-day sessions (expiry was midnight),
took strikes up to ~1,100 points from spot as "ATM", and charged futures sell
orders no STT. All four are fixed; the declared cell is otherwise unchanged.
Log 43's "~1 bps an hour earned intraday, ~18 bps given back overnight" came
from the broken hedge and is superseded.

DECLARED CONFIGURATION -- nothing below may be tuned after seeing a result

    entry            11:00   -- clear of the open, where A3b showed the gap-fade
                                effect lives and where both spread estimators
                                break down
    exit             15:29   -- the cash close
    rehedge          every 15 minutes (~17 hedges per session)
    strike           at-the-money on the session's own opening spot
    expiry           the nearest weekly expiry still trading
    option slippage  102.7 bps of premium per side -- the Corwin-Schultz median
                     measured in `option_spread_measurement.py`. Deliberately the
                     PESSIMISTIC end of a range this desk cannot narrow: a pass
                     here would be robust, and a failure here is not decisive on
                     its own, which the sweep is reported to show.

WHY EVERY BAR AFTER 15:29 IS DISCARDED

NSE extended the F&O session to 15:39 on 2026-08-03 and cash did NOT move, so for
the last ten minutes of every session since, options trade with no underlying
print. A hedge struck there would be marked against a stale spot -- a hedge the
book could not have placed, reported as though it had. Excluding the window costs
22 sessions' worth of tail and keeps one definition of "the close" across the
whole sample.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import load_bars  # noqa: E402
from data.research.black_scholes import (  # noqa: E402
    DEFAULT_RATE,
    implied_vol_from_straddle,
    lot_quantised_delta,
    straddle_delta,
    whole_lots,
)
from data.research.india_costs import InstrumentClass, one_side  # noqa: E402

OPTIONS_MINUTE_LAKE = Path("research/data/lake/normalized/options/1minute")
LAKE_ROOT = Path("research/data/lake/normalized/market_data")
SPOT_KEY = "NSE_INDEX_Nifty_50"

ENTRY_TIME = "11:00"
EXIT_TIME = "15:29"
REHEDGE_MINUTES = 15
GROSS_NOTIONAL = 5_000_000.0

# Corwin-Schultz median from option_spread_measurement.py. See the docstring: this
# is the pessimistic end of a range, chosen deliberately.
DECLARED_OPTION_SLIPPAGE_BPS = 102.7
OPTION_SLIPPAGE_SWEEP_BPS = (3.5, 32.3, 50.0, 102.7, 160.6, 205.4)
FUTURES_SLIPPAGE_BPS = 2.0

# Any bar at or after this is outside the cash session. See the docstring.
CASH_SESSION_END = pd.Timestamp(EXIT_TIME).time()

# P1 fixes (2026-10-05, Head of Trading approval in session chat), matching
# day_night_straddle_study.py: an expiry ends at 15:30, not midnight, and a
# strike more than 25 points from the entry spot is not at the money.
EXPIRY_CLOSE = pd.Timedelta(hours=15, minutes=30)
MAX_ATM_DISTANCE = 25.0


@dataclass(frozen=True)
class SessionTrade:
    session: pd.Timestamp
    expiry: str
    strike: float
    spot_at_entry: float
    premium_in: float
    premium_out: float
    straddle_bps: float
    hedge_bps: float
    gross_bps: float
    rehedges: int
    notional: float = GROSS_NOTIONAL


def load_option_minutes(lake: Path) -> pd.DataFrame:
    """Every ATM-band option minute bar, one row per (session, expiry, strike, type).

    Bars after the cash close are dropped here rather than downstream, so nothing
    later can accidentally reach into the window where no underlying exists.
    """
    rows = []
    for path in sorted(lake.glob("expiry=*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                row = json.loads(line)
                stamp = pd.Timestamp(row["ts"])
                if stamp.time() > CASH_SESSION_END:
                    continue
                rows.append((stamp, row["expiry"], float(row["strike"]),
                             row["option_type"], float(row["close"]),
                             float(row["spot_at_entry"]), int(row["lot_size"])))
    frame = pd.DataFrame(rows, columns=["ts", "expiry", "strike", "type", "close", "spot_ref", "lot_size"])
    return frame.sort_values("ts").reset_index(drop=True)


def load_spot_minutes(lake_root: Path) -> pd.Series:
    frames = load_bars([SPOT_KEY], lake_root=lake_root, unit="minutes", interval=1)
    closes = frames[SPOT_KEY]["close"]
    closes.index = pd.DatetimeIndex(closes.index).tz_localize(None)
    return closes[~closes.index.duplicated(keep="first")].sort_index()


def build_session_trades(options: pd.DataFrame, spot: pd.Series, *,
                         entry_time: str = ENTRY_TIME, exit_time: str = EXIT_TIME,
                         notional: float = GROSS_NOTIONAL) -> list[SessionTrade]:
    """One short delta-hedged ATM straddle per session, 11:00 to 15:29.

    The strike is chosen from the spot at ENTRY, never from where the session
    ended: picking the strike that turned out closest to the close would be
    choosing the option with hindsight, which is the error A11 avoided by the same
    means.
    """
    trades: list[SessionTrade] = []
    options = options.copy()
    options["session"] = options["ts"].dt.normalize()

    for session, day in options.groupby("session", sort=True):
        entry_ts = session + pd.Timedelta(entry_time.replace(":", "h") + "m")
        exit_ts = session + pd.Timedelta(exit_time.replace(":", "h") + "m")
        if entry_ts not in spot.index or exit_ts not in spot.index:
            continue
        spot_in = float(spot.loc[entry_ts])

        # Nearest expiry still trading on this session.
        expiries = sorted({e for e in day["expiry"] if pd.Timestamp(e) >= session})
        if not expiries:
            continue
        expiry = expiries[0]
        chain = day[day["expiry"] == expiry]

        strikes = sorted(chain["strike"].unique())
        if not strikes:
            continue
        strike = min(strikes, key=lambda s: abs(s - spot_in))
        if abs(strike - spot_in) > MAX_ATM_DISTANCE:
            continue

        legs = {}
        for kind in ("CE", "PE"):
            leg = chain[(chain["strike"] == strike) & (chain["type"] == kind)]
            if leg.empty:
                break
            legs[kind] = leg.set_index("ts")["close"].sort_index()
        if len(legs) != 2:
            continue

        # The straddle's own P&L is model-free: it is the change in the two quoted
        # premiums and nothing else. Only the HEDGE needs a model.
        premium = (legs["CE"].reindex(legs["CE"].index.union(legs["PE"].index)).ffill()
                   + legs["PE"].reindex(legs["CE"].index.union(legs["PE"].index)).ffill())
        premium = premium.dropna()
        window = premium[(premium.index >= entry_ts) & (premium.index <= exit_ts)]
        if len(window) < 2:
            continue

        # P3 (2026-10-05): whole lots inside the declared book, hedged in whole lots.
        lot = int(chain["lot_size"].iloc[0])
        lots = whole_lots(notional, spot_in, lot)
        if lots == 0:
            continue
        units = float(lots * lot)
        book = units * spot_in
        premium_in = float(window.iloc[0])
        premium_out = float(window.iloc[-1])
        straddle_pnl = -(premium_out - premium_in) * units

        # Rehedge on a fixed clock grid. A delta that cannot be solved holds the
        # previous hedge rather than guessing: a wrong delta turns a variance bet
        # into a directional one, which is worse than an unchanged one.
        grid = pd.date_range(entry_ts, exit_ts, freq=f"{REHEDGE_MINUTES}min")
        expiry_ts = pd.Timestamp(expiry) + EXPIRY_CLOSE
        hedge_pnl = 0.0
        previous_delta = 0.0
        rehedges = 0
        # Every rehedge is its own EXECUTED ORDER and carries its own flat
        # brokerage. Accumulating the notional and charging it once understates
        # the cost badly here: eighteen adjustments of a small delta pay eighteen
        # flat fees, and at this book size the flat fee is most of the cost.
        hedge_orders: list[tuple[float, bool]] = []   # (notional, is_sell)

        marks = [g for g in grid if g in spot.index and g in premium.index]
        for i, stamp in enumerate(marks):
            level = float(spot.loc[stamp])
            years = max((expiry_ts - stamp).total_seconds(), 0.0) / (365.0 * 86400.0)
            vol = implied_vol_from_straddle(float(premium.loc[stamp]), level, strike, years, DEFAULT_RATE)
            # The short straddle carries -straddle_delta (the LONG straddle's
            # delta, black_scholes.py), so the hedge holds +straddle_delta. Until
            # 2026-10-05 this read -straddle_delta and doubled the exposure.
            delta = previous_delta if vol is None else lot_quantised_delta(
                straddle_delta(level, strike, years, vol, DEFAULT_RATE), units, lot)
            if i + 1 < len(marks):
                nxt = float(spot.loc[marks[i + 1]])
                hedge_pnl += delta * units * (nxt - level)
            traded = abs(delta - previous_delta) * units * level
            if traded > 0:
                hedge_orders.append((traded, delta < previous_delta))
                rehedges += 1
            previous_delta = delta

        # Unwind the final hedge at the close -- its own order too.
        final = abs(previous_delta) * units * float(spot.loc[exit_ts])
        if final > 0:
            hedge_orders.append((final, previous_delta > 0))

        gross = straddle_pnl + hedge_pnl
        trades.append(SessionTrade(
            session=session, expiry=expiry, strike=strike, spot_at_entry=spot_in,
            premium_in=premium_in * units, premium_out=premium_out * units,
            straddle_bps=straddle_pnl / book * 1e4,
            hedge_bps=hedge_pnl / book * 1e4,
            gross_bps=gross / book * 1e4,
            rehedges=rehedges, notional=book,
        ))
        trades[-1].__dict__["hedge_orders"] = hedge_orders
    return trades


def cost_bps(trade: SessionTrade, option_slippage_bps: float) -> float:
    """Round-trip cost in bps of underlying notional.

    Option statutory cost and option slippage are both charged on PREMIUM; the
    hedge's are charged on the futures notional actually traded. Mixing the two
    bases is the arithmetic error CLAUDE.md warns about, so they are converted
    separately and only then added.
    """
    option = (
        one_side(trade.premium_in, sell_side=True,
                 instrument_class=InstrumentClass.EQUITY_OPTIONS).total
        + one_side(trade.premium_out, sell_side=False,
                   instrument_class=InstrumentClass.EQUITY_OPTIONS).total
        + (trade.premium_in + trade.premium_out) * option_slippage_bps / 10000.0
    )
    hedge = 0.0
    for traded, is_sell in trade.__dict__.get("hedge_orders", []):
        hedge += (one_side(traded, sell_side=is_sell,
                           instrument_class=InstrumentClass.EQUITY_FUTURES).total
                  + traded * FUTURES_SLIPPAGE_BPS / 10000.0)
    return (option + hedge) / trade.notional * 1e4


def t_stat(values: np.ndarray) -> float:
    if len(values) < 2:
        return 0.0
    sd = float(np.std(values, ddof=1))
    return 0.0 if sd == 0 else float(np.mean(values) / sd * np.sqrt(len(values)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake", type=Path, default=OPTIONS_MINUTE_LAKE)
    parser.add_argument("--lake-root", type=Path, default=LAKE_ROOT)
    args = parser.parse_args(argv)

    options = load_option_minutes(args.lake)
    spot = load_spot_minutes(args.lake_root)
    trades = build_session_trades(options, spot)
    if not trades:
        print(json.dumps({"error": "no session trades built"}), file=sys.stderr)
        return 1

    gross = np.array([t.gross_bps for t in trades])
    straddle = np.array([t.straddle_bps for t in trades])
    hedge = np.array([t.hedge_bps for t in trades])
    costs = np.array([cost_bps(t, DECLARED_OPTION_SLIPPAGE_BPS) for t in trades])
    net = gross - costs

    sessions = [t.session for t in trades]
    span = (max(sessions) - min(sessions)).days / 365.25

    print(f"A12 -- intraday variance premium, ONE declared cell")
    print(f"sessions traded: {len(trades)}  {min(sessions).date()} .. {max(sessions).date()} "
          f"({span:.2f} years)")
    print(f"median rehedges per session: {int(np.median([t.rehedges for t in trades]))}\n")
    print(f"{'component':22s}{'mean bps':>10s}{'sd':>9s}{'t':>8s}")
    for label, series in (("straddle leg", straddle), ("hedge leg", hedge),
                          ("GROSS", gross), ("cost", -costs), ("NET", net)):
        print(f"  {label:20s}{series.mean():10.3f}{series.std(ddof=1):9.2f}{t_stat(series):8.2f}")

    print(f"\noption slippage sweep (a sensitivity on ONE hypothesis, not new cells):")
    print(f"{'bps of premium/side':>22s}{'mean net bps':>14s}{'t':>8s}")
    for slip in OPTION_SLIPPAGE_SWEEP_BPS:
        alt = gross - np.array([cost_bps(t, slip) for t in trades])
        marker = "  <- declared" if slip == DECLARED_OPTION_SLIPPAGE_BPS else ""
        print(f"{slip:22.1f}{alt.mean():14.3f}{t_stat(alt):8.2f}{marker}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
