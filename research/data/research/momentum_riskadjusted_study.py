"""A2g -- risk-adjusted (volatility-scaled) cross-sectional momentum, long-only.

ONE PRE-DECLARED CELL inside the EXISTING A2 family. No new `study.study` label
is created, so MFT-016 does not apply: this is "a further cell within an
already-approved family", which that rule exempts explicitly.

WHY THIS CONSTRUCTION AND NOT A SEVENTH RE-BLEND
------------------------------------------------
Three independent readings now agree on the same two facts about A2:

  * the selection excess over an equal-weighted hold of its own universe is
    real, at +8.5 to +10.1 %/yr (A2d +10.06 t=3.24, A2e +8.64 t=2.55 on 1,480
    disjoint names, A2f +8.49 t=3.35);
  * its ERA STABILITY does not survive anywhere except the single cell that was
    selected for having cleared it (A2d passed gate 9; A2e's confirmation
    failed it; A2f's six-cell ensemble failed it).

A2f answered "can the instability be diversified away" -- no, it is a common
factor across all six declared constructions. So a seventh blend of the same
six adds nothing, and this file is deliberately NOT that.

The untested mechanism is the one thing the six declared cells share: they all
rank on RAW formation return, which is systematically larger for high-volatility
names. A raw 12-1 winner list is therefore tilted toward high-vol names, and a
high-vol tilt is exactly the kind of exposure whose relative performance flips
with regime. Dividing the formation return by the name's own trailing volatility
removes that tilt while keeping the momentum ordering.

Note this is NOT A2's `zscore` construction. That standardises the formation
return ACROSS the cross-section (one scalar per date). This standardises it
WITHIN each name by that name's own risk (one scalar per name per date). They
are different transforms and only the second changes which names are selected
on risk grounds.

THE PREDICTION, ON RECORD BEFORE ANY DATA IS READ
--------------------------------------------------
1. The selection excess lands in the SAME +8.5 to +10 %/yr band. Three
   measurements agree the effect is there; nothing here should move its size
   much, and a result far outside that band is evidence of a bug, not a
   discovery.

2. Era stability is the open question and I put it near 40% -- better than the
   ensemble (which I predicted would fail, and it did) but NOT a favourite.
   The reasoning is conditional and falsifiable: IF the era instability is
   driven by the high-vol tilt, removing the tilt improves it. IF the
   instability is a property of momentum selection itself, this changes nothing
   and gate 9 fails a fourth time.

3. SECONDARY, AND IT GUARDS AGAINST AN UNINFORMATIVE TEST: the book must hold
   visibly DIFFERENT names from A2d's. `MAX_INFORMATIVE_OVERLAP` = 0.80 -- if
   the median overlap with the raw-signal book exceeds that, the transform is
   not doing anything and the run says so rather than reporting a near-duplicate
   of A2d as if it were independent evidence.

WHAT A PASS WOULD AND WOULD NOT BUY
------------------------------------
A pass does NOT promote anything. It would need a disjoint-universe confirmation
(A2d read 10/10 and its own confirmation then failed gate 9 -- see A2e), and
MFT-022 blocks registration behind an evidence pack approved by Head of Trading
regardless. `PAPER_TRADE` is the ranker's output, never a decision.

COST OF RUNNING IT, MEASURED BEFORE THE FACT
---------------------------------------------
This adds a 15th trial to A2's pool, raising the deflated-Sharpe benchmark for
every A2 cell. Checked in advance rather than discovered afterwards: the
incumbent `a2mom_12m1_quintile_longonly` passes at P=0.99974 against 0.99687
required, and survives a 15th trial whose Sharpe lands in roughly [0.0, 1.9].
It is DEMOTED by a 15th trial below ~0.0 or above ~2.0, because the benchmark
rises with the VARIANCE of the pool's Sharpes and not merely with their count.
A2's existing fourteen span 0.026..1.430.

    python3 -m data.research.momentum_riskadjusted_study --demo
    python3 -m data.research.momentum_riskadjusted_study --dry-run
    python3 -m data.research.momentum_riskadjusted_study --out-dir <dir>
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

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
from data.research.benchmarks import (  # noqa: E402
    equal_weight_universe_returns,
    held_period_returns,
    selection_excess,
)
from data.research.liquid_universe import UniverseParams, select_universe  # noqa: E402
from data.research.momentum_signal import (  # noqa: E402
    IC_FORWARD_SESSIONS,
    MIN_NAMES,
    SESSIONS_PER_MONTH,
    MomentumParams,
    drop_dust,
    formation_returns,
    ic_half_life_sessions,
    information_coefficients,
    longonly_weights,
)
from data.research.momentum_study import (  # noqa: E402
    EMBARGO_BARS,
    GRID,
    HOLDING_BARS,
    N_SPLITS,
    PIT_PANEL_ROOT,
    TRADING_DAYS_PER_YEAR,
    WARMUP_SESSIONS,
    EXCESS_BASIS,
    add_end_date_argument,
    pit_panel_sha256,
    load_closes_pit,
    daily_selection_excess,
    oos_selection_excess,
    pit_notional_panel,
    rebalance_dates,
)
# The disjoint-universe machinery is REUSED, not reimplemented: A2e's overlap
# check is a hard failure in code and duplicating it would let the two drift.
from data.research.momentum_confirmation_study import (  # noqa: E402
    DISJOINT_TARGET,
    assert_disjoint,
    disjoint_membership,
)

ALPHA_NAME = "a2rav_12m1_quintile_longonly"

CAPITAL = 5_000_000.0
PARENT_TARGET = 500

# The declared cell: identical to A2d's surviving cell in every respect except
# the signal transform. Pinned against GRID so a typo cannot quietly test a
# configuration A2 never ran.
CELL = (12, 1, "quintile", "longonly")

# A name whose daily volatility is below this is not a low-risk stock, it is a
# name that barely traded -- a stale or repeated print. Dividing by it produces
# an exploding signal and would put the least tradable names at the top of the
# book, which is the A1 `cash50_intraday_revert` failure (a microcap artifact
# read as a discovery) arriving through a denominator. 0.5% daily is ~8%
# annualised; the liquid-500 universe's real floor is far above it, so this
# rejects broken data rather than screening on risk.
MIN_DAILY_VOL = 0.005

# If the risk-adjusted book holds substantially the same names as the raw-signal
# book, the transform is inert and this cell is a near-duplicate of A2d rather
# than independent evidence about it.
MAX_INFORMATIVE_OVERLAP = 0.80


def declared_cell() -> tuple[int, int, str, str]:
    """Raise unless CELL is a configuration A2 actually declared.

    A4b's lesson, applied here: a configuration invented for this run would be a
    15th trial wearing a 1st's label. The transform is new; the (formation,
    skip, construction, leg) coordinates must not be.
    """
    formation, skip, construction, leg = CELL
    if ((formation, skip), construction, leg) not in GRID:
        raise ValueError(f"{CELL} is not a cell A2 declared; GRID holds {GRID}")
    return CELL


def trailing_volatility(
    closes: pd.DataFrame,
    formation_months: int,
    skip_months: int,
) -> pd.DataFrame:
    """Daily-return standard deviation over the formation window, ending
    `skip_months` ago.

    Deliberately the SAME window and the SAME skip as `formation_returns`, so
    the numerator and denominator of the signal are read from identical data.
    Using a different window would make the ratio a two-horizon signal and the
    comparison against A2d would no longer isolate the transform.

    `min_periods` at half the window lets a name that listed mid-window carry a
    volatility estimate rather than being dropped -- the universe membership
    mask already decides tradability, and dropping here would silently narrow
    the book relative to A2d's and confound the comparison.
    """
    skip = skip_months * SESSIONS_PER_MONTH
    window = formation_months * SESSIONS_PER_MONTH
    daily = closes.pct_change(fill_method=None)
    return daily.shift(skip).rolling(window, min_periods=window // 2).std(ddof=1)


def risk_adjusted_signal(
    closes: pd.DataFrame,
    formation_months: int,
    skip_months: int,
    min_daily_vol: float = MIN_DAILY_VOL,
) -> pd.DataFrame:
    """Formation return divided by the name's own trailing volatility.

    Names below `min_daily_vol` are masked to NaN rather than floored. A floor
    keeps asserting a signal for a name whose risk is unmeasurable; NaN says the
    measurement failed, which is what the |beta|>3 discard-not-clip rule
    established in A2b for exactly this situation.
    """
    raw = formation_returns(closes, formation_months, skip_months)
    vol = trailing_volatility(closes, formation_months, skip_months)
    return raw / vol.where(vol >= min_daily_vol)


def risk_adjusted_positions(
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    gross_notional: float,
) -> pd.DataFrame:
    """Target notional per name, held flat between rebalances -- the same
    convention `momentum_signal.momentum_positions` uses, so this document's
    turnover and cost are read exactly as every other A2 cell's are."""
    formation, skip, construction, _leg = declared_cell()
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    if closes.empty:
        return positions

    signal = risk_adjusted_signal(closes, formation, skip)
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    tradable = closes.notna()

    for date in rebalances:
        if date not in signal.index:
            continue
        candidates = signal.loc[date].where(eligible.loc[date] & tradable.loc[date])
        weights = longonly_weights(candidates, construction, min_names=MIN_NAMES)
        weights = drop_dust(weights, 1e-4)
        if weights.abs().sum() > 0.0:
            positions.loc[date] = weights.reindex(closes.columns).fillna(0.0) * gross_notional

    held = positions.loc[positions.index.isin(rebalances)]
    return held.reindex(closes.index).ffill().fillna(0.0)


def raw_positions(
    closes: pd.DataFrame,
    membership: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
    gross_notional: float,
) -> pd.DataFrame:
    """A2d's book, rebuilt here ONLY to measure name overlap against it."""
    formation, skip, construction, _leg = declared_cell()
    positions = pd.DataFrame(0.0, index=closes.index, columns=closes.columns)
    signal = formation_returns(closes, formation, skip)
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    tradable = closes.notna()
    for date in rebalances:
        if date not in signal.index:
            continue
        candidates = signal.loc[date].where(eligible.loc[date] & tradable.loc[date])
        weights = drop_dust(longonly_weights(candidates, construction, min_names=MIN_NAMES), 1e-4)
        if weights.abs().sum() > 0.0:
            positions.loc[date] = weights.reindex(closes.columns).fillna(0.0) * gross_notional
    held = positions.loc[positions.index.isin(rebalances)]
    return held.reindex(closes.index).ffill().fillna(0.0)


def name_overlap(
    risk_book: pd.DataFrame,
    raw_book: pd.DataFrame,
    rebalances: pd.DatetimeIndex,
) -> float | None:
    """Median Jaccard overlap of the two books' holdings on rebalance dates.

    Reported so an inert transform cannot be mistaken for independent evidence.
    """
    shares = []
    for date in rebalances:
        if date not in risk_book.index or date not in raw_book.index:
            continue
        a = set(risk_book.loc[date][risk_book.loc[date] != 0.0].index)
        b = set(raw_book.loc[date][raw_book.loc[date] != 0.0].index)
        if not a or not b:
            continue
        shares.append(len(a & b) / len(a | b))
    return float(np.median(shares)) if shares else None


def make_signal(membership: pd.DataFrame, rebalances: pd.DatetimeIndex, gross: float):
    def signal_fn(frame: pd.DataFrame, train_frame: pd.DataFrame | None = None) -> pd.DataFrame:
        window = rebalances[(rebalances >= frame.index[0]) & (rebalances <= frame.index[-1])]
        return risk_adjusted_positions(frame, membership, window, gross)
    return signal_fn


def diagnostics(
    closes: pd.DataFrame, membership: pd.DataFrame, rebalances: pd.DatetimeIndex, gross: float,
    positions: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """`instruments_held`, `universe_benchmark`, `era_stability` -- the same
    three fields `momentum_study.book_diagnostics` computes for a declared cell,
    built from precomputed positions rather than a `MomentumParams`.
    `positions` lets another transformed-signal cell (A2h) reuse this unchanged."""
    if positions is None:
        positions = risk_adjusted_positions(closes, membership, rebalances, gross)
    dates = [d for d in rebalances if d in positions.index and d in closes.index]
    weights = {d: positions.loc[d][positions.loc[d] != 0.0] for d in dates}
    weights = {d: w for d, w in weights.items() if not w.empty}
    dates = [d for d in dates if d in weights]

    held = [len(w) for w in weights.values()]
    book = held_period_returns(closes, weights, dates)
    universe = equal_weight_universe_returns(closes, membership, dates)
    years = ((dates[-1] - dates[0]).days / 365.25) if len(dates) > 1 else 0.0

    excess = selection_excess(book, universe, years=years)
    series = (book - universe).dropna()

    def era(chunk: pd.Series) -> dict[str, Any]:
        if len(chunk) < 2 or not np.isfinite(chunk.std(ddof=1)) or chunk.std(ddof=1) <= 0.0:
            return {"t_stat": None, "mean_bps": None, "n_periods": len(chunk)}
        t = float(chunk.mean() / (chunk.std(ddof=1) / np.sqrt(len(chunk))))
        return {"t_stat": round(t, 3), "mean_bps": round(float(chunk.mean()) * 1e4, 1),
                "n_periods": len(chunk)}

    half = len(series) // 2
    return {
        "instruments_held": int(np.median(held)) if held else None,
        "universe_benchmark": {
            "applicable": True,
            "benchmark": "equal-weighted hold of the book's own point-in-time universe, "
                         "rebalanced on the strategy's own dates",
            "book_annual_bps": round(excess.book_annual * 1e4, 1),
            "benchmark_annual_bps": round(excess.benchmark_annual * 1e4, 1),
            "excess_annual_bps": round(excess.excess_annual * 1e4, 1),
            "t_stat": round(excess.t_stat, 3),
            "n_periods": excess.n_periods,
        },
        "era_stability": {
            "applicable": True,
            "statistic": "monthly selection excess over the equal-weighted universe",
            "early": era(series.iloc[:half]),
            "late": era(series.iloc[half:]),
            "boundary": str(series.index[half].date()) if half < len(series) else None,
        },
    }


def demo() -> None:
    """Self-check. No lake, no network."""
    global CELL

    assert declared_cell() == CELL
    saved = CELL
    try:
        CELL = (9, 1, "quintile", "longonly")
        try:
            declared_cell()
            raise AssertionError("undeclared cell was accepted")
        except ValueError:
            pass
    finally:
        CELL = saved

    # The transform must REORDER names, not merely rescale them. Two names with
    # similar formation returns and very different risk must rank differently.
    dates = pd.date_range("2020-01-01", periods=300, freq="B")
    rng = np.random.default_rng(0)
    calm = 100.0 * np.exp(np.cumsum(rng.normal(0.0006, 0.005, len(dates))))
    wild = 100.0 * np.exp(np.cumsum(rng.normal(0.0006, 0.040, len(dates))))
    closes = pd.DataFrame({"CALM": calm, "WILD": wild}, index=dates)

    vol = trailing_volatility(closes, 3, 1).iloc[-1]
    assert vol["WILD"] > vol["CALM"], "volatility estimate does not separate the two"

    raw = formation_returns(closes, 3, 1).iloc[-1]
    adj = risk_adjusted_signal(closes, 3, 1).iloc[-1]
    # The volatile name's advantage over the calm one must SHRINK. Compared on
    # magnitude, because the two raw returns need not share a sign -- on this
    # seed CALM's is negative, and a signed ratio would silently invert the test.
    assert abs(adj["WILD"] / adj["CALM"]) < abs(raw["WILD"] / raw["CALM"]), \
        "risk adjustment did not penalise the volatile name"
    # ... and it must shrink by exactly the volatility ratio, which is the whole
    # mechanism this cell claims. Anything else means the transform is not what
    # the docstring says it is.
    assert np.isclose(abs(adj["WILD"] / adj["CALM"]),
                      abs(raw["WILD"] / raw["CALM"]) * (vol["CALM"] / vol["WILD"])), \
        "signal ratio is not the raw ratio scaled by the inverse volatility ratio"

    # A stale name (repeated print -> ~zero vol) must be MASKED, never floored
    # into an enormous signal that would put it at the top of the book.
    stale = closes.copy()
    stale["DEAD"] = 50.0
    dead = risk_adjusted_signal(stale, 3, 1).iloc[-1]["DEAD"]
    assert not np.isfinite(dead), "a zero-volatility name produced a finite signal"

    # The signal must not read the future: at date t it may use nothing after
    # t - skip. Changing the last `skip` sessions must leave the signal alone.
    skip = 1 * SESSIONS_PER_MONTH
    tampered = closes.copy()
    tampered.iloc[-skip:] *= 3.0
    before = risk_adjusted_signal(closes, 3, 1).iloc[-1]
    after = risk_adjusted_signal(tampered, 3, 1).iloc[-1]
    assert np.allclose(before.to_numpy(), after.to_numpy(), equal_nan=True), \
        "signal moved when only post-skip prices changed -- lookahead"

    # Overlap is a real Jaccard: identical books read 1.0, disjoint ones 0.0.
    idx = pd.DatetimeIndex([dates[-1]])
    book = pd.DataFrame({"A": [1.0], "B": [0.0]}, index=idx)
    other = pd.DataFrame({"A": [0.0], "B": [1.0]}, index=idx)
    assert name_overlap(book, book, idx) == 1.0
    assert name_overlap(book, other, idx) == 0.0

    print("momentum_riskadjusted_study demo: ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=CAPITAL)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    add_end_date_argument(parser)
    parser.add_argument(
        "--confirm", action="store_true",
        help="run the SAME declared cell on names never in the top "
             f"{PARENT_TARGET}, as A2e did for the raw signal",
    )
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0

    formation, skip, construction, leg = declared_cell()
    name = f"a2conf_{ALPHA_NAME}" if args.confirm else ALPHA_NAME
    print(f"{name}: {formation}-{skip}m formation / trailing volatility, "
          f"{construction}, {leg}, INR {args.capital:,.0f}")
    print("PREDICTION ON RECORD (written before any data was read):")
    if args.confirm:
        print("  1. the excess REPLICATES, in the +7 to +10 %/yr band. A2e replicated the raw")
        print("     signal's excess (+8.64 %/yr, t=2.55) on these same names, and three")
        print("     measurements agree the effect is not confined to the liquid band.")
        print("  2. era stability ~45%, and this is the whole test. A2e FAILED it (early")
        print("     t=1.63). If the high-vol tilt is what destabilises momentum, removing it")
        print("     should hold here too. Cutting the other way: these 1,480 names are")
        print("     illiquid, so their volatility estimates -- the denominator of this very")
        print("     signal -- are noisier, which should weaken the transform exactly where")
        print("     it is being asked to work hardest. I do not know which dominates.")
        print("  3. a FAILURE here demotes the parent via gate defect #13, as A2e demoted A2d.")
    else:
        print("  1. selection excess lands in the SAME +8.5 to +10 %/yr band as A2d/A2e/A2f")
        print("  2. era stability ~40% -- IF the instability is the high-vol tilt, removing")
        print("     it helps; IF it is momentum selection itself, gate 9 fails a fourth time")
        print(f"  3. book overlap with A2d must be below {MAX_INFORMATIVE_OVERLAP:.0%}, or the")
        print("     transform is inert and this cell is not independent evidence")
    if args.dry_run:
        return 0

    notional = pit_notional_panel(args.pit_root, end=args.end_date)
    closes, frames = load_closes_pit(args.pit_root, end=args.end_date)
    if args.confirm:
        membership, parent = disjoint_membership(notional)
        membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
        parent = parent.reindex(index=closes.index, columns=closes.columns).fillna(False)
        n_names = assert_disjoint(membership, parent)   # hard failure on any overlap
    else:
        membership = select_universe(notional, UniverseParams(target_size=PARENT_TARGET))
        membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
        n_names = int(membership.any(axis=0).sum())
    rebalances = pd.DatetimeIndex([d for d in rebalance_dates(membership.index)
                                   if bool(membership.loc[d].any())])
    scope = (f"never in the top {PARENT_TARGET} (target {DISJOINT_TARGET})" if args.confirm
             else "ever a member")
    print(f"\nuniverse: {n_names} names {scope}, {len(rebalances)} rebalances")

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
    diag = diagnostics(closes, membership, rebalances, args.capital)

    overlap = name_overlap(
        risk_adjusted_positions(closes, membership, rebalances, args.capital),
        raw_positions(closes, membership, rebalances, args.capital),
        rebalances,
    )

    # The IC of the TRANSFORMED signal, on the same machinery every other A2
    # cell's half-life is measured with. Measured to see what it says -- a flat
    # or insignificant curve must report no half-life at all (MIN_IC_T), which
    # is the honest failure and not something to route around.
    coefficients = information_coefficients(
        closes, membership,
        MomentumParams(formation_months=formation, skip_months=skip,
                       construction=construction, leg=leg, gross_notional=args.capital),
        rebalances,
        signal=risk_adjusted_signal(closes, formation, skip),
    )
    half_life_sessions, is_lower_bound = ic_half_life_sessions(coefficients)

    document = build_evidence_document(
        alpha_name=name, outcome=outcome, frames=member_frames, capital=args.capital,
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
        "study": "A2 cross-sectional momentum, monthly rebalance",
        "construction": f"{construction}, formation return / trailing volatility",
        "formation_months": formation,
        "skip_months": skip,
        "leg": leg,
        "min_daily_vol": MIN_DAILY_VOL,
        "name_overlap_with_raw_signal": round(overlap, 3) if overlap is not None else None,
        "information_coefficients": {
            str(int(lag)): {
                "ic": round(float(row["ic"]), 5),
                "t_stat": round(float(row["t_stat"]), 3),
                "n_dates": int(row["n_dates"]),
            }
            for lag, row in coefficients.iterrows()
        },
        "ic_forward_sessions": IC_FORWARD_SESSIONS,
        "half_life_sessions": half_life_sessions,
        "half_life_is_lower_bound": is_lower_bound,
        "half_life_basis": "decay of the risk-adjusted signal-to-forward-return rank correlation",
        "universe_source": "data.research.liquid_universe on pit_notional_panel (point-in-time)",
        "universe_members_ever": int(membership.any(axis=0).sum()),
        "gross_notional": args.capital,
    }
    if args.confirm:
        # Lineage, per gate defect #11: this is scored against A2's OWN trial
        # pool rather than inheriting a one-trial family's zero benchmark. And
        # per gate defect #13, a gate failed here that the parent passes will
        # demote the parent -- which is the entire point of running it.
        document["study"]["confirms"] = ALPHA_NAME
        document["study"]["confirmation_universe"] = (
            f"{n_names} names ranked beyond the top {PARENT_TARGET} at every rebalance")
    document["study"].update(pit_panel_sha256=pit_panel_sha256(args.pit_root), panel_end=args.end_date)
    write_evidence_document(document, out_dir=args.out_dir)

    ub, er = diag["universe_benchmark"], diag["era_stability"]
    e, l = er["early"], er["late"]
    weaker = min(abs(e["t_stat"] or 0.0), abs(l["t_stat"] or 0.0))
    same_sign = (e["mean_bps"] or 0.0) * (l["mean_bps"] or 0.0) > 0.0
    print(f"\nnet edge {document.get('net_edge_bps'):+.2f} bps, "
          f"{document.get('round_trips')} trips, {document.get('rebalances')} rebalances")
    print(f"sharpe {document.get('sharpe_ratio'):.3f}")
    print(f"selection excess {ub['excess_annual_bps']/100:+.2f}%/yr, t = {ub['t_stat']}")
    print(f"era: early {e['mean_bps']} bps/mo t={e['t_stat']}  "
          f"late {l['mean_bps']} bps/mo t={l['t_stat']}")
    print(f"gate 9: {'PASS' if same_sign and weaker >= 2.0 else 'FAIL'}")
    if overlap is not None:
        verdict = ("informative" if overlap < MAX_INFORMATIVE_OVERLAP
                   else "INERT -- near-duplicate of A2d")
        print(f"name overlap with A2d's book: {overlap:.1%} -- {verdict}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
