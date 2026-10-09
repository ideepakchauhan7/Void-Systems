#!/usr/bin/env python3
"""A17 -- NIFTY turn-of-month, one declared cell.

Hypothesis family #18 (MFT-147). THIS MODULE MAY NOT EMIT A DOCUMENT until the
Head of Trading's named, dated approval is in CLAUDE.md's "Approvals" list:
`main` refuses to run otherwise. Everything here was fixed before any return
was examined.

QUESTION

Does NIFTY earn more over the turn of the month than over the rest of the
month? Mechanism: month-end and early-month flows (salaries, SIP debits,
institutional rebalancing) arrive on a known calendar. The window is the
standard one from the literature (Ariel 1987; Lakonishok & Smidt 1988):
the last trading day of the month and the first three of the next.

THE ONE CELL: `tom_m1p3_long_niftyfut`

Long NIFTY at the close of trading day -2 (the second-to-last session of the
month), flat at the close of day +3. That is four sessions exposed: -1, +1,
+2, +3. The calendar is known in advance, so there is no signal lag. INR 5M
notional, full equity_futures statutory stack plus DEFAULT_SLIPPAGE_BPS per
fill.

The returns are the NIFTY 50 cash index (daily lake, 2015-09 onward), used as
a proxy for the future. Real futures exist on disk only for 2019-2025, which is
too short for the sample-size gate. The proxy error is measured, not assumed:
the same windows are replayed on the front NIFTY future, one contract per
window, and reported beside the result.

CALENDAR

Sessions are the index lake's dates minus SHORT_SESSIONS: Diwali Muhurat
(about an hour, in the evening) and the 2024 disaster-recovery drill sessions.
Two of them sit on month boundaries (2016-10-30, 2024-11-01), and counting one
as "day -1" or "day +1" would put an hour of trading in a slot meant for a
full session. Budget-day weekend sessions are full sessions and stay in.

BENCHMARK: A MATCHED CONTROL, NOT THE INDEX

A long-only timing book on one instrument, scored "while exposed" against that
instrument, has an excess of exactly zero. So each window is paired with the
same month's non-window stretch: the index from the previous window's exit to
this window's entry, compounded to a four-session return. The effect must beat
the control at t >= 2.0 on the test windows.

SPLIT

Development: windows ending on or before 2020-12-31. Test: windows entered on
or after 2021-01-01. The gap between adjacent windows is ~17 sessions, well
over the embargo.

HALF-LIFE

A calendar signal has no information coefficient. What decays is the window
itself, so the statistic is the matched excess of the window shifted k sessions
later, for k in SHIFT_LAGS. It is fed to `ic_half_life_sessions` unchanged, so
it has the same rules as everywhere else: no half-life unless the unshifted
excess is positive at t >= 2.0.

KNOWN CEILINGS, BEFORE THE RUN

* position_granularity: one NIFTY lot is ~INR 17 lakh, so an INR 5M book is ~3
  lots against the 10 the gate requires. It fails whatever the returns are.
  This cell cannot reach PAPER_TRADE at the desk's book size.
* The hurdle is 10.32 bps (4 sessions of risk-free) and the round-trip cost is
  9.73 bps. The window must gross ~20 bps just to clear the net-edge gate.

PREDICTION (written before the run, 2026-09-26)

NIFTY's unconditional drift is ~5 bps a session, ~19 bps per four. The window
grosses more than that, around +25 to +35 bps, so the net edge may clear its
10.32 bps hurdle. But the excess over the matched control is not significant on
the test windows (t < 2), and the eras differ. The cell REJECTs, failing at
least position_granularity, universe_benchmark and deflated_sharpe.

MFT-250 RE-RUN AS A MARGINED BOOK (prediction written before the run, 2026-10-09)

The 2026-09-26 document sized the book as unlevered cash, so INR 5M bought ~3
lots. A future costs its margin (INR 1.64 lakh a lot, Upstox, 2026-10-09), not
its ~INR 14.5 lakh contract value. Declared: 10 lots on INR 5M of margin, 2.9x
exposure (Head of Trading, 2026-10-09), drawdown on margin capital over every
window since 2015 (spans the 2020 crash). Signal, window, costs per rupee of
notional and the deflation series are unchanged, so net edge, Sharpe and
deflated P do not move. Prediction: position_granularity now passes (~30 lots
by margin); era_stability still fails (the effect lives in 2021-26) and
signal_half_life is still absent. The new gates may bite: a -3% NIFTY session
is ~-8.7% of margin capital, so worst session > -7% likely FAILS, and the
2020 windows at 2.9x may approach the 25% drawdown limit. Still REJECT.
"""

from __future__ import annotations

import argparse
import hashlib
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
    TRADING_MINUTES_PER_DAY,
    capacity_inr,
    deflation_block,
    execution_days,
    sample_kurtosis,
    sample_skewness,
    write_evidence_document,
)
from data.research.benchmarks import selection_excess  # noqa: E402
from data.research.fii_positioning_study import FO_PANEL, futures_panel, index_frame  # noqa: E402
from data.research.india_costs import InstrumentClass, round_trip_bps  # noqa: E402
from data.research.margined_futures import leverage, margined_blocks  # noqa: E402
from data.research.momentum_signal import ic_half_life_sessions  # noqa: E402

FAMILY = "A17 NIFTY turn-of-month"
ALPHA_NAME = "tom_m1p3_long_niftyfut"
MFT_ID = "MFT-147"
FAMILY_TAG = "family #18"

DAYS_BEFORE = 1           # exposed on the last session of the month ...
DAYS_AFTER = 3            # ... and the first three of the next
HOLD_SESSIONS = DAYS_BEFORE + DAYS_AFTER
DEV_END = pd.Timestamp("2020-12-31")
TEST_START = pd.Timestamp("2021-01-01")
EMBARGO_SESSIONS = 5
CAPITAL = 5_000_000.0
MIN_T = 2.0
SHIFT_LAGS = (0, 2, 4, 8, 12)
WINDOWS_PER_YEAR = 12.0

# Short sessions, fixed from the exchange circulars before any return was
# examined: Diwali Muhurat (one evening hour) and the 2024 DR-drill sessions.
SHORT_SESSIONS = pd.DatetimeIndex([
    "2015-11-11", "2016-10-30", "2017-10-19", "2018-11-07", "2019-10-27", "2020-11-14",
    "2021-11-04", "2022-10-24", "2023-11-12", "2024-11-01", "2025-10-21",
    "2024-03-02", "2024-05-18",
])


# ---------------------------------------------------------------- windows

def trading_calendar(index_dates: pd.DatetimeIndex) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(sorted(set(index_dates) - set(SHORT_SESSIONS)))


def windows(sessions: pd.DatetimeIndex, shift: int = 0) -> pd.DataFrame:
    """One row per month boundary: entry at the close of day -2, exit at the close
    of day +3, as positions in `sessions`. `shift` moves the whole window later,
    for the half-life only."""
    months = pd.Series(np.arange(len(sessions)), index=sessions).groupby(sessions.to_period("M"))
    last_of_month = months.max().to_numpy()
    rows = []
    for last in last_of_month[:-1]:
        entry = last - DAYS_BEFORE + shift
        exit_ = last + DAYS_AFTER + shift
        if entry < 0 or exit_ >= len(sessions):
            continue
        rows.append({"entry_i": int(entry), "exit_i": int(exit_),
                     "entry_date": sessions[entry], "exit_date": sessions[exit_]})
    return pd.DataFrame(rows)


def window_returns(frame: pd.DataFrame, close: pd.Series) -> pd.DataFrame:
    """Window return and its matched control: the stretch since the previous
    window's exit, compounded to HOLD_SESSIONS."""
    values = close.to_numpy()
    out = frame.copy()
    out["ret"] = values[out["exit_i"]] / values[out["entry_i"]] - 1.0
    prev_exit = out["exit_i"].shift(1)
    gap = out["entry_i"] - prev_exit
    stretch = values[out["entry_i"]] / values[prev_exit.fillna(0).astype(int)]
    out["control"] = np.where(gap >= HOLD_SESSIONS, stretch ** (HOLD_SESSIONS / gap) - 1.0, np.nan)
    return out.dropna(subset=["ret", "control"]).reset_index(drop=True)


def futures_replay(events: pd.DataFrame, fut: pd.DataFrame) -> pd.Series:
    """The same windows on the front future still alive at the exit, close to
    close, one contract per window. NaN where the panel does not cover it."""
    closes = fut.set_index(["date", "expiry"])["close"]
    out = []
    for row in events.itertuples():
        live = fut[(fut["date"] == row.entry_date) & (fut["expiry"] >= row.exit_date)]
        if live.empty:
            out.append(np.nan)
            continue
        expiry = live["expiry"].min()
        end = closes.get((row.exit_date, expiry))
        start = float(live.loc[live["expiry"] == expiry, "close"].iloc[0])
        out.append(end / start - 1.0 if end and start > 0 else np.nan)
    return pd.Series(out, index=events.index)


# ---------------------------------------------------------------- statistics

def t_of_mean(values: pd.Series) -> float:
    sd = float(values.std(ddof=1)) if len(values) > 1 else 0.0
    return float(values.mean() / (sd / math.sqrt(len(values)))) if sd > 0 else 0.0


def sharpe(returns: pd.Series) -> float:
    sd = float(returns.std(ddof=1)) if len(returns) > 1 else 0.0
    return float(returns.mean() / sd * math.sqrt(WINDOWS_PER_YEAR)) if sd > 0 else 0.0


def shift_table(sessions: pd.DatetimeIndex, close: pd.Series) -> pd.DataFrame:
    rows = {}
    for k in SHIFT_LAGS:
        ev = window_returns(windows(sessions, shift=k), close)
        excess = ev["ret"] - ev["control"]
        rows[k] = {"ic": float(excess.mean()), "t_stat": t_of_mean(excess), "n_dates": len(ev)}
    return pd.DataFrame.from_dict(rows, orient="index")


def era_block(net: pd.Series) -> dict[str, Any]:
    half = len(net) // 2
    def one(part: pd.Series) -> dict[str, Any]:
        return {"mean_bps": round(float(part.mean()) * 1e4, 3), "t_stat": round(t_of_mean(part), 3),
                "n_periods": len(part), "first": str(part.index[0].date()), "last": str(part.index[-1].date())}
    return {"applicable": True, "early": one(net.iloc[:half]), "late": one(net.iloc[half:]),
            "statistic": "net window return, chronological halves of every dev+test window"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- document

def build_document(events: pd.DataFrame, sessions: pd.DatetimeIndex, close: pd.Series,
                   fut: pd.DataFrame, *, slippage_bps: float, input_hashes: dict[str, str]) -> dict[str, Any]:
    cost = round_trip_bps(CAPITAL, InstrumentClass.EQUITY_FUTURES) / 1e4 + 2.0 * slippage_bps / 1e4
    events = events.assign(net=events["ret"] - cost).set_index("exit_date", drop=False)
    dev = events[events["exit_date"] <= DEV_END]
    test = events[events["entry_date"] >= TEST_START]
    assert test["entry_i"].min() - dev["exit_i"].max() >= EMBARGO_SESSIONS

    years = (test["exit_date"].max() - test["entry_date"].min()).days / 365.25
    excess = selection_excess(test["ret"], test["control"], years=years)
    shifts = shift_table(sessions, close)
    half_life, bound = ic_half_life_sessions(shifts)

    replay = futures_replay(events, fut)
    both = pd.concat({"index": events["ret"], "future": replay}, axis=1).dropna()

    near = fut[(fut["expiry_rank"] == 1) & (fut["date"] >= TEST_START)].set_index("date")
    frames = {"NIFTY": pd.DataFrame({"close": near["close"], "volume": near["turnover_rupees"] / near["close"]})}
    working_days = execution_days(HOLD_SESSIONS)
    last_row = fut[fut["date"] == fut["date"].max()].sort_values("expiry").iloc[0]
    lot = float(last_row["board_lot_qty"])
    net_bps = test["net"] * 1e4
    cum = test["net"].cumsum()

    # MFT-250: rupee P&L on margin capital at the declared lots, session by
    # session over every window since 2015 (the 2020 crash included). Exposure
    # is held at leverage(CAPITAL) x CAPITAL; half the round trip is charged on
    # the first held session and half on the exit.
    exposure = leverage(CAPITAL) * CAPITAL
    daily = close.pct_change(fill_method=None)
    parts = []
    for row in events.itertuples():
        held = daily.loc[(daily.index > row.entry_date) & (daily.index <= row.exit_date)].dropna()
        if held.empty:
            continue
        pnl = held * exposure
        pnl.iloc[0] -= cost / 2.0 * exposure
        pnl.iloc[-1] -= cost / 2.0 * exposure
        parts.append(pnl)
    path = pd.concat(parts).groupby(level=0).sum()
    basis = "net return per window on notional, out of sample"

    document = {
        "alpha_name": ALPHA_NAME,
        "engine": "data.research.turn_of_month_study",
        "sharpe_ratio": sharpe(test["net"]),
        "n_observations": len(test),
        "observation_basis": "rebalances",
        "independent_observations": len(test),
        "test_span_years": round(years, 2),
        "round_trips": len(test),
        "rebalances": len(test),
        "total_pnl": float(test["net"].sum() * exposure),
        "max_drawdown": float((cum.cummax() - cum).max() * exposure),
        "profit_factor": (float(test.loc[test["net"] > 0, "net"].sum() / -test.loc[test["net"] < 0, "net"].sum())
                          if (test["net"] < 0).any() else float("inf")),
        "return_skewness": sample_skewness(net_bps.to_numpy()),
        "return_kurtosis": sample_kurtosis(net_bps.to_numpy()),
        "net_edge_bps": float(net_bps.mean()),
        "holding_period_minutes": float(HOLD_SESSIONS * TRADING_MINUTES_PER_DAY),
        **({"signal_half_life_minutes": float(half_life * TRADING_MINUTES_PER_DAY)} if half_life is not None else {}),
        "capacity_inr": capacity_inr(frames, execution_days=working_days),
        "capacity_legs_measured": 1,
        "capacity_execution_days": working_days,
        "min_position_inr": lot * float(last_row["close"]),
        "min_position_basis": f"one NIFTY futures lot ({lot:.0f}) at the last panel close",
        "gross_notional": CAPITAL,
        "instruments_held": 1,
        "universe_benchmark": {
            "applicable": True, "reason": None,
            "excess_annual_bps": round(excess.excess_annual * 1e4, 1),
            "t_stat": round(excess.t_stat, 3) if excess.t_stat == excess.t_stat else None,
            "book_annual_pct": round(excess.book_annual * 100, 2),
            "benchmark_annual_pct": round(excess.benchmark_annual * 100, 2),
            "n_periods": excess.n_periods,
            "basis": "gross, test windows only, against each window's matched same-month control "
                     "(index from the previous window's exit to this entry, compounded to 4 sessions)",
        },
        "era_stability": era_block(events["net"]),
        # Returns only, on an index (no corporate actions, no survivorship), on a
        # calendar known in advance: nothing here can see the future.
        "point_in_time_data": True,
        "walk_forward": {
            "train_sharpe": sharpe(dev["net"]), "test_sharpe": sharpe(test["net"]),
            "purged": True, "embargo_bars": EMBARGO_SESSIONS, "n_splits": 1,
            "overfit": sharpe(test["net"]) < 0.7 * sharpe(dev["net"]),
        },
        "study": {
            "study": FAMILY, "hypothesis_family": FAMILY, "mft": MFT_ID,
            "grid_cells_declared": 1,
            "window": f"close of day -{DAYS_BEFORE + 1} to close of day +{DAYS_AFTER}",
            "price_source": "NSE_INDEX|Nifty 50 daily lake, as a proxy for the front future",
            "point_in_time_basis": "index returns on a calendar fixed in advance",
            "short_sessions_excluded": [str(d.date()) for d in SHORT_SESSIONS],
            "gross_mean_bps": {"dev": round(float(dev["ret"].mean()) * 1e4, 2),
                               "test": round(float(test["ret"].mean()) * 1e4, 2)},
            "control_mean_bps": {"dev": round(float(dev["control"].mean()) * 1e4, 2),
                                 "test": round(float(test["control"].mean()) * 1e4, 2)},
            "matched_excess_t": {"dev": round(t_of_mean(dev["ret"] - dev["control"]), 3),
                                 "test": round(t_of_mean(test["ret"] - test["control"]), 3)},
            "futures_replay": {
                "windows": len(both),
                "mean_index_bps": round(float(both["index"].mean()) * 1e4, 2) if len(both) else None,
                "mean_future_bps": round(float(both["future"].mean()) * 1e4, 2) if len(both) else None,
                "correlation": round(float(both["index"].corr(both["future"])), 4) if len(both) > 2 else None,
            },
            "window_shift_excess": {str(k): {"mean_bps": round(float(r["ic"]) * 1e4, 2),
                                             "t_stat": round(float(r["t_stat"]), 3), "n": int(r["n_dates"])}
                                    for k, r in shifts.iterrows()},
            "half_life_sessions": half_life, "half_life_is_lower_bound": bound,
            "half_life_basis": "decay of the matched window excess as the window is shifted later",
            "instrument_class": InstrumentClass.EQUITY_FUTURES.value,
            "round_trip_cost_bps": round(cost * 1e4, 3),
            "slippage_bps": slippage_bps,
            "windows_total": len(events), "windows_dev": len(dev), "windows_test": len(test),
            "first_entry": str(events["entry_date"].min().date()),
            "last_exit": str(events["exit_date"].max().date()),
            "input_sha256": input_hashes,
        },
    }
    document["deflation_series"] = deflation_block(test["net"], basis)
    document.update(margined_blocks(
        path, capital=CAPITAL, basis=basis, net_edge_bps=float(net_bps.mean()),
        statutory_bps=round_trip_bps(CAPITAL, InstrumentClass.EQUITY_FUTURES),
        slippage_bps_per_side=slippage_bps,
        session_note="daily index close-to-close inside each window, every window since 2015"))
    return document


def approval_recorded(claude_md: Path = Path("CLAUDE.md")) -> bool:
    text = claude_md.read_text(encoding="utf-8") if claude_md.exists() else ""
    return any(line.startswith("- ") and MFT_ID in line and FAMILY_TAG in line for line in text.splitlines())


# ---------------------------------------------------------------- self-check

def demo() -> None:
    sessions = pd.bdate_range("2020-10-01", "2021-03-31")
    sessions = trading_calendar(sessions.append(pd.DatetimeIndex(["2020-11-14"])))
    assert pd.Timestamp("2020-11-14") not in sessions, "Muhurat is dropped"
    ev = windows(sessions)
    for row in ev.itertuples():
        assert row.exit_i - row.entry_i == HOLD_SESSIONS
        assert row.entry_date.month != row.exit_date.month or row.entry_date.year != row.exit_date.year
        # entry is day -2: exactly one more session of the same month follows it
        same_month = sessions[(sessions > row.entry_date) & (sessions.to_period("M") == row.entry_date.to_period("M"))]
        assert len(same_month) == DAYS_BEFORE
    # A constant-drift index has zero matched excess.
    close = pd.Series(np.exp(0.0005 * np.arange(len(sessions))), index=sessions)
    r = window_returns(ev, close)
    assert np.allclose(r["ret"], r["control"], atol=1e-12)
    # A planted 30 bps jump inside every window shows up as excess.
    bumped = close.copy()
    for row in ev.itertuples():
        bumped.iloc[row.entry_i + 1:] *= 1.003
    r2 = window_returns(ev, bumped)
    assert (r2["ret"] - r2["control"]).mean() > 0.0025
    print("turn_of_month_study demo: all checks passed")


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--demo", action="store_true", help="synthetic self-check, touches no real returns")
    args = parser.parse_args(argv)

    if args.demo:
        demo()
        return 0
    print(f"{FAMILY}: 1 declared cell, {ALPHA_NAME}, charged at equity_futures")
    if args.dry_run:
        return 0
    if not approval_recorded():
        print(f"refusing to run: no '{MFT_ID} ... {FAMILY_TAG}' approval line in CLAUDE.md Approvals. "
              "A new family needs the Head of Trading's named, dated approval before any "
              "document is emitted (MFT-016).", file=sys.stderr)
        return 2

    idx = index_frame(args.lake_root)
    sessions = trading_calendar(pd.DatetimeIndex(idx.index))
    close = idx["close"].reindex(sessions)
    events = window_returns(windows(sessions), close)
    fut = futures_panel()
    index_file = sorted((args.lake_root / "intraday_days_1" / "NSE_INDEX_Nifty_50").rglob("*"))
    hashes = {str(FO_PANEL): sha256(FO_PANEL),
              "NSE_INDEX_Nifty_50 lake files": hashlib.sha256(
                  b"".join(sha256(p).encode() for p in index_file if p.is_file())).hexdigest()}
    document = build_document(events, sessions, close, fut, slippage_bps=args.slippage_bps, input_hashes=hashes)
    path = write_evidence_document(document, out_dir=args.out_dir)
    s = document["study"]
    print(f"windows {s['windows_total']} (dev {s['windows_dev']}, test {s['windows_test']})")
    print(f"gross mean bps dev/test {s['gross_mean_bps']}, control {s['control_mean_bps']}, "
          f"matched excess t {s['matched_excess_t']}")
    wf = document["walk_forward"]
    print(f"book: net edge {document['net_edge_bps']:+.2f} bps/RT, train SR {wf['train_sharpe']:+.2f}, "
          f"test SR {wf['test_sharpe']:+.2f}; futures replay {s['futures_replay']}; wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
