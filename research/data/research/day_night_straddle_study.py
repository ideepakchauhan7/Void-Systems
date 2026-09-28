#!/usr/bin/env python3
"""H1 and H2 -- two declared index-option cells for a ONE-LOT book.

Inside the A11 straddle hypothesis (A11, A11b, A12). A MEASUREMENT, NOT A
CANDIDATE: no document is written to data/analytics. A11/A11b/A12 never
emitted one, so an "A11" document would register a 19th hypothesis family,
and that needs the Head of Trading's named approval under MFT-016 first. Both
cells are declared here, and the module is committed, before any return is
examined. Declared 2026-09-28 at the Head of Trading's request in session chat.

WHY THESE TWO

A12 measured the short-straddle variance premium at ~1 bps of notional per
INTRADAY hour. A11b measured +4.61 bps over a five-session hold, about 18 bps
less than 22 intraday hours should have earned. So the overnight segments seem
to give that premium back, roughly 4.5 bps a night, to the LONG side. That
figure is a residual between two studies, never measured on its own.
Muravyev & Ni (2020) report the same sign flip in US options: delta-hedged
returns negative by day, positive overnight.

  H1 `h1_long_atm_straddle_overnight`
      BUY one lot of the ATM straddle at the 15:20 close, SELL it at the
      09:30 close of the next session. No hedge: an ATM straddle starts near
      delta zero, and nothing is re-hedged overnight anyway, so the unhedged
      book is what a one-lot trader can actually hold. The expiry is the
      nearest one strictly AFTER the entry session (on an expiry day it rolls
      to the next week's). Weekends and holidays are included.

  H2 `h2_short_iron_fly_expiry_day`
      On each expiry session, SELL one lot of the ATM straddle and BUY the
      wings at ATM +/- 150 points (3 strikes), at the 09:30 close, and close
      all four legs at the 15:15 close. The risk is capped at
      (150 - credit) x lot, which is what makes the margin small. The
      catalogue's "expiry-cycle effects" idea, which data in hand could
      already test.

DECLARED CONFIGURATION -- nothing below may be tuned after seeing a result

    book             one lot, at each contract's own lot size (25 / 75 / 65)
    strike           nearest listed strike to the index at ENTRY; skipped if it
                     is more than 25 points away (the lake keeps a band of 11
                     strikes set five sessions earlier, so its edge strike is
                     not at the money once the index has left the band)
    prices           last print at or before the stamp, same session, no older
                     than 5 minutes; a missing leg skips the trade
    option slippage  102.7 bps of premium per side on every leg (the
                     Corwin-Schultz median, the pessimistic end; A12's choice)
    costs            the shared statutory stack via `india_costs.one_side`,
                     charged per LEG ORDER: flat brokerage is per order, and at
                     one lot it is a large part of the cost
    unit             bps of the underlying notional of one lot at entry

Reported alongside, not as extra cells: a slippage sweep, chronological
halves, weekday vs weekend nights for H1, and H1 with a static index hedge
struck at entry (the diagnostic of the mechanism, not a tradable book).

KNOWN CEILINGS, BEFORE THE RUN

* position_granularity: one lot is one unit, against the gate's 10. Neither
  cell can reach PAPER_TRADE at this size, whatever the returns.
* Net edge hurdle: 10 bps. H1's motivating residual is 4.5 bps gross.
* The data ends at the 2026-09-01 expiry (the index minute lake at 2026-08-28).
  It was not refreshed for this run: ~4 more expiries cannot move a verdict.

PREDICTION (written before the run, 2026-09-28)

H1: gross positive but small, +1 to +5 bps a night, and NOT significant
unhedged (t < 2): unhedged, the overnight gap's direction is noise on top of
the premium. The static-hedge diagnostic is more positive than the unhedged
figure, with a higher t. Cost is ~3-4 bps (spread on a ~1%-of-spot premium,
plus four flat brokerages), so net sits within +/-1.5 bps of zero. Far below
the 10 bps hurdle. Measurement verdict: no tradable edge.

H2: gross +2 to +6 bps of notional on ~95 expiry sessions, t < 2. The
expiry-day decay is real, but an unhedged iron fly carries the day's
direction. Cost ~3-5 bps (eight orders). Net within +/-2 bps of zero.
Measurement verdict: no tradable edge. The worst session loses close to the
capped (150 - credit) x lot.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.black_scholes import (  # noqa: E402
    DEFAULT_RATE,
    implied_vol_from_straddle,
    straddle_delta,
)
from data.research.india_costs import InstrumentClass, one_side  # noqa: E402
from data.research.intraday_straddle_study import (  # noqa: E402
    LAKE_ROOT,
    OPTIONS_MINUTE_LAKE,
    load_option_minutes,
    load_spot_minutes,
    t_stat,
)

H1_NAME = "h1_long_atm_straddle_overnight"
H2_NAME = "h2_short_iron_fly_expiry_day"
H1_ENTRY, H1_EXIT = "15:20", "09:30"
H2_ENTRY, H2_EXIT = "09:30", "15:15"
H2_WING_POINTS = 150.0
MAX_STALENESS = pd.Timedelta(minutes=5)
MAX_ATM_DISTANCE = 25.0
EXPIRY_CLOSE = pd.Timedelta(hours=15, minutes=30)

DECLARED_OPTION_SLIPPAGE_BPS = 102.7
OPTION_SLIPPAGE_SWEEP_BPS = (3.5, 32.3, 50.0, 102.7, 160.6, 205.4)


def at(session: pd.Timestamp, hhmm: str) -> pd.Timestamp:
    h, m = hhmm.split(":")
    return session + pd.Timedelta(hours=int(h), minutes=int(m))


class Chain:
    """Per-contract close series, and each expiry's lot size and strikes."""

    def __init__(self, options: pd.DataFrame, lots: dict[str, int]):
        self.series = {key: g.set_index("ts")["close"].sort_index()
                       for key, g in options.groupby(["expiry", "strike", "type"])}
        self.strikes = {e: sorted(g["strike"].unique()) for e, g in options.groupby("expiry")}
        self.expiries = sorted(self.strikes)
        self.lots = lots

    def price(self, expiry: str, strike: float, kind: str, stamp: pd.Timestamp) -> float | None:
        s = self.series.get((expiry, strike, kind))
        if s is None:
            return None
        s = s.loc[:stamp]
        if s.empty or s.index[-1].normalize() != stamp.normalize() or stamp - s.index[-1] > MAX_STALENESS:
            return None
        return float(s.iloc[-1])


def load_lots(lake: Path) -> dict[str, int]:
    """Lot size per expiry, from the first row of each file."""
    import json
    lots = {}
    for path in sorted(lake.glob("expiry=*.jsonl")):
        with path.open(encoding="utf-8") as handle:
            row = json.loads(handle.readline())
        lots[row["expiry"]] = int(row["lot_size"])
    return lots


def leg_cost(values: list[tuple[float, bool]], slippage_bps: float) -> float:
    """Rupee cost of a list of (premium value, sell_side) leg orders."""
    return sum(one_side(v, sell_side=sell, instrument_class=InstrumentClass.EQUITY_OPTIONS).total
               + v * slippage_bps / 1e4 for v, sell in values)


# ---------------------------------------------------------------- H1

def build_h1(chain: Chain, spot: pd.Series) -> pd.DataFrame:
    sessions = sorted(spot.index.normalize().unique())
    rows = []
    for d, nxt in zip(sessions, sessions[1:]):
        t_in, t_out = at(d, H1_ENTRY), at(nxt, H1_EXIT)
        if t_in not in spot.index or t_out not in spot.index:
            continue
        s_in, s_out = float(spot.loc[t_in]), float(spot.loc[t_out])
        live = [e for e in chain.expiries if pd.Timestamp(e) > d]
        if not live:
            continue
        expiry = live[0]
        strike = min(chain.strikes[expiry], key=lambda k: abs(k - s_in))
        if abs(strike - s_in) > MAX_ATM_DISTANCE:
            continue
        px = {(kind, when): chain.price(expiry, strike, kind, stamp)
              for kind in ("CE", "PE") for when, stamp in (("in", t_in), ("out", t_out))}
        if any(v is None for v in px.values()):
            continue
        lot = chain.lots[expiry]
        p_in = px[("CE", "in")] + px[("PE", "in")]
        p_out = px[("CE", "out")] + px[("PE", "out")]
        notional = lot * s_in

        years = ((pd.Timestamp(expiry) + EXPIRY_CLOSE) - t_in).total_seconds() / (365.0 * 86400.0)
        vol = implied_vol_from_straddle(p_in, s_in, strike, years, DEFAULT_RATE)
        delta = straddle_delta(s_in, strike, years, vol, DEFAULT_RATE) if vol is not None else np.nan

        rows.append({
            "session": d, "next": nxt, "expiry": expiry, "strike": strike, "lot": lot,
            "notional": notional, "premium_pct": p_in / s_in,
            "gap_days": (nxt - d).days,
            "gross_rs": (p_out - p_in) * lot,
            "hedge_rs": -delta * lot * (s_out - s_in) if np.isfinite(delta) else np.nan,
            "orders": [(px[("CE", "in")] * lot, False), (px[("PE", "in")] * lot, False),
                       (px[("CE", "out")] * lot, True), (px[("PE", "out")] * lot, True)],
            "premium_rs": p_in * lot,
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- H2

def build_h2(chain: Chain, spot: pd.Series) -> pd.DataFrame:
    rows = []
    for expiry in chain.expiries:
        d = pd.Timestamp(expiry)
        t_in, t_out = at(d, H2_ENTRY), at(d, H2_EXIT)
        if t_in not in spot.index:
            continue
        s_in = float(spot.loc[t_in])
        strikes = chain.strikes[expiry]
        k = min(strikes, key=lambda x: abs(x - s_in))
        if abs(k - s_in) > MAX_ATM_DISTANCE:
            rows.append({"session": d, "skipped": "ATM outside the band"})
            continue
        legs = {("CE", k): -1, ("PE", k): -1, ("CE", k + H2_WING_POINTS): 1, ("PE", k - H2_WING_POINTS): 1}
        if any(strike not in strikes for _, strike in legs):
            rows.append({"session": d, "skipped": "wing outside the band"})
            continue
        px_in = {leg: chain.price(expiry, leg[1], leg[0], t_in) for leg in legs}
        px_out = {leg: chain.price(expiry, leg[1], leg[0], t_out) for leg in legs}
        if any(v is None for v in (*px_in.values(), *px_out.values())):
            rows.append({"session": d, "skipped": "missing print"})
            continue
        lot = chain.lots[expiry]
        credit_in = -sum(sign * px_in[leg] for leg, sign in legs.items())
        credit_out = -sum(sign * px_out[leg] for leg, sign in legs.items())
        orders = ([(px_in[leg] * lot, sign < 0) for leg, sign in legs.items()]
                  + [(px_out[leg] * lot, sign > 0) for leg, sign in legs.items()])
        rows.append({
            "session": d, "skipped": None, "expiry": expiry, "strike": k, "lot": lot,
            "notional": lot * s_in, "premium_pct": credit_in / s_in,
            "gross_rs": (credit_in - credit_out) * lot,
            "max_loss_rs": (H2_WING_POINTS - credit_in) * lot,
            "orders": orders, "premium_rs": credit_in * lot,
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- report

def bps(frame: pd.DataFrame, column: str) -> np.ndarray:
    return (frame[column] / frame["notional"] * 1e4).to_numpy()


def net_bps(frame: pd.DataFrame, slippage_bps: float) -> np.ndarray:
    cost = frame["orders"].map(lambda o: leg_cost(o, slippage_bps))
    return ((frame["gross_rs"] - cost) / frame["notional"] * 1e4).to_numpy()


def line(label: str, x: np.ndarray) -> str:
    return f"  {label:34s}{len(x):5d}{x.mean():10.3f}{x.std(ddof=1):9.2f}{t_stat(x):8.2f}"


def report(name: str, frame: pd.DataFrame, extra: list[str]) -> None:
    gross = bps(frame, "gross_rs")
    net = net_bps(frame, DECLARED_OPTION_SLIPPAGE_BPS)
    half = len(frame) // 2
    print(f"\n{name}: {len(frame)} trades, {frame['session'].min().date()} .. {frame['session'].max().date()}, "
          f"premium {frame['premium_pct'].mean() * 100:.2f}% of spot")
    print(f"  {'':34s}{'n':>5s}{'mean bps':>10s}{'sd':>9s}{'t':>8s}")
    print(line("GROSS", gross))
    print(line("cost", gross - net))
    print(line("NET (declared)", net))
    print(line("net, first half", net[:half]))
    print(line("net, second half", net[half:]))
    for text in extra:
        print(text)
    rs = frame["gross_rs"] - frame["orders"].map(lambda o: leg_cost(o, DECLARED_OPTION_SLIPPAGE_BPS))
    print(f"  per lot: net mean Rs {rs.mean():,.0f}, worst Rs {rs.min():,.0f}, best Rs {rs.max():,.0f}; "
          f"net / premium {rs.sum() / frame['premium_rs'].sum() * 100:+.2f}%")
    print(f"  slippage sweep (bps of premium/side -> net bps, t):  " + "  ".join(
        f"{s:g}:{net_bps(frame, s).mean():+.2f} ({t_stat(net_bps(frame, s)):+.2f})"
        for s in OPTION_SLIPPAGE_SWEEP_BPS))


def demo() -> None:
    """Synthetic check: expiry roll, strike choice, and the P&L signs."""
    d1, d2 = pd.Timestamp("2025-01-07"), pd.Timestamp("2025-01-08")
    stamps = [at(d1, "09:30"), at(d1, "15:15"), at(d1, "15:20"), at(d2, "09:30")]
    spot = pd.Series([100.0, 101.0, 101.0, 104.0], index=stamps)
    rows = []
    for expiry, (ce, pe) in {"2025-01-07": ((6, 1), (6, 1)), "2025-01-14": ((5, 8), (5, 6))}.items():
        for strike in (-50.0, 50.0, 100.0, 250.0):
            for kind, (a, b) in (("CE", ce), ("PE", pe)):
                wing = strike != 100.0
                for ts, px in zip(stamps, (a, b, a, b)):
                    rows.append({"ts": ts, "expiry": expiry, "strike": strike, "type": kind,
                                 "close": 0.5 if wing else float(px)})
    chain = Chain(pd.DataFrame(rows), {"2025-01-07": 10, "2025-01-14": 10})
    h1 = build_h1(chain, spot)
    assert list(h1["expiry"]) == ["2025-01-14"], "H1 rolls past an expiry that is the entry session"
    assert h1["strike"].iloc[0] == 100.0 and h1["gross_rs"].iloc[0] == (14 - 10) * 10
    h2 = build_h2(chain, spot)
    live = h2[h2["skipped"].isna()]
    assert list(live["expiry"]) == ["2025-01-07"], "only the expiry session trades H2"
    assert live["gross_rs"].iloc[0] == (11 - 1) * 10, "short fly earns the straddle's decay"
    assert net_bps(live, 0.0)[0] < bps(live, "gross_rs")[0], "costs are charged"
    print("day_night_straddle_study demo: all checks passed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake", type=Path, default=OPTIONS_MINUTE_LAKE)
    parser.add_argument("--lake-root", type=Path, default=LAKE_ROOT)
    parser.add_argument("--demo", action="store_true", help="synthetic self-check, touches no real returns")
    parser.add_argument("--cell", choices=("h1", "h2", "both"), default="both",
                        help="h2 alone on the expiry-day lake (--entry-offset 1 --width 8 backfill)")
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0

    chain = Chain(load_option_minutes(args.lake), load_lots(args.lake))
    spot = load_spot_minutes(args.lake_root)

    if args.cell != "h2":
        run_h1(chain, spot)
    if args.cell != "h1":
        run_h2(chain, spot)
    return 0


def run_h1(chain: Chain, spot: pd.Series) -> None:
    h1 = build_h1(chain, spot)
    hedged = h1.dropna(subset=["hedge_rs"])
    weekday = h1[h1["gap_days"] == 1]
    longer = h1[h1["gap_days"] > 1]
    report(H1_NAME, h1, [
        line("diag: static index hedge, gross", ((hedged["gross_rs"] + hedged["hedge_rs"])
                                                  / hedged["notional"] * 1e4).to_numpy()),
        line("diag: weekday nights, net", net_bps(weekday, DECLARED_OPTION_SLIPPAGE_BPS)),
        line("diag: weekend/holiday gaps, net", net_bps(longer, DECLARED_OPTION_SLIPPAGE_BPS)),
    ])


def run_h2(chain: Chain, spot: pd.Series) -> None:
    h2_all = build_h2(chain, spot)
    h2 = h2_all[h2_all["skipped"].isna()].reset_index(drop=True)
    skipped = h2_all["skipped"].dropna().value_counts().to_dict()
    report(H2_NAME, h2, [
        f"  skipped expiry sessions: {skipped or 'none'}",
        f"  capped max loss per lot: mean Rs {h2['max_loss_rs'].mean():,.0f}",
    ])


if __name__ == "__main__":
    raise SystemExit(main())
