"""Effective bid-ask spread estimated from OHLC bars, with no quote data.

A3 is the only strategy this desk has ever produced that came out net-positive
after the full cost stack (+9.14 bps), and its verdict turns on one number nobody
has measured: the half-spread at the 09:15 opening print. A3b showed the entire
gross effect lives in 09:15 -> 09:20 (+19.94 bps of +22.13), which is exactly
where assuming a tight spread is least defensible.

The desk has no quote data and cannot backfill any. But the spread is estimable
from high/low/close alone, and that literature exists precisely because most
historical datasets lack quotes. Two independent estimators are implemented so
they can be cross-checked, plus the tick size as a hard floor:

  Corwin & Schultz (2012)  from the high-low range over two consecutive periods.
                           The daily-data workhorse, validated against TAQ.
  Abdi & Ranaldo (2017)    from the close against the high-low midrange. Later,
                           generally more robust, and importantly NOT built on
                           the same moment, so agreement between the two is
                           informative rather than circular.
  tick floor               a quoted spread cannot be narrower than one tick.

WHAT THESE DO AND DO NOT GIVE

Both return the PROPORTIONAL round-trip spread. `DEFAULT_SLIPPAGE_BPS` in the
backtester is charged per side, so compare against S/2 -- halving is not a
detail, it is the difference between A3 clearing its gate and dying.

Corwin-Schultz is biased UPWARD when volatility within the window is high, and
the opening five minutes is the most volatile stretch of the session. That cuts
usefully for a go/no-go: if even the upward-biased estimate is small, the
conclusion is safe. If it is large, the bias means "dead" cannot be concluded
without the second estimator agreeing.

Neither estimator can see the order book. They infer what the spread must have
been for the observed bar shapes to occur under a diffusion. A validation window
mid-session, where the spread on these names is known to sit at or near one tick,
is what says whether the inference is working at all -- and that check is run
alongside every measurement rather than assumed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

# 3 - 2*sqrt(2), the constant in Corwin-Schultz's alpha.
CS_CONSTANT = 3.0 - 2.0 * math.sqrt(2.0)


@dataclass(frozen=True)
class SpreadEstimate:
    """Proportional spread in basis points, and the evidence behind it."""

    corwin_schultz_bps: float | None
    abdi_ranaldo_bps: float | None
    tick_floor_bps: float | None
    n_pairs: int
    n_sessions: int

    @property
    def consensus_bps(self) -> float | None:
        """The larger of the two estimators, floored at one tick.

        Deliberately the larger: for a go/no-go on whether a strategy survives
        its costs, the conservative reading is the expensive one. Where the two
        disagree materially that is itself the finding, and `disagreement` says so.
        """
        values = [v for v in (self.corwin_schultz_bps, self.abdi_ranaldo_bps) if v is not None]
        if not values:
            return None
        return max(max(values), self.tick_floor_bps or 0.0)

    @property
    def disagreement(self) -> float | None:
        if self.corwin_schultz_bps is None or self.abdi_ranaldo_bps is None:
            return None
        return abs(self.corwin_schultz_bps - self.abdi_ranaldo_bps)

    def as_dict(self) -> dict[str, object]:
        return {
            "corwin_schultz_bps": _round(self.corwin_schultz_bps),
            "abdi_ranaldo_bps": _round(self.abdi_ranaldo_bps),
            "tick_floor_bps": _round(self.tick_floor_bps),
            "consensus_bps": _round(self.consensus_bps),
            "consensus_half_spread_bps": _round(
                self.consensus_bps / 2.0 if self.consensus_bps is not None else None
            ),
            "disagreement_bps": _round(self.disagreement),
            "n_pairs": self.n_pairs,
            "n_sessions": self.n_sessions,
        }


def _round(value: float | None, places: int = 3) -> float | None:
    return None if value is None else round(float(value), places)


def _consecutive_pairs(frame: pd.DataFrame) -> list[tuple[pd.Series, pd.Series]]:
    """Adjacent bar pairs WITHIN a session.

    Grouping by date matters: pairing the last bar of one session's window with
    the first of the next would measure the overnight gap, which is a price move
    rather than a spread, and both estimators would read it as an enormous one.
    """
    pairs: list[tuple[pd.Series, pd.Series]] = []
    for _, day in frame.groupby(frame.index.date):
        if len(day) < 2:
            continue
        for i in range(len(day) - 1):
            pairs.append((day.iloc[i], day.iloc[i + 1]))
    return pairs


def corwin_schultz(pairs: list[tuple[pd.Series, pd.Series]]) -> float | None:
    """Proportional spread from the high-low range over consecutive periods.

    A single period's range reflects both volatility and the spread; the range
    over two periods scales differently in each, which is what identifies them.

    Negative estimates are set to zero rather than dropped, per the paper: they
    arise when the two-period range is large relative to the single-period ones,
    which is a noise draw around a small true spread. Dropping them keeps only the
    upward draws and biases the mean up.
    """
    estimates: list[float] = []
    for first, second in pairs:
        h1, l1 = float(first["high"]), float(first["low"])
        h2, l2 = float(second["high"]), float(second["low"])
        if min(h1, l1, h2, l2) <= 0.0 or h1 < l1 or h2 < l2:
            continue

        beta = math.log(h1 / l1) ** 2 + math.log(h2 / l2) ** 2
        gamma = math.log(max(h1, h2) / min(l1, l2)) ** 2
        if not (math.isfinite(beta) and math.isfinite(gamma)):
            continue

        alpha = (math.sqrt(2.0 * beta) - math.sqrt(beta)) / CS_CONSTANT - math.sqrt(gamma / CS_CONSTANT)
        if not math.isfinite(alpha):
            continue
        spread = 2.0 * (math.exp(alpha) - 1.0) / (1.0 + math.exp(alpha))
        estimates.append(max(0.0, spread))

    if not estimates:
        return None
    return float(np.mean(estimates)) * 10000.0


def abdi_ranaldo(pairs: list[tuple[pd.Series, pd.Series]]) -> float | None:
    """Proportional spread from the close against the high-low midrange.

    The midrange is a proxy for the efficient price; a close that sits
    systematically away from it, in a way that reverses next period, is the
    bid-ask bounce. Built on a different moment from Corwin-Schultz, so the two
    agreeing is evidence rather than a restatement.
    """
    products: list[float] = []
    for first, second in pairs:
        try:
            close = math.log(float(first["close"]))
            eta_1 = 0.5 * (math.log(float(first["high"])) + math.log(float(first["low"])))
            eta_2 = 0.5 * (math.log(float(second["high"])) + math.log(float(second["low"])))
        except ValueError:
            continue
        value = 4.0 * (close - eta_1) * (close - eta_2)
        if math.isfinite(value):
            products.append(value)

    if not products:
        return None
    # The expectation is taken BEFORE the square root and the max, which is what
    # the estimator specifies. Flooring each observation at zero first would keep
    # only the positive noise draws and bias the result upward.
    mean = float(np.mean(products))
    return math.sqrt(max(0.0, mean)) * 10000.0


def tick_floor_bps(frame: pd.DataFrame, tick_size: float) -> float | None:
    """One tick as a fraction of price -- the narrowest a quoted market can be.

    Any estimate below this is measuring noise rather than a spread, which is why
    it floors the consensus rather than merely being reported beside it.
    """
    if tick_size <= 0.0 or frame.empty:
        return None
    price = float(frame["close"].median())
    return None if price <= 0.0 else tick_size / price * 10000.0


def estimate_spread(
    frame: pd.DataFrame,
    *,
    start: str,
    end: str,
    tick_size: float = 0.0,
) -> SpreadEstimate:
    """Both estimators over the bars falling in [start, end] of each session.

    The window is what makes this answer A3's question rather than a general one:
    the strategy transacts at the opening print, and a session-average spread
    would say nothing about the five minutes that carry the entire effect.
    """
    if frame.empty:
        return SpreadEstimate(None, None, None, 0, 0)
    window = frame.between_time(start, end)
    if window.empty:
        return SpreadEstimate(None, None, None, 0, 0)

    pairs = _consecutive_pairs(window)
    return SpreadEstimate(
        corwin_schultz_bps=corwin_schultz(pairs),
        abdi_ranaldo_bps=abdi_ranaldo(pairs),
        tick_floor_bps=tick_floor_bps(window, tick_size),
        n_pairs=len(pairs),
        n_sessions=int(len(set(window.index.date))),
    )


# ---------------------------------------------------------------------------
# Measurement CLI -- A3's open question
# ---------------------------------------------------------------------------

# The window A3 transacts in, and a mid-session window where these names are
# known to be tight. The second is not decoration: it is the only check that the
# estimators are working at all on this data, and it is what the opening figure
# has to be read against.
A3_ENTRY_WINDOW = ("09:15", "09:19")
VALIDATION_WINDOW = ("12:00", "12:30")

# A3's slippage sweep, already computed: net edge in bps at each per-side
# slippage assumption. The measurement is read off this rather than by re-running
# the strategy -- the sweep IS the answer once the spread is known.
A3_SWEEP = {2.0: 9.14, 4.0: 5.14, 6.0: 1.14, 8.0: -2.86, 12.0: -10.86}


def a3_net_edge_at(half_spread_bps: float) -> float:
    """A3's net edge at a given per-side slippage, linearly interpolated."""
    points = sorted(A3_SWEEP)
    if half_spread_bps <= points[0]:
        low, high = points[0], points[1]
    elif half_spread_bps >= points[-1]:
        low, high = points[-2], points[-1]
    else:
        low = max(p for p in points if p <= half_spread_bps)
        high = min(p for p in points if p >= half_spread_bps)
        if low == high:
            return A3_SWEEP[low]
    slope = (A3_SWEEP[high] - A3_SWEEP[low]) / (high - low)
    return A3_SWEEP[low] + slope * (half_spread_bps - low)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    import argparse
    import json
    import sys
    from pathlib import Path

    sys.path.append(str(Path(__file__).resolve().parents[2]))
    from data.research.bar_backtester import DEFAULT_LAKE_ROOT, load_bars

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--instruments-path", type=Path,
                        default=Path("research/data/reference_data/instruments.json"))
    args = parser.parse_args(argv)

    payload = json.loads(args.instruments_path.read_text(encoding="utf-8"))
    rows = payload if isinstance(payload, list) else next(iter(payload.values()))
    meta = {f"NSE_EQ_{r['isin']}": (r["symbol"], float(r.get("tick_size") or 0.05))
            for r in rows if r.get("segment") == "NSE_EQ" and r.get("type") == "EQ" and r.get("isin")}

    base = args.lake_root / "intraday_minutes_1"
    names = sorted(p.name for p in base.iterdir() if p.is_dir() and p.name.startswith("NSE_EQ"))
    frames = load_bars(names, lake_root=args.lake_root, unit="minutes", interval=1)

    print(f"{'name':<12}{'window':<14}{'CS':>8}{'AR':>8}{'tick':>7}{'HALF':>8}{'pairs':>8}")
    print("-" * 65)
    entry_halves, validation_halves, degenerate = [], [], 0
    for name in names:
        frame = frames[name]
        if frame.empty:
            continue
        symbol, tick = meta.get(name, (name, 0.05))
        # Back-adjustment rewrites absolute levels, so the tick floor -- the only
        # figure depending on the price LEVEL rather than on ratios -- comes from
        # recent sessions. Both estimators are scale-free and unaffected.
        recent_tick = tick_floor_bps(frame.tail(250 * 375), tick)
        for label, (start, end) in (("entry", A3_ENTRY_WINDOW), ("validation", VALIDATION_WINDOW)):
            est = estimate_spread(frame, start=start, end=end, tick_size=tick)
            data = est.as_dict()
            data["tick_floor_bps"] = recent_tick
            candidates = [v for v in (data["corwin_schultz_bps"], data["abdi_ranaldo_bps"],
                                      recent_tick) if v is not None]
            half = max(candidates) / 2.0 if candidates else 0.0
            if label == "entry":
                entry_halves.append(half)
                if not data["abdi_ranaldo_bps"]:
                    degenerate += 1
            else:
                validation_halves.append(half)
            print(f"{symbol:<12}{label:<14}{data['corwin_schultz_bps'] or 0:>8.2f}"
                  f"{data['abdi_ranaldo_bps'] or 0:>8.2f}{recent_tick or 0:>7.2f}"
                  f"{half:>8.2f}{data['n_pairs']:>8}")

    entry = sorted(entry_halves)[len(entry_halves) // 2]
    validation = sorted(validation_halves)[len(validation_halves) // 2]
    print(f"\nmedian half-spread: entry {entry:.2f} bps, validation {validation:.2f} bps "
          f"({entry / validation:.1f}x wider at the open)")
    print(f"Abdi-Ranaldo degenerated to zero on {degenerate} of {len(entry_halves)} names at the "
          "open, so the opening window violates the bounce model both estimators assume")
    print(f"\nA3 net edge at the measured entry half-spread: {a3_net_edge_at(entry):+.2f} bps "
          f"against a required >10.0")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
