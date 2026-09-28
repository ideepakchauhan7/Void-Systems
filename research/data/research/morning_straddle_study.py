#!/usr/bin/env python3
"""M1 -- the variance premium in the 09:30-11:00 morning. ONE declared cell.

Inside the A11 straddle hypothesis. A MEASUREMENT, NOT A CANDIDATE: no
document is emitted, for the same reason as H1/H2 (research log 109): an "A11"
document would register a 19th hypothesis family under MFT-016. Declared
2026-09-28 at the Head of Trading's request in session chat, and committed
before any 09:30-11:00 return was examined.

WHY THIS WINDOW, DISCLOSED

This cell was proposed AFTER H1's null (log 109), so it is a follow-up and
counts as a trial. A12 earned ~1 bps of notional an hour, 11:00-15:29. A11b's
five-session hold earned +4.61 bps against ~22.7 that rate implies, which
leaves ~18 bps unaccounted for. H1 showed it is not in 15:20 -> 09:30. The one
stretch of the session no study has measured is 09:30-11:00. A3b showed the
first minutes are where the gap is priced, so the window starts at 09:30,
not 09:15.

The residual was never significant, and that sets the prior: A12's rate
scaled to 22 hours is 22.7 +/- 9.3 bps, and against A11b's one-cell SE of 5.7
the residual is 18.1 +/- 11.0, t = 1.65. "The missing premium is in the
morning" is therefore a weak hypothesis before any data is read.

THE CELL: `m1_short_atm_straddle_0930_1100_hedged`

A12's construction, exactly, with only the window changed. Sell the ATM
straddle on the nearest weekly expiry at 09:30, delta-hedge every 15 minutes
in the index, and buy it back at 11:00. INR 5M gross, option slippage 102.7
bps of premium a side (the Corwin-Schultz median), costs from A12's
`cost_bps`. Same code path as A12 (`build_session_trades` with the window
passed in), so the two results are directly comparable. The LONG straddle is
this cell's mirror, less a second set of costs; a negative gross is reported
as the long side's gross, not as a new cell.

Reported alongside, not as cells: the straddle leg alone (the unhedged,
low-capital version), a slippage sweep, and chronological halves.

KNOWN CEILINGS, BEFORE THE RUN

* A hedged book needs index futures (one lot ~INR 16 lakh): it is not a
  low-capital trade. The unhedged diagnostic is what one lot could do.
* A12's `cost_bps` books the straddle as ONE option order a side, not two.
  At INR 5M that understates brokerage by ~0.1 bps. Kept for comparability
  with A12.
* Net edge hurdle: 10 bps. 1.5 hours at A12's rate is ~1.5 bps gross.

PREDICTION (written before the run, 2026-09-28)

Gross for the short is between -2 and +3 bps, |t| < 2: the morning behaves
roughly like the rest of the session, and does NOT hold the ~-4 bps a session
the residual would need (18 bps over ~4-5 sessions). Cost is ~4-5 bps (fewer
rehedges than A12's 18), so net is -2 to -6 bps. The unhedged straddle leg
has the same sign and a larger sd. Verdict: no tradable edge on either side,
and the A11b/A12 residual is read as noise between two studies, not as a
premium sitting in one window.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.intraday_straddle_study import (  # noqa: E402
    DECLARED_OPTION_SLIPPAGE_BPS,
    LAKE_ROOT,
    OPTION_SLIPPAGE_SWEEP_BPS,
    OPTIONS_MINUTE_LAKE,
    build_session_trades,
    cost_bps,
    load_option_minutes,
    load_spot_minutes,
    t_stat,
)

CELL = "m1_short_atm_straddle_0930_1100_hedged"
ENTRY_TIME, EXIT_TIME = "09:30", "11:00"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake", type=Path, default=OPTIONS_MINUTE_LAKE)
    parser.add_argument("--lake-root", type=Path, default=LAKE_ROOT)
    args = parser.parse_args(argv)

    trades = build_session_trades(load_option_minutes(args.lake), load_spot_minutes(args.lake_root),
                                  entry_time=ENTRY_TIME, exit_time=EXIT_TIME)
    if not trades:
        print("no session trades built", file=sys.stderr)
        return 1
    gross = np.array([t.gross_bps for t in trades])
    straddle = np.array([t.straddle_bps for t in trades])
    hedge = np.array([t.hedge_bps for t in trades])
    costs = np.array([cost_bps(t, DECLARED_OPTION_SLIPPAGE_BPS) for t in trades])
    net = gross - costs
    half = len(net) // 2
    sessions = [t.session for t in trades]

    print(f"{CELL}: {len(trades)} sessions, {min(sessions).date()} .. {max(sessions).date()}, "
          f"median rehedges {int(np.median([t.rehedges for t in trades]))}")
    print(f"  {'':30s}{'mean bps':>10s}{'sd':>9s}{'t':>8s}")
    for label, x in (("straddle leg (unhedged diag)", straddle), ("hedge leg", hedge), ("GROSS", gross),
                     ("cost", costs), ("NET (declared)", net),
                     ("net, first half", net[:half]), ("net, second half", net[half:])):
        print(f"  {label:30s}{x.mean():10.3f}{x.std(ddof=1):9.2f}{t_stat(x):8.2f}")
    print(f"  gross per hour: {gross.mean() / 1.5:+.3f} bps (A12, 11:00-15:29: +1.03)")
    print("  slippage sweep (bps of premium/side -> net bps, t):  " + "  ".join(
        f"{s:g}:{(gross - [cost_bps(t, s) for t in trades]).mean():+.2f} "
        f"({t_stat(gross - np.array([cost_bps(t, s) for t in trades])):+.2f})"
        for s in OPTION_SLIPPAGE_SWEEP_BPS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
