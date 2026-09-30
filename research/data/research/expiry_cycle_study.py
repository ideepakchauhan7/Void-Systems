#!/usr/bin/env python3
"""A18 -- NIFTY expiry-cycle, two declared cells, on NIFTYBEES.

Hypothesis family #19 (MFT-184, approved by the Head of Trading, 2026-09-30).
THIS MODULE MAY NOT EMIT A DOCUMENT until that approval is in CLAUDE.md's
"Approvals" list: `main` refuses to run otherwise. Everything here, including
the prediction, was fixed and committed before any return was examined.

QUESTION

Does NIFTY earn more in the run-up to an index-derivatives expiry than in the
rest of the expiry cycle? Mechanism: dealers who are short index options unwind
their delta hedges into expiry, which the US literature finds as a positive
option-expiration-week return (Stivers & Sun, 2013). India's option volume is
almost all NIFTY index weeklies, so the weekly cycle is tested beside the
monthly one.

THE TWO CELLS (both long NIFTYBEES, INR 5M in one leg, equity_etf_delivery
statutory stack plus DEFAULT_SLIPPAGE_BPS per fill)

* `exp_month_week_long_niftybees` (C1): enter at the close five sessions before
  the monthly expiry, exit at the close of expiry day. Five sessions exposed.
* `exp_week_day_long_niftybees` (C2): enter at the close of the session before
  each weekly expiry, exit at the close of expiry day. One session exposed.

The calendar is known in advance, so there is no signal lag.

INSTRUMENT

NIFTYBEES (`NSE_EQ|INF204KB14I2`). A NIFTY futures book fails
position_granularity at INR 5M (~3 lots against 10), which is how A17 failed;
one ETF unit is ~INR 280. The NIFTY 50 index is replayed on the same windows
and reported beside the result as a tracking check.

CALENDAR (point in time)

* Sessions: the NIFTYBEES lake's dates minus SHORT_SESSIONS (A17's list:
  Diwali Muhurat and the 2024 DR drills).
* Monthly expiry: the last Thursday of the month, or the last Tuesday for
  expiries from 2025-09-01; if that day is not a session, the previous one. The
  NSE F&O bhavcopy panel (`FO_PANEL`, NIFTY futures expiries, 2019-01 onward)
  must match this rule in EVERY month it covers, or the study stops.
* Weekly expiry (from 2019-02-14, NIFTY's first weekly): every Thursday, Tuesday
  from 2025-09-01, with the same holiday rule. The options lake's expiries
  (2024-10 onward) must match it on every week both cover, or the study stops.

BENCHMARK: A MATCHED CONTROL

Each window is paired with the stretch since the previous window of the same
cell exited, compounded to the window's length. This is A17's control. The
effect must beat it at t >= 2.0 on the test windows.

SPLIT

Development: windows ending on or before 2020-12-31. Test: windows entered on
or after 2021-01-01.

HALF-LIFE

As in A17: the matched excess of the window shifted k sessions later, fed to
`ic_half_life_sessions`. C1 shifts by (0, 2, 4, 8, 12) sessions, C2 by
(0, 1, 2, 3), since C2's windows are only ~5 sessions apart.

DIAGNOSTICS (reported, no extra cells): the matched excess inside each era.
2019-02-14 (weekly expiries begin), 2024-11-20 (SEBI's F&O curbs) and
2025-09-01 (Tuesday expiry).

PREDICTION (written before the run, 2026-09-30)

* C1: matched excess over its control between -10 and +15 bps per window, t < 2
  on the test windows.
* C2: matched excess between -5 and +8 bps per window, t < 2.
* Each cell fails at least universe_benchmark and deflated_sharpe. The chance
  either passes the MFT-181 screen is about 15%.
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
    execution_days,
    load_bars,
    sample_kurtosis,
    sample_skewness,
    write_evidence_document,
)
from data.research.benchmarks import selection_excess  # noqa: E402
from data.research.fii_positioning_study import FO_PANEL, futures_panel, index_frame  # noqa: E402
from data.research.india_costs import InstrumentClass, round_trip_bps  # noqa: E402
from data.research.momentum_signal import ic_half_life_sessions  # noqa: E402
from data.research.turn_of_month_study import SHORT_SESSIONS, era_block, sha256, t_of_mean  # noqa: E402

FAMILY = "A18 NIFTY expiry-cycle"
MFT_ID = "MFT-184"
FAMILY_TAG = "family #19"
ETF_KEY = "NSE_EQ|INF204KB14I2"
ETF_DIR = "NSE_EQ_INF204KB14I2"
OPTIONS_LAKE = Path("research/data/lake/normalized/options")

TUESDAY_FROM = pd.Timestamp("2025-09-01")
FIRST_WEEKLY = pd.Timestamp("2019-02-14")
DEV_END = pd.Timestamp("2020-12-31")
TEST_START = pd.Timestamp("2021-01-01")
EMBARGO_SESSIONS = 1
CAPITAL = 5_000_000.0
ERA_BREAKS = (pd.Timestamp("2019-02-14"), pd.Timestamp("2024-11-20"), TUESDAY_FROM)

CELLS: dict[str, dict[str, Any]] = {
    "exp_month_week_long_niftybees": {"cycle": "monthly", "hold": 5, "per_year": 12.0,
                                      "shifts": (0, 2, 4, 8, 12)},
    "exp_week_day_long_niftybees": {"cycle": "weekly", "hold": 1, "per_year": 52.0,
                                    "shifts": (0, 1, 2, 3)},
}


class CalendarMismatch(RuntimeError):
    """The expiry rule disagrees with an exchange record: the declared stop."""


# ---------------------------------------------------------------- calendar

def expiry_weekday(day: pd.Timestamp) -> int:
    return 1 if day >= TUESDAY_FROM else 3   # Tuesday / Thursday


def on_or_before(day: pd.Timestamp, sessions: pd.DatetimeIndex) -> pd.Timestamp | None:
    i = sessions.searchsorted(day, side="right") - 1
    return sessions[i] if i >= 0 else None


def monthly_expiries(sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    out = []
    for month in pd.period_range(sessions[0], sessions[-1], freq="M"):
        last = month.end_time.normalize()
        wd = expiry_weekday(last)
        day = last - pd.Timedelta(days=(last.weekday() - wd) % 7)
        e = on_or_before(day, sessions)
        if e is not None and e.to_period("M") == month and e <= sessions[-1]:
            out.append(e)
    return pd.DatetimeIndex(out)


def weekly_expiries(sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    out = []
    day = FIRST_WEEKLY
    while day <= sessions[-1]:
        nominal = next(d for d in pd.date_range(day, periods=7) if d.weekday() == expiry_weekday(d))
        e = on_or_before(nominal, sessions)
        if e is not None and (not out or e > out[-1]):
            out.append(e)
        day = nominal + pd.Timedelta(days=1)
    return pd.DatetimeIndex([e for e in out if e >= FIRST_WEEKLY])


def check_against(rule: pd.DatetimeIndex, record: pd.DatetimeIndex, key: str) -> int:
    """Every period the record covers must hold exactly the rule's date."""
    rule_by = pd.Series(rule, index=rule.to_period(key)).groupby(level=0).agg(list)
    rec_by = pd.Series(record, index=record.to_period(key)).groupby(level=0).agg(list)
    bad = [(str(p), [str(d.date()) for d in rec_by[p]], [str(d.date()) for d in rule_by.get(p, [])])
           for p in rec_by.index if rule_by.get(p, []) != rec_by[p]]
    if bad:
        raise CalendarMismatch(f"expiry rule disagrees with the exchange record ({key}): {bad[:10]}")
    return len(rec_by)


def panel_monthly_expiries(fut: pd.DataFrame, sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Expiries a contract actually traded on. A re-dated contract keeps its old
    label in earlier rows (2023-06-29 -> 06-28 after a late holiday change;
    2025-09-25 -> 09-30 at the Tuesday switch), and only the real date has a row."""
    e = pd.DatetimeIndex(sorted(fut.loc[fut["date"] == fut["expiry"], "expiry"].unique()))
    return e[(e >= sessions[0]) & (e <= sessions[-1])]


def options_lake_expiries(root: Path, sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    e = pd.DatetimeIndex(sorted({p.stem.split("=")[1] for p in root.glob("expiry=*.jsonl")}))
    return e[(e >= sessions[0]) & (e <= sessions[-1])]


# ---------------------------------------------------------------- windows

def windows(sessions: pd.DatetimeIndex, expiries: pd.DatetimeIndex, hold: int, shift: int = 0) -> pd.DataFrame:
    pos = sessions.get_indexer(expiries)
    rows = []
    for e in pos[pos >= 0]:
        entry, exit_ = e - hold + shift, e + shift
        if entry < 0 or exit_ >= len(sessions):
            continue
        rows.append({"entry_i": int(entry), "exit_i": int(exit_),
                     "entry_date": sessions[entry], "exit_date": sessions[exit_]})
    return pd.DataFrame(rows)


def window_returns(frame: pd.DataFrame, close: pd.Series, hold: int) -> pd.DataFrame:
    """Window return and its matched control: the stretch since the previous
    window's exit, compounded to `hold` sessions (A17's control)."""
    values = close.to_numpy()
    out = frame.copy()
    out["ret"] = values[out["exit_i"]] / values[out["entry_i"]] - 1.0
    prev_exit = out["exit_i"].shift(1)
    gap = out["entry_i"] - prev_exit
    stretch = values[out["entry_i"]] / values[prev_exit.fillna(0).astype(int)]
    out["control"] = np.where(gap >= hold, stretch ** (hold / gap) - 1.0, np.nan)
    return out.dropna(subset=["ret", "control"]).reset_index(drop=True)


# ---------------------------------------------------------------- statistics

def sharpe(returns: pd.Series, per_year: float) -> float:
    sd = float(returns.std(ddof=1)) if len(returns) > 1 else 0.0
    return float(returns.mean() / sd * math.sqrt(per_year)) if sd > 0 else 0.0


def shift_table(sessions, expiries, close, hold, lags) -> pd.DataFrame:
    rows = {}
    for k in lags:
        ev = window_returns(windows(sessions, expiries, hold, shift=k), close, hold)
        excess = ev["ret"] - ev["control"]
        rows[k] = {"ic": float(excess.mean()), "t_stat": t_of_mean(excess), "n_dates": len(ev)}
    return pd.DataFrame.from_dict(rows, orient="index")


def era_diagnostics(events: pd.DataFrame) -> dict[str, Any]:
    edges = [events["entry_date"].min(), *ERA_BREAKS, events["exit_date"].max() + pd.Timedelta(days=1)]
    out = {}
    for lo, hi in zip(edges[:-1], edges[1:]):
        part = events[(events["entry_date"] >= lo) & (events["entry_date"] < hi)]
        if len(part) == 0:
            continue
        x = part["ret"] - part["control"]
        out[f"{lo.date()}..{(hi - pd.Timedelta(days=1)).date()}"] = {
            "n": len(part), "excess_mean_bps": round(float(x.mean()) * 1e4, 2), "t_stat": round(t_of_mean(x), 3)}
    return out


# ---------------------------------------------------------------- document

def build_document(name: str, cell: dict[str, Any], expiries: pd.DatetimeIndex, sessions: pd.DatetimeIndex,
                   close: pd.Series, index_close: pd.Series, volume: pd.Series, *,
                   slippage_bps: float, input_hashes: dict[str, str], calendar_checks: dict[str, int]) -> dict[str, Any]:
    hold, per_year = cell["hold"], cell["per_year"]
    events = window_returns(windows(sessions, expiries, hold), close, hold)
    cost = round_trip_bps(CAPITAL, InstrumentClass.EQUITY_ETF_DELIVERY) / 1e4 + 2.0 * slippage_bps / 1e4
    events = events.assign(net=events["ret"] - cost).set_index("exit_date", drop=False)
    dev = events[events["exit_date"] <= DEV_END]
    test = events[events["entry_date"] >= TEST_START]
    assert test["entry_i"].min() - dev["exit_i"].max() >= EMBARGO_SESSIONS

    years = (test["exit_date"].max() - test["entry_date"].min()).days / 365.25
    excess = selection_excess(test["ret"], test["control"], years=years)
    shifts = shift_table(sessions, expiries, close, hold, cell["shifts"])
    half_life, bound = ic_half_life_sessions(shifts)

    idx = index_close.to_numpy()
    index_ret = pd.Series(idx[events["exit_i"]] / idx[events["entry_i"]] - 1.0, index=events.index)
    both = pd.concat({"etf": events["ret"], "index": index_ret}, axis=1).dropna()

    live = sessions[sessions >= TEST_START]
    frames = {"NIFTYBEES": pd.DataFrame({"close": close.reindex(live), "volume": volume.reindex(live)})}
    working_days = execution_days(hold)
    net_bps = test["net"] * 1e4
    cum = test["net"].cumsum()
    unit = float(close.iloc[-1])

    return {
        "alpha_name": name,
        "engine": "data.research.expiry_cycle_study",
        "sharpe_ratio": sharpe(test["net"], per_year),
        "n_observations": len(test),
        "observation_basis": "rebalances",
        "independent_observations": len(test),
        "test_span_years": round(years, 2),
        "round_trips": len(test),
        "rebalances": len(test),
        "total_pnl": float(test["net"].sum() * CAPITAL),
        "max_drawdown": float((cum.cummax() - cum).max() * CAPITAL),
        "profit_factor": (float(test.loc[test["net"] > 0, "net"].sum() / -test.loc[test["net"] < 0, "net"].sum())
                          if (test["net"] < 0).any() else float("inf")),
        "return_skewness": sample_skewness(net_bps.to_numpy()),
        "return_kurtosis": sample_kurtosis(net_bps.to_numpy()),
        "net_edge_bps": float(net_bps.mean()),
        "holding_period_minutes": float(hold * TRADING_MINUTES_PER_DAY),
        **({"signal_half_life_minutes": float(half_life * TRADING_MINUTES_PER_DAY)} if half_life is not None else {}),
        "capacity_inr": capacity_inr(frames, execution_days=working_days),
        "capacity_legs_measured": 1,
        "capacity_execution_days": working_days,
        "min_position_inr": unit,
        "min_position_basis": "one NIFTYBEES unit at the last lake close",
        "gross_notional": CAPITAL,
        "instruments_held": 1,
        "universe_benchmark": {
            "applicable": True, "reason": None,
            "excess_annual_bps": round(excess.excess_annual * 1e4, 1),
            "t_stat": round(excess.t_stat, 3) if excess.t_stat == excess.t_stat else None,
            "book_annual_pct": round(excess.book_annual * 100, 2),
            "benchmark_annual_pct": round(excess.benchmark_annual * 100, 2),
            "n_periods": excess.n_periods,
            "basis": f"gross, test windows only, against each window's matched control (NIFTYBEES from the "
                     f"previous {cell['cycle']} window's exit to this entry, compounded to {hold} sessions)",
        },
        "era_stability": era_block(events["net"]),
        # An index ETF's returns (no survivorship) on an expiry calendar fixed in
        # advance and checked against the exchange's own records.
        "point_in_time_data": True,
        "walk_forward": {
            "train_sharpe": sharpe(dev["net"], per_year), "test_sharpe": sharpe(test["net"], per_year),
            "purged": True, "embargo_bars": EMBARGO_SESSIONS, "n_splits": 1,
            "overfit": sharpe(test["net"], per_year) < 0.7 * sharpe(dev["net"], per_year),
        },
        "study": {
            "study": FAMILY, "hypothesis_family": FAMILY, "mft": MFT_ID,
            "grid_cells_declared": len(CELLS), "cell": name, "cycle": cell["cycle"],
            "window": f"close of expiry session -{hold} to close of expiry day",
            "price_source": f"{ETF_KEY} (NIFTYBEES) daily lake",
            "point_in_time_basis": "ETF returns on an expiry calendar fixed in advance",
            "calendar_checks": calendar_checks,
            "short_sessions_excluded": [str(d.date()) for d in SHORT_SESSIONS],
            "gross_mean_bps": {"dev": round(float(dev["ret"].mean()) * 1e4, 2),
                               "test": round(float(test["ret"].mean()) * 1e4, 2)},
            "control_mean_bps": {"dev": round(float(dev["control"].mean()) * 1e4, 2),
                                 "test": round(float(test["control"].mean()) * 1e4, 2)},
            "matched_excess_t": {"dev": round(t_of_mean(dev["ret"] - dev["control"]), 3),
                                 "test": round(t_of_mean(test["ret"] - test["control"]), 3)},
            "matched_excess_mean_bps": {"dev": round(float((dev["ret"] - dev["control"]).mean()) * 1e4, 2),
                                        "test": round(float((test["ret"] - test["control"]).mean()) * 1e4, 2)},
            "era_diagnostics": era_diagnostics(events),
            "index_replay": {
                "windows": len(both),
                "mean_etf_bps": round(float(both["etf"].mean()) * 1e4, 2) if len(both) else None,
                "mean_index_bps": round(float(both["index"].mean()) * 1e4, 2) if len(both) else None,
                "correlation": round(float(both["etf"].corr(both["index"])), 4) if len(both) > 2 else None,
            },
            "window_shift_excess": {str(k): {"mean_bps": round(float(r["ic"]) * 1e4, 2),
                                             "t_stat": round(float(r["t_stat"]), 3), "n": int(r["n_dates"])}
                                    for k, r in shifts.iterrows()},
            "half_life_sessions": half_life, "half_life_is_lower_bound": bound,
            "half_life_basis": "decay of the matched window excess as the window is shifted later",
            "instrument_class": InstrumentClass.EQUITY_ETF_DELIVERY.value,
            "round_trip_cost_bps": round(cost * 1e4, 3),
            "slippage_bps": slippage_bps,
            "windows_total": len(events), "windows_dev": len(dev), "windows_test": len(test),
            "first_entry": str(events["entry_date"].min().date()),
            "last_exit": str(events["exit_date"].max().date()),
            "input_sha256": input_hashes,
        },
    }


def approval_recorded(claude_md: Path = Path("CLAUDE.md")) -> bool:
    text = claude_md.read_text(encoding="utf-8") if claude_md.exists() else ""
    return any(line.startswith("- ") and MFT_ID in line and FAMILY_TAG in line for line in text.splitlines())


def lake_hash(root: Path, name: str) -> str:
    files = sorted(p for p in (root / "intraday_days_1" / name).rglob("*") if p.is_file())
    return hashlib.sha256(b"".join(sha256(p).encode() for p in files)).hexdigest()


# ---------------------------------------------------------------- self-check

def demo() -> None:
    sessions = pd.bdate_range("2025-07-01", "2025-11-28")
    sessions = pd.DatetimeIndex(sorted(set(sessions) - {pd.Timestamp("2025-08-28"), pd.Timestamp("2025-10-21")}))
    m = monthly_expiries(sessions)
    # Thursday rule with a holiday shift, then Tuesday from September.
    assert list(m.strftime("%Y-%m-%d")) == ["2025-07-31", "2025-08-27", "2025-09-30", "2025-10-28", "2025-11-25"], m
    w = weekly_expiries(sessions)
    assert pd.Timestamp("2025-10-20") in w, "Tuesday 2025-10-21 is not a session, so Monday"
    assert pd.Timestamp("2025-09-02") in w and pd.Timestamp("2025-09-04") not in w, "the switch week"
    assert pd.Timestamp("2025-08-21") in w, "still Thursday in August"
    assert all(d.weekday() in (1, 3) or d + pd.Timedelta(days=1) not in sessions for d in w)
    try:
        check_against(m, pd.DatetimeIndex(["2025-08-28"]), "M")
        raise AssertionError("a mismatch must stop the study")
    except CalendarMismatch:
        pass
    # A constant-drift price has zero matched excess; a planted jump inside each
    # window shows up as excess.
    close = pd.Series(np.exp(0.0005 * np.arange(len(sessions))), index=sessions)
    for hold, exp in ((5, m), (1, w)):
        ev = windows(sessions, exp, hold)
        r = window_returns(ev, close, hold)
        assert np.allclose(r["ret"], r["control"], atol=1e-12)
        bumped = close.copy()
        for row in ev.itertuples():
            bumped.iloc[row.exit_i:] *= 1.003
        r2 = window_returns(ev, bumped, hold)
        assert (r2["ret"] - r2["control"]).mean() > 0.002
    print("expiry_cycle_study demo: all checks passed")


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--dry-run", action="store_true", help="build and check the calendar only; no returns")
    parser.add_argument("--demo", action="store_true", help="synthetic self-check, touches no real returns")
    args = parser.parse_args(argv)

    if args.demo:
        demo()
        return 0
    print(f"{FAMILY}: {len(CELLS)} declared cells {list(CELLS)}, charged at equity_etf_delivery")
    if not approval_recorded():
        print(f"refusing to run: no '{MFT_ID} ... {FAMILY_TAG}' approval line in CLAUDE.md Approvals.",
              file=sys.stderr)
        return 2

    etf = load_bars([ETF_KEY], lake_root=args.lake_root, unit="days", interval=1)[ETF_KEY]
    etf.index = pd.DatetimeIndex(etf.index.tz_localize(None) if etf.index.tz is not None else etf.index).normalize()
    etf = etf[~etf.index.duplicated(keep="last")]
    idx = index_frame(args.lake_root)
    sessions = pd.DatetimeIndex(sorted(set(etf.index) - set(SHORT_SESSIONS)))
    fut = futures_panel()

    monthly = monthly_expiries(sessions)
    weekly = weekly_expiries(sessions)
    checks = {
        "monthly_vs_fo_bhavcopy_months": check_against(monthly, panel_monthly_expiries(fut, sessions), "M"),
        "weekly_vs_options_lake_weeks": check_against(weekly, options_lake_expiries(OPTIONS_LAKE, sessions), "W-SAT"),
    }
    print(f"calendar: {len(monthly)} monthly, {len(weekly)} weekly expiries; checks passed {checks}")
    if args.dry_run:
        return 0

    close = etf["close"].reindex(sessions)
    volume = etf["volume"].reindex(sessions)
    index_close = idx["close"].reindex(sessions)
    hashes = {str(FO_PANEL): sha256(FO_PANEL), f"{ETF_DIR} lake files": lake_hash(args.lake_root, ETF_DIR),
              "NSE_INDEX_Nifty_50 lake files": lake_hash(args.lake_root, "NSE_INDEX_Nifty_50")}
    for name, cell in CELLS.items():
        expiries = monthly if cell["cycle"] == "monthly" else weekly
        document = build_document(name, cell, expiries, sessions, close, index_close, volume,
                                  slippage_bps=args.slippage_bps, input_hashes=hashes, calendar_checks=checks)
        path = write_evidence_document(document, out_dir=args.out_dir)
        s, wf = document["study"], document["walk_forward"]
        print(f"{name}: windows {s['windows_total']} (dev {s['windows_dev']}, test {s['windows_test']}); "
              f"matched excess bps {s['matched_excess_mean_bps']} t {s['matched_excess_t']}; "
              f"net edge {document['net_edge_bps']:+.2f} bps/RT; train SR {wf['train_sharpe']:+.2f}, "
              f"test SR {wf['test_sharpe']:+.2f}; eras {s['era_diagnostics']}; wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
