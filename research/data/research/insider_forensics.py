#!/usr/bin/env python3
"""A15b -- forensics on A15, and the matched-control design this desk should reuse.

A MEASUREMENT MODULE. It emits no candidate documents and spends no trial budget,
exactly as `benchmarks.py` did for A2c and the drift profile did for A8. It is
committed because A4 is this repo's standing lesson on what an uncommitted study
is worth as evidence: written down and re-run, it inverted.

WHAT IT ESTABLISHED

A15's two declared cells both REJECT, and its raw leg table says insider BUYING
predicts nothing while SELLING predicts -206 bps. That reading is confounded.
Insiders sell after a run-up and buy after a fall:

    universe 500   trailing-60      forward-60
    sell leg       +218.5 (t 20.0)  -209.6 (t -21.0)
    buy  leg       -265.3 (t -11.7)  -19.1 (t  -0.9)

So a book long-buys/short-sells is MECHANICALLY long recent losers and short
recent winners -- a reversal factor. The raw spread cannot tell that apart from
information, and the unconditional buy leg is a real positive signal cancelled by
the drag of the names' own recent fall.

THE FIX, AND IT IS THE REUSABLE PART. Compare every event to non-event names in
the SAME session, the SAME universe and the SAME trailing-return quintile. That
holds the reversal state, the date and the liquidity band fixed at once, and it
cancels A2c's breadth premium exactly -- which matters because the LEVELS here
are badly contaminated by it (abnormal return is measured against a
cross-sectional mean including the microcap tail, so every liquid name reads
hugely negative post-2020 for reasons that have nothing to do with insiders).

Controlled that way the reading reverses:

    universe 500   vs matched control
    buy  leg       +161.1 bps (t +7.63)
    sell leg        -67.0 bps (t -6.75)

AND THE RESULT THAT DECIDES IT. Neither leg is era-stable -- the buy leg works
only pre-2020, and the sell leg REVERSES SIGN at t = +8.27 early against
t = -25.05 late. But both legs move together, which is a large time-varying
common component that a dollar-neutral book removes. So gate 9's test belongs on
the SPREAD:

    universe  era     matched spread   Welch t
    500       early       +109.7         3.60   <- passes: both eras positive,
    500       late        +352.4        10.24      weaker era above 2.0
    200       early        +47.0         1.14   <- fails
    200       late        +363.4         7.27

The effect lives in names 200-500 by liquidity. India has 46 SLB-eligible stocks
and 210 single-stock futures -- 60 of which DO sit in the 201-500 band, so the
"no instrument reaches that band" reading is wrong (see `fno_eligibility.py`).
Measured on the real set the early era reads t = 1.72, still short of the 2.0
gate 9 requires, so the conclusion survives its own correction. There is no
instrument that holds ENOUGH of that band
short for sixty sessions. The alpha is real and unreachable -- the third family
after A2c and A8b to die on breadth rather than on statistics.

EVERY FIGURE ABOVE IS THIS MODULE'S OWN OUTPUT, not the scratch pass that
produced the first reading. Those differed slightly in the first two tables --
pooled rather than quintile-balanced controls, and a trailing window offset by
one session -- and the era table, which is the one that decides the verdict,
reproduces bit for bit. Quoting a number no committed code produces is the A4
failure, so the header is regenerated from a real run rather than transcribed.

WHY THIS IS NOT A CANDIDATE. The matched-control book is a construction chosen
AFTER seeing A15's result. Running it as a cell would be the post-hoc rescue this
repo warns about most often (A12's full-session hold, A8b's late-era x 100
slice). It must be pre-declared, and it should not be until someone identifies an
instrument for that band -- a broker and market-structure question with a price,
not a research task.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.earnings_signal import (  # noqa: E402
    abnormal_returns,
    calendar_coverage_end,
    drop_impossible_names,
)
from data.research.insider_calendar import DEFAULT_CALENDAR_ROOT, load_events  # noqa: E402
from data.research.insider_study import (  # noqa: E402
    build_events,
    reaction_sessions,
    symbol_timeline,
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
    pit_notional_panel,
)

HORIZON = 60
QUINTILES = 5

# 500 is where A15 measured. 200 was ORIGINALLY included here on the claim that
# it is "roughly NSE's single-stock-futures list (~208 names)" -- that claim is
# WRONG and was withdrawn 2026-09-16 (see the A8e entry in CLAUDE.md). The count
# is right and the composition is not: 60 of the real 210 SSF names sit in the
# 201-500 turnover band and 40 of the top-200 names carry no future at all. 200
# is kept as the liquidity proxy A15b was recorded on; "ssf" is the real set.
# Applying today's eligibility list historically is lookahead, so the ssf row is
# an UPPER BOUND on what a futures book could have done.
UNIVERSES: tuple[int | str, ...] = (500, 200, "ssf")

# The widest universe, used only to probe where the disclosure record ends.
BASE_UNIVERSE = 500


def welch(a: np.ndarray, b: np.ndarray) -> tuple[float, float]:
    """(difference in bps, Welch t). Unequal variances AND unequal sizes.

    Student's t would be wrong here for a reason A15 demonstrates: the legs run
    3.6:1, and `drift_profile`'s pooled statistic -- whose mean is not the
    difference of leg means when sizes differ -- reports t = 17.48 where this
    reports 8.31, and in the promoter table disagrees with its own spread in SIGN.
    """
    if a.size < 2 or b.size < 2:
        return float("nan"), float("nan")
    diff = a.mean() - b.mean()
    se = np.sqrt(a.var(ddof=1) / a.size + b.var(ddof=1) / b.size)
    return diff * 1e4, (diff / se if se > 0 else float("nan"))


def one_sample_t(x: np.ndarray) -> float:
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(x.size))) if x.size > 1 else float("nan")


def compounded_windows(abn: pd.DataFrame, horizon: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """`(trailing, forward)` compounded abnormal return over `horizon` sessions.

    Via cumulative log growth rather than a per-event python loop, which is what
    makes a 2,783 x 3,272 panel tractable. Compounded, not summed: adding sixty
    arithmetic returns lets one unadjusted corporate action contribute thousands
    of bps to a mean, which is the defect `drift_profile` already guards.

    An incomplete window is NaN, never padded -- and the `valid` mask is what
    makes that true, since a cumulative difference happily spans a gap.
    """
    logs = np.log1p(abn.where(np.isfinite(abn)))
    cum = logs.cumsum()
    valid = logs.notna().rolling(horizon).sum() == horizon
    trailing = np.expm1(cum - cum.shift(horizon)).where(valid)
    forward = np.expm1(cum.shift(-horizon) - cum).where(valid.shift(-horizon).fillna(False))
    return trailing, forward


def load_panel(pit_root: Path, calendar_root: Path) -> dict[str, Any]:
    """Panel, events and the trailing/forward windows, cut at calendar coverage."""
    trades = load_events(calendar_root)
    closes, _ = load_closes_pit(pit_root)
    closes, _ = drop_impossible_names(closes)
    notional = pit_notional_panel(pit_root).reindex(index=closes.index, columns=closes.columns)
    timeline = symbol_timeline(pit_root)

    base = select_universe(notional, UniverseParams(target_size=BASE_UNIVERSE))
    base = base.reindex(index=closes.index, columns=closes.columns).fillna(False)
    placed = reaction_sessions(trades, closes.index, timeline)

    # The record ends abruptly. Past that point every window scores a book holding
    # nothing, which is what A8's calendar_coverage_end exists to prevent.
    probe, _ = build_events(trades, closes, notional, base, "all", timeline, placed=placed)
    end = calendar_coverage_end(probe)
    if end is not None:
        closes, notional = closes.loc[:end], notional.loc[:end]
        placed = placed[placed["session"] <= end]

    abn = abnormal_returns(closes)
    trailing, forward = compounded_windows(abn, HORIZON)
    return {"trades": trades, "closes": closes, "notional": notional, "timeline": timeline,
            "placed": placed, "trailing": trailing, "forward": forward}


def event_sets(panel: dict[str, Any], target: int | str):
    if target == "ssf":
        member = ssf_member_mask(panel["closes"], ssf_columns(set(single_stock_futures())))
    else:
        member = select_universe(panel["notional"], UniverseParams(target_size=int(target)))
    member = member.reindex(index=panel["closes"].index,
                            columns=panel["closes"].columns).fillna(False)
    events, _ = build_events(panel["trades"], panel["closes"], panel["notional"], member,
                             "all", panel["timeline"], placed=panel["placed"])
    sell = set(zip(events.loc[events["score"] < 0, "session"],
                   events.loc[events["score"] < 0, "column"]))
    buy = set(zip(events.loc[events["score"] > 0, "session"],
                  events.loc[events["score"] > 0, "column"]))
    return events, buy, sell, member


def matched_frame(panel: dict[str, Any], target: int | str, boundary: pd.Timestamp) -> pd.DataFrame:
    """One row per (event session, priced universe member): era, trailing quintile,
    whether it was a buy event / a sell event / neither, and its forward return.

    The control group is every NON-event member on a session some event fired, so
    the comparison is always within the same day and the same liquidity band.
    """
    events, buy, sell, member = event_sets(panel, target)
    ranks = panel["trailing"].where(member).rank(axis=1, pct=True)
    forward = panel["forward"]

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
            kind = 1 if key in sell else (2 if key in buy else 0)
            rows.append((era, int(min(int(pct * QUINTILES), QUINTILES - 1)), kind, float(value)))
    return pd.DataFrame(rows, columns=["era", "quintile", "kind", "fwd"])


def quintile_demeaned(block: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """Each event's forward return minus its OWN trailing-quintile control mean.

    Demeaning within the bucket rather than pooling first is what stops a leg that
    concentrates in one quintile from importing that quintile's control mean into
    the headline -- the sell leg is three times the buy leg's size and is not
    distributed like it.
    """
    buys, sells = [], []
    for quintile in range(QUINTILES):
        cell = block[block["quintile"] == quintile]
        control = cell.loc[cell["kind"] == 0, "fwd"].to_numpy()
        if control.size < 2:
            continue
        sell = cell.loc[cell["kind"] == 1, "fwd"].to_numpy()
        buy = cell.loc[cell["kind"] == 2, "fwd"].to_numpy()
        if buy.size >= 2:
            buys.append(buy - control.mean())
        if sell.size >= 2:
            sells.append(sell - control.mean())
    return (np.concatenate(buys) if buys else np.asarray([]),
            np.concatenate(sells) if sells else np.asarray([]))


def report(panel: dict[str, Any]) -> None:
    closes = panel["closes"]
    boundary = closes.index[len(closes.index) // 2]

    print("=" * 84)
    print("1. THE REVERSAL CONFOUND -- what these names did BEFORE the disclosure")
    print("=" * 84)
    print(f"{'univ':>5}{'leg':>6}{'trail-60':>11}{'t':>8}{'fwd-60':>10}{'t':>8}{'n':>8}")
    for target in UNIVERSES:
        events, _, _, _ = event_sets(panel, target)
        for leg, mask in (("sell", events["score"] < 0), ("buy", events["score"] > 0)):
            pre, fwd = [], []
            for session, column in zip(events.loc[mask, "session"], events.loc[mask, "column"]):
                if column not in panel["trailing"].columns or session not in panel["trailing"].index:
                    continue
                t_val = panel["trailing"].at[session, column]
                f_val = panel["forward"].at[session, column]
                if np.isfinite(t_val):
                    pre.append(float(t_val))
                if np.isfinite(f_val):
                    fwd.append(float(f_val))
            pre, fwd = np.asarray(pre), np.asarray(fwd)
            if pre.size < 2 or fwd.size < 2:
                continue
            print(f"{target:>5}{leg:>6}{pre.mean()*1e4:>11.1f}{one_sample_t(pre):>8.2f}"
                  f"{fwd.mean()*1e4:>10.1f}{one_sample_t(fwd):>8.2f}{fwd.size:>8}")

    print()
    print("=" * 84)
    print("2. MATCHED CONTROL -- same session, same universe, same trailing quintile")
    print("=" * 84)
    print(f"{'univ':>5}{'leg':>6}{'vs control':>13}{'t':>8}{'n':>8}")
    frames = {target: matched_frame(panel, target, boundary) for target in UNIVERSES}
    for target, frame in frames.items():
        buy_d, sell_d = quintile_demeaned(frame)
        for leg, values in (("buy", buy_d), ("sell", sell_d)):
            if values.size < 2:
                continue
            print(f"{target:>5}{leg:>6}{values.mean()*1e4:>13.1f}"
                  f"{one_sample_t(values):>8.2f}{values.size:>8}")

    print()
    print("=" * 84)
    print(f"3. GATE 9 ON THE MATCHED SPREAD (boundary {boundary.date()}) -- both eras the")
    print("   same sign, weaker |t| >= 2.0")
    print("=" * 84)
    print(f"{'univ':>5}{'era':>7}{'buy':>10}{'t':>7}{'sell':>10}{'t':>8}"
          f"{'SPREAD':>10}{'Welch t':>9}  verdict")
    for target, frame in frames.items():
        era_stats: dict[str, tuple] = {}
        for era in ("early", "late"):
            buy_d, sell_d = quintile_demeaned(frame[frame["era"] == era])
            if buy_d.size < 2 or sell_d.size < 2:
                continue
            spread, t_spread = welch(buy_d, sell_d)
            era_stats[era] = (buy_d, sell_d, spread, t_spread)
        if len(era_stats) < 2:
            continue
        weaker = min(abs(era_stats[e][3]) for e in era_stats)
        same_sign = len({np.sign(era_stats[e][2]) for e in era_stats}) == 1
        for era, (buy_d, sell_d, spread, t_spread) in era_stats.items():
            mark = ("PASS" if same_sign and weaker >= 2.0 else "FAIL") if era == "late" else ""
            print(f"{target:>5}{era:>7}{buy_d.mean()*1e4:>10.1f}{one_sample_t(buy_d):>7.2f}"
                  f"{sell_d.mean()*1e4:>10.1f}{one_sample_t(sell_d):>8.2f}"
                  f"{spread:>10.1f}{t_spread:>9.2f}  {mark}")

    print()
    print("Execution reality, checked 2026-09-16 and not inferred: NSE lists 46 SLB-eligible")
    print("stocks and 210 single-stock futures. The 'ssf' row above IS that real list, not a")
    print("turnover proxy -- 60 of its names sit in the 201-500 band, so the shortable set")
    print("does reach where the effect lives. It still fails gate 9 there (early t = 1.72),")
    print("and one SSF lot is Rs3.0-6.6 lakh of notional, so a ~160-name book is ~Rs107M of")
    print("gross against this desk's Rs5M. Statistics and granularity both bind, separately.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--calendar-root", type=Path, default=DEFAULT_CALENDAR_ROOT)
    args = parser.parse_args(argv)
    report(load_panel(args.pit_root, args.calendar_root))
    return 0


def demo() -> None:
    """Self-check for the two pieces of logic that would fail SILENTLY.

    `compounded_windows` spanning a data gap, and `quintile_demeaned` importing a
    bucket's control mean when a leg is concentrated -- the error the sell leg's
    3.6:1 size advantage would otherwise cause.
    """
    idx = pd.DatetimeIndex(pd.bdate_range("2020-01-01", periods=200))
    flat = pd.DataFrame(0.01, index=idx, columns=["A", "B"])
    trailing, forward = compounded_windows(flat, 5)
    # Five compounded 1% returns = 1.01^5 - 1, not 5%.
    assert abs(float(trailing["A"].iloc[10]) - (1.01 ** 5 - 1)) < 1e-12
    assert abs(float(forward["A"].iloc[10]) - (1.01 ** 5 - 1)) < 1e-12
    # A window spanning a gap must be NaN, never a cumulative difference across it.
    holed = flat.copy()
    holed.iloc[20, 0] = np.nan
    t2, _ = compounded_windows(holed, 5)
    assert bool(np.isnan(t2["A"].iloc[23])), "a window spanning a gap must be NaN"
    assert np.isfinite(t2["B"].iloc[23]), "the gap must not contaminate another column"

    # Leg concentration: buys sit only in quintile 0, sells only in quintile 4,
    # and the two buckets have very different control means. Demeaning within the
    # bucket must recover +100 bps and -100 bps, NOT the gap between the buckets.
    rows: list[tuple[str, int, int, float]] = []
    for _ in range(50):
        rows.append(("early", 0, 0, 0.00))      # control mean 0 in Q0
        rows.append(("early", 4, 0, 0.50))      # control mean +50% in Q4
    rows += [("early", 0, 2, 0.01)] * 30        # buys in Q0: +100 bps over control
    rows += [("early", 4, 1, 0.49)] * 30        # sells in Q4: -100 bps under control
    block = pd.DataFrame(rows, columns=["era", "quintile", "kind", "fwd"])
    buy_d, sell_d = quintile_demeaned(block)
    assert abs(buy_d.mean() * 1e4 - 100.0) < 1e-6, buy_d.mean() * 1e4
    assert abs(sell_d.mean() * 1e4 + 100.0) < 1e-6, sell_d.mean() * 1e4
    spread, _ = welch(buy_d, sell_d)
    assert abs(spread - 200.0) < 1e-6, spread
    # Pooling before demeaning would have reported the gap between the buckets
    # (roughly -4,800 bps) instead of +200. That is the error this guards.
    naive = (np.array([0.01] * 30).mean() - np.array([0.49] * 30).mean()) * 1e4
    assert abs(naive - spread) > 1000.0

    # Welch must stay finite with wildly unequal sizes and variances.
    a = np.random.default_rng(0).normal(0.01, 0.10, 100)
    b = np.random.default_rng(1).normal(0.00, 0.40, 10000)
    assert np.isfinite(welch(a, b)[1])
    print("insider_forensics demo: ok")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
    else:
        raise SystemExit(main())
