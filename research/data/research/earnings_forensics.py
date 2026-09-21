#!/usr/bin/env python3
"""A8d -- the matched control A8 never had.

A MEASUREMENT MODULE. No candidate documents, no trial budget, same contract as
`insider_forensics.py` (A15b) and `benchmarks.py` (A2c). Committed rather than
left in a scratch directory because A4 is this repo's standing lesson on what an
uncommitted study is worth as evidence.

WHY THIS EXISTS. `a8pead_h5_graded_neutral` is the programme's leading candidate
at 8/9, and every number behind it comes from `drift_profile`, which compares
good-news events to bad-news events and controls for NOTHING. It never asks what
those names were already doing. A15b showed that omission can invert a reading
completely: A15's raw leg table said insider buying predicted nothing, and a
matched control said it was the stronger leg at t = +7.63 -- the raw reading was
the names' own trailing drift cancelling a real signal.

The same confound is MORE likely here, not less, because of how A8 scores. Its
surprise measure IS the announcement session's abnormal return standardised by
trailing volatility. So "good news" means, by construction, a large positive
return on session t. If these names were already drifting, or if there is any
short-horizon continuation at all, part of A8's drift is momentum rather than
under-reaction to earnings -- and nothing in the gate set can see the difference.

THE ONE DESIGN POINT THAT DECIDES VALIDITY. The matching variable is the trailing
60-session abnormal return ending at t-1, NOT at t. A8's score is session t's own
return, so a trailing window that included t would match partly on the signal
itself and control away the very thing under test. Ending at t-1 asks the right
question: given two names that had been doing the SAME thing up to the eve of the
announcement, does the one that then reported well outperform the one that
reported badly?

WHAT THE CONTROL GROUP IS. Every non-event name that was a universe member on the
same session, in the same trailing-return quintile. That holds the date, the
liquidity band and the prior drift fixed at once, and it cancels A2c's breadth
premium exactly -- which matters because A8's own entry records that its raw
levels are negative in both legs for precisely that reason ("the event names are
large caps measured against a cross-sectional mean over 2,375 names including the
microcap tail").

Horizons are 5 and 21: the cell gate 9 promoted, and A8's original headline.
Universes are 500 (where A8 measured) and 200 (roughly NSE's single-stock-futures
list, the widest band this desk could hold short -- the constraint A15b showed is
binding across three separate families).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.earnings_calendar import (  # noqa: E402
    DEFAULT_CALENDAR_ROOT,
    load_events,
)
from data.research.earnings_signal import (  # noqa: E402
    SURPRISE_VOL_SESSIONS,
    abnormal_returns,
    calendar_coverage_end,
    drop_impossible_names,
    reaction_sessions,
    restrict_to_universe,
    surprise_scores,
)
from data.research.insider_forensics import (  # noqa: E402
    QUINTILES,
    compounded_windows,
    one_sample_t,
    quintile_demeaned,
    welch,
)
from data.research.fno_eligibility import (  # noqa: E402
    single_stock_futures,
    ssf_columns,
    ssf_member_mask,
)
from data.research.liquid_universe import UniverseParams, select_universe  # noqa: E402
from data.research.momentum_study import (  # noqa: E402
    PIT_PANEL_ROOT,
    load_closes_pit,
    pit_isin_aliases,
    pit_notional_panel,
)

# A8's surviving cell and its original headline.
HORIZONS = (5, 21)

# The window the match is made on. 60 sessions matches A8's own surprise
# volatility window, so the control asks about the same stretch of history the
# score is standardised over.
MATCH_WINDOW = SURPRISE_VOL_SESSIONS

# 500 and 200 are the liquidity proxies A8/A8b/A8d were measured on. "ssf" is
# the REAL shortable set -- the ~210 names NSE lists futures on -- and it is not
# the same shape as either: it spans turnover ranks 1-100/101-200/201-500 as
# 78/72/60. See `fno_eligibility.py`. Applying today's list historically is
# lookahead, so the ssf row is an UPPER BOUND on what an SSF book could have done.
UNIVERSES: tuple[int | str, ...] = (500, 200, "ssf")


def load_panel(pit_root: Path, calendar_root: Path) -> dict[str, Any]:
    """A8's panel and scored events, point-in-time, cut at calendar coverage.

    The pit source is used rather than the Upstox lake because that is what A8's
    surviving cell was re-run on, and because the lake holds no delisted name --
    which bites hardest on the bad-news leg that carries most of A8's drift.
    """
    raw = load_events(calendar_root)
    if not raw:
        raise SystemExit(f"no earnings calendar under {calendar_root}; "
                         "run python3 -m data.research.earnings_calendar")

    closes, _ = load_closes_pit(pit_root)
    closes, _ = drop_impossible_names(closes)
    notional = pit_notional_panel(pit_root).reindex(index=closes.index, columns=closes.columns)

    placed = reaction_sessions(raw, closes.index)
    # A filing carries whatever ISIN was current that quarter; the pit panel holds
    # one column per company keyed to its earliest. Fold the two, or a company
    # that split mid-sample becomes two half-length series.
    alias = pit_isin_aliases(pit_root)
    placed["column"] = placed["column"].map(lambda c: alias.get(c, c))

    end = calendar_coverage_end(placed)
    if end is not None:
        closes, notional = closes.loc[:end], notional.loc[:end]
        placed = placed[placed["session"] <= end]

    scored = surprise_scores(placed, closes)
    abn = abnormal_returns(closes)

    # Trailing window ending at t-1. The shift is the whole validity argument:
    # A8's score IS session t's abnormal return, so matching on a window that
    # included t would control away the signal.
    trailing_at_t, _ = compounded_windows(abn, MATCH_WINDOW)
    trailing = trailing_at_t.shift(1)

    forwards = {h: compounded_windows(abn, h)[1] for h in HORIZONS}
    return {"closes": closes, "notional": notional, "scored": scored,
            "trailing": trailing, "forwards": forwards}


def universe_events(
    panel: dict[str, Any], target: int | str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    if target == "ssf":
        lots = single_stock_futures()
        member = ssf_member_mask(panel["closes"], ssf_columns(set(lots)))
    else:
        member = select_universe(panel["notional"], UniverseParams(target_size=int(target)))
    member = member.reindex(index=panel["closes"].index,
                            columns=panel["closes"].columns).fillna(False)
    return restrict_to_universe(panel["scored"], member), member


def matched_frame(
    panel: dict[str, Any],
    events: pd.DataFrame,
    member: pd.DataFrame,
    horizon: int,
    boundary: pd.Timestamp,
) -> pd.DataFrame:
    """One row per (event session, priced member): era, trailing quintile, kind, forward.

    kind 2 = good news (score > 0), 1 = bad news (score < 0), 0 = control.
    """
    good = set(zip(events.loc[events["score"] > 0, "session"],
                   events.loc[events["score"] > 0, "column"]))
    bad = set(zip(events.loc[events["score"] < 0, "session"],
                  events.loc[events["score"] < 0, "column"]))
    ranks = panel["trailing"].where(member).rank(axis=1, pct=True)
    forward = panel["forwards"][horizon]

    rows: list[tuple[str, int, int, float]] = []
    for session in events["session"].unique():
        if session not in ranks.index:
            continue
        pct_row = ranks.loc[session].dropna()
        fwd_row = forward.loc[session]
        era = "early" if session <= boundary else "late"
        for name, pct in pct_row.items():
            value = fwd_row.get(name)
            if value is None or not np.isfinite(value):
                continue
            key = (session, name)
            kind = 1 if key in bad else (2 if key in good else 0)
            rows.append((era, int(min(int(pct * QUINTILES), QUINTILES - 1)), kind, float(value)))
    return pd.DataFrame(rows, columns=["era", "quintile", "kind", "fwd"])


def raw_spread(panel: dict[str, Any], events: pd.DataFrame, horizon: int) -> tuple:
    """A8's own statistic: good minus bad, no control. Reported for comparison."""
    forward = panel["forwards"][horizon]
    good, bad = [], []
    for session, column, score in zip(events["session"], events["column"], events["score"]):
        if column not in forward.columns or session not in forward.index:
            continue
        value = forward.at[session, column]
        if not np.isfinite(value):
            continue
        (good if score > 0 else bad).append(float(value))
    good, bad = np.asarray(good), np.asarray(bad)
    spread, t_spread = welch(good, bad)
    return good, bad, spread, t_spread


def report(panel: dict[str, Any]) -> None:
    closes = panel["closes"]
    boundary = closes.index[len(closes.index) // 2]
    print(f"panel {closes.shape[0]:,} sessions x {closes.shape[1]:,} names, "
          f"{len(panel['scored']):,} scored events, era boundary {boundary.date()}")
    print(f"matching on the trailing {MATCH_WINDOW}-session abnormal return ending at t-1 "
          f"(NOT t: A8's score is t's own return)")

    for target in UNIVERSES:
        events, member = universe_events(panel, target)
        print()
        print("=" * 94)
        print(f"UNIVERSE {target}: {len(events):,} in-universe events over "
              f"{events['column'].nunique()} names")
        print("=" * 94)
        print(f"{'h':>3}{'RAW good':>11}{'RAW bad':>10}{'RAW spread':>12}{'t':>8}"
              f"{'|':>3}{'MCH good':>11}{'MCH bad':>10}{'MCH spread':>12}{'t':>8}"
              f"{'survives':>10}")
        for horizon in HORIZONS:
            good, bad, spread, t_spread = raw_spread(panel, events, horizon)
            frame = matched_frame(panel, events, member, horizon, boundary)
            good_d, bad_d = quintile_demeaned(frame)
            if good_d.size < 2 or bad_d.size < 2:
                continue
            m_spread, m_t = welch(good_d, bad_d)
            kept = m_spread / spread if spread else float("nan")
            print(f"{horizon:>3}{good.mean()*1e4:>11.1f}{bad.mean()*1e4:>10.1f}"
                  f"{spread:>12.1f}{t_spread:>8.2f}{'|':>3}"
                  f"{good_d.mean()*1e4:>11.1f}{bad_d.mean()*1e4:>10.1f}"
                  f"{m_spread:>12.1f}{m_t:>8.2f}{kept:>9.0%}")

        print()
        print("  gate 9 on the MATCHED spread -- both eras same sign, weaker |t| >= 2.0")
        print(f"  {'h':>3}{'era':>7}{'good':>10}{'t':>7}{'bad':>10}{'t':>7}"
              f"{'SPREAD':>10}{'Welch t':>9}  verdict")
        for horizon in HORIZONS:
            frame = matched_frame(panel, events, member, horizon, boundary)
            stats: dict[str, tuple] = {}
            for era in ("early", "late"):
                good_d, bad_d = quintile_demeaned(frame[frame["era"] == era])
                if good_d.size < 2 or bad_d.size < 2:
                    continue
                stats[era] = (good_d, bad_d) + welch(good_d, bad_d)
            if len(stats) < 2:
                continue
            weaker = min(abs(stats[e][3]) for e in stats)
            same_sign = len({np.sign(stats[e][2]) for e in stats}) == 1
            for era, (good_d, bad_d, spread, t_spread) in stats.items():
                mark = ("PASS" if same_sign and weaker >= 2.0 else "FAIL") if era == "late" else ""
                print(f"  {horizon:>3}{era:>7}{good_d.mean()*1e4:>10.1f}"
                      f"{one_sample_t(good_d):>7.2f}{bad_d.mean()*1e4:>10.1f}"
                      f"{one_sample_t(bad_d):>7.2f}{spread:>10.1f}{t_spread:>9.2f}  {mark}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--calendar-root", type=Path, default=DEFAULT_CALENDAR_ROOT)
    args = parser.parse_args(argv)
    report(load_panel(args.pit_root, args.calendar_root))
    return 0


def demo() -> None:
    """Self-check for the one thing here that would fail silently: the t-1 shift.

    If the matching window ended at t instead of t-1 it would include A8's own
    signal, and the test would control away the effect it is measuring. A
    constructed panel where session t's return is the ONLY thing distinguishing
    two otherwise identical names pins the difference.
    """
    idx = pd.DatetimeIndex(pd.bdate_range("2020-01-01", periods=120))
    abn = pd.DataFrame(0.0, index=idx, columns=["A", "B"])
    event = idx[80]
    abn.loc[event, "A"] = 0.10          # the announcement jump, only on session t
    trailing_at_t, _ = compounded_windows(abn, 5)
    trailing_at_prev = trailing_at_t.shift(1)

    # Ending at t, the jump is INSIDE the window -- A and B differ, so matching
    # on it would pair the good-news name against a different control group.
    assert abs(float(trailing_at_t.at[event, "A"]) - 0.10) < 1e-9
    # Ending at t-1 the jump is outside it, and the two names are indistinguishable
    # on history, which is exactly the comparison the test needs.
    assert abs(float(trailing_at_prev.at[event, "A"])) < 1e-12
    assert abs(float(trailing_at_prev.at[event, "B"])) < 1e-12

    # And the forward window must start at t+1, so the jump is never earned.
    _, forward = compounded_windows(abn, 5)
    assert abs(float(forward.at[event, "A"])) < 1e-12, "the jump leaked into the forward window"

    print("earnings_forensics demo: ok")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
    else:
        raise SystemExit(main())
