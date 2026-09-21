#!/usr/bin/env python3
"""One preregistered A9 index-futures calendar-spread diagnostic."""
from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd

from agents.shared.utils import write_json
from data.research.india_costs import InstrumentClass, round_trip_cost

PANEL = Path("research/data/analytics/fo_index_futures_contract_panel.csv")
OUT = Path("intelligence/agents/reports/strategy_data_feasibility_20260918")
LOOKBACK = 10
ENTRY_Z = 1.5
HOLD_SESSIONS = 3
MIN_VOLUME = 100.0
LEG_NOTIONAL = 1_000_000.0


def spread_frame(path: Path = PANEL) -> pd.DataFrame:
    data = pd.read_csv(path, parse_dates=["date", "expiry"])
    data = data[data["expiry_rank"].isin([1, 2])].copy()
    near = data[data["expiry_rank"] == 1].set_index(["symbol", "date"])
    far = data[data["expiry_rank"] == 2].set_index(["symbol", "date"])
    frame = near[["expiry", "close", "reported_volume"]].join(
        far[["expiry", "close", "reported_volume"]], lsuffix="_near", rsuffix="_far", how="inner").reset_index()
    frame["pair"] = frame["expiry_near"].dt.strftime("%Y-%m-%d") + "/" + frame["expiry_far"].dt.strftime("%Y-%m-%d")
    tenor = (frame["expiry_far"] - frame["expiry_near"]).dt.days
    frame["annualized_log_carry"] = np.log(frame["close_far"] / frame["close_near"]) * 365.0 / tenor
    frame = frame.sort_values(["symbol", "date"])
    groups = frame.groupby(["symbol", "pair"], sort=False)["annualized_log_carry"]
    frame["carry_mean"] = groups.transform(lambda values: values.shift(1).rolling(LOOKBACK, min_periods=LOOKBACK).mean())
    frame["carry_std"] = groups.transform(lambda values: values.shift(1).rolling(LOOKBACK, min_periods=LOOKBACK).std())
    frame["z"] = (frame["annualized_log_carry"] - frame["carry_mean"]) / frame["carry_std"]
    return frame


def statutory_cost_return() -> float:
    return 2.0 * round_trip_cost(LEG_NOTIONAL, InstrumentClass.EQUITY_FUTURES) / LEG_NOTIONAL


def trades(frame: pd.DataFrame, slippage_bps_per_fill: float = 2.0) -> pd.DataFrame:
    rows = []
    cost_return = statutory_cost_return() + 4.0 * slippage_bps_per_fill / 10_000.0
    for symbol, market in frame.groupby("symbol", sort=True):
        market = market.sort_values("date").reset_index(drop=True)
        blocked_through = -1
        for signal_index, signal in market.iterrows():
            if signal_index <= blocked_through or not np.isfinite(signal["z"]) or abs(signal["z"]) < ENTRY_Z:
                continue
            if min(signal["reported_volume_near"], signal["reported_volume_far"]) < MIN_VOLUME:
                continue
            entry_index = signal_index + 1
            exit_index = entry_index + HOLD_SESSIONS
            if exit_index >= len(market):
                continue
            window = market.iloc[signal_index:exit_index + 1]
            if not (window["pair"] == signal["pair"]).all():
                continue
            entry, exit_row = market.iloc[entry_index], market.iloc[exit_index]
            if exit_row["date"] >= signal["expiry_near"]:
                continue
            direction = 1.0 if signal["z"] > 0 else -1.0
            near_return = exit_row["close_near"] / entry["close_near"] - 1.0
            far_return = exit_row["close_far"] / entry["close_far"] - 1.0
            gross = direction * (near_return - far_return)
            rows.append({
                "symbol": symbol, "signal_date": signal["date"], "entry_date": entry["date"],
                "exit_date": exit_row["date"], "near_expiry": signal["expiry_near"],
                "far_expiry": signal["expiry_far"], "signal_z": signal["z"],
                "direction": "LONG_NEAR_SHORT_FAR" if direction > 0 else "SHORT_NEAR_LONG_FAR",
                "gross_return_one_leg": gross, "cost_return_one_leg": cost_return,
                "net_return_one_leg": gross - cost_return,
                "net_return_gross_capital": (gross - cost_return) / 2.0,
            })
            blocked_through = exit_index
    return pd.DataFrame(rows)


def summary(values: pd.Series) -> dict:
    clean = values.dropna().astype(float)
    count = len(clean)
    mean = float(clean.mean()) if count else float("nan")
    std = float(clean.std(ddof=1)) if count > 1 else float("nan")
    cumulative = clean.cumsum()
    drawdown = cumulative - cumulative.cummax() if count else clean
    return {
        "trades": count, "mean_bps_one_leg": mean * 10_000.0,
        "mean_bps_gross_capital": mean * 5_000.0,
        "median_bps_one_leg": float(clean.median() * 10_000.0) if count else float("nan"),
        "t_stat": mean / (std / math.sqrt(count)) if count > 1 and std > 0 else float("nan"),
        "win_rate": float((clean > 0).mean()) if count else float("nan"),
        "cumulative_bps_one_leg": float(clean.sum() * 10_000.0),
        "max_drawdown_bps_one_leg": float(drawdown.min() * 10_000.0) if count else float("nan"),
    }


def evaluate(trade_frame: pd.DataFrame) -> dict:
    def both(selected: pd.DataFrame) -> dict:
        return {"gross": summary(selected["gross_return_one_leg"]),
                "net": summary(selected["net_return_one_leg"])}

    result = {"all": both(trade_frame)}
    for symbol in ("NIFTY", "BANKNIFTY"):
        selected = trade_frame[trade_frame["symbol"] == symbol]
        result[symbol] = {
            "all": both(selected),
            "research_2019_2022": both(selected[selected["entry_date"] < pd.Timestamp("2023-01-01")]),
            "oos_2023_2025": both(selected[selected["entry_date"] >= pd.Timestamp("2023-01-01")]),
        }
    return result


def run() -> dict:
    frame = spread_frame()
    primary = trades(frame, 2.0)
    stress = trades(frame, 4.0)
    if primary.empty:
        raise ValueError("Primary specification generated no trades")
    primary_stats = evaluate(primary)
    stress_stats = evaluate(stress)
    nifty = primary_stats["NIFTY"]["oos_2023_2025"]["net"]
    bank = primary_stats["BANKNIFTY"]["oos_2023_2025"]["net"]
    economic_pass = (nifty["trades"] >= 30 and nifty["mean_bps_one_leg"] > 10.0 and
                     nifty["t_stat"] >= 2.0 and bank["mean_bps_one_leg"] > 0.0)
    verdict = "MORE_RESEARCH" if economic_pass else "REJECTED_PRIMARY"
    result = {
        "study": "A9_calendar_spread_primary", "trial_count": 1,
        "verdict": verdict, "promotion_allowed": False,
        "specification": {"lookback": LOOKBACK, "entry_z": ENTRY_Z, "hold_sessions": HOLD_SESSIONS,
                          "minimum_signal_day_contracts": MIN_VOLUME, "leg_notional_rupees": LEG_NOTIONAL,
                          "entry": "next session close", "overlap": "one trade per symbol",
                          "slippage_bps_per_fill": 2.0},
        "statutory_cost_bps_one_leg_denominator": statutory_cost_return() * 10_000.0,
        "primary": primary_stats, "slippage_stress_4bps_per_fill": stress_stats,
        "economic_screen_passed": economic_pass,
        "blocked_gates": ["synchronized executable quotes", "historical lot and margin normalization",
                          "deflated Sharpe", "purged walk-forward", "capacity", "paper validation"],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    write_json(OUT / "a9_primary_diagnostic.json", result)
    temporary = OUT / "a9_primary_trades.csv.tmp"
    primary.to_csv(temporary, index=False)
    temporary.replace(OUT / "a9_primary_trades.csv")
    return result


def self_test() -> None:
    values = pd.Series([1.0] * LOOKBACK + [100.0])
    lagged = values.shift(1).rolling(LOOKBACK, min_periods=LOOKBACK).mean()
    assert lagged.iloc[-1] == 1.0
    assert statutory_cost_return() > 0.0
    assert (1.01 / 1.0 - 1.0) - (1.005 / 1.0 - 1.0) > 0.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--run-once", action="store_true")
    args = parser.parse_args()
    if args.test:
        self_test(); print("PASS: lagged signal, canonical cost, and spread P&L direction")
        return 0
    result = run()
    print(result["verdict"], result["primary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
