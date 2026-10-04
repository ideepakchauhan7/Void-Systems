#!/usr/bin/env python3
"""A15 -- insider-purchase drift, TWO pre-declared cells.

Approved as hypothesis family #16 by Head of Trading (Deepak Chauhan) on
2026-09-16, MFT-101; see CLAUDE.md for the approval, the endpoint scoping that
preceded it, and the cost it charges every other family (required deflated-Sharpe
probability 0.99667 -> 0.99688).

THE HYPOTHESIS. An insider buying their own company's shares on the open market
is disclosing a costly, voluntary, informed opinion. The Indian literature reports
a 90-day CAAR of +6.67% following PIT-disclosed insider purchases over 2015-2024,
stronger for promoter trades and for small caps. This tests whether that survives
this desk's cost stack, its capacity constraint, and its nine gates.

WHY TWO CELLS AND NOT TWELVE. A8 reached 8/9 and can never pass gate 2, because
twelve configurations were searched and the deflation that follows cannot be
undone by further analysis of the same sample. So the trial budget here is two,
declared before any backtest was run, differing on ONE axis: whether the event
set is restricted to Promoter / Promoter Group. Two rather than one is
deliberate -- a one-trial family carries a selection benchmark of exactly 0.0 and
would clear gate 2 mechanically, which is gate defect #11's bypass arriving
through the front door instead of through a relabelled confirmation.

Everything else is fixed by argument rather than by search:

    holding      60 sessions, because the literature's window is 90 calendar days
                 and that is what 60 sessions is. Not swept.
    construction graded -- the size of an insider's trade relative to their
                 company's turnover is the informative part, and `signed` throws
                 it away. A8 found graded beat signed in every pairing.
    leg          neutral -- buys long against sells short. Dollar-neutral because
                 A2c showed a long-only book in this universe inherits ~860 bps/yr
                 of size-and-breadth premium that is not selection, and gate 8
                 exists to catch exactly that.
    universe     point-in-time liquid 500, prices from pit_panel, so
                 `point_in_time_data=True` is earned from the first run rather
                 than deferred as it was for A8.

THE SCORE, AND WHY IT IS TURNOVER-SCALED. A INR 10 crore purchase is noise in
RELIANCE and a week of volume in a midcap. The score is the day's NET signed
rupee value across all disclosing insiders, divided by the name's own trailing
60-session median daily turnover, clipped at +/-4. Scale-free, comparable across
the cross-section, and computed from turnover through t-1 only -- the event
session's own turnover is excluded, because a large insider trade moves it and
dividing by it would shrink every large signal by exactly the amount that made
it large. That is the same shift, for the same reason, as A8's surprise
denominator.

Netting within a session is deliberate: a promoter buying while a departing
director sells is a weaker signal than either alone, and treating them as two
independent events would double-count one company's news.

THE BUY/SELL ASYMMETRY, RECORDED BEFORE THE FIRST BACKTEST. The backfill returns
43,504 buys against 138,041 sells -- roughly one to three. That is not a data
defect, it is what insider records look like everywhere: an insider sells for
liquidity, diversification or tax and buys only on conviction, which is precisely
why the literature studies purchases rather than trades. Two consequences, both
stated now rather than discovered later:

  - `leg="neutral"` here signs the stake, it does not ENFORCE neutrality. With an
    asymmetric event set the book will carry a systematic net SHORT tilt, and in
    a bull sample that is a guaranteed drag which has nothing to do with the
    hypothesis. `universe_benchmark` declares gate 8 inapplicable for a neutral
    cell but attaches the measured net exposure so the claim is checkable rather
    than taken -- read that number before reading the edge. A large net exposure
    means the cell is not the dollar-neutral book its label claims, and that is a
    finding about the construction rather than about insiders.
  - The short leg needs SLB borrow for a 60-session hold, which outside the
    largest names is thin. Recorded in the document; it is the same objection A2
    carried and it is not modelled here.

Deliberately NOT fixed by demeaning the cross-section or normalising each leg to
half the gross. Positions persist 60 sessions, so per-session demeaning of new
entries would not make the live book neutral anyway, and rebuilding A8's position
machinery to enforce it would change the one piece of shared code whose three
defects were found the hard way. The honest move is to measure the tilt and
report it.

WHAT WOULD MAKE ME STOP, recorded before the run. The literature says the effect
concentrates in small caps. A8b showed this desk cannot trade that: every
configuration was either measurable or tradable, never both. So capacity is
measured at 500 / 200 / 100 names in the same run rather than bolted on after a
flattering headline. If the edge only exists at 500 names and the 100-name book
is flat, this is A8b again and the answer is no -- whatever the headline says.

PREDICTION, recorded before any backtest was run. The drift is real and positive
at 60 sessions, with the promoter cell stronger than the all-insider cell,
because employee-category disclosures are dominated by small routine trades. Net
edge clears the ~155 bps hurdle a 60-session hold implies. Capacity fails, or the
100-name sensitivity collapses, and the cell is not promotable.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import (  # noqa: E402
    DEFAULT_SLIPPAGE_BPS,
    TRADING_DAYS_PER_YEAR,
    build_evidence_document,
    run_purged_walk_forward,
    write_evidence_document,
)
from data.research.earnings_signal import (  # noqa: E402
    MAX_ABS_SCORE,
    EarningsParams,
    calendar_coverage_end,
    concurrent_names,
    drift_profile,
    drop_impossible_names,
    earnings_positions,
    make_earnings_signal,
    restrict_to_universe,
)
from data.research.earnings_study import (  # noqa: E402
    EMBARGO_BARS,
    N_SPLITS,
    era_stability,
    net_exposure_fraction,
    universe_benchmark,
    warmup_sessions,
)
from data.research.india_costs import InstrumentClass  # noqa: E402
from data.research.insider_calendar import (  # noqa: E402
    DEFAULT_CALENDAR_ROOT,
    InsiderTrade,
    load_events,
)
from data.research.liquid_universe import UniverseParams, select_universe  # noqa: E402
from data.research.momentum_study import (  # noqa: E402
    PIT_PANEL_ROOT,
    load_closes_pit,
    pit_notional_panel,
)
from data.research.overnight_study import priced_universe_fingerprint, universe_fingerprint  # noqa: E402

# The literature's window is 90 calendar days. Fixed, not swept.
HOLDING = 60

# Trailing window for the turnover denominator. Matches A8's surprise volatility
# window so the two event studies scale their signals over the same horizon.
TURNOVER_SESSIONS = 60
MIN_TURNOVER_SESSIONS = 20

# Documents in research/data/analytics/ when this study was declared. Recorded so the
# trial count in the deflated Sharpe is auditable rather than asserted.
PRIOR_TRIALS = 111

# The capacity sensitivity. NOT cells -- they emit no documents and spend no
# trial budget, exactly as A8b's universe sweep did. They exist because the
# literature predicts the effect concentrates where this desk cannot trade it.
CAPACITY_TARGETS = (500, 200, 100)

DEFAULT_CAPITAL = 5_000_000.0


@dataclass(frozen=True)
class InsiderParams(EarningsParams):
    """A8's book machinery with A15's label and its one declared axis.

    Subclassed rather than reimplemented: the position construction, the slot
    sizing and the walk-forward signal are all the identical problem -- an event
    with a date, a sign and a magnitude, held to a fixed horizon -- and A8's
    versions already carry the three defects that were found the hard way
    (no daily rescale of the live book, no cohort budgeting, equal stake per
    event sized from the training window's concurrency).
    """

    person_filter: str = "all"      # "promoter" | "all"

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.person_filter not in ("promoter", "all"):
            raise ValueError("person_filter must be 'promoter' or 'all'")

    @property
    def label(self) -> str:
        return f"a15insider_{self.person_filter}_{self.leg}"


# THE DECLARED CELLS. Anything not in this list is a sensitivity and emits no
# document; `declared_cell` refuses a configuration that is not here, so
# "nothing was tuned" is checkable rather than claimed.
DECLARED: tuple[InsiderParams, ...] = (
    InsiderParams(holding_sessions=HOLDING, construction="graded", leg="neutral",
                  person_filter="promoter"),
    InsiderParams(holding_sessions=HOLDING, construction="graded", leg="neutral",
                  person_filter="all"),
)


def declared_cell(label: str) -> InsiderParams:
    for params in DECLARED:
        if params.label == label:
            return params
    raise ValueError(f"{label!r} is not one of the declared cells: "
                     f"{[p.label for p in DECLARED]}")


# ---------------------------------------------------------------------------
# symbol -> panel column, point-in-time
# ---------------------------------------------------------------------------


def symbol_timeline(
    pit_root: Path = PIT_PANEL_ROOT,
) -> dict[str, list[tuple[pd.Timestamp, pd.Timestamp, str]]]:
    """`symbol -> [(first_date, last_date, NSE_EQ_<first_isin>), ...]`.

    The PIT feed carries NO ISIN -- unlike the earnings feed, which joined
    straight onto the panel. So the join runs on ticker, and a ticker is not a
    stable identifier: NSE reassigns a handful of them between companies, and
    `pit_panel` already resolves renames through the surviving ISIN. Resolving a
    disclosure by its DATE rather than by the ticker's current owner is what stops
    a 2016 filing being attributed to whoever holds that ticker in 2026.
    """
    timeline: dict[str, list[tuple[pd.Timestamp, pd.Timestamp, str]]] = {}
    text = (pit_root / "entities.jsonl").read_text(encoding="utf-8")
    for line in text.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        entity_id = str(row["entity_id"])
        column = f"NSE_EQ_{entity_id.split(':', 1)[1]}"
        timeline.setdefault(str(row["symbol"]).strip().upper(), []).append((
            pd.Timestamp(row["first_date"]),
            pd.Timestamp(row["last_date"]),
            column,
        ))
    for spans in timeline.values():
        spans.sort(key=lambda span: span[0])
    return timeline


def resolve_column(
    timeline: dict[str, list[tuple[pd.Timestamp, pd.Timestamp, str]]],
    symbol: str,
    when: pd.Timestamp,
) -> str | None:
    """The panel column that ticker meant on that date, or None.

    None rather than a guess: a disclosure that cannot be placed against a price
    series is dropped, because attributing it to the wrong company is strictly
    worse than not having it. Where the date falls in no span the ticker was not
    listed then and the filing belongs to a company outside the panel.
    """
    for first, last, column in timeline.get(symbol.upper(), ()):
        if first <= when <= last:
            return column
    return None


# ---------------------------------------------------------------------------
# trades -> scored events
# ---------------------------------------------------------------------------


def reaction_sessions(
    trades: Iterable[InsiderTrade],
    sessions: pd.DatetimeIndex,
    timeline: dict[str, list[tuple[pd.Timestamp, pd.Timestamp, str]]],
) -> pd.DataFrame:
    """Each disclosure placed on the session whose close-to-close return contains it.

    A disclosure before the close is priced into that session; one at or after it
    into the next. `searchsorted` places both against the real trading calendar,
    so a Saturday broadcast lands on Monday and one on an exchange holiday lands
    on the next session that traded -- neither of which a +1-calendar-day rule
    gets right.

    The position is then set at that session's CLOSE and the backtester earns it
    from the next bar, so no part of the disclosure-day move is claimed by this
    book. That is conservative on purpose: the whole question is the drift, and a
    study that banks the reaction is measuring the jump.
    """
    columns = ["symbol", "column", "session", "disclosed_at",
               "after_close", "signed_value", "promoter"]
    if not len(sessions):
        return pd.DataFrame(columns=columns)
    days = pd.DatetimeIndex(sessions).normalize()
    rows: list[dict[str, Any]] = []
    for trade in trades:
        stamp = pd.Timestamp(trade.disclosed_at)
        column = resolve_column(timeline, trade.symbol, stamp.normalize())
        if column is None:
            continue
        side = "right" if trade.tradable_from_next_session else "left"
        position = int(days.searchsorted(stamp.normalize(), side=side))
        if position >= len(days):
            continue
        rows.append({
            "symbol": trade.symbol,
            "column": column,
            "session": sessions[position],
            "disclosed_at": stamp,
            "after_close": bool(trade.tradable_from_next_session),
            "signed_value": float(trade.direction) * float(trade.value_inr),
            "promoter": bool(trade.is_promoter),
        })
    return pd.DataFrame(rows, columns=columns)


def net_by_session(placed: pd.DataFrame, person_filter: str) -> pd.DataFrame:
    """One event per (company, session): the NET signed rupee value disclosed.

    A promoter buying while a departing director sells is a weaker signal than
    either alone; treating them as two independent events would double-count one
    company's news and hand the book two full-size positions on opposite sides of
    the same claim.
    """
    if placed.empty:
        return placed
    frame = placed[placed["promoter"]] if person_filter == "promoter" else placed
    if frame.empty:
        return frame.iloc[0:0]
    grouped = (frame.groupby(["column", "session"], as_index=False)
               .agg(signed_value=("signed_value", "sum"),
                    disclosures=("signed_value", "size"),
                    after_close=("after_close", "any")))
    return grouped[grouped["signed_value"] != 0.0].reset_index(drop=True)


def turnover_scores(events: pd.DataFrame, turnover: pd.DataFrame) -> pd.DataFrame:
    """Net disclosed value as a multiple of the name's own trailing daily turnover.

    The denominator is a trailing 60-session MEDIAN, shifted one session so the
    event's own turnover is excluded -- a large insider trade moves the day's
    volume, and dividing by it would shrink every large signal by exactly the
    amount that made it large. Median rather than mean because a single block
    trade inside the window would otherwise set the scale for the whole name.
    """
    if events.empty or turnover.empty:
        return events.assign(turnover_inr=np.nan, score=np.nan).iloc[0:0]

    trailing = (turnover.rolling(TURNOVER_SESSIONS, min_periods=MIN_TURNOVER_SESSIONS)
                .median()
                .shift(1))
    known = events[events["column"].isin(trailing.columns)].copy()
    if known.empty:
        return known.assign(turnover_inr=np.nan, score=np.nan)

    known["turnover_inr"] = [
        float(trailing.at[session, column]) if session in trailing.index else np.nan
        for session, column in zip(known["session"], known["column"])
    ]
    scored = known[np.isfinite(known["turnover_inr"]) & (known["turnover_inr"] > 0.0)].copy()
    scored["score"] = (scored["signed_value"] / scored["turnover_inr"]).clip(
        -MAX_ABS_SCORE, MAX_ABS_SCORE
    )
    return scored.reset_index(drop=True)


def build_events(
    trades: Iterable[InsiderTrade],
    closes: pd.DataFrame,
    turnover: pd.DataFrame,
    membership: pd.DataFrame,
    person_filter: str,
    timeline: dict[str, list[tuple[pd.Timestamp, pd.Timestamp, str]]],
    *,
    placed: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """`(traded, scored)` -- restricted to the universe, and not.

    Both are returned because every sensitivity that varies the universe has to
    start from the unrestricted set. A8b's disjoint-universe test reported "no
    events" on its first run for exactly this reason: it intersected an
    already-restricted event set with a disjoint band, which is empty by
    construction.

    `placed` is accepted so the per-trade session placement -- the expensive part,
    and identical across cells -- runs once rather than per cell.
    """
    if placed is None:
        placed = reaction_sessions(trades, closes.index, timeline)
    netted = net_by_session(placed, person_filter)
    scored = turnover_scores(netted, turnover)
    return restrict_to_universe(scored, membership), scored


# ---------------------------------------------------------------------------
# the cell
# ---------------------------------------------------------------------------


def run_cell(
    params: InsiderParams,
    *,
    closes: pd.DataFrame,
    frames: dict[str, Any],
    membership: pd.DataFrame,
    events: pd.DataFrame,
    capital: float,
    slippage_bps: float,
    n_splits: int,
    excluded_names: int,
) -> dict[str, Any]:
    outcome = run_purged_walk_forward(
        closes,
        make_earnings_signal(events, params),
        capital=capital,
        n_splits=n_splits,
        holding_bars=params.holding_sessions,
        embargo_bars=EMBARGO_BARS,
        instrument_class=InstrumentClass.EQUITY_DELIVERY,
        slippage_bps=slippage_bps,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        warmup_bars=warmup_sessions(params.holding_sessions),
        per_instrument_trades=True,
    )

    # Capacity is bounded by the thinnest leg the book actually touches, measured
    # over names tradable NOW rather than ever-members -- the trap A2 recorded
    # and A8 reintroduced anyway (INR 654 against INR 39,104).
    current = membership.iloc[-1]
    tradable = {name for name in membership.columns[current.to_numpy()]}
    traded = [name for name in events["column"].unique()
              if name in frames and name in tradable]
    positions = earnings_positions(closes, events, params)
    breadth = concurrent_names(positions)
    net_fraction = net_exposure_fraction(positions)

    stakes = positions.to_numpy()
    stakes = np.abs(stakes[stakes != 0.0])
    typical_stake = float(np.median(stakes)) if stakes.size else 0.0
    legs = int(round(capital / typical_stake)) if typical_stake > 0.0 else None

    document = build_evidence_document(
        alpha_name=params.label,
        outcome=outcome,
        frames={name: frames[name] for name in traded},
        capital=capital,
        signal_series=None,
        interval_minutes=375.0,
        # pit_panel is survivorship-free (the bhavcopy archive keeps delisted
        # names) and corporate-action adjusted, and the score is a rupee value
        # over a rupee turnover, so it touches no absolute price level.
        point_in_time_data=True,
        bars_per_year=TRADING_DAYS_PER_YEAR,
        observation_basis="trades",
        instruments_held=legs,
        universe_benchmark=universe_benchmark(
            outcome.test_net_pnl, closes, membership, capital=capital, params=params,
            net_fraction=net_fraction,
        ),
        era_stability=era_stability(events, closes, params.holding_sessions),
    )

    # The horizon IS the holding period and was fixed by the literature's 90-day
    # window rather than estimated. Reporting a fitted half-life would assert a
    # decay curve this design never measured -- and A2's three wrong versions of
    # that diagnostic are why it is not asserted here.
    document["signal_half_life_minutes"] = float(params.holding_sessions * 375.0)

    document["study"] = {
        "study": "A15 insider-purchase drift, SEBI PIT disclosures",
        "grid_cells_declared": len(DECLARED),
        "prior_trials_this_programme": PRIOR_TRIALS,
        "family_approval": ("MFT-101, Head of Trading (Deepak Chauhan), 2026-09-16; "
                            "hypothesis family #16 under the MFT-016 freeze"),
        "holding_sessions": params.holding_sessions,
        "construction": params.construction,
        "leg": params.leg,
        "person_filter": params.person_filter,
        "instrument_class": InstrumentClass.EQUITY_DELIVERY.value,
        "signal_measure": ("net signed rupee value of open-market insider trades disclosed "
                           "for the company that session, divided by the name's own trailing "
                           f"{TURNOVER_SESSIONS}-session median daily turnover shifted one "
                           f"session, clipped at +/-{MAX_ABS_SCORE}"),
        "event_filter": ("acqMode in (Market Purchase, Market Sale) and secType is ordinary "
                         "equity: ESOP, pledge, inter-se transfer, off-market and gift are "
                         "excluded as mechanical rather than informed"),
        "entry": ("close of the disclosure's reaction session, so the disclosure-day move is "
                  "earned by nobody in this book -- the backtester earns a position set at t "
                  "from bar t+1"),
        "book_construction": ("equal rupee stake per event scaled by the score, fixed at entry "
                              "and held to expiry; turnover at entry and exit only, never as a "
                              "daily rescale of the live book. Sized from the 95th percentile "
                              "of concurrent live events over the TRAINING window"),
        "netting": ("one event per company-session, netting all disclosing insiders, so a "
                    "promoter buying against a director selling is one weaker signal rather "
                    "than two full-size opposing positions"),
        "symbol_join": ("the PIT feed carries no ISIN, so the join is on ticker resolved "
                        "POINT-IN-TIME through pit_panel's entity timeline; a ticker that "
                        "resolves to no entity on the disclosure date is dropped rather "
                        "than attributed to its later owner"),
        "buy_sell_asymmetry_caveat": ("the record is roughly 1 buy to 3 sells, because "
                                      "insiders sell for liquidity and buy on conviction. "
                                      "`neutral` SIGNS the stake, it does not ENFORCE "
                                      "neutrality, so read mean_net_exposure_fraction before "
                                      "reading the edge: a large tilt means this is not the "
                                      "dollar-neutral book the label claims"),
        "mean_net_exposure_fraction": round(net_fraction, 4),
        "typical_leg_notional_inr": round(typical_stake, 2),
        "events_total": int(len(events)),
        "events_after_close": (int(events["after_close"].sum())
                               if "after_close" in events else None),
        "event_names": int(events["column"].nunique()),
        "universe_source": "data.research.liquid_universe over pit_panel (point-in-time)",
        "price_source": "pit",
        "price_source_detail": ("pit_panel.py -- survivorship-free bhavcopy prices, "
                                "corporate-action adjusted, validated return-for-return "
                                "against the Upstox lake"),
        "excluded_impossible_print_names": excluded_names,
        "universe_fingerprint": priced_universe_fingerprint(closes),
        "panel_columns_fingerprint": universe_fingerprint(list(closes.columns)),
        "universe_members_ever": int(membership.any(axis=0).sum()),
        "sessions": int(closes.shape[0]),
        "first_session": str(closes.index[0].date()),
        "last_session": str(closes.index[-1].date()),
        "gross_notional": capital,
        "slippage_bps": slippage_bps,
        "mean_concurrent_names": round(breadth, 1),
        "short_leg_requires_slb": params.leg == "neutral",
        "observation_independence_caveat": ("disclosures cluster around board meetings and "
                                            "trading windows; round trips are separate "
                                            "decisions about separate firms but share "
                                            "market-wide conditions within a cluster"),
        "era_stability_caveat": ("the COMPOSITION of the filing record shifts across eras -- "
                                 "open-market purchases run 888 of 7,689 rows in 2016Q1 "
                                 "against 1,927 of 4,056 in 2026Q1 -- so an era split here "
                                 "partly measures a changing filing regime rather than a "
                                 "changing effect. Gate 9 cannot distinguish the two."),
        "feed_currency_caveat": ("NSE's corporates-pit record ends 2026-04-30; a forward "
                                 "confirmation in time is not available today. Re-probe with "
                                 "`insider_calendar --probe` before assuming it is dead: at "
                                 "~5 months this is not yet distinguishable from a lag, and "
                                 "the corporateActions control on the same session is live."),
        "half_life_basis": ("the holding period itself, fixed at 60 sessions to match the "
                            "literature's 90-calendar-day window; no AR(1) or IC curve is "
                            "fitted and none is claimed"),
    }
    return document


def capacity_sensitivity(
    params: InsiderParams,
    *,
    closes: pd.DataFrame,
    frames: dict[str, Any],
    notional: pd.DataFrame,
    scored: pd.DataFrame,
    capital: float,
    slippage_bps: float,
    n_splits: int,
) -> list[dict[str, Any]]:
    """Does the edge survive a universe a desk could actually fill?

    A SENSITIVITY, NOT CELLS -- it emits no documents and spends no trial budget,
    exactly as A8b's universe sweep did. It runs in the same pass because the
    literature predicts the effect concentrates in small caps, which is precisely
    where A8b found every configuration was either measurable or tradable and
    never both. Finding that out after publishing a flattering 500-name headline
    is the failure this ordering avoids.
    """
    out: list[dict[str, Any]] = []
    for target in CAPACITY_TARGETS:
        membership = select_universe(notional, UniverseParams(target_size=target))
        membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
        events = restrict_to_universe(scored, membership)
        if events.empty:
            out.append({"target": target, "events": 0})
            continue
        outcome = run_purged_walk_forward(
            closes,
            make_earnings_signal(events, params),
            capital=capital,
            n_splits=n_splits,
            holding_bars=params.holding_sessions,
            embargo_bars=EMBARGO_BARS,
            instrument_class=InstrumentClass.EQUITY_DELIVERY,
            slippage_bps=slippage_bps,
            bars_per_year=TRADING_DAYS_PER_YEAR,
            warmup_bars=warmup_sessions(params.holding_sessions),
            per_instrument_trades=True,
        )
        # Scored through build_evidence_document rather than off the raw outcome,
        # so `net_edge_bps` and `capacity_*` here are computed by exactly the same
        # code as the declared cell's. A sensitivity whose numbers are produced
        # differently from the cell's cannot be compared with it, which is the
        # whole point of running it. Nothing is written: this emits no document
        # and spends no trial budget.
        traded = [name for name in events["column"].unique() if name in frames]
        document = build_evidence_document(
            alpha_name=f"{params.label}_sens{target}",
            outcome=outcome,
            frames={name: frames[name] for name in traded},
            capital=capital,
            signal_series=None,
            interval_minutes=375.0,
            point_in_time_data=True,
            bars_per_year=TRADING_DAYS_PER_YEAR,
            observation_basis="trades",
        )
        out.append({
            "target": target,
            "events": int(len(events)),
            "names": int(events["column"].nunique()),
            "net_edge_bps": round(float(document["net_edge_bps"]), 2),
            "round_trips": int(document["round_trips"]),
            "test_sharpe": round(float(outcome.test_sharpe), 2),
            "train_sharpe": round(float(outcome.train_sharpe), 2),
            "capacity_trimmed_inr": round(float(document["capacity_trimmed_inr"] or 0.0), 0),
        })
    return out


def summarize(documents: Iterable[dict[str, Any]]) -> str:
    header = (f"{'cell':<32}{'trips':>8}{'edge bps':>11}{'test SR':>9}"
              f"{'train SR':>10}{'net expo':>10}")
    lines = [header, "-" * len(header)]
    for doc in documents:
        walk = doc.get("walk_forward", {})
        lines.append(
            f"{doc['alpha_name']:<32}"
            f"{doc.get('round_trips', 0):>8}"
            f"{doc.get('net_edge_bps', float('nan')):>11.2f}"
            f"{walk.get('test_sharpe', float('nan')):>9.2f}"
            f"{walk.get('train_sharpe', float('nan')):>10.2f}"
            f"{doc['study'].get('mean_net_exposure_fraction', float('nan')):>10.3f}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--calendar-root", type=Path, default=DEFAULT_CALENDAR_ROOT)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--out-dir", type=Path, default=Path("research/data/analytics"))
    parser.add_argument("--capital", type=float, default=DEFAULT_CAPITAL)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--n-splits", type=int, default=N_SPLITS)
    parser.add_argument("--universe-target", type=int, default=500)
    parser.add_argument("--only", help="run one declared cell by label")
    parser.add_argument("--capacity-sweep", action="store_true",
                        help="also run the 500/200/100 sensitivity (emits no documents)")
    parser.add_argument("--drift-profile", action="store_true",
                        help="measure the buy-minus-sell drift across horizons and stop "
                             "(a measurement: no documents, no trial budget)")
    parser.add_argument("--dry-run", action="store_true",
                        help="report the event set and stop before any backtest")
    args = parser.parse_args(argv)

    trades = load_events(args.calendar_root)
    if not trades:
        print("no open-market insider disclosures cached; run insider_calendar first",
              file=sys.stderr)
        return 1
    print(f"{len(trades):,} open-market disclosures cached")

    closes, frames = load_closes_pit(args.pit_root)
    closes, excluded = drop_impossible_names(closes)
    notional = pit_notional_panel(args.pit_root).reindex(
        index=closes.index, columns=closes.columns)
    timeline = symbol_timeline(args.pit_root)
    n_excluded = excluded if isinstance(excluded, int) else len(excluded)
    print(f"panel {closes.shape[0]:,} sessions x {closes.shape[1]:,} names, "
          f"{n_excluded} impossible-print names excluded")

    placed = reaction_sessions(trades, closes.index, timeline)
    print(f"{len(placed):,} disclosures placed on a session "
          f"({len(placed) / max(len(trades), 1):.0%} of the record resolved to a panel column)")

    membership = select_universe(notional, UniverseParams(target_size=args.universe_target))
    membership = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)

    # The record ends abruptly rather than tapering. Run past that point and the
    # final walk-forward split scores a book holding nothing and calls it decay --
    # which is what A8's calendar_coverage_end exists to prevent.
    probe, _ = build_events(trades, closes, notional, membership, "all", timeline, placed=placed)
    coverage_end = calendar_coverage_end(probe)
    if coverage_end is not None:
        closes = closes.loc[:coverage_end]
        notional = notional.loc[:coverage_end]
        membership = membership.loc[:coverage_end]
        placed = placed[placed["session"] <= coverage_end]
        print(f"calendar coverage ends {coverage_end.date()}; panel cut there")

    if args.drift_profile:
        # The direct read on whether the effect exists AT ALL, independent of any
        # book construction, cost model or holding period. A8's headline table was
        # this measurement; the backtest is downstream of it. If the spread is flat
        # or wrong-signed here, no construction rescues it.
        for person_filter in ("promoter", "all"):
            events, _ = build_events(trades, closes, notional, membership,
                                     person_filter, timeline, placed=placed)
            print(f"\n  {person_filter}: {len(events):,} events "
                  f"(horizon 0 is the disclosure-session move this book never earns)")
            profile = drift_profile(events, closes, horizons=(0, 1, 5, 21, 60))
            print(profile.to_string())
        return 0

    cells = [declared_cell(args.only)] if args.only else list(DECLARED)
    documents: list[dict[str, Any]] = []
    for params in cells:
        events, scored = build_events(trades, closes, notional, membership,
                                      params.person_filter, timeline, placed=placed)
        names = events["column"].nunique() if not events.empty else 0
        print(f"\n{params.label}: {len(events):,} in-universe events "
              f"({len(scored):,} scored overall) over {names} names")
        if args.dry_run:
            continue
        if events.empty:
            print("  no events after universe restriction; skipped")
            continue
        document = run_cell(
            params, closes=closes, frames=frames, membership=membership, events=events,
            capital=args.capital, slippage_bps=args.slippage_bps, n_splits=args.n_splits,
            excluded_names=excluded)
        path = write_evidence_document(document, out_dir=args.out_dir)
        documents.append(document)
        print(f"  wrote {path}")

        if args.capacity_sweep:
            print("  capacity sensitivity (no documents emitted):")
            for row in capacity_sensitivity(
                    params, closes=closes, frames=frames, notional=notional, scored=scored,
                    capital=args.capital, slippage_bps=args.slippage_bps,
                    n_splits=args.n_splits):
                print(f"    {row}")

    if documents:
        print("\n" + summarize(documents))
    return 0


def demo() -> None:
    """Self-check for the two pieces of non-trivial logic this module adds.

    Everything else is A8's and is covered by its own tests. What is new here is
    the point-in-time ticker resolution and the netting/scaling of a session's
    disclosures -- both of which fail SILENTLY if wrong, which is why they are
    checked rather than eyeballed.
    """
    timeline = {
        "ACME": [(pd.Timestamp("2015-06-01"), pd.Timestamp("2019-12-31"), "NSE_EQ_INE111A01011"),
                 (pd.Timestamp("2021-01-01"), pd.Timestamp("2026-09-04"), "NSE_EQ_INE222B01022")],
    }
    # A ticker reassigned between two companies resolves by DATE, not by owner.
    assert resolve_column(timeline, "ACME", pd.Timestamp("2016-05-02")) == "NSE_EQ_INE111A01011"
    assert resolve_column(timeline, "ACME", pd.Timestamp("2022-05-02")) == "NSE_EQ_INE222B01022"
    # The gap between the two listings belongs to neither, and an unknown ticker
    # is dropped rather than guessed.
    assert resolve_column(timeline, "ACME", pd.Timestamp("2020-05-02")) is None
    assert resolve_column(timeline, "NOSUCH", pd.Timestamp("2022-05-02")) is None

    sessions = pd.DatetimeIndex(pd.bdate_range("2020-01-01", periods=120))
    day = sessions[80]
    placed = pd.DataFrame({
        "symbol": ["ACME", "ACME", "ACME"],
        "column": ["NSE_EQ_X", "NSE_EQ_X", "NSE_EQ_Y"],
        "session": [day, day, day],
        "after_close": [False, False, True],
        "signed_value": [3_000_000.0, -1_000_000.0, 5_000_000.0],
        "promoter": [True, False, True],
    })
    # Netting: two opposing disclosures for one company on one session are ONE
    # weaker event, not two full-size opposing positions.
    allc = net_by_session(placed, "all")
    assert len(allc) == 2, allc
    assert float(allc.loc[allc["column"] == "NSE_EQ_X", "signed_value"].iloc[0]) == 2_000_000.0
    # The promoter filter drops the director's sale, which makes the same company
    # a STRONGER buy -- so the filter is not merely a subset of the events.
    prom = net_by_session(placed, "promoter")
    assert float(prom.loc[prom["column"] == "NSE_EQ_X", "signed_value"].iloc[0]) == 3_000_000.0

    turnover = pd.DataFrame(1_000_000.0, index=sessions, columns=["NSE_EQ_X", "NSE_EQ_Y"])
    scored = turnover_scores(allc, turnover)
    # 2,000,000 net over 1,000,000 median turnover = 2.0, and the clip binds at 4.
    assert abs(float(scored.loc[scored["column"] == "NSE_EQ_X", "score"].iloc[0]) - 2.0) < 1e-9
    assert float(scored["score"].abs().max()) <= MAX_ABS_SCORE

    # The denominator must not see the event session's own turnover: spiking it
    # on the event day must leave the score unchanged.
    spiked = turnover.copy()
    spiked.loc[day] = 1e12
    respiked = turnover_scores(allc, spiked)
    assert abs(float(respiked.loc[respiked["column"] == "NSE_EQ_X", "score"].iloc[0]) - 2.0) < 1e-9

    # The declared set is two cells and refuses anything else.
    assert [p.label for p in DECLARED] == ["a15insider_promoter_neutral",
                                           "a15insider_all_neutral"]
    try:
        declared_cell("a15insider_promoter_longonly")
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("declared_cell accepted an undeclared configuration")
    print("insider_study demo: ok")


if __name__ == "__main__":
    if "--demo" in sys.argv:
        demo()
    else:
        raise SystemExit(main())
