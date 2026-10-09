#!/usr/bin/env python3
"""A16 -- delayed FII index-futures positioning, one declared cell.

Hypothesis family #17 (MFT-146). THIS MODULE MAY NOT EMIT A DOCUMENT until the
Head of Trading's named, dated approval is in CLAUDE.md's "Approvals" list:
`main` refuses to run otherwise. The specification is the review-only proposal
in intelligence/agents/reports/participant_oi_feasibility_20260925/
HYPOTHESIS_PROPOSAL.md, completed below where it left items open. Everything
here was fixed before any return was examined.

QUESTION

Does a five-session rise in FII index-futures net-long share predict a higher
five-session NIFTY return, after a two-session allowance for the report to
become available?

  q_t = (FII long - FII short) / (FII long + FII short), aggregate NSE index futures
  x_t = q_t - q_(t-5), defined only when all six reports t-5..t exist
  y_t = NIFTY open(t+2) -> open(t+7), less 5 sessions of risk-free accrual

Session offsets are the F&O panel's own calendar (1,729 sessions, 2019-2025).
Decision slots are every fifth session from the first session x is defined;
a slot whose inputs or target are missing is dropped and never replaced, so
holdings are adjacent and never overlap.

SPLIT

Development: slots whose exit is on or before 2022-12-30. Test: slots whose
report date is in 2023 or later AND whose entry is at least EMBARGO_SESSIONS
after the last development exit. A slot straddling the boundary is purged.

PRIMARY TEST (the forecast, not the book)

Controls model, fitted on development only: y ~ 1 + r5 + expiry, where r5 is
NIFTY close(t-5) -> close(t) and expiry is 1 when a NIFTY monthly futures
expiry falls on a session in [entry, exit). Full model adds x. The effect is
PRESENT only if both hold:
  1. out-of-sample R^2 of full over controls on the test slots is > 0;
  2. the slope on x, refitted on the test slots alone with the controls, is
     positive at t >= 2.0 (plain OLS; the slots do not overlap).
Otherwise the specification is closed. STOP RULE, from the proposal: no sign
flip, no new threshold, no other participant category, no shorter lag.

THE ONE TRADABLE CELL: `fiipos_x5_sign_niftyfut`

sign(x_t) in NIFTY futures, entered at open(t+2) and exited at open(t+7), in
the nearest contract that has not expired by the exit session -- one contract
per trade, so no return is ever taken across a roll. INR 5M notional, full
equity_futures statutory stack plus DEFAULT_SLIPPAGE_BPS per fill. Scored
against a long hold of the same contract on the same slots (the "universe" of
a one-instrument timing book is that instrument).

KNOWN CEILINGS, BEFORE THE RUN

* point_in_time_data is FALSE. The participant-OI files carry no publication
  timestamp and historical vintages are unverified (the audit's TIMING.md);
  the two-session lag is an assumption, not a certification. The best verdict
  this document can reach is MORE_RESEARCH.
* position_granularity: one NIFTY lot is ~INR 17 lakh (65 x ~26,000), so an
  INR 5M book is ~3 lots against the 10 the gate requires. Expected to fail.
* The target is the cash index open, which is largely the pre-open equilibrium
  print; the book uses the futures open, which is a traded price.

PREDICTION (written before the run, 2026-09-26)

The skeptical prior from the proposal. The development slope on x may be
positive, but on the test slots it will not reach t = 2.0 and the full model
will not beat the controls out of sample: the specification closes. The
tradable cell REJECTs, failing at least point_in_time, position_granularity,
deflated_sharpe and universe_benchmark.

MFT-250 RE-RUN AS A MARGINED BOOK (prediction written before the run, 2026-10-09)

Same cell, sized on margin (MFT-221 P4): 10 lots on INR 5M of margin, 2.9x
exposure (Head of Trading, 2026-10-09), drawdown on margin capital per 5-session
slot (worst "session" is a worst slot, conservative). The edge is unchanged
and negative, so this cannot rescue it: position_granularity may pass on margin
if the sample spans the 2020 crash, but net_edge_bps, deflated_sharpe,
walk-forward, point_in_time, universe_benchmark and era_stability still fail,
and drawdown at 2.9x on a losing book fails harder. Still REJECT.
"""

from __future__ import annotations

import argparse
import hashlib
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_LAKE_ROOT,
    DEFAULT_SLIPPAGE_BPS,
    TRADING_DAYS_PER_YEAR,
    TRADING_MINUTES_PER_DAY,
    capacity_inr,
    deflation_block,
    execution_days,
    load_bars,
    sample_kurtosis,
    sample_skewness,
    write_evidence_document,
)
from data.research.benchmarks import selection_excess  # noqa: E402
from data.research.india_costs import InstrumentClass, round_trip_bps  # noqa: E402
from data.research.margined_futures import leverage, margined_blocks  # noqa: E402
from data.research.momentum_signal import ic_half_life_sessions  # noqa: E402

FAMILY = "A16 delayed FII index-futures positioning"
ALPHA_NAME = "fiipos_x5_sign_niftyfut"
MFT_ID = "MFT-146"

POSITIONING_CSV = Path("intelligence/agents/reports/participant_oi_feasibility_20260925/"
                       "continuous_2019_2025/index_futures_counts.csv")
FO_PANEL = Path("research/data/analytics/fo_index_futures_contract_panel.csv")
INDEX_KEY = "NSE_INDEX|Nifty 50"
SYMBOL = "NIFTY"

CHANGE_SESSIONS = 5       # x_t = q_t - q_(t-5)
LAG_SESSIONS = 2          # report t is acted on at the open of t+2
HOLD_SESSIONS = 5         # open(t+2) -> open(t+7)
SLOT_SPACING = 5          # one decision every fifth session: holdings abut, never overlap
EMBARGO_SESSIONS = 5
DEV_END = pd.Timestamp("2022-12-30")
TEST_START = pd.Timestamp("2023-01-01")
CAPITAL = 5_000_000.0
MIN_T = 2.0
IC_LAGS = (0, 5, 10, 21, 42)   # sessions the target window is shifted beyond t+2
SLOTS_PER_YEAR = TRADING_DAYS_PER_YEAR / SLOT_SPACING
# Same constant the ranker's net-edge hurdle uses (ANNUAL_RISK_FREE_RATE), so the
# target's excess and the gate's hurdle measure against one rate. A constant,
# not a series: the proposal's "contemporaneous cash rate" has no source on disk.
RISK_FREE_ANNUAL = 0.065
PRIOR_TRIALS_IN_PROGRAMME = 131


# ---------------------------------------------------------------- inputs

def positioning_series(counts: pd.DataFrame) -> pd.Series:
    """q by report date, FII only, from rows whose futures arithmetic passed."""
    fii = counts[(counts["participant"] == "fii") & (counts["index_futures_status"] == "PASS")]
    long_, short = fii["index_futures_long"].astype(float), fii["index_futures_short"].astype(float)
    total = long_ + short
    q = ((long_ - short) / total).where(total > 0)
    return pd.Series(q.to_numpy(), index=pd.to_datetime(fii["date"]).to_numpy()).dropna().sort_index()


def positioning_change(q: pd.Series, sessions: pd.DatetimeIndex) -> pd.Series:
    """x on the session calendar; NaN wherever any of the six reports is missing.
    A quarantined or absent report invalidates every window that crosses it --
    nothing is forward-filled."""
    on_calendar = q.reindex(sessions)
    present = on_calendar.notna().astype(float)
    complete = present.rolling(CHANGE_SESSIONS + 1).sum() == CHANGE_SESSIONS + 1
    return (on_calendar - on_calendar.shift(CHANGE_SESSIONS)).where(complete)


def futures_panel(path: Path = FO_PANEL) -> pd.DataFrame:
    panel = pd.read_csv(path, parse_dates=["date", "expiry"])
    return panel[panel["symbol"] == SYMBOL].copy()


def index_frame(lake_root: Path) -> pd.DataFrame:
    frame = load_bars([INDEX_KEY], lake_root=lake_root, unit="days", interval=1)[INDEX_KEY]
    if frame.index.tz is not None:
        frame.index = frame.index.tz_localize(None)
    frame.index = pd.DatetimeIndex(frame.index).normalize()
    return frame[~frame.index.duplicated(keep="last")]


# ---------------------------------------------------------------- slots

def contract_for(fut: pd.DataFrame, entry: pd.Timestamp, exit_: pd.Timestamp) -> tuple[float, pd.Timestamp] | None:
    """Gross return of the nearest contract still alive at the exit session, open
    to open, or None if either print is missing. One contract end to end."""
    live = fut[(fut["date"] == entry) & (fut["expiry"] >= exit_)]
    if live.empty:
        return None
    expiry = live["expiry"].min()
    start = live.loc[live["expiry"] == expiry, "open"].iloc[0]
    end_rows = fut[(fut["date"] == exit_) & (fut["expiry"] == expiry)]
    if end_rows.empty:
        return None
    end = end_rows["open"].iloc[0]
    if not (start > 0 and end > 0):
        return None
    return float(end / start - 1.0), expiry


@dataclass(frozen=True)
class Inputs:
    sessions: pd.DatetimeIndex
    x: pd.Series
    index_open: pd.Series
    index_close: pd.Series
    futures: pd.DataFrame


def build_slots(inputs: Inputs) -> pd.DataFrame:
    sessions, x = inputs.sessions, inputs.x
    defined = np.flatnonzero(x.notna().to_numpy())
    if defined.size == 0:
        return pd.DataFrame()
    expiries = pd.DatetimeIndex(sorted(inputs.futures.loc[inputs.futures["expiry_rank"] == 1, "expiry"].unique()))
    rf = RISK_FREE_ANNUAL * HOLD_SESSIONS / TRADING_DAYS_PER_YEAR
    rows = []
    for t in range(int(defined[0]), len(sessions), SLOT_SPACING):
        entry_i, exit_i = t + LAG_SESSIONS, t + LAG_SESSIONS + HOLD_SESSIONS
        if exit_i >= len(sessions) or not np.isfinite(x.iloc[t]):
            continue
        d_t, d_in, d_out = sessions[t], sessions[entry_i], sessions[exit_i]
        o_in, o_out = inputs.index_open.get(d_in), inputs.index_open.get(d_out)
        c_t, c_back = inputs.index_close.get(d_t), inputs.index_close.get(sessions[t - CHANGE_SESSIONS])
        if None in (o_in, o_out, c_t, c_back) or not all(np.isfinite([o_in, o_out, c_t, c_back])):
            continue
        fut = contract_for(inputs.futures, d_in, d_out)
        if fut is None:
            continue
        # IC targets at later lags, for the half-life only; NaN past the calendar.
        lagged = {}
        for lag in IC_LAGS:
            a, b = entry_i + lag, exit_i + lag
            if b < len(sessions):
                pa, pb = inputs.index_open.get(sessions[a]), inputs.index_open.get(sessions[b])
                lagged[f"y_lag{lag}"] = (pb / pa - 1.0 - rf) if pa and pb else np.nan
            else:
                lagged[f"y_lag{lag}"] = np.nan
        rows.append({
            "t": t, "report_date": d_t, "entry_date": d_in, "exit_date": d_out,
            "x": float(x.iloc[t]),
            "y": float(o_out / o_in - 1.0 - rf),
            "r5": float(c_t / c_back - 1.0),
            "expiry": float(((expiries >= d_in) & (expiries < d_out)).any()),
            "fut_return": fut[0], "fut_expiry": fut[1],
            **lagged,
        })
    return pd.DataFrame(rows)


def split(slots: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    dev = slots[slots["exit_date"] <= DEV_END]
    if dev.empty:
        return dev, slots.iloc[0:0]
    last_dev_exit_t = int(dev["t"].max()) + LAG_SESSIONS + HOLD_SESSIONS
    test = slots[(slots["report_date"] >= TEST_START)
                 & (slots["t"] + LAG_SESSIONS >= last_dev_exit_t + EMBARGO_SESSIONS)]
    return dev, test


# ---------------------------------------------------------------- statistics

def ols(y: np.ndarray, X: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Coefficients and their t-statistics, plain OLS with an explicit design."""
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    dof = len(y) - X.shape[1]
    sigma2 = float(resid @ resid) / dof if dof > 0 else float("nan")
    cov = sigma2 * np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.diag(cov))
    return beta, np.divide(beta, se, out=np.full_like(beta, np.nan), where=se > 0)


def design(frame: pd.DataFrame, with_x: bool) -> np.ndarray:
    cols = [np.ones(len(frame)), frame["r5"].to_numpy(), frame["expiry"].to_numpy()]
    if with_x:
        cols.append(frame["x"].to_numpy())
    return np.column_stack(cols)


def forecast_test(dev: pd.DataFrame, test: pd.DataFrame) -> dict[str, Any]:
    y_dev, y_test = dev["y"].to_numpy(), test["y"].to_numpy()
    b_ctrl, _ = ols(y_dev, design(dev, False))
    b_full, t_full_dev = ols(y_dev, design(dev, True))
    sse_ctrl = float(((y_test - design(test, False) @ b_ctrl) ** 2).sum())
    sse_full = float(((y_test - design(test, True) @ b_full) ** 2).sum())
    oos_r2 = 1.0 - sse_full / sse_ctrl if sse_ctrl > 0 else float("nan")
    b_test, t_test = ols(y_test, design(test, True))
    present = bool(oos_r2 > 0.0 and b_test[3] > 0.0 and t_test[3] >= MIN_T)
    return {
        "n_dev": len(dev), "n_test": len(test),
        "dev_slope_x": round(float(b_full[3]), 6), "dev_t_x": round(float(t_full_dev[3]), 3),
        "test_slope_x": round(float(b_test[3]), 6), "test_t_x": round(float(t_test[3]), 3),
        "oos_r2_full_over_controls": round(float(oos_r2), 5),
        "effect_present": present,
        "rule": f"PRESENT iff oos_r2 > 0 AND test slope on x > 0 at t >= {MIN_T}",
    }


def rank_ic(a: pd.Series, b: pd.Series) -> tuple[float, float, int]:
    joined = pd.concat([a, b], axis=1).dropna()
    n = len(joined)
    if n < 3:
        return float("nan"), float("nan"), n
    ic = float(joined.iloc[:, 0].rank().corr(joined.iloc[:, 1].rank()))
    t = ic * math.sqrt((n - 2) / max(1e-12, 1.0 - ic * ic))
    return ic, t, n


def ic_table(slots: pd.DataFrame) -> pd.DataFrame:
    rows = {lag: dict(zip(("ic", "t_stat", "n_dates"), rank_ic(slots["x"], slots[f"y_lag{lag}"])))
            for lag in IC_LAGS}
    return pd.DataFrame.from_dict(rows, orient="index")


def book_returns(slots: pd.DataFrame, slippage_bps: float) -> pd.DataFrame:
    cost = round_trip_bps(CAPITAL, InstrumentClass.EQUITY_FUTURES) / 1e4 + 2.0 * slippage_bps / 1e4
    position = np.sign(slots["x"].to_numpy())
    out = slots[["exit_date"]].copy()
    out["position"] = position
    out["gross"] = position * slots["fut_return"].to_numpy()
    out["net"] = out["gross"] - cost * np.abs(position)
    out["hold"] = slots["fut_return"].to_numpy()
    return out.set_index("exit_date")


def sharpe(returns: pd.Series) -> float:
    sd = float(returns.std(ddof=1)) if len(returns) > 1 else 0.0
    return float(returns.mean() / sd * math.sqrt(SLOTS_PER_YEAR)) if sd > 0 else 0.0


def t_of_mean(values: pd.Series) -> float:
    sd = float(values.std(ddof=1)) if len(values) > 1 else 0.0
    return float(values.mean() / (sd / math.sqrt(len(values)))) if sd > 0 else 0.0


def era_block(net: pd.Series) -> dict[str, Any]:
    half = len(net) // 2
    early, late = net.iloc[:half], net.iloc[half:]
    def one(part: pd.Series) -> dict[str, Any]:
        return {"mean_bps": round(float(part.mean()) * 1e4, 3), "t_stat": round(t_of_mean(part), 3),
                "n_periods": len(part), "first": str(part.index[0].date()), "last": str(part.index[-1].date())}
    return {"applicable": True, "early": one(early), "late": one(late),
            "statistic": "net book return per slot, chronological halves of every dev+test slot"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------- document

def build_document(slots: pd.DataFrame, futures: pd.DataFrame, *, slippage_bps: float,
                   input_hashes: dict[str, str]) -> dict[str, Any]:
    dev, test = split(slots)
    forecast = forecast_test(dev, test)
    book = book_returns(pd.concat([dev, test]), slippage_bps)
    dev_book, test_book = book.loc[dev["exit_date"]], book.loc[test["exit_date"]]

    coefficients = ic_table(pd.concat([dev, test]))
    half_life, bound = ic_half_life_sessions(coefficients)

    years = (test["exit_date"].max() - test["entry_date"].min()).days / 365.25
    excess = selection_excess(test_book["gross"], test_book["hold"], years=years)

    near = futures[(futures["expiry_rank"] == 1) & (futures["date"] >= TEST_START)].set_index("date")
    # close x (turnover / close) = rupee turnover, the notional capacity_inr reads.
    frames = {SYMBOL: pd.DataFrame({"close": near["close"], "volume": near["turnover_rupees"] / near["close"]})}
    working_days = execution_days(HOLD_SESSIONS)
    last_row = futures[futures["date"] == futures["date"].max()].sort_values("expiry").iloc[0]
    lot = float(last_row["board_lot_qty"])

    trips = test_book[test_book["position"] != 0]
    net_bps = trips["net"] * 1e4
    # MFT-250: rupee P&L on margin capital at the declared lots, one entry per
    # 5-session slot (slots abut, never overlap) on its exit date, every slot.
    exposure = leverage(CAPITAL) * CAPITAL
    path = book["net"] * exposure
    basis = "net return per traded slot on notional, out of sample"
    document = {
        "alpha_name": ALPHA_NAME,
        "engine": "data.research.fii_positioning_study",
        "sharpe_ratio": sharpe(test_book["net"]),
        "n_observations": len(test_book),
        "observation_basis": "rebalances",
        "independent_observations": len(test_book),
        "test_span_years": round(years, 2),
        "round_trips": len(trips),
        "rebalances": len(test_book),
        "total_pnl": float(test_book["net"].sum() * exposure),
        "max_drawdown": float((test_book["net"].cumsum() - test_book["net"].cumsum().cummax()).min() * -exposure),
        "profit_factor": (float(trips.loc[trips["net"] > 0, "net"].sum() / -trips.loc[trips["net"] < 0, "net"].sum())
                          if (trips["net"] < 0).any() else float("inf")),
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
            "basis": "gross, test slots only, against a long hold of the same contract on the same slots",
        },
        "era_stability": era_block(book["net"]),
        "point_in_time_data": False,
        "walk_forward": {
            "train_sharpe": sharpe(dev_book["net"]), "test_sharpe": sharpe(test_book["net"]),
            "purged": True, "embargo_bars": EMBARGO_SESSIONS, "n_splits": 1,
            "overfit": sharpe(test_book["net"]) < 0.7 * sharpe(dev_book["net"]),
        },
        "study": {
            "study": FAMILY, "hypothesis_family": FAMILY, "mft": MFT_ID,
            "grid_cells_declared": 1,
            "prior_trials_this_programme": PRIOR_TRIALS_IN_PROGRAMME,
            "proposal": "intelligence/agents/reports/participant_oi_feasibility_20260925/HYPOTHESIS_PROPOSAL.md",
            "point_in_time_reason": "participant-OI reports carry no publication timestamp; historical "
                                    "vintages unverified (audit TIMING.md). The two-session lag is an assumption.",
            "forecast_test": forecast,
            "information_coefficients": {str(lag): {k: (round(float(v), 5) if k != "n_dates" else int(v))
                                                    for k, v in row.items()}
                                         for lag, row in coefficients.iterrows()},
            "half_life_sessions": half_life, "half_life_is_lower_bound": bound,
            "instrument_class": InstrumentClass.EQUITY_FUTURES.value,
            "round_trip_cost_bps": round(round_trip_bps(CAPITAL, InstrumentClass.EQUITY_FUTURES)
                                         + 2 * slippage_bps, 3),
            "slippage_bps": slippage_bps,
            "slots_total": len(slots), "slots_dev": len(dev), "slots_test": len(test),
            "slots_purged": len(slots) - len(dev) - len(test),
            "first_report": str(slots["report_date"].min().date()),
            "last_exit": str(slots["exit_date"].max().date()),
            "input_sha256": input_hashes,
        },
    }
    document["deflation_series"] = deflation_block(trips["net"], basis)
    document.update(margined_blocks(
        path, capital=CAPITAL, basis=basis, net_edge_bps=float(net_bps.mean()),
        statutory_bps=round_trip_bps(CAPITAL, InstrumentClass.EQUITY_FUTURES),
        slippage_bps_per_side=slippage_bps,
        session_note="one entry per 5-session slot on its exit date (worst slot, conservative)"))
    return document


def approval_recorded(claude_md: Path = Path("CLAUDE.md")) -> bool:
    """The family may not emit a document before its approval is on record."""
    text = claude_md.read_text(encoding="utf-8") if claude_md.exists() else ""
    return any(line.startswith("- ") and MFT_ID in line and "family #17" in line for line in text.splitlines())


# ---------------------------------------------------------------- self-check

def demo() -> None:
    sessions = pd.bdate_range("2022-11-01", "2023-03-31")
    rng = np.random.default_rng(0)
    q = pd.Series(rng.normal(0, 0.1, len(sessions)), index=sessions).drop(sessions[20])
    x = positioning_change(q, sessions)
    # A missing report invalidates exactly the six windows that contain it.
    assert x.iloc[20:26].isna().all() and x.iloc[26:].notna().all() and x.iloc[5:20].notna().all()
    assert abs(x.iloc[10] - (q.iloc[10] - q.iloc[5])) < 1e-12

    level = pd.Series(np.linspace(100, 120, len(sessions)), index=sessions)
    expiries = [pd.Timestamp("2022-11-24"), pd.Timestamp("2022-12-29"), pd.Timestamp("2023-01-25"),
                pd.Timestamp("2023-02-23"), pd.Timestamp("2023-03-29"), pd.Timestamp("2023-04-27")]
    rows = []
    for d in sessions:
        live = [e for e in expiries if e >= d][:3]
        for rank, e in enumerate(live, 1):
            rows.append({"date": d, "expiry": e, "expiry_rank": rank, "open": level[d] * (1 + 0.001 * rank),
                         "close": level[d], "turnover_rupees": 1e11, "board_lot_qty": 65.0, "symbol": SYMBOL})
    fut = pd.DataFrame(rows)
    slots = build_slots(Inputs(sessions, x, level, level, fut))
    assert (np.diff(slots["t"]) % SLOT_SPACING == 0).all(), "slots stay on the 5-session grid"
    assert (slots["fut_expiry"] >= slots["exit_date"]).all(), "never held past expiry"
    assert not ((slots["t"] >= 20) & (slots["t"] <= 25)).any(), "windows over the gap are dropped"
    dev, test = split(slots)
    assert (dev["exit_date"] <= DEV_END).all() and (test["report_date"] >= TEST_START).all()
    assert test["t"].min() + LAG_SESSIONS >= dev["t"].max() + LAG_SESSIONS + HOLD_SESSIONS + EMBARGO_SESSIONS
    # Contract choice rolls to the next month when the near one dies inside the hold.
    ret, expiry = contract_for(fut, pd.Timestamp("2022-12-27"), pd.Timestamp("2023-01-03"))
    assert expiry == pd.Timestamp("2023-01-25")
    # OLS recovers a planted slope.
    X = np.column_stack([np.ones(200), rng.normal(size=200)])
    b, t = ols(X @ np.array([0.0, 2.0]) + rng.normal(0, 0.1, 200), X)
    assert abs(b[1] - 2.0) < 0.05 and t[1] > 50
    print("fii_positioning_study demo: all checks passed")


# ---------------------------------------------------------------- main

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--dry-run", action="store_true", help="print the declared cell and stop")
    parser.add_argument("--demo", action="store_true", help="synthetic self-check, touches no real returns")
    args = parser.parse_args(argv)

    if args.demo:
        demo()
        return 0
    print(f"{FAMILY}: 1 declared cell, {ALPHA_NAME}, charged at equity_futures")
    if args.dry_run:
        return 0
    if not approval_recorded():
        print(f"refusing to run: no '{MFT_ID} ... family #17' approval line in CLAUDE.md Approvals. "
              "A new family needs the Head of Trading's named, dated approval before any "
              "document is emitted (MFT-016).", file=sys.stderr)
        return 2

    counts = pd.read_csv(POSITIONING_CSV)
    futures = futures_panel()
    sessions = pd.DatetimeIndex(sorted(futures["date"].unique()))
    idx = index_frame(args.lake_root)
    inputs = Inputs(sessions, positioning_change(positioning_series(counts), sessions),
                    idx["open"].reindex(sessions), idx["close"].reindex(sessions), futures)
    slots = build_slots(inputs)
    document = build_document(slots, futures, slippage_bps=args.slippage_bps,
                              input_hashes={str(POSITIONING_CSV): sha256(POSITIONING_CSV),
                                            str(FO_PANEL): sha256(FO_PANEL)})
    path = write_evidence_document(document, out_dir=args.out_dir)
    forecast = document["study"]["forecast_test"]
    print(f"slots {len(slots)} (dev {forecast['n_dev']}, test {forecast['n_test']})")
    print(f"forecast: dev slope t={forecast['dev_t_x']:+.2f}, test slope t={forecast['test_t_x']:+.2f}, "
          f"OOS R2 over controls {forecast['oos_r2_full_over_controls']:+.4f} -> "
          f"{'PRESENT' if forecast['effect_present'] else 'ABSENT (stop rule: close)'}")
    wf = document["walk_forward"]
    print(f"book: net edge {document['net_edge_bps']:+.2f} bps/RT, train SR {wf['train_sharpe']:+.2f}, "
          f"test SR {wf['test_sharpe']:+.2f}; wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
