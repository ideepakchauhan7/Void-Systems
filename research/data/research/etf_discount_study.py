#!/usr/bin/env python3
"""A20 -- ETF discount to NAV, ONE declared cell (MFT-230, log 148).

Registered by the Head of Trading (Deepak Chauhan), session chat 2026-10-05,
after MFT-229's data scoping and before any NAV history was backfilled or any
discount computed. The cell and the prediction below are the whole study: no
threshold grid, no second holding period, no alternative direction.

  universe      NSE-listed DOMESTIC EQUITY ETF units on day t-1: an AMFI row
                whose category or name says ETF/BeES/Exchange Traded and whose
                category + name match none of EXCLUDE (gold, silver, foreign,
                debt, liquid); NAV and raw close both present on t-1, NAV within
                +/-10% of the close (else a unit mismatch, not a price); median
                traded value over the 21 sessions ending t-1 >= INR 1 crore
  score         discount on t-1: NAV(t-1) / raw NSE close(t-1) - 1 (positive =
                trading below NAV). t-1, not t: AMFI publishes NAV(t) the evening
                of t, so the earliest trade is the close of t+1.
  direction     a deeper discount -> a higher next-session return than the
                equal-weighted ETF universe (the discount closes)
  book          top quintile by discount, equal weight, long only, rebuilt every
                session, >= 10 eligible units or flat; INR 5M, ETF delivery costs
                (MFT-183) at Flattrade rates + DP, 2 bps slippage; purged
                walk-forward (5 folds, embargo 5, test windows on sessions);
                scored on net OOS selection excess over the EW universe (#17)

Data: `amfi_nav_backfill.py` (NAV by ISIN in force on the day), raw closes from
the NSE bhavcopy (raw against raw, so unit splits cancel), adjusted closes and
traded value from `pit_panel` for returns and liquidity.
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.amfi_nav_backfill import DEFAULT_ROOT as NAV_ROOT, load as load_navs  # noqa: E402
from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_SLIPPAGE_BPS,
    InstrumentClass,
    build_evidence_document,
    run_purged_walk_forward,
    write_evidence_document,
)
from data.research.bhavcopy_backfill import DEFAULT_ROOT as BHAVCOPY_ROOT  # noqa: E402
from data.research.bhavcopy_backfill import parse as parse_bhavcopy, raw_path as bhavcopy_path  # noqa: E402
from data.research.momentum_signal import (  # noqa: E402
    MomentumParams,
    drop_dust,
    ic_half_life_sessions,
    information_coefficients,
    longonly_weights,
)
from data.research.momentum_study import (  # noqa: E402
    EXCESS_BASIS,
    PIT_PANEL_ROOT,
    TRADING_DAYS_PER_YEAR,
    _pit_entity_maps,
    add_end_date_argument,
    daily_selection_excess,
    load_closes_pit,
    oos_selection_excess,
    pit_notional_panel,
    pit_panel_sha256,
)
from data.research.momentum_riskadjusted_study import diagnostics  # noqa: E402

ALPHA_NAME = "a20etf_navdisc_quintile_daily_longonly"
STUDY = "A20 ETF discount to NAV, daily rebalance"
CAPITAL = 5_000_000.0
CELL = {"lag": 1, "construction": "quintile", "leg": "longonly", "min_units": 10,
        "liquidity_sessions": 21, "min_median_value_inr": 1e7, "max_abs_gap": 0.10,
        "holding_bars": 1, "embargo_bars": 5, "n_splits": 5}
ETF_WORDS = re.compile(r"ETF|BeES|Exchange Traded", re.I)
EXCLUDE = re.compile(
    r"gold|silver|nasdaq|s&p|hang ?seng|nyse|fang|global|international|overseas|\bus\b|u\.s\.|china|"
    r"japan|taiwan|msci|world|gilt|g-?sec|\bsdl\b|bond|liquid|overnight|money market|debt|income|"
    r"treasury|t-?bill|constant maturity|crisil|\baaa\b|1d rate|fund of funds|\bfof\b", re.I)
WARMUP_SESSIONS = CELL["liquidity_sessions"] + CELL["lag"] + 5


def declared_cell() -> dict:
    """Raise on anything but the registered cell: another value is a second trial."""
    if CELL != {"lag": 1, "construction": "quintile", "leg": "longonly", "min_units": 10,
                "liquidity_sessions": 21, "min_median_value_inr": 1e7, "max_abs_gap": 0.10,
                "holding_bars": 1, "embargo_bars": 5, "n_splits": 5}:
        raise ValueError(f"{CELL} is not the cell registered in log 148")
    return CELL


def is_domestic_equity_etf(category: str, name: str) -> bool:
    return bool(ETF_WORDS.search(f"{category} {name}")) and not EXCLUDE.search(f"{category} {name}")


def etf_panels(closes: pd.DataFrame, pit_root: Path = PIT_PANEL_ROOT,
               nav_root: Path = NAV_ROOT) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(raw NSE close, NAV) on the price panel's index and columns, NaN where a
    unit is not a domestic equity ETF that day or either price is missing."""
    _, isin_alias = _pit_entity_maps(pit_root)
    column_of = {c: i for i, c in enumerate(closes.columns)}
    raw = np.full(closes.shape, np.nan)
    nav = np.full(closes.shape, np.nan)
    for row, stamp in enumerate(closes.index):
        day = date(stamp.year, stamp.month, stamp.day)
        navs = load_navs(nav_root, day)
        bhav = bhavcopy_path(BHAVCOPY_ROOT, day)
        if not navs or not bhav.exists():
            continue
        close_of = {r["isin"]: r["close"] for r in parse_bhavcopy(bhav.read_bytes(), day)
                    if r["isin"].startswith("INF")}
        for r in navs:
            if not is_domestic_equity_etf(r["category"], r["name"]) or r["isin"] not in close_of:
                continue
            column = isin_alias.get(f"NSE_EQ_{r['isin']}")
            j = column_of.get(column) if column else None
            if j is not None and r["nav"] > 0 and close_of[r["isin"]] > 0:
                raw[row, j], nav[row, j] = close_of[r["isin"]], r["nav"]
    return pd.DataFrame(raw, closes.index, closes.columns), pd.DataFrame(nav, closes.index, closes.columns)


def eligibility(raw: pd.DataFrame, nav: pd.DataFrame, value: pd.DataFrame) -> pd.DataFrame:
    """Membership at row t from rows <= t-1 only."""
    c = declared_cell()
    gap_ok = ((raw / nav - 1.0).abs() <= c["max_abs_gap"])
    liquid = value.reindex_like(raw).rolling(c["liquidity_sessions"], min_periods=c["liquidity_sessions"]) \
        .median() >= c["min_median_value_inr"]
    return (gap_ok & liquid).shift(c["lag"]).fillna(False).astype(bool)


def discount_signal(raw: pd.DataFrame, nav: pd.DataFrame, membership: pd.DataFrame) -> pd.DataFrame:
    """Score at row t: NAV(t-1)/close(t-1) - 1 where the unit is eligible at t."""
    return (nav / raw - 1.0).shift(declared_cell()["lag"]).where(membership)


def discount_positions(signal: pd.DataFrame, gross: float) -> pd.DataFrame:
    c = declared_cell()
    positions = pd.DataFrame(0.0, index=signal.index, columns=signal.columns)
    for day in signal.index:
        weights = drop_dust(longonly_weights(signal.loc[day], c["construction"], min_names=c["min_units"]), 1e-4)
        if weights.abs().sum() > 0.0:
            positions.loc[day] = weights * gross
    return positions


def make_signal(signal: pd.DataFrame, gross: float):
    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        return discount_positions(signal.loc[frame.index, frame.columns], gross)
    return signal_fn


def print_prediction() -> None:
    print("PREDICTION ON RECORD (log 148, written before any NAV history was backfilled):")
    print("  1. eligible units: ~10-20 in 2016 rising to 80-150 by 2026; the book is flat")
    print("     (< 10 units) for part of 2015-17")
    print("  2. GROSS next-session selection excess positive, universe_benchmark t >= 2.0 (55%)")
    print("  3. turnover is the risk: the top quintile churns daily; NET selection excess")
    print("     -4 to +6 %/yr (central +1); deflated P 0.2..0.9; deflated_sharpe FAILS (60%)")
    print("  4. REJECT or MORE_RESEARCH most likely; a pass still needs the MFT-181 forward screen")


def demo() -> None:
    """Self-check, no lake: the score at t uses t-1 only, eligibility needs the
    liquidity window, the unit-mismatch guard drops a 10x price, and the filter
    keeps domestic equity ETFs only."""
    idx = pd.bdate_range("2020-01-01", periods=30)
    raw = pd.DataFrame({"A": 100.0, "B": 100.0, "C": 10.0}, index=idx)
    nav = pd.DataFrame({"A": 100.0, "B": 100.0, "C": 100.0}, index=idx)
    nav.iloc[-2, 0] = 101.0                       # A at a 1% discount on t-1
    nav.iloc[-1, 1] = 150.0                       # B's gap is on day t itself: invisible at t
    value = pd.DataFrame(2e7, index=idx, columns=raw.columns)
    member = eligibility(raw, nav, value)
    signal = discount_signal(raw, nav, member)
    assert not member.iloc[:CELL["liquidity_sessions"]].to_numpy().any()
    assert np.isclose(signal.iloc[-1]["A"], 0.01) and np.isclose(signal.iloc[-1]["B"], 0.0), signal.iloc[-1]
    assert not member.iloc[-1]["C"]               # 10x price: a unit mismatch, never a discount
    assert is_domestic_equity_etf("Open Ended Schemes ( Other ETFs )", "Nippon India ETF Nifty 50 BeES")
    for name in ("Nippon India ETF Gold BeES", "Mirae Asset NYSE FANG+ ETF", "Nippon India ETF Nifty 1D Rate Liquid BeES",
                 "Motilal Oswal Nasdaq 100 ETF", "Bharat Bond ETF - April 2030", "SBI Nifty 10 yr Benchmark G-Sec ETF"):
        assert not is_domestic_equity_etf("Open Ended Schemes ( Other ETFs )", name), name
    assert not is_domestic_equity_etf("Close Ended Schemes ( Income )", "Some FMP Series 12")
    print("etf_discount_study demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--nav-root", type=Path, default=NAV_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=CAPITAL)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    add_end_date_argument(parser)
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0
    c = declared_cell()
    print(f"{ALPHA_NAME}: {c}, INR {args.capital:,.0f}")
    print_prediction()
    if args.dry_run:
        return 0

    closes, frames = load_closes_pit(args.pit_root, end=args.end_date)
    closes = closes[[col for col in closes.columns if col.startswith("NSE_EQ_INF")]]
    value = pit_notional_panel(args.pit_root, end=args.end_date).reindex(index=closes.index, columns=closes.columns)
    raw, nav = etf_panels(closes, args.pit_root, args.nav_root)
    membership = eligibility(raw, nav, value)
    signal = discount_signal(raw, nav, membership)
    sessions = pd.DatetimeIndex([d for d in closes.index if int(membership.loc[d].sum()) >= c["min_units"]])
    print(f"\nETF units ever eligible {int(membership.any(axis=0).sum())}; sessions with >= {c['min_units']} "
          f"eligible {len(sessions)} ({sessions[0].date()} .. {sessions[-1].date()})")

    outcome = run_purged_walk_forward(
        closes, make_signal(signal, args.capital), capital=args.capital, n_splits=c["n_splits"],
        holding_bars=c["holding_bars"], embargo_bars=c["embargo_bars"],
        instrument_class=InstrumentClass.EQUITY_ETF_DELIVERY, slippage_bps=DEFAULT_SLIPPAGE_BPS,
        bars_per_year=TRADING_DAYS_PER_YEAR, warmup_bars=WARMUP_SESSIONS, per_instrument_trades=True,
        align_test_starts_to=sessions,
    )
    positions = discount_positions(signal, args.capital)
    diag = diagnostics(closes, membership, sessions, args.capital, positions=positions)
    coefficients = information_coefficients(
        closes, membership, MomentumParams(formation_months=12, skip_months=1, construction="quintile",
                                           leg="longonly", gross_notional=args.capital),
        sessions, forward_sessions=c["holding_bars"], signal=signal.loc[sessions])
    half_life, is_lower_bound = ic_half_life_sessions(coefficients)

    held = membership.columns[membership.loc[sessions[-1]].to_numpy()]
    document = build_evidence_document(
        alpha_name=ALPHA_NAME, outcome=outcome, frames={n: frames[n] for n in held if n in frames},
        capital=args.capital, interval_minutes=375.0, point_in_time_data=True,
        bars_per_year=TRADING_DAYS_PER_YEAR, observation_basis="rebalances",
        instruments_held=diag["instruments_held"], universe_benchmark=diag["universe_benchmark"],
        era_stability=diag["era_stability"],
        deflation_series=oos_selection_excess(outcome, args.capital, closes, membership),
        deflation_basis=EXCESS_BASIS,
        risk_daily_series=daily_selection_excess(outcome, args.capital, closes, membership),
    )
    if half_life is not None:
        document["signal_half_life_minutes"] = float(half_life * 375.0)
    document["study"] = {
        "study": STUDY, "strategy": STUDY, "cell": c, "leg": c["leg"],
        "construction": "top quintile by NAV(t-1)/close(t-1) - 1 among liquid domestic equity ETFs",
        "mft": "MFT-230", "approval": "Deepak Chauhan (Head of Trading), session chat 2026-10-05; log 148",
        "first_signal_date": str(sessions[0].date()), "eligible_sessions": len(sessions),
        "units_ever_eligible": int(membership.any(axis=0).sum()),
        "information_coefficients": {str(int(k)): {"ic": round(float(r["ic"]), 5), "t_stat": round(float(r["t_stat"]), 3),
                                                   "n_dates": int(r["n_dates"])} for k, r in coefficients.iterrows()},
        "ic_forward_sessions": c["holding_bars"],
        "half_life_sessions": half_life, "half_life_is_lower_bound": is_lower_bound,
        "universe_source": "AMFI NAV by ISIN (amfi_nav_backfill) joined to the raw NSE bhavcopy; pit_panel returns",
        "gross_notional": args.capital, "slippage_bps": DEFAULT_SLIPPAGE_BPS,
        "pit_panel_sha256": pit_panel_sha256(args.pit_root), "panel_end": args.end_date,
    }
    write_evidence_document(document, out_dir=args.out_dir)

    ub, er, ds = diag["universe_benchmark"], diag["era_stability"], document.get("deflation_series") or {}
    print(f"\nnet edge {document.get('net_edge_bps'):+.2f} bps")
    print(f"selection excess {ub['excess_annual_bps']/100:+.2f}%/yr, t = {ub['t_stat']}")
    print(f"OOS excess sharpe/obs {ds.get('sharpe_per_observation')} over n = {ds.get('n')}")
    print(f"era early t={er['early']['t_stat']} late t={er['late']['t_stat']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
