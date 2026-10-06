#!/usr/bin/env python3
"""Ranks alpha candidates against the mid-frequency research gates in CLAUDE.md.

This screens many candidates, which is exactly the setup that manufactures false
discoveries: the best of N noise strategies always looks good. Two structural
choices follow from that.

1. HARD GATES, NOT A WEIGHTED SCORE. The previous implementation summed
   sharpe/drawdown/profit_factor/novelty into one number and promoted anything
   above a threshold, which let a flattering Sharpe buy its way past missing
   walk-forward evidence. Every gate below is now independently mandatory. A
   candidate missing evidence is not "lower scoring", it is REJECTED -- absence
   of evidence is failure, not a small penalty.

2. DEFLATED SHARPE, NOT RAW. Selection bias is priced in explicitly via
   intelligence/agents/research/alpha_statistics.py. The old `sharpe > 1.0` test had no notion
   of how many candidates were screened; at 200 candidates a Sharpe of 1.0 is
   unremarkable noise.

The `novelty` term was deleted outright. It awarded 1.0 to unseen names and 0.4
to familiar ones, i.e. it actively favoured the LEAST validated candidates. That
is backwards for a promotion gate.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import statistics
import sys
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))
sys.path.append(str(Path(__file__).resolve().parents[3] / "research"))  # research/strategies (MFT-185)

from agents.research.alpha_statistics import (  # noqa: E402
    evaluate_deflated_sharpe,
    sample_kurtosis,
    sample_skewness,
)
from agents.shared.firm_management import log_agent, read_json, safe_float, telegram_send, write_report  # noqa: E402
from agents.research.risk_cost_gates import evaluate_risk_cost_gates, stressed_deflated_probability  # noqa: E402


AGENT = "alpha_candidate_ranker"

# Order matters. This agent judges backtest_*.json documents, and backtests run on
# HISTORICAL candles -- so the historical lake's gate
# (research/data/research/historical_data_quality_gate.py) is the one that actually governs
# whether these results mean anything. The live-session gate
# (research/data/research/data_quality_gate.py) audits a different thing entirely: today's
# tick capture, for live feature generation. It stays as a fallback so pipelines
# that build candidates from live features are still gated, but it cannot vouch
# for a backtest.
#
# The historical gate is unit-scoped as of 2026-09-05, because auditing the minute
# lake used to overwrite the verdict that governs DAILY-bar studies -- and a lake
# mid-backfill reads PARTIAL, which sets alpha_allowed=false for every candidate
# here. The canonical unscoped path is still first and is written only on an
# explicit --promote-signal; the unit-scoped daily signal follows it as a fallback
# so a desk that has promoted nothing is still gated by something real rather than
# by whichever unit happened to run last.
DATA_QUALITY_PATHS = [
    Path("intelligence/agents/signals/research_historical_data_quality.json"),
    Path("intelligence/agents/signals/research_historical_data_quality_days_1.json"),
    Path("research/data/analytics/research/historical_data_quality_days_1_latest.json"),
    Path("research/data/analytics/research/historical_data_quality_latest.json"),
    Path("intelligence/agents/signals/research_data_quality.json"),
    Path("research/data/analytics/research/data_quality_latest.json"),
]
CANDIDATE_DATA_QUALITY_PATH = Path(
    "intelligence/agents/signals/research_candidate_pit_quality.json")

# Thresholds. These encode the promotion gates in CLAUDE.md; changing one is a
# change to the firm's risk posture, not a tuning knob.
MIN_NET_EDGE_BPS = 10.0        # the desk's design rule, net of the full cost stack
MIN_DEFLATED_PROBABILITY = 0.95
MAX_WALK_FORWARD_DECAY = 0.30   # test Sharpe must retain >=70% of train Sharpe
MIN_EMBARGO_BARS = 1            # purged CV without an embargo still leaks across the boundary

# GATE DEFECT #3 -- the net-edge threshold is holding-period-dependent (2026-09-04).
#
# "10 bps per round trip" is a real hurdle for a strategy that buys in the morning
# and sells in the afternoon, and a rounding error for one that holds for three
# months: a round trip is then a quarter-long investment return, cleared by
# accident. A2 reported +879 bps and A3 +9.14, and those numbers sat side by side
# in the record as though they were the same kind of thing.
#
# The floor is therefore whichever is larger: the 10 bps design rule, or what the
# money would have earned sitting in T-bills for the same holding period. Costs
# are already netted out of net_edge_bps, so the hurdle is the risk-free rate
# alone. For a one-session hold the design rule binds (6.5%/252 is 2.6 bps) and
# nothing about short-horizon judgement changes.
ANNUAL_RISK_FREE_RATE = 0.065   # Indian short-term sovereign yield, ~6.5%
TRADING_MINUTES_PER_YEAR = 375.0 * 252.0

# GATE DEFECT #4 -- the sample-size gate counted the wrong thing (2026-09-04).
#
# MIN_OBSERVATIONS was 100, which is unreachable at monthly cadence: the whole
# lake holds 128 rebalances and walk-forward scores half of them, so a monthly
# strategy tops out near 70 and about SEVENTEEN YEARS of history would be needed.
# Every monthly strategy failed automatically, whatever its merit.
#
# The count was never the point; the SPAN is. Seventy monthly decisions spread
# over five out-of-sample years is real evidence, and five thousand trades crammed
# into one month is not -- and the old rule passed the second while failing the
# first. So a candidate must now clear a much lower count AND cover enough
# calendar time for a regime to have changed underneath it.
MIN_OBSERVATIONS = 30
MIN_TEST_SPAN_YEARS = 3.0

# GATE DEFECT #10 -- the span test blocked a shape of evidence it was not aimed at
# (2026-09-05). This is the only change to the gate set that LOOSENS it, and it is
# recorded at length because that direction deserves the scrutiny.
#
# The span test was written against daily bars and monthly rebalances, where three
# out-of-sample years is cheap. It is not cheap everywhere: the expired-options API
# starts 2024-10, so the whole F&O record is 23 months and walk-forward scores half
# of it. NO F&O study can reach 3.0 years, whatever it finds -- the gate closes an
# instrument class rather than judging a candidate, which is the same structural
# failure MIN_OBSERVATIONS = 100 had for monthly strategies.
#
# What span is actually protecting against is two different things, and only one of
# them still needs it:
#
#   (a) Decisions clustered into too little calendar time. Still real, and the FLOOR
#       below is what stops it -- 5,000 trades inside one month spans 0.08 years and
#       fails on the floor alone, with no appeal available.
#   (b) A sample too short to contain a regime change. Span was the ONLY test of
#       this when it was written. It no longer is: gate 9 (`era_stability`) splits
#       the sample and requires the weaker half to stand on its own. A 1.5-year
#       sample gives two ~9-month eras, which is a weak regime test but is not the
#       absence of one, and it is measured rather than assumed from the calendar.
#
# So a candidate below MIN_TEST_SPAN_YEARS may still pass, by ONE alternate route
# with three conditions that must all hold:
#
#   1. `test_span_years >= MIN_TEST_SPAN_YEARS_FLOOR`. Hard, unbuyable.
#   2. `independent_observations >= MIN_DECISION_DATES_SHORT_SPAN` -- DISTINCT
#      DECISION DATES, never pooled trips. A8's 6,975 per-name round trips cluster
#      into a few dozen reporting seasons and must not open this door.
#   3. The document must actually report both. Silence keeps the strict rule, as it
#      does for point_in_time, universe_benchmark and era_stability.
#
# 120 is not a round number: a year is ~252 sessions and walk-forward scores half,
# so ~126 are available. Requiring 120 means the alternate route is open only to a
# strategy that decided on very nearly every session of a test window at least a
# year long. A monthly book over 18 months has 18 decisions and cannot use it --
# correctly, because span is the right question to ask of a monthly book.
MIN_TEST_SPAN_YEARS_FLOOR = 1.0
MIN_DECISION_DATES_SHORT_SPAN = 120

# GATE DEFECT #6 -- the deflated Sharpe trusted a clustered count (2026-09-04).
#
# Its confidence scales with the number of observations, and A8 handed it 6,975
# pooled per-name round trips: P = 1.0000, apparently certain. The same
# calculation gives 0.9822 at 100 and 1.0000 at 700, so the certainty came from
# the count rather than the result. Indian companies report in four seasons a
# year, so thousands of those trades share a few dozen market-wide days -- if one
# reporting season was unusual, it moved hundreds of "independent" observations at
# once. Where a document reports how many distinct periods its evidence actually
# spans, that is what the correction is given.
MIN_INDEPENDENT_OBSERVATIONS = 12

# The count-only rule documents were judged under before the span test existed.
# Kept so re-ranking an old document cannot silently change its verdict.
LEGACY_MIN_OBSERVATIONS = 100

# Capacity must cover what the book actually puts through one leg. `capacity_inr`
# is the notional a single instrument absorbs per round trip, so a book spread
# over K names needs it to cover gross/K. When a document does not report K, this
# fraction stands in: 0.02 encodes "a book must be spreadable over at least ~50
# legs", which is the shape of every cross-sectional strategy this desk has run.
# The fallback is deliberately approximate and the exact test is used whenever
# instruments_held is present.
MIN_CAPACITY_FRACTION_OF_BOOK = 0.02

# Below this many legs a "decile" is one or two names, and dropping them is a
# change to the strategy rather than a trim of its tail -- so a narrow book keeps
# the strict minimum. A pair, in particular, is only as tradable as its least
# liquid side and must never be judged on a trimmed figure.
MIN_LEGS_FOR_TRIMMED_CAPACITY = 30

# GATE DEFECT #12 -- capacity tests a CEILING and never a FLOOR (2026-09-16).
#
# `capacity_inr` is the notional one leg can ABSORB, so the capacity gate asks
# "is my per-leg stake small enough for the market to fill?". An instrument also
# has a smallest expressible position -- one share in cash equity, one LOT in
# futures -- and a book fails just as completely when its per-leg stake is too
# SMALL to buy one unit. Nothing in the gate set asked that.
#
# It is not hypothetical. A8e measured the real NSE single-stock-futures list:
# the cheapest lot is INR 303,140 of notional and the median INR 660,082, against
# the INR 37,037 per leg a INR 5M book spreads over the ~135 legs A8 needs. Zero
# of 210 names have a lot that fits, and the capacity gate passes all of it,
# because INR 37,037 is comfortably below what the market can absorb. A8's h5
# cell stands at 8/9 failing `deflated_sharpe` alone; close that and the set
# reads 9/9 and PAPER_TRADE for a book no instrument in this market can hold.
# That is gate defect #9's situation exactly -- the gate set would promote
# something already known to be unexecutable.
#
# Ten units, not one, and the reason is rounding rather than affordability. A leg
# that affords 1.4 lots trades 1, which is a 29% mis-weighting the backtester does
# not model; at ten units whole-unit rounding costs at most 10%. This is the same
# floor CLAUDE.md already recorded in prose for cash equity -- "below roughly INR 2M
# the book holds ~135 names at about twenty shares each, and the backtest stops
# describing anything tradable" -- now enforced rather than remembered.
MIN_POSITION_UNITS_PER_LEG = 10.0

# MFT-221 P4 (Head of Trading, 2026-10-05) -- margined derivative books. A short
# option or futures book posts margin, not notional, so (a) the risk-free time
# term of the net-edge hurdle is charged on margin, and (b) granularity counts
# lots against margin -- (b) only when the drawdown is declared on margin capital
# at that leverage and the sample spans the 2020 crash. Opt-in by a
# `margined_book` block; long-only cash, ETFs and long-premium options keep the
# notional rules.
MARGINED_CLASSES = frozenset({"equity_futures", "equity_options"})
MARGINED_CRASH_WINDOW = ("2020-02-01", "2020-04-30")

# A long-only book must beat an equal-weighted hold of its own universe by more
# than noise. A2c measured the alternative: scored against NIFTY 50 instead, A2b
# reported ~860 bps/yr of a size-and-breadth premium it merely inherited as
# selection alpha. Where the excess is significant only at untradable size, the
# capacity gate is what catches it -- the two gates are meant to bite together.
MIN_BENCHMARK_T = 2.0

# GATE DEFECT #9 -- nothing asked whether the effect survives a change of era
# (2026-09-04).
#
# A8 reached 7/8 failing only point_in_time, so the moment survivorship is fixed
# it would read 8/8 and PAPER_TRADE. A8b had already shown its drift is
# essentially absent before 2020 -- +15.9 bps at t = 0.95 at the horizon it
# trades, against +171.0 at t = 7.04 after -- and no gate asked.
#
# The purged walk-forward cannot ask it. `purged_walk_forward_splits` reserves the
# first half of the sample so the earliest split has real training data, so every
# test window sits in the LATE era; A8's 1.736 retention and its null early era
# are both true and describe different periods. The study has to measure it, and
# silence fails.
#
# Both halves must be positive and the WEAKER one must reach this t. A t-statistic
# scales with the square root of the sample, so an effect genuinely significant at
# t = 5.7 over the whole period should read about 4 in each half -- clearing 2.0
# is not a demanding ask of a stable effect, and it is exactly what an effect
# confined to one era cannot do.
MIN_ERA_T = 2.0

# MFT-185 (2026-09-30, Head of Trading: Deepak Chauhan): STRATEGIES ARE INDEPENDENT.
# Until now every strategy sat in a "hypothesis family" count that raised
# MIN_DEFLATED_PROBABILITY for all the others (Bonferroni 0.95 -> 0.99715 across 18
# families, Benjamini-Hochberg from MFT-150), and MFT-016 froze that count so a new
# study needed a named approval. All of that is gone: a strategy is deflated only
# for the configurations it tried itself, at MIN_DEFLATED_PROBABILITY, and adding
# one changes nobody else's score. `research/strategies/<slug>/strategy.json` is
# the one place that says which documents belong to which strategy; the corpus
# test in tests/unit/test_strategies.py fails on a document no strategy claims.
# Registering a new strategy is still an act (see CLAUDE.md), but it is no longer a
# tax on the existing ones.


@dataclass
class Gate:
    name: str
    passed: bool
    detail: str

    def as_dict(self) -> dict:
        return {"gate": self.name, "passed": self.passed, "detail": self.detail}


@dataclass
class CandidateEvidence:
    """What a backtest must report for a candidate to be judged at all. Fields
    left as None mean the backtest did not supply them, which fails the
    corresponding gate rather than defaulting to something permissive."""

    name: str
    source: str
    strategy: str = ""
    sharpe: float = 0.0
    net_edge_bps: float | None = None
    n_observations: int | None = None
    # How many genuinely independent periods the evidence spans, when the study
    # can say. Round trips that share a reporting season are not independent
    # draws, and the deflated Sharpe treats whatever it is given as though they
    # were.
    independent_observations: int | None = None
    test_span_years: float | None = None
    skewness: float = 0.0
    kurtosis: float = 3.0
    train_sharpe: float | None = None
    test_sharpe: float | None = None
    purged: bool = False
    embargo_bars: int | None = None
    signal_half_life_minutes: float | None = None
    holding_period_minutes: float | None = None
    capacity_inr: float | None = None
    capacity_trimmed_inr: float | None = None
    capacity_legs_measured: int | None = None
    capacity_untradable_fraction: float | None = None
    capacity_execution_days: int | None = None
    min_position_inr: float | None = None
    min_position_basis: str | None = None
    gross_notional: float | None = None
    instruments_held: int | None = None
    universe_benchmark: dict | None = None
    era_stability: dict | None = None
    # The cell this document CONFIRMS or re-slices, by `alpha_name`. A
    # confirmation is not an independent hypothesis: the configuration it tests
    # was chosen by searching its parent's strategy, and running it again on fresh
    # data does not un-happen that search. Declaring the parent lets the deflated
    # Sharpe pool the two, which is what stops a one-trial strategy from having a
    # benchmark of zero. None means "this is an independent hypothesis", which is
    # a claim the study author is making.
    confirms: str | None = None
    point_in_time: bool = False
    # MFT-153: the study's declared leg; "longonly" is the pilot tier's bounded failure mode.
    leg: str = ""
    # Gate defects #16/#17 (MFT-165): the one per-observation series the study
    # declares for deflation -- Sharpe, count and moments measured together.
    # None for documents written before it; they keep the #15 rule until re-run.
    deflation_series: dict | None = None
    # MFT-170 (MFT-168 option A): the drawdown and cost-stress inputs.
    generated_at: str = ""
    risk: dict | None = None
    cost_sensitivity: dict | None = None
    portfolio_study: dict | None = None
    portfolio_evidence: dict | None = None
    margined_book: dict | None = None
    max_drawdown: float = 0.0
    profit_factor: float = 0.0
    gates: list[Gate] = field(default_factory=list)


def current_data_quality() -> dict:
    for path in DATA_QUALITY_PATHS:
        data = read_json(path, {})
        if isinstance(data, dict) and data:
            return data
    return {"classification": "UNKNOWN", "alpha_allowed": False, "reason": "No data-quality report found"}


def alpha_promotion_allowed(data_quality: dict) -> bool:
    return str(data_quality.get("classification")) == "RESEARCH_CLEAN" and bool(data_quality.get("alpha_allowed"))


def current_candidate_data_quality() -> dict:
    data = read_json(CANDIDATE_DATA_QUALITY_PATH, {})
    return data if isinstance(data, dict) else {}


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def candidate_scoped_promotion_allowed(
    evidence: CandidateEvidence,
    scoped_quality: dict,
) -> tuple[bool, dict]:
    """Use a scoped verdict only when its protocol and exact evidence still match."""
    if scoped_quality.get("global_platform_quality_remains_binding") is not True:
        return False, {"reason": "Scoped report does not retain the global platform-quality block."}
    protocol_path = Path(str(scoped_quality.get("protocol_path", "")))
    expected_protocol_hash = scoped_quality.get("protocol_sha256")
    if not expected_protocol_hash or _sha256(protocol_path) != expected_protocol_hash:
        return False, {"reason": "Scoped quality protocol is missing or changed after assessment."}
    row = scoped_quality.get("candidates", {}).get(evidence.name)
    if not isinstance(row, dict):
        return False, {"reason": "No candidate-scoped PIT quality assessment exists."}
    if Path(str(row.get("evidence_path", ""))) != Path(evidence.source):
        return False, {"reason": "Scoped assessment points to a different evidence document."}
    if _sha256(Path(evidence.source)) != row.get("evidence_sha256"):
        return False, {"reason": "Candidate evidence changed after scoped quality assessment."}
    allowed = alpha_promotion_allowed(row)
    return allowed, row


def _opt_float(value) -> float | None:
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result else None  # reject NaN


def _opt_int(value) -> int | None:
    result = _opt_float(value)
    return int(result) if result is not None else None


def strategy_key(data: dict, name: str) -> str:
    """Which strategy this document is a configuration OF.

    The deflated Sharpe's benchmark comes from the dispersion of trials under a
    common null, which holds across the cells of one study -- same signal, same
    cost model, varying parameters -- and fails across studies, where the
    dispersion is real difference rather than luck. So the trial pool is the
    strategy, and `study.strategy` declares it. `study.hypothesis_family` and
    `study.study` are read as the same thing for documents written before
    MFT-185; they are not rewritten, so every existing document keeps its pool.

    Eighteen documents predate the `study` block (A1's cash50/indexproxy and
    A1b's indexfut). Their prefix is used instead, which splits A1's cash and
    index-proxy panels into separate pools -- correct rather than merely
    convenient, since those differ by instrument class and it is exactly that
    cost-drag difference that inflates a pooled dispersion.
    """
    study = data.get("study")
    if isinstance(study, dict):
        declared = study.get("strategy") or study.get("hypothesis_family") or study.get("study")
        if isinstance(declared, str) and declared.strip():
            return declared.strip()
    return name.split("_", 1)[0] or name


def _book_size(data: dict) -> float | None:
    """The gross notional the backtest was run at, which is what capacity must be
    judged against.

    Read from the top level first, where `build_evidence_document` now writes it.
    Documents written before that fall back to `study.gross_notional`, which every
    study block since A1 has carried -- so most existing evidence is still
    judgeable rather than failing on a missing field.
    """
    top = _opt_float(data.get("gross_notional"))
    if top is not None:
        return top
    study = data.get("study")
    return _opt_float(study.get("gross_notional")) if isinstance(study, dict) else None


def _declared_confirms(data: dict) -> str | None:
    """The parent cell this document confirms, from either place a study may put it.

    `earnings_confirmation_study` and `pairs_confirmation_study` have recorded
    this under `study.confirms` since they were written -- the ranker simply was
    not reading it, so every derivative document in the corpus was scored as an
    independent hypothesis against its own two-trial pool. Reading the field
    the studies already emit is a CORRECTION rather than a new requirement: it
    needs no re-run, and it can only raise a benchmark, so it cannot promote
    anything that was previously failing.

    The root-level key is checked first and TAKES PRECEDENCE when both are
    present -- `study.confirms` is read only as a fallback for documents that
    only ever wrote it there, not as an override of a root-level value. A
    blank or non-string value is treated as absent -- silence means
    "independent hypothesis", which is a claim, not a default.
    """
    for candidate in (data.get("confirms"),
                      (data.get("study") or {}).get("confirms")
                      if isinstance(data.get("study"), dict) else None):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return None


def load_evidence(data: dict, source: str) -> CandidateEvidence:
    """Map a backtest_*.json document onto the evidence the gates require."""
    walk_forward = data.get("walk_forward") if isinstance(data.get("walk_forward"), dict) else {}
    edge = data.get("net_edge_bps")
    if edge is None:
        edge = data.get("net_of_cost_edge_bps")
    return CandidateEvidence(
        name=(name := str(data.get("alpha_name") or Path(source).stem)),
        source=source,
        strategy=strategy_key(data, name),
        sharpe=safe_float(data.get("sharpe_ratio")),
        net_edge_bps=_opt_float(edge),
        n_observations=_opt_int(data.get("n_observations") or data.get("trade_count")),
        independent_observations=_opt_int(data.get("independent_observations")),
        test_span_years=_opt_float(data.get("test_span_years")),
        skewness=safe_float(data.get("return_skewness")),
        kurtosis=safe_float(data.get("return_kurtosis")) or 3.0,
        train_sharpe=_opt_float(walk_forward.get("train_sharpe")),
        test_sharpe=_opt_float(walk_forward.get("test_sharpe")),
        purged=bool(walk_forward.get("purged")),
        embargo_bars=_opt_int(walk_forward.get("embargo_bars")),
        signal_half_life_minutes=_opt_float(data.get("signal_half_life_minutes")),
        holding_period_minutes=_opt_float(data.get("holding_period_minutes")),
        capacity_inr=_opt_float(data.get("capacity_inr")),
        capacity_trimmed_inr=_opt_float(data.get("capacity_trimmed_inr")),
        capacity_legs_measured=_opt_int(data.get("capacity_legs_measured")),
        capacity_untradable_fraction=_opt_float(data.get("capacity_untradable_fraction")),
        capacity_execution_days=_opt_int(data.get("capacity_execution_days")),
        min_position_inr=_opt_float(data.get("min_position_inr")),
        min_position_basis=data.get("min_position_basis"),
        gross_notional=_book_size(data),
        instruments_held=_opt_int(data.get("instruments_held")),
        universe_benchmark=(data.get("universe_benchmark")
                            if isinstance(data.get("universe_benchmark"), dict) else None),
        era_stability=(data.get("era_stability")
                       if isinstance(data.get("era_stability"), dict) else None),
        confirms=_declared_confirms(data),
        point_in_time=bool(data.get("point_in_time_data")),
        max_drawdown=safe_float(data.get("max_drawdown")),
        profit_factor=safe_float(data.get("profit_factor")),
        leg=str((data.get("study") or {}).get("leg") or "") if isinstance(data.get("study"), dict) else "",
        deflation_series=_deflation_series(data.get("deflation_series")),
        portfolio_study=(data["study"] if isinstance(data.get("study"), dict)
                         and "portfolio_of" in data["study"] else None),
        portfolio_evidence=data.get("portfolio_evidence") if isinstance(data.get("portfolio_evidence"), dict) else None,
        margined_book=data.get("margined_book") if isinstance(data.get("margined_book"), dict) else None,
        generated_at=str(data.get("generated_at") or ""),
        risk=data.get("risk") if isinstance(data.get("risk"), dict) else None,
        cost_sensitivity=data.get("cost_sensitivity") if isinstance(data.get("cost_sensitivity"), dict) else None,
    )


def _deflation_series(block) -> dict | None:
    """A usable `deflation_series` block, or None. Every field must be present
    and finite: a partial block is not a basis to score on."""
    if not isinstance(block, dict):
        return None
    sharpe, n = _opt_float(block.get("sharpe_per_observation")), _opt_int(block.get("n"))
    skew, kurt = _opt_float(block.get("skewness")), _opt_float(block.get("kurtosis"))
    if None in (sharpe, n, skew, kurt) or n < 2 or not all(map(math.isfinite, (sharpe, skew, kurt))):
        return None
    periods = block.get("periods")
    return {"basis": str(block.get("basis") or "not named"), "sharpe": sharpe, "n": n,
            "skewness": skew, "kurtosis": kurt,
            "std_per_observation": _opt_float(block.get("std_per_observation")),
            "periods": periods if isinstance(periods, dict) and periods else None}


def deflation_observations(evidence: CandidateEvidence) -> int:
    """The observation count the deflated Sharpe should be given.

    Its confidence rises with this number, so handing it a pooled per-name trade
    count asserts an independence the data does not have: a cross-sectional book
    rebalances hundreds of names on the same dates, and an event book's trades
    cluster into a few reporting seasons a year. Where a study reports how many
    distinct periods its evidence actually spans, that is the honest input; where
    it does not, the raw count stands, because inventing a smaller one would be
    just as unfounded as trusting the larger.
    """
    if evidence.independent_observations and evidence.independent_observations > 0:
        return int(evidence.independent_observations)
    return int(evidence.n_observations or 0)


def per_observation_scale(evidence: CandidateEvidence) -> float | None:
    """sqrt(observations per year): what an annualised Sharpe is divided by to
    put it on the same basis as `deflation_observations`.

    Gate defect #15 (MFT-148, approved by Head of Trading 2026-09-26). The
    Mertens/Lo statistic is (SR - SR*) * sqrt(n - 1) with SR measured PER
    OBSERVATION. Documents report an annualised SR while n counts months, windows
    or event dates, so every z was inflated by sqrt(observations per year): x3.5
    for a monthly book, up to x14 for A8's daily event books. That is what made
    the gate "saturate at P = 1 above n ~ 700", and it passed
    a2mom_12m1_quintile_longonly at 0.9995 where the consistent reading is 0.941.

    None when the document does not report `test_span_years`: the basis cannot
    be recovered without a re-run, so the document keeps the rule it was judged
    under (the repo's standing rule), and the gate detail says so.
    """
    n = deflation_observations(evidence)
    if evidence.test_span_years and evidence.test_span_years > 0.0 and n > 1:
        return math.sqrt(n / evidence.test_span_years)
    return None


def margin_fraction(evidence: CandidateEvidence) -> float | None:
    """MFT-221 P4 scope: margin / notional for an eligible margined book, else None.

    Eligible means a `margined_book` block naming a futures book, or an options
    book that is short premium, with 0 < margin <= notional per lot. Anything
    malformed is not eligible and keeps the notional rules.
    """
    block = evidence.margined_book
    if not isinstance(block, dict) or block.get("instrument_class") not in MARGINED_CLASSES:
        return None
    if block["instrument_class"] == "equity_options" and block.get("short_premium") is not True:
        return None
    margin, notional = _opt_float(block.get("margin_per_lot_inr")), _opt_float(block.get("notional_per_lot_inr"))
    if margin is None or notional is None or not 0.0 < margin <= notional:
        return None
    return margin / notional


def required_net_edge_bps(holding_period_minutes: float | None,
                          margin_frac: float | None = None) -> tuple[float, str]:
    """The net-edge hurdle for a given holding period, and how it was arrived at.

    Whichever is larger: the desk's 10 bps design rule, or the risk-free return
    over the same holding period. A round trip held for a quarter must beat a
    quarter of T-bills, not a number written for a strategy that squares off by
    the bell. For a margined book (MFT-221 P4) only the posted margin forgoes
    the risk-free rate, so the time term is scaled by margin / notional.
    """
    if not holding_period_minutes or holding_period_minutes <= 0.0:
        return MIN_NET_EDGE_BPS, "holding period not reported, so the flat design rule applies"
    years = holding_period_minutes / TRADING_MINUTES_PER_YEAR
    scale = 1.0 if margin_frac is None else margin_frac
    hurdle = ANNUAL_RISK_FREE_RATE * years * scale * 10000.0
    on = "" if margin_frac is None else f" on margin ({margin_frac:.1%} of notional, MFT-221)"
    if hurdle <= MIN_NET_EDGE_BPS:
        return MIN_NET_EDGE_BPS, f"{years * 252:.1f}-session hold{on}; the 10 bps design rule binds"
    return hurdle, (f"{years * 252:.1f}-session hold at {ANNUAL_RISK_FREE_RATE:.1%}/yr risk-free{on} "
                    f"= {hurdle:.2f} bps, which binds above the 10 bps design rule")


def margined_granularity(evidence: CandidateEvidence) -> tuple[float | None, str]:
    """MFT-221 P4(b): lots a leg counted against margin, or None with the guard that failed."""
    if margin_fraction(evidence) is None:
        return None, "not an eligible margined book"
    block, risk = evidence.margined_book, evidence.risk if isinstance(evidence.risk, dict) else {}
    margin = float(block["margin_per_lot_inr"])
    lots = _opt_float(block.get("lots_per_leg"))
    legs, book = evidence.instruments_held, evidence.gross_notional
    if not legs or not book:
        return None, "gross_notional and instruments_held are needed"
    if lots is None or lots < MIN_POSITION_UNITS_PER_LEG or lots * margin * legs > book * (1 + 1e-9):
        return None, f"lots_per_leg {lots} must be >= {MIN_POSITION_UNITS_PER_LEG:.0f} and fit the book's margin"
    if risk.get("capital_basis") != "margin":
        return None, "drawdown not declared on margin capital (risk.capital_basis)"
    start, end = str(block.get("sample_start") or ""), str(block.get("sample_end") or "")
    if not (start and end and start <= MARGINED_CRASH_WINDOW[0] and end >= MARGINED_CRASH_WINDOW[1]):
        return None, f"sample {start or '?'} -> {end or '?'} does not span {MARGINED_CRASH_WINDOW[0]} -> {MARGINED_CRASH_WINDOW[1]}"
    return book / margin / legs, f"INR {margin:,.0f} margin a lot, {lots:.0f} lots a leg held"


def era_difference_test(era: dict, early_t: float, late_t: float) -> tuple[bool, float, float] | None:
    """Gate defect #14 (approved by Head of Trading, 2026-09-17): is the effect
    STABLE across eras, rather than separately significant in each?

    The old rule -- the weaker era must reach MIN_ERA_T on its own -- is a power
    test. Halving a sample divides each half's t by ~sqrt(2), so a perfectly
    constant effect at A2's overall t of ~3.1 passed it 33-38% of the time, and
    two random halves of the same liquid-500 drew opposite verdicts while their
    excesses did not differ (`momentum_era_forensics.py`).

    Stable means three things together:
      * both eras positive -- a sign flip is still a failure;
      * the effect EXISTS: both eras pooled reach t >= MIN_ERA_T. Without this
        the change would be a loosening, since two null eras differ by nothing;
      * the eras do not DIFFER: Welch |t| < MIN_ERA_T on early - late.

    Each era's standard deviation is recovered exactly from its recorded mean,
    t and n, so no document needs re-running. Returns None -- keep the old rule
    -- when either era lacks `mean_bps` or `n_periods`, or reports a zero t or
    too few periods to recover a variance: a document keeps the rule it was
    judged under.
    """
    early = era.get("early") or {}
    late = era.get("late") or {}
    m_e, m_l = _opt_float(early.get("mean_bps")), _opt_float(late.get("mean_bps"))
    n_e, n_l = _opt_float(early.get("n_periods")), _opt_float(late.get("n_periods"))
    if None in (m_e, m_l, n_e, n_l) or n_e < 2 or n_l < 2 or early_t == 0.0 or late_t == 0.0:
        return None
    s_e = abs(m_e) * math.sqrt(n_e) / abs(early_t)
    s_l = abs(m_l) * math.sqrt(n_l) / abs(late_t)
    se_diff = math.sqrt(s_e ** 2 / n_e + s_l ** 2 / n_l)
    total = n_e + n_l
    pooled_mean = (n_e * m_e + n_l * m_l) / total
    pooled_var = ((n_e - 1) * s_e ** 2 + (n_l - 1) * s_l ** 2
                  + n_e * (m_e - pooled_mean) ** 2 + n_l * (m_l - pooled_mean) ** 2) / (total - 1)
    if se_diff <= 0.0 or pooled_var <= 0.0:
        return None
    diff_t = (m_e - m_l) / se_diff
    pooled_t = pooled_mean / math.sqrt(pooled_var / total)
    ok = early_t > 0.0 and late_t > 0.0 and pooled_t >= MIN_ERA_T and abs(diff_t) < MIN_ERA_T
    return ok, pooled_t, diff_t


def evaluate_gates(evidence: CandidateEvidence, deflated: dict) -> list[Gate]:
    gates: list[Gate] = []

    # 1. Net-of-cost edge, against a hurdle that scales with the holding period.
    if evidence.net_edge_bps is None:
        gates.append(Gate("net_edge_bps", False, "backtest did not report net_edge_bps (net of the full cost stack)"))
    else:
        required, basis = required_net_edge_bps(evidence.holding_period_minutes, margin_fraction(evidence))
        ok = evidence.net_edge_bps > required
        gates.append(Gate("net_edge_bps", ok,
                          f"{evidence.net_edge_bps:.2f} bps vs required >{required:.2f} ({basis})"))

    # 2. Multiple-testing correction: the deflated Sharpe corrects for picking the
    # best of N configurations WITHIN one strategy. Its benchmark comes from the
    # dispersion of that strategy's trials under a COMMON NULL, which is why the
    # pool is the strategy: pooling every study in the repo estimated a dispersion
    # driven by real differences in cost drag and instrument class rather than by
    # luck, and produced a benchmark Sharpe of 8.14. There is no correction ACROSS
    # strategies (MFT-185): each is judged on its own evidence.
    #
    # A strategy of ONE has a benchmark of exactly 0.0 and any positive Sharpe
    # passes. That is a mechanical bypass rather than a result, and it is
    # reachable simply by giving a document a new label: the pit re-run of
    # `a8pead_h5_graded_neutral` fails at P = 0.8198 inside A8's own thirteen
    # trials and passes at P = 1.0000 relabelled, on identical evidence. A document
    # that confirms or re-slices another cell must therefore declare its lineage,
    # and `rank_candidates` pools it with its parent. Silence is safe here only
    # because a document WITHOUT `confirms` is claiming to be an independent
    # hypothesis; a document naming a parent that is not in the corpus fails this
    # gate rather than falling back to its own small pool, which would be the
    # permissive default the gate set exists to refuse.
    if deflated.get("lineage_error"):
        gates.append(Gate("deflated_sharpe", False, str(deflated["lineage_error"])))
    else:
        probability = float(deflated.get("deflated_probability", 0.0))
        benchmark = float(deflated.get("benchmark_sharpe_from_selection_bias", 0.0))
        required = float(deflated.get("required_probability", MIN_DEFLATED_PROBABILITY))
        pooled_with = deflated.get("pooled_with_parent")
        lineage = (f", pooled with parent {pooled_with!r} which this document declares "
                   f"it confirms" if pooled_with else "")
        gates.append(Gate(
            "deflated_sharpe",
            probability >= required,
            f"P(true Sharpe > selection-bias benchmark {benchmark:.3f}) = {probability:.4f}, "
            f"required >={required:.5f}, across "
            f"{deflated.get('n_trials_screened', 0)} trials of strategy "
            f"{deflated.get('strategy', 'unknown')!r}{lineage}"
            + (f"; Sharpe basis: {deflated['sharpe_basis']}" if deflated.get("sharpe_basis") else ""),
        ))

    # 3. Purged walk-forward CV with an embargo.
    if not evidence.purged:
        gates.append(Gate("purged_walk_forward", False, "walk_forward.purged is not true; plain k-fold leaks across adjacent bars"))
    elif evidence.embargo_bars is None or evidence.embargo_bars < MIN_EMBARGO_BARS:
        gates.append(Gate("purged_walk_forward", False, f"embargo_bars={evidence.embargo_bars}, required >={MIN_EMBARGO_BARS}"))
    elif evidence.train_sharpe is None or evidence.test_sharpe is None:
        gates.append(Gate("purged_walk_forward", False, "walk_forward is missing train_sharpe/test_sharpe"))
    elif evidence.train_sharpe <= 0.0:
        gates.append(Gate("purged_walk_forward", False, f"train_sharpe={evidence.train_sharpe:.3f} is not positive"))
    else:
        retained = evidence.test_sharpe / evidence.train_sharpe
        ok = retained >= (1.0 - MAX_WALK_FORWARD_DECAY)
        gates.append(Gate("purged_walk_forward", ok, f"test/train Sharpe = {retained:.3f}, required >={1.0 - MAX_WALK_FORWARD_DECAY:.2f}"))

    # 4. Sample size: enough decisions, over enough calendar time.
    if evidence.n_observations is None:
        gates.append(Gate("sample_size", False, "backtest did not report n_observations"))
    elif evidence.n_observations < MIN_OBSERVATIONS:
        gates.append(Gate("sample_size", False,
                          f"{evidence.n_observations} observations vs required >={MIN_OBSERVATIONS}"))
    elif evidence.test_span_years is None:
        # Documents predating the field keep the rule they were judged under, so
        # no recorded verdict moves without the study being re-run.
        ok = evidence.n_observations >= LEGACY_MIN_OBSERVATIONS
        gates.append(Gate("sample_size", ok,
                          f"{evidence.n_observations} observations vs required "
                          f">={LEGACY_MIN_OBSERVATIONS} (test_span_years not reported, so the "
                          "count-only rule this document was written under still applies)"))
    elif evidence.test_span_years >= MIN_TEST_SPAN_YEARS:
        gates.append(Gate("sample_size", True,
                          f"{evidence.n_observations} observations over "
                          f"{evidence.test_span_years:.1f} out-of-sample years, required "
                          f">={MIN_OBSERVATIONS} over >={MIN_TEST_SPAN_YEARS:.0f} years"))
    elif evidence.test_span_years < MIN_TEST_SPAN_YEARS_FLOOR:
        # The floor has no appeal: below a year there is no amount of trading that
        # makes the sample cover enough calendar time to have been tested.
        gates.append(Gate("sample_size", False,
                          f"{evidence.test_span_years:.2f} out-of-sample years is below the "
                          f"{MIN_TEST_SPAN_YEARS_FLOOR:.0f}-year floor, which "
                          f"{evidence.n_observations} observations cannot substitute for"))
    else:
        # Between the floor and the full span, the alternate route is open -- but
        # only on DISTINCT DECISION DATES, and only if the document reported them.
        dates = evidence.independent_observations
        if dates is None or dates <= 0:
            gates.append(Gate("sample_size", False,
                              f"{evidence.test_span_years:.1f} out-of-sample years is short of "
                              f"{MIN_TEST_SPAN_YEARS:.0f}, and independent_observations was not "
                              "reported, so the decision-date route is unavailable"))
        else:
            ok = dates >= MIN_DECISION_DATES_SHORT_SPAN
            gates.append(Gate("sample_size", ok,
                              f"{dates} distinct decision dates over "
                              f"{evidence.test_span_years:.1f} out-of-sample years; short of the "
                              f"{MIN_TEST_SPAN_YEARS:.0f}-year span, so the decision-date route "
                              f"applies and requires >={MIN_DECISION_DATES_SHORT_SPAN}"))

    # 5. Signal half-life must match the holding period.
    if evidence.signal_half_life_minutes is None or evidence.holding_period_minutes is None:
        gates.append(Gate("signal_half_life", False, "missing signal_half_life_minutes and/or holding_period_minutes"))
    else:
        # Holding materially beyond the half-life means trading a signal that has
        # already decayed; holding far below it wastes the edge on costs.
        ok = evidence.holding_period_minutes <= 2.0 * evidence.signal_half_life_minutes
        gates.append(Gate(
            "signal_half_life",
            ok,
            f"holding {evidence.holding_period_minutes:.1f}min vs half-life {evidence.signal_half_life_minutes:.1f}min "
            f"(required holding <= 2x half-life)",
        ))

    # 6. Capacity.
    # Not "was capacity reported" but "is the reported capacity survivable". The
    # previous version passed on capacity_inr > 0, so A2b cleared this gate with
    # INR 7,242 of capacity against a INR 50M book -- a strategy that cannot
    # absorb a single order was being called tradable.
    if evidence.capacity_inr is None or evidence.capacity_inr <= 0.0:
        gates.append(Gate("capacity", False, "backtest did not report capacity_inr"))
    elif evidence.gross_notional is None or evidence.gross_notional <= 0.0:
        gates.append(Gate("capacity", False,
                          f"capacity INR {evidence.capacity_inr:,.0f} reported, but the backtest did "
                          "not report gross_notional, so there is nothing to judge it against"))
    elif evidence.instruments_held:
        # Exact: the book puts gross/K through each of K legs.
        #
        # WHICH capacity figure is compared is the substance of this gate. The
        # strict minimum over every leg describes the book's single worst name,
        # not the book, and it penalises breadth -- a 300-name book is likelier to
        # contain one thin name than a 30-name one, so diversifying scores worse.
        # A broad book is therefore judged on `capacity_trimmed_inr`, which allows
        # the thinnest decile of legs to be undeliverable; a narrow one keeps the
        # strict minimum, because with ten legs a "decile" is one leg and trimming
        # it changes the strategy. Documents predating the field fall back to the
        # strict figure, so no recorded result is silently rescored.
        per_leg = evidence.gross_notional / evidence.instruments_held
        broad = (evidence.capacity_trimmed_inr is not None
                 and (evidence.capacity_legs_measured or 0) >= MIN_LEGS_FOR_TRIMMED_CAPACITY)
        measured = evidence.capacity_trimmed_inr if broad else evidence.capacity_inr
        trimmed = evidence.capacity_untradable_fraction or 0.0
        basis = (f"thinnest leg after trimming the least tradable {trimmed:.0%} of "
                 f"{evidence.capacity_legs_measured} legs"
                 if broad else "thinnest of every leg")
        ok = measured >= per_leg
        gates.append(Gate("capacity", ok,
                          f"capacity INR {measured:,.0f} per leg vs INR {per_leg:,.0f} "
                          f"required (INR {evidence.gross_notional:,.0f} book over "
                          f"{evidence.instruments_held} legs; {basis}"
                          + (f", worked over {evidence.capacity_execution_days} sessions"
                             if (evidence.capacity_execution_days or 1) > 1 else "")
                          + (f"; strict minimum INR {evidence.capacity_inr:,.0f})" if broad else ")")))
    else:
        required = MIN_CAPACITY_FRACTION_OF_BOOK * evidence.gross_notional
        ok = evidence.capacity_inr >= required
        gates.append(Gate("capacity", ok,
                          f"capacity INR {evidence.capacity_inr:,.0f} vs INR {required:,.0f} required "
                          f"({MIN_CAPACITY_FRACTION_OF_BOOK:.0%} of a INR {evidence.gross_notional:,.0f} "
                          "book; instruments_held not reported, so the exact per-leg test is unavailable)"))

    # 6b. Position granularity -- gate defect #12, see the constant above.
    #
    # Scored ONLY when the document reports the field. A document predating it
    # keeps the nine gates it was judged under, because this repo's rule is that a
    # study must be RE-RUN to be re-scored -- and unlike gate defect #3 this needs
    # a measurement nothing has recorded, so it cannot be applied retroactively
    # without moving verdicts no one re-measured. `build_evidence_document` derives
    # it for every study that re-runs, so the omission is not a loophole a new
    # study can take on purpose.
    margined_units, margined_basis = margined_granularity(evidence)
    if margined_units is not None:
        gates.append(Gate(
            "position_granularity", margined_units >= MIN_POSITION_UNITS_PER_LEG,
            f"margined book (MFT-221): the book's margin buys {margined_units:,.1f} lots a leg "
            f"({margined_basis}); {MIN_POSITION_UNITS_PER_LEG:.0f} required; drawdown on margin "
            "capital and the 2020 crash in sample"))
    elif (minimum := evidence.min_position_inr or (
            _opt_float(evidence.margined_book.get("notional_per_lot_inr"))
            if isinstance(evidence.margined_book, dict) else None)) and minimum > 0.0:
        # A margined book whose guards fail falls back to the notional rule, on
        # its declared notional a lot when min_position_inr is absent.
        note = ("" if evidence.margined_book is None
                else f"; margined-book rule not applied: {margined_basis}")
        if evidence.gross_notional and evidence.instruments_held:
            per_leg = evidence.gross_notional / evidence.instruments_held
            units = per_leg / minimum
            affordable = evidence.gross_notional / minimum
            gates.append(Gate(
                "position_granularity",
                units >= MIN_POSITION_UNITS_PER_LEG,
                f"INR {per_leg:,.0f} per leg buys {units:,.1f} of the smallest position "
                f"the instrument can express (INR {minimum:,.0f}"
                + (f", {evidence.min_position_basis}" if evidence.min_position_basis else "")
                + f"); {MIN_POSITION_UNITS_PER_LEG:.0f} required so whole-unit rounding stays "
                f"under 10%. This book affords {affordable:,.0f} such positions against "
                f"{evidence.instruments_held} legs{note}"))
        else:
            gates.append(Gate("position_granularity", False,
                              f"min_position_inr INR {minimum:,.0f} reported, but "
                              f"gross_notional and instruments_held are needed to judge it{note}"))

    # 7. Point-in-time data.
    gates.append(Gate(
        "point_in_time",
        evidence.point_in_time,
        "point_in_time_data attested" if evidence.point_in_time
        else "point_in_time_data not attested; back-adjusted prices carry lookahead in absolute levels",
    ))

    # 8. Beats an equal-weighted hold of its own universe.
    #
    # A2c is the whole reason this exists. A2b scored a 500-name equal-weighted
    # momentum book against NIFTY 50, measured a realised beta of +0.046, and
    # called the remainder market-neutral alpha. The universe itself returned
    # +17.17%/yr against the index's +8.59% at a beta of only 1.08, so ~860 bps a
    # year of size-and-breadth premium the book merely inherited was being
    # reported as selection. An index is not the benchmark for a book that picks
    # from a universe; a passive hold of that universe is.
    #
    # An explicit caller assertion, like point_in_time_data: a dollar-neutral book
    # has no meaningful passive-hold comparison, and only the study author knows
    # which construction was run. Silence fails, because silence is what produced
    # A2b.
    benchmark = evidence.universe_benchmark
    if not isinstance(benchmark, dict):
        gates.append(Gate("universe_benchmark", False,
                          "backtest did not state whether an own-universe benchmark applies; "
                          "scoring a long-only book against an index credits it with returns it "
                          "inherited (A2c measured this at ~860 bps/yr)"))
    elif not benchmark.get("applicable", True):
        gates.append(Gate("universe_benchmark", True,
                          f"declared not applicable: {benchmark.get('reason') or 'no reason given'}"))
    else:
        excess = _opt_float(benchmark.get("excess_annual_bps"))
        t_stat = _opt_float(benchmark.get("t_stat"))
        # An event book is flat between seasons and the benchmark never is, so
        # comparing them over every session charges the strategy for the days it
        # was not playing. Where the study reports its exposure and an
        # exposure-matched excess, the comparison is made over the sessions the
        # book actually held something -- which is a question about SELECTION,
        # the thing this gate exists to test. The always-invested figure is still
        # reported beside it, so a book cannot hide poor deployment behind a good
        # headline.
        exposed = _opt_float(benchmark.get("book_exposed_fraction"))
        matched = _opt_float(benchmark.get("excess_annual_bps_while_exposed"))
        matched_t = _opt_float(benchmark.get("t_stat_while_exposed"))
        if excess is None or t_stat is None:
            gates.append(Gate("universe_benchmark", False,
                              "benchmark declared applicable but excess_annual_bps/t_stat not reported"))
        elif matched is not None and matched_t is not None and exposed is not None:
            ok = matched > 0.0 and matched_t >= MIN_BENCHMARK_T
            gates.append(Gate("universe_benchmark", ok,
                              f"{matched:+.1f} bps/yr over an equal-weighted hold of its own "
                              f"universe while invested, t = {matched_t:+.2f}, required >0 bps at "
                              f"t >= {MIN_BENCHMARK_T} (invested {exposed:.0%} of sessions; "
                              f"unadjusted {excess:+.1f} bps/yr at t = {t_stat:+.2f})"))
        else:
            ok = excess > 0.0 and t_stat >= MIN_BENCHMARK_T
            gates.append(Gate("universe_benchmark", ok,
                              f"{excess:+.1f} bps/yr over an equal-weighted hold of its own universe, "
                              f"t = {t_stat:+.2f}, required >0 bps at t >= {MIN_BENCHMARK_T}"))

    # 9. Era stability. Does the effect exist in both halves of the sample, or
    # only in one?
    #
    # This gate exists because A8 reached 7/8 failing only point_in_time, which
    # means fixing survivorship would have promoted it -- while A8b had already
    # shown its drift lives almost entirely after 2020. Every other gate was
    # satisfied by a candidate whose effect covers half its own sample.
    era = evidence.era_stability
    if not isinstance(era, dict):
        gates.append(Gate("era_stability", False,
                          "backtest did not report whether the effect holds in both halves of "
                          "its sample; the purged walk-forward cannot answer this, because it "
                          "reserves the first half for training and never tests it"))
    elif not era.get("applicable", True):
        gates.append(Gate("era_stability", True,
                          f"declared not applicable: {era.get('reason') or 'no reason given'}"))
    else:
        early_t = _opt_float((era.get("early") or {}).get("t_stat"))
        late_t = _opt_float((era.get("late") or {}).get("t_stat"))
        if early_t is None or late_t is None:
            gates.append(Gate("era_stability", False,
                              "era_stability declared applicable but early/late t_stat not reported"))
        else:
            stable = era_difference_test(era, early_t, late_t)
            if stable is not None:
                ok, pooled_t, diff_t = stable
                gates.append(Gate("era_stability", ok,
                                  f"early t = {early_t:+.2f}, late t = {late_t:+.2f}; both eras must "
                                  f"be positive, the pooled effect must reach t >= {MIN_ERA_T} "
                                  f"(reads {pooled_t:+.2f}) and the eras must not differ, "
                                  f"|Welch t| < {MIN_ERA_T} (reads {diff_t:+.2f}) "
                                  f"({era.get('statistic') or 'statistic not named'}; gate defect #14)"))
            else:
                # A document without per-era means and counts keeps the rule it
                # was judged under.
                weaker, stronger = sorted((early_t, late_t))
                ok = weaker >= MIN_ERA_T
                gates.append(Gate("era_stability", ok,
                                  f"early t = {early_t:+.2f}, late t = {late_t:+.2f}; the weaker era "
                                  f"must reach t >= {MIN_ERA_T} and reads {weaker:+.2f} "
                                  f"({era.get('statistic') or 'statistic not named'})"))


    # 12-13. MFT-168 option A (approved 2026-09-27): drawdown and cost stress.
    gates.extend(evaluate_risk_cost_gates(evidence, deflated))
    return gates


# MFT-153 (approved 2026-09-26, option A): the pilot tier. A candidate passing every
# gate but deflated_sharpe may run at its TESTED size under stops. This computes
# eligibility BESIDE the recommendation and never replaces it: nothing becomes
# PAPER_TRADE here, and the research gates are unchanged. Registration still needs
# the MFT-022 evidence pack, approved by the Head of Trading, and the MFT-102
# held-basket sessions -- those are checked there, not here.
PILOT_MIN_PROBABILITY = 0.90
PILOT_STAGE2_PROBABILITY = 0.98
PILOT_STAGE2_FORWARD_MONTHS = 24
PILOT_BOOK_INR = 5_000_000  # the tested size; a shrunk book is a different strategy
FORWARD_HOLDOUT_ROOT = Path("intelligence/agents/reports")
FORWARD_STATUS_MAX_AGE_DAYS = 7


def forward_holdout_dir(alpha_name: str, root: Path = FORWARD_HOLDOUT_ROOT) -> Path | None:
    """The frozen forward holdout declared for this candidate, if any."""
    for protocol in sorted(Path(root).glob("*forward_holdout*/protocol.json")):
        data = read_json(str(protocol), {}) or {}
        if data.get("alpha_name") == alpha_name and data.get("status") == "FROZEN_FORWARD_HOLDOUT":
            return protocol.parent
    return None


def forward_screen(evidence: CandidateEvidence, gates: list[Gate]) -> dict:
    """MFT-181: honesty and tradability decide whether forward capture may start."""
    scored = {g.name: g.passed for g in gates}
    checks = {name: scored.get(name, False) for name in (
        "point_in_time", "net_edge_bps", "capacity", "position_granularity", "sample_size")}
    benchmark = evidence.universe_benchmark or {}
    excess = _opt_float(benchmark.get("excess_annual_bps_while_exposed"
                                    if benchmark.get("excess_annual_bps_while_exposed") is not None
                                    else "excess_annual_bps"))
    checks["positive_universe_estimate"] = (
        bool(benchmark.get("reason")) if benchmark.get("applicable") is False
        else excess is not None and math.isfinite(excess) and excess > 0)
    era = evidence.era_stability or {}
    for half in ("early", "late"):
        mean = _opt_float((era.get(half) or {}).get("mean_bps"))
        checks[f"positive_{half}_era_estimate"] = mean is not None and math.isfinite(mean) and mean > 0
    # The approved forward rule does not waive MFT-168 safety/cost checks.
    checks.update({name: scored[name] for name in ("drawdown", "cost_stress") if name in scored})
    return {"passed": all(checks.values()), "checks": checks,
            "failed_checks": [name for name, passed in checks.items() if not passed],
            "advisory_failed_gates": [g.name for g in gates if not g.passed and g.name not in checks]}


def forward_assessment(evidence: CandidateEvidence, gates: list[Gate], manifest: dict | None = None,
                       *, judgements: Path | None = None, now: datetime | None = None) -> dict:
    from data.research.forward_ledger import JUDGEMENTS, assess
    screen = forward_screen(evidence, gates)
    base = {"screen": screen, "paper_eligible": False, "orders_emitted": 0,
            "requires_your_approval": True}
    if not manifest or not manifest.get("forward_ledger"):
        return {**base, "status": "REGISTRATION_REQUIRED" if screen["passed"] else "SCREEN_FAILED"}
    out = Path(manifest["forward_ledger"])
    if not (out / "promotion_protocol.json").is_file():
        return {**base, "status": "ACCUMULATING", "mode": "legacy_observation_only",
                "completed_decisions": 0, "promotion_evidence_complete": False,
                "reason": "MFT-181 timing, cost and named protocol amendment are not recorded"}
    try:
        result = assess(out, judgements=judgements or JUDGEMENTS, now=now)
        if result["alpha_name"] != evidence.name:
            raise ValueError("Forward protocol belongs to another candidate")
        if result["paper_eligible"]:
            from data.research.forward_ledger import timestamp
            age = timestamp(now or datetime.now(timezone.utc)) - timestamp(result["latest_mark_at"])
            if age.total_seconds() < 0 or age > timedelta(days=FORWARD_STATUS_MAX_AGE_DAYS):
                return {**base, **result, "status": "STALE_FORWARD_EVIDENCE", "paper_eligible": False}
        return {**base, **result}
    except (ValueError, KeyError, TypeError, OSError, OverflowError) as error:
        return {**base, "status": "BLOCKED_FORWARD_EVIDENCE", "reason": str(error)}


def pilot_assessment(evidence: CandidateEvidence, deflated: dict, failed_gates: list[str],
                     root: Path = FORWARD_HOLDOUT_ROOT, now: datetime | None = None) -> dict:
    probability = float(deflated.get("deflated_probability", 0.0))
    # MFT-168: the pilot floor is read at the 10 bps/side cost stress too.
    stressed = stressed_deflated_probability(evidence, deflated)
    if stressed is not None:
        probability = min(probability, stressed)
    holdout = forward_holdout_dir(evidence.name, root)
    status = read_json(str(holdout / "status.json"), {}) if holdout else {}
    stop = read_json(str(holdout / "relative_stop.json"), {}) if holdout else {}
    fresh = False
    if status.get("source_hashes_verified") is True and status.get("generated_at"):
        # MFT-232: a malformed or future stamp fails this one check, not the whole ranking.
        try:
            stamped = datetime.fromisoformat(str(status["generated_at"]))
        except ValueError:
            stamped = None
        if stamped is not None:
            if stamped.tzinfo is None:
                stamped = stamped.replace(tzinfo=timezone.utc)
            age = (now or datetime.now(timezone.utc)) - stamped
            fresh = timedelta(0) <= age <= timedelta(days=FORWARD_STATUS_MAX_AGE_DAYS)
    checks = {
        "every_gate_but_deflated_sharpe": set(failed_gates) <= {"deflated_sharpe"},
        "deflated_probability_at_least_0_90_per_observation": probability >= PILOT_MIN_PROBABILITY and str(
            deflated.get("sharpe_basis", "")).startswith("per observation"),
        "bounded_failure_mode_long_only": evidence.leg == "longonly",
        "frozen_forward_holdout_running": holdout is not None and fresh,
    }
    months = int(stop.get("decisions_used") or 0)
    excess = float(stop.get("cumulative_book_net") or 0.0) - float(stop.get("cumulative_universe") or 0.0)
    if not all(checks.values()):
        verdict, stage = "NOT_ELIGIBLE", None
    elif stop.get("status") == "BREACHED":
        # The edge test failed: freeze and recommend exit. The Head of Trading
        # decides; liquidation is only ever the explicit portfolio flatten.
        verdict, stage = "FROZEN_RECOMMEND_EXIT", None
    else:
        verdict = "PILOT_ELIGIBLE"
        if probability >= float(deflated.get("required_probability", 1.0)):
            stage = "full"
        elif (probability >= PILOT_STAGE2_PROBABILITY and months >= PILOT_STAGE2_FORWARD_MONTHS and excess > 0):
            stage = "stage2"
        else:
            stage = "pilot"
    return {
        "status": verdict,
        "checks": checks,
        "stage_eligible": stage,
        "book_inr_at_pilot": PILOT_BOOK_INR,
        "forward_holdout": str(holdout) if holdout else None,
        "forward_decisions": months,
        "forward_excess": round(excess, 5),
        "relative_stop_status": stop.get("status"),
        "stage_change_requires": "Head of Trading sign-off by name and an MFT-046 record (MFT-153)",
        "still_required_before_capital": ["MFT-102 held-basket paper sessions", "MFT-022 evidence pack approved "
                                          "against PILOT_ELIGIBLE", "MFT-155 holdings reconciliation",
                                          "MFT-093..096 regulatory items"],
        "requires_your_approval": True,
    }


def recommend(gates: list[Gate]) -> str:
    """PAPER_TRADE requires every gate. There is no partial credit: a candidate
    that clears six gates and fails the cost gate is not 'almost ready', it is
    unprofitable."""
    if all(gate.passed for gate in gates):
        return "PAPER_TRADE"
    return "MORE_RESEARCH" if sum(gate.passed for gate in gates) >= len(gates) - 2 else "REJECT"


@dataclass(frozen=True)
class _TrialPool:
    pool_sharpes: list[float]
    lineage_error: str | None = None
    pooled_with_parent: str | None = None


def pool_key(label: str) -> str:
    """MFT-204: trials pool by STRATEGY FOLDER, not by the label a study writes.
    A folder lists every label of one signal family (research/strategies/), so a
    relabelled cousin cannot escape its family's benchmark. A label no folder
    claims pools alone (test_strategies.py fails on such a document)."""
    from strategies import slug_for_pool  # research/ is on the path in tests and ops scripts

    return slug_for_pool(label) or label


def _resolve_trial_pool(
    evidence: CandidateEvidence,
    strategies: dict[str, list[float]],
    strategy_of: dict[str, str],
) -> _TrialPool:
    """The trial pool one candidate is measured against for the deflated Sharpe.

    Ordinarily `strategies[evidence.strategy]`. A document declaring `confirms` is
    measured against its PARENT's pool instead (see the LINEAGE comment in
    `rank_candidates`), with its own Sharpe appended -- UNLESS it already
    shares its parent's strategy label. `strategies` was built by iterating every
    document in `evidence_list` and appending each one's Sharpe under its own
    strategy, so a confirmation that reuses its parent's strategy string is
    already present once in `strategies[parent_strategy]`; appending its Sharpe a
    second time here would double-count that one trial, inflating the pool
    and overstating how many independent trials this candidate is judged
    against (Copilot review, PR #2).

    Factored out from `rank_candidates` so this can be unit-tested directly
    against synthetic strategies/lineage rather than only through a full
    `research/data/analytics/*.json` corpus on disk.
    """
    if not evidence.confirms:
        return _TrialPool(pool_sharpes=strategies.get(pool_key(evidence.strategy), [evidence.sharpe]))

    parent_strategy = strategy_of.get(evidence.confirms)
    parent_strategy = pool_key(parent_strategy) if parent_strategy is not None else None
    if parent_strategy is None:
        return _TrialPool(
            pool_sharpes=strategies.get(pool_key(evidence.strategy), [evidence.sharpe]),
            lineage_error=(
                f"declares confirms={evidence.confirms!r}, but no document with that "
                f"alpha_name is in the corpus, so the parent's trial pool cannot be "
                f"established. A confirmation is scored against the strategy its "
                f"hypothesis was selected from; without it the benchmark would "
                f"collapse toward zero and this gate would pass on relabelling alone"),
        )

    parent_sharpes = list(strategies.get(parent_strategy, []))
    if pool_key(evidence.strategy) == parent_strategy:
        pool_sharpes = parent_sharpes
    else:
        # Concatenated, never de-duplicated across genuinely different
        # strategies: two different cells can post the same Sharpe, and
        # dropping one would understate the trial count in the direction
        # that makes this gate easier.
        pool_sharpes = parent_sharpes + [evidence.sharpe]
    return _TrialPool(pool_sharpes=pool_sharpes, pooled_with_parent=evidence.confirms)


def contradicting_confirmations(
    evidence: CandidateEvidence,
    gates: list[Gate],
    scored: dict[str, list[Gate]],
    confirms_index: dict[str, list[str]],
    ineligible: set[str] | None = None,
) -> Gate | None:
    """GATE DEFECT #13 -- a FAILED CONFIRMATION DOES NOT DEMOTE ITS PARENT (2026-09-16).

    The ranker scores every document independently, so a candidate keeps its
    verdict no matter what its own confirmation found. That is not hypothetical
    and it has now happened twice:

    * A4 reached 5/7 and stayed there after A4b inverted its sign (+55.04 ->
      -57.62 bps). CLAUDE.md had to say in prose that the repo's best candidate
      was one "which this test says not to believe", because no gate could.
    * `a2mom_12m1_quintile_longonly` reads 10/10 PAPER_TRADE while
      `a2conf_...` -- its own disjoint-universe confirmation, on 1,480 names it
      was never searched over -- FAILS `era_stability`, the single gate whose
      pass made it promotable and which it had cleared by 0.12.

    This is gate defect #9's situation a third time: the set recommends promoting
    something already known not to replicate. So a confirmation that fails a gate
    its parent PASSED is a failing gate on the parent.

    Scored only where a confirmation EXISTS. Silence is not a failure here -- an
    unconfirmed candidate is a different and lesser problem than a contradicted
    one, and making silence fail would move every recorded verdict in a corpus
    that holds two confirmations. It is deliberately NOT symmetric: a
    confirmation that passes everything adds no gate, because replicating once is
    not evidence of promotability on its own.
    """
    passed_here = {gate.name for gate in gates if gate.passed}
    blocked = ineligible or set()
    contradictions: list[str] = []
    for child_name in confirms_index.get(evidence.name, []):
        child_gates = scored.get(child_name) or []
        broken = sorted({gate.name for gate in child_gates
                         if not gate.passed and gate.name in passed_here})
        if broken:
            # Say so when the contradicting document is itself data-quality
            # blocked. It still demotes -- failing closed is this gate set's
            # rule -- but an approver must be able to see that the
            # contradiction came from a document that was never itself cleared.
            note = " (itself data-quality blocked)" if child_name in blocked else ""
            contradictions.append(f"{child_name}{note} fails {', '.join(broken)}")
    if not contradictions:
        return None
    return Gate("confirmation", False,
                "a confirmation of this candidate fails a gate this candidate passes: "
                + "; ".join(contradictions)
                + ". A4b is why this is a gate: A4 stayed above REJECT after its "
                  "confirmation inverted, and only prose recorded the contradiction")


def load_deduped_evidence_corpus(
    directory: str = "research/data/analytics", *, extra_directory: str | Path | None = None,
) -> tuple[list[CandidateEvidence], int]:
    """Load every `backtest_*.json` candidate document, newest-per-`alpha_name`
    only. Extracted from `rank_candidates()` so this is the ONE place the corpus
    is assembled -- the strategy-registry test calls this directly rather
    than re-deriving its own glob/dedup logic, which would risk silently drifting
    from what the ranker itself actually scores.

    Returns (deduped evidence list, count of superseded/older documents dropped).
    """
    # Every document, never a tail: a cap would drop the alphabetically first
    # strategies from the trial pools once the corpus grew past it (MFT-165).
    paths = sorted(Path(directory).glob("backtest_*.json"))
    if extra_directory is not None:
        # A run-local remeasurement replaces the canonical document for the
        # same alpha_name, while the full historical trial pool stays present.
        paths.extend(sorted(Path(extra_directory).glob("backtest_*.json")))
    loaded: list[CandidateEvidence] = []
    for path in paths:
        data = read_json(path, {})
        if isinstance(data, dict):
            loaded.append(load_evidence(data, str(path)))

    # A RE-RUN SUPERSEDES ITS EARLIER DOCUMENT; it is not a second shot at noise.
    # The glob above is by filename, which carries the date, so the same
    # `alpha_name` appears once per run -- and the pit re-run of
    # `a8pead_h5_graded_neutral` was being pooled as a thirteenth trial alongside
    # its own lake twin, against which it was then measured. Accumulating punishes
    # re-measuring a cell more honestly: it raised that strategy's benchmark from
    # 1.1417 to 1.1956 purely because the study was re-run. Paths sort
    # lexicographically and the date is the suffix, so the last one wins.
    newest: dict[str, CandidateEvidence] = {}
    for evidence in loaded:
        newest[evidence.name] = evidence
    evidence_list = list(newest.values())
    superseded = len(loaded) - len(evidence_list)
    return evidence_list, superseded


def portfolio_trial_members(evidence: CandidateEvidence,
                            corpus: dict[str, CandidateEvidence]) -> tuple[list[CandidateEvidence], str | None]:
    """Union the selected components' effective pools under confirmation lineage."""
    names = (evidence.portfolio_study or {}).get("portfolio_of")
    if (not isinstance(names, list) or len(names) < 2
            or any(not isinstance(name, str) or not name.strip() for name in names)
            or len(set(names)) != len(names)):
        return [], "portfolio_of must name at least two distinct components"
    pools: set[str] = set()
    for name in names:
        member = corpus.get(name)
        if member is None or member.portfolio_study is not None or name == evidence.name:
            return [], f"portfolio component {name!r} is missing, nested, or self-referential"
        if member.confirms:
            parent = corpus.get(member.confirms)
            if parent is None or parent.portfolio_study is not None:
                return [], f"portfolio component {name!r} has an unresolved confirmation parent"
            pools.add(parent.strategy)
            # The individual confirmation is one additional trial only when
            # it uses a distinct label. Other documents carrying that label
            # are not automatically a searched family; `_resolve_trial_pool`
            # assigns this confirmation only its parent's family plus itself.
        else:
            pools.add(member.strategy)
    pool = [member for member in corpus.values()
            if member.portfolio_study is None and (member.strategy in pools or member.name in names)]
    return pool, None


def _portfolio_returns(raw: object) -> dict[str, float] | None:
    """Daily fractional returns keyed by ISO date; no silently dropped dates."""
    if not isinstance(raw, dict) or not raw:
        return None
    values: dict[str, float] = {}
    for day, value in raw.items():
        if not isinstance(day, str):
            return None
        try:
            if date.fromisoformat(day).isoformat() != day:
                return None
        except ValueError:
            return None
        number = _opt_float(value)
        if number is None or not math.isfinite(number):
            return None
        values[day] = number
    return values


def _portfolio_era_gate(days: list[str], excess: list[float]) -> Gate:
    """Test equal-length chronological halves of the combined forward excess.

    This is intentionally calculated from the portfolio's reconciled return
    series, never copied from a component's backtest metadata. Daily excesses
    are expressed in bps for the existing era-stability test helper.
    """
    if len(days) != len(excess) or len(excess) < 4:
        return Gate("era_stability", False,
                    "combined forward excess needs at least four aligned daily observations")
    split = len(excess) // 2
    halves = (excess[:split], excess[split:])
    era: dict[str, dict] = {}
    for name, values in zip(("early", "late"), halves):
        if len(values) < 2:
            return Gate("era_stability", False, "each combined era needs at least two observations")
        mean_bps = statistics.mean(values) * 10_000
        spread_bps = statistics.stdev(values) * 10_000
        if not math.isfinite(spread_bps) or spread_bps <= 0:
            return Gate("era_stability", False, f"{name} combined era has no measurable variation")
        t_stat = mean_bps * math.sqrt(len(values)) / spread_bps
        era[name] = {"mean_bps": mean_bps, "n_periods": len(values), "t_stat": t_stat}
    stable = era_difference_test(era, era["early"]["t_stat"], era["late"]["t_stat"])
    if stable is None:
        return Gate("era_stability", False, "combined forward era statistics are incomplete")
    ok, pooled_t, diff_t = stable
    return Gate("era_stability", ok,
                f"combined forward excess early/late t={era['early']['t_stat']:+.2f}/"
                f"{era['late']['t_stat']:+.2f}; pooled t={pooled_t:+.2f}, "
                f"|Welch t|={abs(diff_t):.2f}; each half positive and stable required")


def evaluate_portfolio_gates(evidence: CandidateEvidence, gates: list[Gate],
                             corpus: dict[str, CandidateEvidence],
                             scored: dict[str, list[Gate]], eligible: set[str]) -> list[Gate]:
    """MFT-171: score the declared fixed-weight book and each component separately.

    The first supported sizing rule is fixed capital weights. Daily return maps
    use fractions (0.01 = 1%). Missing declarations or forward returns fail.
    """
    study = evidence.portfolio_study or {}
    names = study.get("portfolio_of")
    _, error = portfolio_trial_members(evidence, corpus)
    # These gates are judged at component allocation, not at the combined book.
    gates = [gate for gate in gates if gate.name not in {
        "net_edge_bps", "capacity", "signal_half_life", "position_granularity",
        "universe_benchmark", "era_stability", "portfolio_correlation"}]
    if error:
        return gates + [
            Gate("portfolio_declaration", False, error),
            Gate("portfolio_components", False, error),
            Gate("portfolio_forward", False, "no valid component declaration"),
            Gate("universe_benchmark", False, "no valid component declaration"),
            Gate("era_stability", False, "no combined forward series to test"),
            Gate("signal_half_life", False, "no valid component declaration"),
            Gate("position_granularity", False, "no valid component declaration"),
            Gate("portfolio_correlation", True, "diagnostic only; no valid component declaration"),
        ]

    weights = study.get("capital_weights")
    holds = study.get("holding_period_minutes")
    book = evidence.gross_notional
    declared = study.get("declared_at")
    try:
        declaration = datetime.fromisoformat(declared)
    except (TypeError, ValueError):
        declaration = None
    valid = (isinstance(weights, dict) and set(weights) == set(names)
             and isinstance(holds, dict) and set(holds) == set(names)
             and study.get("sizing_rule") == "fixed_capital_weights"
             and study.get("rebalance_calendar") in {"daily", "monthly"}
             and book is not None and math.isfinite(book) and book > 0
             and declaration is not None and declaration.tzinfo is not None)
    if valid:
        allocations = {name: _opt_float(weights[name]) for name in names}
        holding = {name: _opt_float(holds[name]) for name in names}
        valid = (all(value is not None and math.isfinite(value) and value > 0
                     for value in (*allocations.values(), *holding.values()))
                 and math.isclose(sum(allocations.values()), 1.0, abs_tol=1e-9))
    else:
        allocations, holding = {}, {}
    gates.append(Gate("portfolio_declaration", valid,
                      "fixed target weights, positive declared holds, daily/monthly rebalance calendar, "
                      "book size and timezone-aware pre-return declaration required"))

    honesty = {"point_in_time", "net_edge_bps", "capacity", "sample_size", "era_stability"}
    broken: list[str] = []
    half_life_broken: list[str] = []
    granularity_broken: list[str] = []
    for name in names:
        member = corpus[name]
        member_gates = {gate.name: gate for gate in scored.get(name, [])}
        missing = sorted(key for key in honesty
                         if key not in member_gates or not member_gates[key].passed)
        if name not in eligible:
            missing.append("candidate_data_quality")
        if missing:
            broken.append(f"{name}: {', '.join(missing)}")
        hold = holding.get(name)
        half_life = member.signal_half_life_minutes
        if (hold is None or half_life is None or not math.isfinite(half_life)
                or half_life <= 0 or hold > 2 * half_life):
            half_life_broken.append(name)
        minimum = member.min_position_inr
        count = member.instruments_held
        if (not valid or minimum is None or not math.isfinite(minimum) or minimum <= 0
                or not count or count <= 0
                or book * allocations[name] / count / minimum < MIN_POSITION_UNITS_PER_LEG):
            granularity_broken.append(name)
    gates.append(Gate("portfolio_components", not broken,
                      "; ".join(broken) if broken else "every component passes honesty gates on its own document"))
    gates.append(Gate("signal_half_life", valid and not half_life_broken,
                      f"declared hold exceeds 2x half-life or is missing: {half_life_broken}"))
    gates.append(Gate("position_granularity", valid and not granularity_broken,
                      f"fewer than {MIN_POSITION_UNITS_PER_LEG:g} units per allocated leg or missing: "
                      f"{granularity_broken}"))

    record = evidence.portfolio_evidence or {}
    component_returns = record.get("component_daily_returns")
    benchmark_returns = record.get("component_daily_benchmark_returns")
    combined = _portfolio_returns(record.get("combined_daily_returns"))
    series_ok = (valid and isinstance(component_returns, dict)
                 and isinstance(benchmark_returns, dict)
                 and set(component_returns) == set(names)
                 and set(benchmark_returns) == set(names) and combined is not None)
    if series_ok:
        returns = {name: _portfolio_returns(component_returns[name]) for name in names}
        benchmarks = {name: _portfolio_returns(benchmark_returns[name]) for name in names}
        days = sorted(combined)
        series_ok = (all(returns[name] is not None and benchmarks[name] is not None
                         and set(returns[name]) == set(days) and set(benchmarks[name]) == set(days)
                         for name in names)
                     and len(days) >= 2
                     and all(date.fromisoformat(day) > max(declaration.date(),
                                                            declaration.astimezone(timezone.utc).date())
                             for day in days)
                     and evidence.n_observations == len(days)
                     and isinstance(evidence.deflation_series, dict)
                     and evidence.deflation_series.get("n") == len(days))
        if series_ok:
            active = dict(allocations)
            weighted_benchmarks: dict[str, float] = {}
            for index, day in enumerate(days):
                if (index == 0 or study["rebalance_calendar"] == "daily"
                        or day[:7] != days[index - 1][:7]):
                    active = dict(allocations)
                measured = sum(active[name] * returns[name][day] for name in names)
                if (measured <= -1 or any(returns[name][day] < -1 for name in names)
                        or not math.isclose(combined[day], measured, abs_tol=1e-10, rel_tol=1e-8)):
                    series_ok = False
                    break
                weighted_benchmarks[day] = sum(
                    active[name] * benchmarks[name][day] for name in names)
                active = {name: active[name] * (1 + returns[name][day]) / (1 + measured)
                          for name in names}
        if series_ok:
            observations = [combined[day] for day in days]
            spread = statistics.stdev(observations)
            series = evidence.deflation_series
            moments = (
                (statistics.mean(observations) / spread, _opt_float(series.get("sharpe"))),
                (spread, _opt_float(series.get("std_per_observation"))),
                (sample_skewness(observations), _opt_float(series.get("skewness"))),
                (sample_kurtosis(observations), _opt_float(series.get("kurtosis"))),
            )
            series_ok = (spread > 0 and series.get("basis") == "portfolio daily returns"
                         and all(reported is not None and math.isfinite(reported)
                                 and math.isclose(actual, reported, rel_tol=1e-6, abs_tol=1e-8)
                                 for actual, reported in moments))
    gates.append(Gate("portfolio_forward", series_ok,
                      "aligned daily returns must follow the declaration and reconcile to "
                      "the declared rebalance calendar; counts and moments must match the deflation series"))
    if not series_ok:
        gates.append(Gate("universe_benchmark", False, "weighted component benchmark cannot be verified"))
        gates.append(Gate("era_stability", False, "combined forward series unavailable for era stability"))
        gates.append(Gate("portfolio_correlation", True,
                          "diagnostic only; correlation unavailable because aligned component returns failed validation"))
        return gates

    excess = [combined[day] - weighted_benchmarks[day] for day in days]
    spread = statistics.stdev(excess)
    t_stat = statistics.mean(excess) * math.sqrt(len(excess)) / spread if spread > 0 else None
    annual_bps = statistics.mean(excess) * 252 * 10000
    benchmark_ok = t_stat is not None and annual_bps > 0 and t_stat >= MIN_BENCHMARK_T
    gates.append(Gate("universe_benchmark", benchmark_ok,
                      f"weighted own-universe excess {annual_bps:+.1f} bps/year, "
                      f"t={t_stat}; required positive and t>={MIN_BENCHMARK_T}"))
    gates.append(_portfolio_era_gate(days, excess))
    correlations: dict[str, float | None] = {}
    for index, left in enumerate(names):
        for right in names[index + 1:]:
            a = [returns[left][day] for day in days]
            b = [returns[right][day] for day in days]
            correlations[f"{left}|{right}"] = (round(statistics.correlation(a, b), 6)
                                                if statistics.stdev(a) > 0 and statistics.stdev(b) > 0
                                                else None)
    record["pairwise_correlation"] = correlations
    record["weighted_benchmark"] = {"excess_annual_bps": round(annual_bps, 3), "t_stat": t_stat}
    gates.append(Gate("portfolio_correlation", True,
                      f"diagnostic only; pairwise overlapping-return correlations: {correlations}; "
                      "no diversification credit is assumed"))
    return gates


def cell_data_quality(evidence: CandidateEvidence, manifest: dict, scoped_quality: dict) -> tuple[bool, dict]:
    """MFT-185: a cell with a manifest is judged on its own data-quality route only;
    the platform-wide verdict neither blocks nor admits it. Fails closed."""
    route = (manifest.get("data_quality") or {}).get("route")
    if manifest.get("data_quality_hold"):
        return False, {"route": "cell", "reason": f"held: {manifest['data_quality_hold']}"}
    if route == "candidate_scoped_pit":
        allowed, row = candidate_scoped_promotion_allowed(evidence, scoped_quality)
        return allowed, {"route": "cell:candidate_scoped_pit", **row}
    if route == "historical_lake":
        dq = manifest["data_quality"]
        report = read_json(dq.get("report", ""), {})
        allowed = (report.get("scope") == "cell" and alpha_promotion_allowed(report)
                   and report.get("instruments_file") == dq.get("instruments_file"))
        return allowed, {"route": "cell:historical_lake", "report": dq.get("report"),
                         "classification": report.get("classification", "MISSING"),
                         "alpha_allowed": allowed, "reason": report.get("reason", "no scoped report")}
    return False, {"route": "cell", "reason": f"unknown data-quality route {route!r}"}


def rank_candidates(*, report_path: str | Path | None = None, emit_log: bool = True,
                    strategy: str | None = None, cell: str | None = None,
                    extra_evidence_dir: str | Path | None = None) -> list[dict]:
    """`strategy` (a slug from research/strategies/) ranks only that strategy's
    documents. Nothing crosses strategies, so its rows equal the same rows of the
    full ranking (tests/unit/test_strategies.py); it just writes its own report.
    `cell` (an alpha_name in that strategy) keeps only that cell's row; the cell is
    still deflated against its whole pool."""
    if report_path is None:
        report_path = ("intelligence/agents/proposals/ranked_candidates.json" if strategy is None
                       else f"intelligence/agents/proposals/ranked_{cell or strategy}.json")
    data_quality = current_data_quality()
    evidence_list, superseded = load_deduped_evidence_corpus(extra_directory=extra_evidence_dir)
    if strategy is not None:
        from strategies import pools_for  # research/ is on the path in tests and ops scripts

        pools = pools_for(strategy)
        evidence_list = [e for e in evidence_list if e.strategy in pools]
    globally_allowed = alpha_promotion_allowed(data_quality)
    scoped_quality = current_candidate_data_quality()
    scoped_assessments: dict[str, dict] = {}
    eligible_names: set[str] = set()
    from strategies import cell_manifests  # research/ is on the path in tests and ops scripts

    manifests = cell_manifests()
    for evidence in evidence_list:
        if evidence.name in manifests:
            allowed, scoped_assessments[evidence.name] = cell_data_quality(
                evidence, manifests[evidence.name], scoped_quality)
            if allowed:
                eligible_names.add(evidence.name)
        elif globally_allowed:
            eligible_names.add(evidence.name)
            scoped_assessments[evidence.name] = {
                "route": "global_platform_quality",
                "classification": data_quality.get("classification"),
                "alpha_allowed": True,
            }
        else:
            allowed, assessment = candidate_scoped_promotion_allowed(evidence, scoped_quality)
            scoped_assessments[evidence.name] = assessment
            if allowed:
                eligible_names.add(evidence.name)

    if not eligible_names:
        payload = {
            "status": "BLOCKED_DATA_QUALITY",
            "ranked_candidates": [],
            "promotion_allowed": False,
            "requires_your_approval": True,
            "data_quality": {
                "classification": data_quality.get("classification", "UNKNOWN"),
                "alpha_allowed": bool(data_quality.get("alpha_allowed", False)),
                "date": data_quality.get("date_key") or data_quality.get("date"),
                "reason": data_quality.get("reason", "Data quality is not approved for alpha promotion."),
            },
            "candidate_scoped_data_quality": {
                "path": str(CANDIDATE_DATA_QUALITY_PATH),
                "approval": scoped_quality.get("approval"),
                "assessed": scoped_quality.get("summary", {}).get("assessed", 0),
                "research_clean": scoped_quality.get("summary", {}).get("research_clean", 0),
                "eligible_candidates": [],
                "global_platform_quality_remains_binding":
                    scoped_quality.get("global_platform_quality_remains_binding") is True,
            },
            # MFT-232: a manifest cell is judged on its own route, so its own
            # reason is the cause -- never the platform-wide verdict above.
            "cell_routes": {name: scoped_assessments[name] for name in sorted(manifests)
                            if name in scoped_assessments},
            "blockers": [
                "Require global RESEARCH_CLEAN quality or an exact, current candidate-scoped PIT assessment.",
                "Require alpha_allowed=true from the applicable data-quality gate.",
            ],
        }
        write_report(report_path, payload)
        if emit_log:
            log_agent(AGENT, "WARN", "alpha_candidates_blocked_data_quality", data_quality=payload["data_quality"])
        return []

    # Every candidate read is a trial, including ones that will fail other gates.
    # Excluding losers here would understate selection bias and inflate the
    # survivors' deflated Sharpe -- the exact error this gate exists to prevent.
    #
    # Trials are pooled PER STRATEGY, not globally: a strategy is deflated for the
    # configurations it tried itself and for nothing else. Across strategies the
    # dispersion is real difference rather than luck (pooling it produced a
    # benchmark of 8.14), and since MFT-185 (2026-09-30) there is no cross-strategy
    # correction either: running one more strategy never changes another's score.
    strategies: dict[str, list[float]] = {}
    # The same trials on the directly measured per-observation basis (gate
    # defects #16/#17), NaN where a document predates `deflation_series`.
    strategies_direct: dict[str, list[float]] = {}
    for candidate in evidence_list:
        if candidate.portfolio_study is not None:
            continue  # MFT-171: combining cannot create an independent strategy.
        key = pool_key(candidate.strategy)
        strategies.setdefault(key, []).append(candidate.sharpe)
        strategies_direct.setdefault(key, []).append(
            candidate.deflation_series["sharpe"] if candidate.deflation_series else math.nan)

    # LINEAGE. Within a strategy the benchmark is an expected maximum over that
    # strategy's trials, so a strategy of ONE has a benchmark of exactly 0.0 and any
    # positive Sharpe clears the gate. That is reachable by relabelling alone: the
    # pit re-run of `a8pead_h5_graded_neutral` fails at P = 0.8198 among A8's own
    # trials and passes at P = 1.0000 as a strategy of one, on identical evidence.
    # The A8b era cells already sit in two-trial pools whose benchmarks read
    # 0.0931 and 0.1236 against their parent's 1.1956.
    #
    # A confirmation is not an independent hypothesis. The configuration it tests
    # was chosen by searching its parent's strategy, and re-running it on fresh data
    # does not un-happen that search -- it makes the EVIDENCE better, which shows
    # up as a higher Sharpe, and that is the honest way to clear this gate. So a
    # document declaring `confirms` is measured against its parent's pool.
    strategy_of: dict[str, str] = {c.name: c.strategy for c in evidence_list}
    corpus = {c.name: c for c in evidence_list}

    # Which documents declare themselves a confirmation of which parent.
    confirms_index: dict[str, list[str]] = {}
    for candidate in evidence_list:
        if candidate.confirms:
            confirms_index.setdefault(candidate.confirms, []).append(candidate.name)

    ranked: list[dict] = []
    deflated_by_name: dict[str, dict] = {}
    scored_gates: dict[str, list[Gate]] = {}
    pending: list[tuple[CandidateEvidence, dict, list[Gate]]] = []
    # GATE DEFECT #13 WAS STRUCTURALLY INERT UNDER THE SCOPED-PIT ROUTE (fixed
    # 2026-09-21). This loop used to `continue` past an ineligible document, so
    # its gates were never scored and `scored_gates` had no entry for it. A
    # confirmation is admitted by the candidate-scoped PIT gate only if it has
    # its own executable replay, and neither A2 confirmation does -- so
    # `contradicting_confirmations` read `scored.get(child) -> []`, found no
    # broken gates, and COULD NOT FIRE for the only promotable candidate in the
    # corpus. The gate built to stop promoting a contradicted candidate was
    # silently doing nothing.
    #
    # Harmless when it was found -- `a2conf_a2mom_12m1_quintile_longonly` passes
    # all ten gates when scored, so there was no contradiction to miss -- but a
    # future failing confirmation would have been invisible, which is exactly
    # the A4b situation gate defect #13 exists to prevent.
    #
    # So: score EVERY document, rank only the eligible ones. Eligibility decides
    # what may be RECOMMENDED, never what may be OBSERVED about a pair. Note the
    # direction this fails in: a confirmation that is itself data-quality-blocked
    # can now demote its parent, which is the conservative side and consistent
    # with this gate set's rule that absence of evidence is failure. The gate
    # detail says so explicitly, so an approver can see the contradiction came
    # from a document that is itself blocked.
    for evidence in evidence_list:
        pool = _resolve_trial_pool(evidence, strategies, strategy_of)
        pool_sharpes = pool.pool_sharpes
        lineage_error = pool.lineage_error
        portfolio_members = None
        if evidence.portfolio_study is not None:
            portfolio_members, lineage_error = portfolio_trial_members(evidence, corpus)
            pool_sharpes = [member.sharpe for member in portfolio_members]
        pooled_with_parent = pool.pooled_with_parent
        # Gate defect #15: candidate and trial pool on the per-observation basis
        # n is counted in. The pool is scaled by the CANDIDATE's k, which scales
        # the selection benchmark linearly, exactly as the Sharpe it is compared to.
        scale = per_observation_scale(evidence)
        k = scale or 1.0
        series = evidence.deflation_series
        if series:
            # Gate defects #16/#17: Sharpe, count and moments from the one series
            # the study declares. The pool uses each trial's own direct figure,
            # falling back to annualised / k for a trial not yet re-run.
            if portfolio_members is not None:
                # Components can report per-trade or per-rebalance series. Put
                # every trial on the portfolio's daily basis before pooling.
                trial_sharpes = [member.sharpe / math.sqrt(252) for member in portfolio_members]
            else:
                direct_pool = _resolve_trial_pool(
                    replace(evidence, sharpe=series["sharpe"]), strategies_direct, strategy_of).pool_sharpes
                trial_sharpes = [direct if math.isfinite(direct) else annual / k
                                 for direct, annual in zip(direct_pool, pool_sharpes)]
            observed, n_obs = series["sharpe"], series["n"]
            skewness, kurtosis = series["skewness"], series["kurtosis"]
        else:
            trial_sharpes = [sharpe / k for sharpe in pool_sharpes]
            # Independent PERIODS where the study reports them, not pooled trips.
            # A8 handed this 6,975 per-name round trips clustered into a few dozen
            # reporting seasons and got P = 1.0000; the confidence was the count,
            # not the result.
            observed, n_obs = evidence.sharpe / k, deflation_observations(evidence)
            skewness, kurtosis = evidence.skewness, evidence.kurtosis
        deflated = evaluate_deflated_sharpe(
            observed_sharpe=observed,
            all_trial_sharpes=trial_sharpes,
            n_observations=n_obs,
            skewness=skewness,
            kurtosis=kurtosis,
        ).as_dict()
        deflated.update({
            "strategy": evidence.strategy,
            "n_trials_all_strategies": len(evidence_list),
            "n_documents_superseded": superseded,
            "base_probability": MIN_DEFLATED_PROBABILITY,
            "annualised_sharpe": evidence.sharpe,
            "sharpe_basis": ("portfolio daily returns; component-strategy trials' annualised Sharpe / sqrt(252)"
                             if series and portfolio_members is not None
                             else f"per observation, measured directly on {series['basis']} "
                             f"(gate defects #16/#17)" if series
                             else f"per observation (annualised / {k:.3f}, gate defect #15)" if scale
                             else "annualised: test_span_years not reported, so this document "
                                  "keeps the pre-#15 rule until it is re-run"),
        })
        if portfolio_members is not None:
            deflated["strategy"] = "portfolio component-strategy union"
            deflated["portfolio_trial_members"] = [member.name for member in portfolio_members]
        if pooled_with_parent:
            deflated["pooled_with_parent"] = pooled_with_parent
        if lineage_error:
            deflated["lineage_error"] = lineage_error
        deflated_by_name[evidence.name] = deflated

    # No cross-strategy correction (MFT-185, 2026-09-30, replacing the MFT-150
    # Benjamini-Hochberg rule): every document is held to MIN_DEFLATED_PROBABILITY
    # against its own strategy's trial pool.
    for evidence in evidence_list:
        deflated = deflated_by_name[evidence.name]
        deflated["required_probability"] = MIN_DEFLATED_PROBABILITY
        gates = evaluate_gates(evidence, deflated)
        scored_gates[evidence.name] = gates
        if evidence.name in eligible_names:
            pending.append((evidence, deflated, gates))

    # Components are scored even when DQ-blocked; wrapping cannot hide a bad component.
    for evidence, deflated, gates in pending:
        if evidence.portfolio_study is not None:
            gates[:] = evaluate_portfolio_gates(evidence, gates, corpus, scored_gates, eligible_names)

    # SECOND PASS. A contradiction is a fact about a PAIR of documents, so it
    # cannot be seen while scoring one of them -- every candidate must be scored
    # before any parent can be told what its confirmation found.
    for evidence, deflated, gates in pending:
        contradiction = contradicting_confirmations(
            evidence, gates, scored_gates, confirms_index,
            ineligible=set(scored_gates) - eligible_names)
        if contradiction is not None:
            gates = gates + [contradiction]
        backtest_recommendation = recommend(gates)
        forward = forward_assessment(evidence, gates, manifests.get(evidence.name))
        recommendation = ("PAPER_TRADE" if forward["paper_eligible"] else
                          "REJECT" if forward["status"] == "REJECT" else
                          "MORE_RESEARCH" if backtest_recommendation == "PAPER_TRADE" else backtest_recommendation)
        if evidence.portfolio_study is not None and any(
                gate.name == "portfolio_forward" and not gate.passed for gate in gates):
            recommendation = "REJECT"
        failed = [gate.name for gate in gates if not gate.passed]
        ranked.append({
            "alpha_name": evidence.name,
            "recommendation": recommendation,
            "backtest_recommendation": backtest_recommendation,
            "forward": forward,
            "pilot": pilot_assessment(evidence, deflated, failed),
            "deflated_sharpe": deflated,
            "gates": [gate.as_dict() for gate in gates],
            "gates_passed": sum(gate.passed for gate in gates),
            "gates_total": len(gates),
            "failed_gates": failed,
            "key_metrics": {
                "sharpe_ratio": evidence.sharpe,
                "net_edge_bps": evidence.net_edge_bps,
                "max_drawdown": evidence.max_drawdown,
                "profit_factor": evidence.profit_factor,
                "n_observations": evidence.n_observations,
                "independent_observations": evidence.independent_observations,
                "deflation_observations": deflation_observations(evidence),
            },
            "concerns": [gate.detail for gate in gates if not gate.passed],
            "requires_your_approval": True,
            "source": evidence.source,
            **({"portfolio": {
                "study": evidence.portfolio_study,
                "pairwise_correlation": (evidence.portfolio_evidence or {}).get("pairwise_correlation"),
                "weighted_benchmark": (evidence.portfolio_evidence or {}).get("weighted_benchmark"),
            }} if evidence.portfolio_study is not None else {}),
            "data_quality": {
                "global_platform": {
                    "classification": data_quality.get("classification", "UNKNOWN"),
                    "alpha_allowed": bool(data_quality.get("alpha_allowed", False)),
                },
                "candidate_scope": scoped_assessments[evidence.name],
            },
        })

    # Rank by deflated probability, then by net edge. Never by raw Sharpe.
    ranked.sort(
        key=lambda row: (
            row["deflated_sharpe"]["deflated_probability"],
            row["key_metrics"]["net_edge_bps"] if row["key_metrics"]["net_edge_bps"] is not None else -1e9,
        ),
        reverse=True,
    )
    for index, row in enumerate(ranked, 1):
        row["rank"] = index
    if cell is not None:
        ranked = [row for row in ranked if row["alpha_name"] == cell]

    write_report(report_path, ranked)
    promotable = sum(1 for row in ranked if row["recommendation"] == "PAPER_TRADE")
    if emit_log:
        log_agent(AGENT, "INFO", "alpha_candidates_ranked", count=len(ranked), promotable=promotable,
                  trials=len(evidence_list), strategies=len(strategies),
                  required_probability=MIN_DEFLATED_PROBABILITY)
    return ranked


async def _notify(rows: list[dict]) -> None:
    payload = read_json("intelligence/agents/proposals/ranked_candidates.json", {})
    if isinstance(payload, dict) and payload.get("status") == "BLOCKED_DATA_QUALITY":
        quality = payload.get("data_quality", {})
        cells = "".join(f" {name}: {row.get('reason', row.get('classification', 'blocked'))}."
                        for name, row in (payload.get("cell_routes") or {}).items())
        await telegram_send(
            "Research Pipeline blocked: data quality "
            f"{quality.get('classification', 'UNKNOWN')} alpha_allowed={quality.get('alpha_allowed', False)}."
            f"{cells} Review intelligence/agents/proposals/ranked_candidates.json",
            "WARNING",
        )
        return
    top = rows[0] if rows else {}
    ready = len([r for r in rows if r.get("recommendation") == "PAPER_TRADE"])
    probability = top.get("deflated_sharpe", {}).get("deflated_probability", 0.0) if top else 0.0
    await telegram_send(
        f"Research Pipeline: {len(rows)} candidates screened. "
        f"Top={top.get('alpha_name', 'none')} P(skill)={probability} "
        f"gates={top.get('gates_passed', 0)}/{top.get('gates_total', 0)} ready={ready}. "
        "Review intelligence/agents/proposals/ranked_candidates.json",
        "INFO",
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-once", "--once", action="store_true")
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--strategy", help="rank one strategy (slug in research/strategies/) only")
    args = parser.parse_args()
    if args.test:
        os.environ["AGENT_TEST_MODE"] = "true"
    rows = rank_candidates(strategy=args.strategy)
    if not args.test and args.strategy is None:  # a single-strategy run is a manual look, no Telegram
        import asyncio

        asyncio.run(_notify(rows))
    payload = read_json("intelligence/agents/proposals/ranked_"
                        + (args.strategy or "candidates") + ".json", {})
    status = payload.get("status", "OK") if isinstance(payload, dict) else "OK"
    promotable = sum(1 for row in rows if row.get("recommendation") == "PAPER_TRADE")
    print(json.dumps({"ok": True, "status": status, "candidates": len(rows), "promotable": promotable}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
