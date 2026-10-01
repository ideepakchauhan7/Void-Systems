"""A2h -- residual (idiosyncratic) momentum, long-only. MFT-166.

ONE PRE-DECLARED CELL inside the EXISTING A2 family ("A2 cross-sectional
momentum, monthly rebalance"). No new `study.study` label, so MFT-016 does not
apply. Approved by Deepak Chauhan (Head of Trading) in session chat, 2026-09-27.
It registers nothing: MFT-022 still blocks the factory behind an approved pack.

THE SIGNAL (Blitz, Huij & Martens 2011, one factor)
---------------------------------------------------
At each rebalance t, for every name in the point-in-time liquid-500 universe:

  * monthly returns are 21-session blocks, the unit `formation_returns` uses;
  * regress the name's monthly returns on the equal-weighted return of the
    universe members AT t (the set the book chooses from, known at t), with an
    intercept, over the REGRESSION_MONTHS blocks ending `skip` months ago;
  * score = sum of the residuals over the 12 formation blocks (the newest 12 of
    the regression window, the same 12-1 window A2d reads) divided by the
    standard deviation of those same residuals (BHM scale by the formation
    period's residual volatility).

The regression window ends at t - skip, not t: the whole signal is then blind to
the skipped month, the property A2g's lookahead check asserts.

THE REGRESSION WINDOW IS 36 MONTHS, DECLARED ONCE, BEFORE ANY DATA WAS READ
---------------------------------------------------------------------------
24 was considered and rejected; 36 is the paper's own window.

  * With an intercept, the residuals sum to zero over the regression window, so
    the formation residuals are exactly the negative of the rest of the
    window's. At 24 months the formation is half the window and the score would
    be half a contrast against the PRIOR year -- a long-term-reversal signal
    wearing momentum's name. At 36 the formation is a third of the window.
  * What 36 costs, checked against the walk-forward: the signal needs
    (1 + 36) x 21 = 777 sessions, so WARMUP = 782. The panel starts 2015-06 and
    `purged_walk_forward_splits` opens the first test window at half the sample
    (~2021-01 at a 2026-09-04 end, ~1,390 sessions in), so every test window is
    fully warmed and the OUT-OF-SAMPLE evidence (net edge, walk-forward, the
    deflation series) loses nothing. What is lost is in-sample: the signal
    starts ~2018-07 instead of a2mom's ~2016-07, so the full-sample diagnostics
    (universe benchmark, era halves, IC) run on ~97 monthly periods against
    a2mom's ~121, and the first split trains on ~2.4 years of positions.
  * Coverage: a name needs >= 80% of the 36 blocks (29) to be regressed, and
    >= 80% of the 12 formation blocks (10). That excludes names listed less than
    ~2.4 years -- a narrower book than A2d's, stated here rather than found.
  * |beta| > 3 is DISCARDED, not clipped (A2b: an unbounded beta is a failed
    measurement, and a clipped one still asserts a number).

THE PREDICTION, ON RECORD BEFORE ANY DATA IS READ
--------------------------------------------------
1. Selection excess over an equal-weighted hold of its own universe: +5 to
   +9 %/yr, central +7, t 2 to 3. Below a2mom's +10.0 because removing the
   universe component gives up the high-beta tilt that a raw winner list carries
   into a rising market; not near zero, because BHM's claim is that the
   idiosyncratic part is where momentum's return lives.
2. Era stability (gate 10, the two-sample rule of defect #14): ~65% pass. Every
   A2 long-only reading so far shows Welch |t| < 1 between halves, and BHM's
   central claim is lower time-variation. The risk is pooled t < 2.0 on a
   diagnostic series ~20% shorter than a2mom's.
3. Deflated P: per-observation Sharpe of the OOS selection excess 0.15 to 0.35,
   central 0.25, so P between 0.55 and 0.90. deflated_sharpe FAILS (>95%
   confident): at n ~70 and a benchmark ~0.16 a pass needs ~0.50 per
   observation, above anything A2 has produced (max 0.32).
4. Median name overlap with A2d's book 30 to 55%, below the 80% inertness line.
5. Verdict if it were eligible: MORE_RESEARCH, 9/10 most likely (failing only
   deflated_sharpe), 8/10 if gate 10 fails. It is data-quality-ineligible as
   emitted (the candidate-scoped PIT gate covers a2mom only), so it is scored
   but not ranked.

COST OF RUNNING IT, MEASURED BEFORE THE FACT (rule A2g)
-------------------------------------------------------
A2's pool holds 16 documents, per-observation Sharpes 0.005 .. 0.319 on the
OOS selection-excess basis. a2mom_12m1_quintile_longonly: 0.2989 over 70
observations, benchmark 0.1610, P = 0.8805 against 0.99722 required. Adding
this 17th trial at per-observation Sharpe x:

    x      benchmark   a2mom P
   -0.10    0.1976     0.8064
    0.00    0.1747     0.8555
    0.05    0.1666     0.8707
    0.10    0.1611     0.8804
    0.15    0.1585     0.8847
    0.20    0.1590     0.8839
    0.25    0.1625     0.8779
    0.30    0.1689     0.8664
    0.35    0.1779     0.8492
    0.40    0.1891     0.8259
    0.45    0.2020     0.7959
    0.50    0.2165     0.7592

Across the predicted 0.15..0.35 a2mom's P moves -0.03..+0.004. It falls
materially only if this cell lands near or below zero or above ~0.40 -- and at
0.40+ this cell would itself be the stronger candidate. a2mom does not pass
today; the approver chose to run the cell.

    .venv/bin/python -m data.research.residual_momentum_study --demo
    .venv/bin/python -m data.research.residual_momentum_study --dry-run
    .venv/bin/python -m data.research.residual_momentum_study --end-date 2026-09-04
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_SLIPPAGE_BPS,
    InstrumentClass,
    build_evidence_document,
    run_purged_walk_forward,
    write_evidence_document,
)
from data.research.liquid_universe import UniverseParams, select_universe  # noqa: E402
from data.research.momentum_signal import (  # noqa: E402
    IC_FORWARD_SESSIONS,
    MIN_NAMES,
    SESSIONS_PER_MONTH,
    MomentumParams,
    drop_dust,
    ic_half_life_sessions,
    information_coefficients,
    longonly_weights,
)
from data.research.momentum_study import (  # noqa: E402
    EMBARGO_BARS,
    EXCESS_BASIS,
    GRID,
    HOLDING_BARS,
    N_SPLITS,
    PIT_PANEL_ROOT,
    TRADING_DAYS_PER_YEAR,
    add_end_date_argument,
    load_closes_pit,
    daily_selection_excess,
    oos_selection_excess,
    pit_notional_panel,
    pit_panel_sha256,
    rebalance_dates,
)
# Reused, not reimplemented: the benchmark/era diagnostics and A2d's book for
# the overlap check are the same code A2g was judged with.
from data.research.momentum_riskadjusted_study import (  # noqa: E402
    MAX_INFORMATIVE_OVERLAP,
    diagnostics,
    name_overlap,
    raw_positions,
)

ALPHA_NAME = "a2res_12m1_quintile_longonly"
STUDY = "A2 cross-sectional momentum, monthly rebalance"
CAPITAL = 5_000_000.0
PARENT_TARGET = 500

CELL = (12, 1, "quintile", "longonly")
REGRESSION_MONTHS = 36
MIN_COVERAGE = 0.80
MAX_ABS_BETA = 3.0
# MFT-202: a test window opens on a rebalance date (`align_test_starts_to`), and
# that first day's P&L is the PREVIOUS rebalance's book, so the warmup must reach a
# full formation + skip before that earlier rebalance. Formation + 5 sessions left
# fold starts flat until the next month-end while the benchmark was charged.
WARMUP_SESSIONS = (CELL[1] + REGRESSION_MONTHS + 1) * SESSIONS_PER_MONTH + 5


def declared_cell() -> tuple[int, int, str, str]:
    """Raise unless CELL is a configuration A2 declared and the window is the
    one on record. The transform is new; the coordinates must not be."""
    formation, skip, construction, leg = CELL
    if ((formation, skip), construction, leg) not in GRID:
        raise ValueError(f"{CELL} is not a cell A2 declared; GRID holds {GRID}")
    if REGRESSION_MONTHS != 36 or MIN_COVERAGE != 0.80 or MAX_ABS_BETA != 3.0:
        raise ValueError("regression window, coverage and beta bound are declared at "
                         "36 / 0.80 / 3.0; another value is a second trial")
    return CELL


def residual_scores(closes: pd.DataFrame, members: pd.Index, date: pd.Timestamp,
                    formation: int, skip: int, window: int = REGRESSION_MONTHS) -> pd.Series:
    """BHM score for `members` at `date`; NaN where the regression is not
    measurable (coverage, |beta|, degenerate variance)."""
    pos = closes.index.get_loc(date)
    if pos - (skip + window) * SESSIONS_PER_MONTH < 0 or len(members) == 0:
        return pd.Series(np.nan, index=members)
    # Block k (0 = newest) spans [pos-(skip+k+1)*21, pos-(skip+k)*21].
    edges = pos - (skip + np.arange(window + 1)) * SESSIONS_PER_MONTH
    px = closes[members].to_numpy(dtype=float)[edges]
    px = np.where(px > 0.0, px, np.nan)
    y = px[:-1] / px[1:] - 1.0                                     # (window, N)

    counts = np.isfinite(y).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        m = np.where(counts >= MIN_NAMES, np.nansum(y, axis=1) / counts, np.nan)
    ok = np.isfinite(y) & np.isfinite(m)[:, None]
    x = np.broadcast_to(m[:, None], y.shape)
    w = ok.astype(float)
    xv, yv = np.where(ok, x, 0.0), np.where(ok, y, 0.0)
    n = w.sum(axis=0)
    sx, sy = xv.sum(axis=0), yv.sum(axis=0)
    sxx, sxy = (xv * xv).sum(axis=0), (xv * yv).sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        denom = n * sxx - sx * sx
        beta = (n * sxy - sx * sy) / denom
        alpha = (sy - beta * sx) / n
        resid = np.where(ok, y - alpha - beta * x, np.nan)[:formation]
        n_form = np.isfinite(resid).sum(axis=0)
        total = np.nansum(resid, axis=0)
        sd = np.sqrt(np.nansum((resid - total / n_form) ** 2, axis=0) / (n_form - 1))
        score = total / sd
    valid = ((n >= math.ceil(MIN_COVERAGE * window)) & (n_form >= math.ceil(MIN_COVERAGE * formation))
             & (denom > 0.0) & (np.abs(beta) <= MAX_ABS_BETA) & (sd > 0.0))
    return pd.Series(np.where(valid, score, np.nan), index=members)


def residual_signal(closes: pd.DataFrame, membership: pd.DataFrame,
                    rebalances: pd.DatetimeIndex) -> pd.DataFrame:
    """Score per rebalance date (rows) and name (columns), members only."""
    formation, skip, _construction, _leg = declared_cell()
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    rows = {}
    for date in rebalances:
        if date not in closes.index:
            continue
        members = closes.columns[(eligible.loc[date] & closes.loc[date].notna()).to_numpy()]
        rows[date] = residual_scores(closes, members, date, formation, skip)
    return pd.DataFrame(rows).T.reindex(columns=closes.columns) if rows else \
        pd.DataFrame(columns=closes.columns, dtype=float)


def residual_positions(closes: pd.DataFrame, membership: pd.DataFrame,
                       rebalances: pd.DatetimeIndex, gross_notional: float) -> pd.DataFrame:
    """Target notional per name, held flat between rebalances (A2g's convention)."""
    _f, _s, construction, _leg = declared_cell()
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    if closes.empty:
        return positions
    signal = residual_signal(closes, membership, rebalances)
    for date in signal.index:
        weights = drop_dust(longonly_weights(signal.loc[date], construction, min_names=MIN_NAMES), 1e-4)
        if weights.abs().sum() > 0.0:
            positions.loc[date] = weights.reindex(closes.columns).fillna(0.0) * gross_notional
    held = positions.loc[positions.index.isin(rebalances)]
    return held.reindex(closes.index).ffill().fillna(0.0)


def make_signal(membership: pd.DataFrame, rebalances: pd.DatetimeIndex, gross: float):
    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        window = rebalances[(rebalances >= frame.index[0]) & (rebalances <= frame.index[-1])]
        return residual_positions(frame, membership, window, gross)
    return signal_fn


def print_prediction() -> None:
    print("PREDICTION ON RECORD (written before any data was read):")
    print("  1. selection excess +5 to +9 %/yr (central +7), t 2 to 3 -- below a2mom's +10.0")
    print("  2. era stability (gate 10, defect #14 rule) ~65% pass")
    print("  3. OOS selection-excess Sharpe/obs 0.15..0.35 (central 0.25), deflated P 0.55..0.90;")
    print("     deflated_sharpe FAILS (>95% confident): a pass needs ~0.50/obs")
    print(f"  4. median name overlap with A2d's book 30..55%, below {MAX_INFORMATIVE_OVERLAP:.0%}")
    print("  5. 9/10 MORE_RESEARCH most likely if eligible; 8/10 if gate 10 fails")


def synthetic_panel(seed: int = 0, n_fillers: int = 200) -> pd.DataFrame:
    """Daily closes whose 21-session block returns are EXACTLY linear in a common
    factor: fillers at beta 1, LOWB/HIGHB sharing one idiosyncratic path at betas
    0.5 and 2.0, mirror names carrying the opposite path so the EW universe
    return is linear in the factor alone, and WILD at beta 4 (must be discarded).
    Used by `demo` and the unit test."""
    rng = np.random.default_rng(seed)
    blocks = REGRESSION_MONTHS + 1
    rf, u = rng.normal(0.04, 0.05, blocks), rng.normal(0.0, 0.04, blocks)
    returns = {f"F{i}": rf for i in range(n_fillers)}
    returns.update(LOWB=0.5 * rf + u, HIGHB=2.0 * rf + u, LOWM=0.5 * rf - u, HIGHM=2.0 * rf - u,
                   WILD=4.0 * rf)
    prices = {k: np.repeat(100.0 * np.cumprod(np.r_[1.0, 1.0 + r]), SESSIONS_PER_MONTH)
              for k, r in returns.items()}
    dates = pd.bdate_range("2015-01-01", periods=(blocks + 1) * SESSIONS_PER_MONTH)
    return pd.DataFrame(prices, index=dates)


def demo() -> None:
    """Self-check. No lake, no network."""
    closes = synthetic_panel()
    s = residual_scores(closes, closes.columns, closes.index[-1], 12, 1)
    raw = closes.shift(21).iloc[-1] / closes.shift(273).iloc[-1] - 1
    assert abs(raw["HIGHB"] - raw["LOWB"]) > 0.2, "fixture has no beta spread to remove"
    assert np.isfinite(s["LOWB"]) and np.isclose(s["HIGHB"], s["LOWB"]), (s["HIGHB"], s["LOWB"])
    tampered = closes.copy()
    tampered.iloc[-SESSIONS_PER_MONTH:] *= 3.0
    assert np.allclose(s, residual_scores(tampered, closes.columns, closes.index[-1], 12, 1), equal_nan=True)
    print("residual_momentum_study demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=CAPITAL)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    add_end_date_argument(parser)
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0

    formation, skip, construction, leg = declared_cell()
    print(f"{ALPHA_NAME}: {formation}-{skip}m residual momentum ({REGRESSION_MONTHS}m one-factor "
          f"regression on the EW universe), {construction}, {leg}, INR {args.capital:,.0f}")
    print_prediction()
    if args.dry_run:
        return 0

    notional = pit_notional_panel(args.pit_root, end=args.end_date)
    closes, frames = load_closes_pit(args.pit_root, end=args.end_date)
    membership = select_universe(notional, UniverseParams(target_size=PARENT_TARGET))
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                   if bool(membership.loc[d].any())])
    print(f"\nuniverse: {int(membership.any(axis=0).sum())} names ever a member, "
          f"{len(rebalances)} rebalances, panel {closes.index[0].date()} .. {closes.index[-1].date()}")

    outcome = run_purged_walk_forward(
        closes, make_signal(membership, rebalances, args.capital),
        capital=args.capital, n_splits=N_SPLITS, holding_bars=HOLDING_BARS,
        embargo_bars=EMBARGO_BARS, instrument_class=InstrumentClass.EQUITY_DELIVERY,
        slippage_bps=DEFAULT_SLIPPAGE_BPS, bars_per_year=TRADING_DAYS_PER_YEAR,
        warmup_bars=WARMUP_SESSIONS, per_instrument_trades=True,
        align_test_starts_to=rebalances,
    )

    current = membership.loc[rebalances[-1]] if len(rebalances) else membership.iloc[-1]
    member_frames = {name: frames[name] for name in membership.columns[current.to_numpy()]
                     if name in frames}
    positions = residual_positions(closes, membership, rebalances, args.capital)
    diag = diagnostics(closes, membership, rebalances, args.capital, positions=positions)
    overlap = name_overlap(positions, raw_positions(closes, membership, rebalances, args.capital),
                           rebalances)
    signal = residual_signal(closes, membership, rebalances)
    first_signal = signal.dropna(how="all").index.min()
    coefficients = information_coefficients(
        closes, membership,
        MomentumParams(formation_months=formation, skip_months=skip,
                       construction=construction, leg=leg, gross_notional=args.capital),
        rebalances, signal=signal,
    )
    half_life_sessions, is_lower_bound = ic_half_life_sessions(coefficients)

    document = build_evidence_document(
        alpha_name=ALPHA_NAME, outcome=outcome, frames=member_frames, capital=args.capital,
        interval_minutes=375.0, point_in_time_data=True, bars_per_year=TRADING_DAYS_PER_YEAR,
        observation_basis="rebalances", instruments_held=diag["instruments_held"],
        universe_benchmark=diag["universe_benchmark"], era_stability=diag["era_stability"],
        deflation_series=oos_selection_excess(outcome, args.capital, closes, membership),
        deflation_basis=EXCESS_BASIS,
        risk_daily_series=daily_selection_excess(outcome, args.capital, closes, membership),
    )
    if half_life_sessions is not None:
        document["signal_half_life_minutes"] = float(half_life_sessions * 375.0)

    document["study"] = {
        "study": STUDY,
        "construction": f"{construction}, residual momentum: sum of 12-1 residuals / residual sd "
                        f"(Blitz, Huij & Martens 2011), one factor = EW return of the universe at t",
        "formation_months": formation,
        "skip_months": skip,
        "leg": leg,
        "regression_months": REGRESSION_MONTHS,
        "min_coverage": MIN_COVERAGE,
        "max_abs_beta": MAX_ABS_BETA,
        "warmup_sessions": WARMUP_SESSIONS,
        "first_signal_date": str(first_signal.date()) if pd.notna(first_signal) else None,
        "mft": "MFT-166",
        "approval": "Deepak Chauhan (Head of Trading), session chat 2026-09-27",
        "name_overlap_with_raw_signal": round(overlap, 3) if overlap is not None else None,
        "information_coefficients": {
            str(int(lag)): {"ic": round(float(row["ic"]), 5), "t_stat": round(float(row["t_stat"]), 3),
                            "n_dates": int(row["n_dates"])}
            for lag, row in coefficients.iterrows()
        },
        "ic_forward_sessions": IC_FORWARD_SESSIONS,
        "half_life_sessions": half_life_sessions,
        "half_life_is_lower_bound": is_lower_bound,
        "half_life_basis": "decay of the residual-momentum signal-to-forward-return rank correlation",
        "universe_source": "data.research.liquid_universe on pit_notional_panel (point-in-time)",
        "universe_members_ever": int(membership.any(axis=0).sum()),
        "gross_notional": args.capital,
        "pit_panel_sha256": pit_panel_sha256(args.pit_root),
        "panel_end": args.end_date,
    }
    write_evidence_document(document, out_dir=args.out_dir)

    ub, er = diag["universe_benchmark"], diag["era_stability"]
    e, l = er["early"], er["late"]
    ds = document.get("deflation_series") or {}
    print(f"\nfirst signal {document['study']['first_signal_date']}")
    print(f"net edge {document.get('net_edge_bps'):+.2f} bps, "
          f"{document.get('round_trips')} trips, {document.get('rebalances')} rebalances")
    print(f"sharpe {document.get('sharpe_ratio'):.3f}; OOS excess sharpe/obs "
          f"{ds.get('sharpe_per_observation')} over n = {ds.get('n')}")
    print(f"selection excess {ub['excess_annual_bps']/100:+.2f}%/yr, t = {ub['t_stat']}")
    print(f"era: early {e['mean_bps']} bps/mo t={e['t_stat']} n={e['n_periods']}  "
          f"late {l['mean_bps']} bps/mo t={l['t_stat']} n={l['n_periods']}")
    print(f"half-life {half_life_sessions} sessions (lower bound: {is_lower_bound})")
    if overlap is not None:
        verdict = "informative" if overlap < MAX_INFORMATIVE_OVERLAP else "INERT -- near-duplicate of A2d"
        print(f"name overlap with A2d's book: {overlap:.1%} -- {verdict}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
