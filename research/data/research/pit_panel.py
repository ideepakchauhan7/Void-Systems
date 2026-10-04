#!/usr/bin/env python3
"""A survivorship-free, corporate-action-adjusted daily price panel.

This is the module that makes `point_in_time_data=True` sayable. Every study in
the programme has failed that gate, and every one of them failed it for the same
reason: prices come from the Upstox lake, the Upstox lake is built from the live
instrument master, and the live instrument master holds no delisted names. A
company that announced badly in 2018 and died in 2020 is not merely mispriced
there -- it is absent, and no amount of care with the surviving names recovers it.

The NSE bhavcopy archive does have those companies, because it records what
actually traded on each date rather than what is listed today. What it does NOT
have is adjusted prices: `bhavcopy_backfill` deliberately emits no price panel so
that raw as-traded prices cannot be used by accident. RELIANCE's 1:1 bonus on
2024-10-28 prints a naive -49.8% "return" in that data.

So there are exactly two things to build, and both are here:

  1. AN IDENTITY CHAIN, because ISINs churn. A share split issues a new ISIN --
     BAJFINANCE went INE296A01016 -> INE296A01032 -- so a study following one
     company across a split sees a delisting followed by a new listing. Counting
     that as a death is how the naive survivorship measure read 43.6% when the
     real attrition is ~0.45%/yr.
  2. CORPORATE-ACTION ADJUSTMENT, from the 822 adjustable actions in the
     corporate-actions lake, so returns are continuous across bonuses and splits.

BACK-ADJUSTED, DELIBERATELY, AND THAT IS NOT A CONTRADICTION

The output is back-adjusted: prices before an action are scaled to today's share
basis. That rewrites absolute levels with hindsight, which is the very thing
CLAUDE.md warns about -- so it needs justifying rather than assuming.

It is right here for two reasons. Returns are exact under back-adjustment and
that is all a returns-based strategy consumes; A8 scores a surprise as a
market-adjusted return over a trailing volatility, and touches no absolute level.
And it matches the convention the Upstox lake already uses, which is what makes
the validation below possible at all. A study keyed to absolute price -- a
rupee-denominated filter, a round-number level, a price-band position cap --
still cannot claim point-in-time from this panel, and must say so.

THE VALIDATION IS THE POINT

An adjustment pipeline that is quietly wrong produces a panel that looks fine and
poisons everything downstream. `validate_against_lake` compares daily returns for
names present in BOTH sources: Upstox's back-adjusted series and this one must
agree, because they are two independent routes to the same number. Where they
disagree, this panel is wrong until shown otherwise.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bhavcopy_backfill import DEFAULT_ROOT as BHAVCOPY_ROOT  # noqa: E402
from data.research.bhavcopy_backfill import DEFAULT_SERIES, TRADABLE_SERIES, iter_rows  # noqa: E402
from data.research.corporate_actions import DEFAULT_ROOT as ACTIONS_ROOT  # noqa: E402
from data.research.corporate_actions import (  # noqa: E402
    _FACE, ADJUSTABLE, CorporateAction, is_non_equity_issue, load_actions)
from data.research.liquid_universe import save_panel  # noqa: E402

# Two ISIN runs under one symbol are the same company if they are contiguous.
# A share split swaps the ISIN overnight; a symbol REASSIGNED to a different
# company only happens after the first has stopped trading, which leaves months
# or years. Thirty CALENDAR days sits far from both.
#
# Calendar days rather than panel sessions on purpose: a session count is
# meaningful only when the frame contains every trading day of every name, so it
# silently reads a four-year gap as one session on any narrower slice. The unit
# should not depend on what else happens to be in the frame.
MAX_IDENTITY_GAP_DAYS = 30

# An adjustment factor outside this range is a parse failure rather than a
# corporate action. The widest real split in the archive is 10:1 (factor 0.1);
# anything beyond an order of magnitude either way is not to be trusted silently.
MIN_ADJUSTMENT_FACTOR = 0.01
MAX_ADJUSTMENT_FACTOR = 100.0

# NSE rows excluded by name, each with its approval. (isin, ex_date, symbol).
# GATECH "Bonus 1:4" ex 2017-01-10 on STAMPEDE's ISIN: the raw bhavcopy shows no
# bonus (prev_close 27.50, close 26.10, normal volume, no ~20% step either side),
# so applying it books a false +18.6% day. Excluded 2026-09-28 by the Head of
# Trading (Deepak Chauhan), MFT-173 option (b).
EXCLUDED_ACTIONS = frozenset({("INE224E01028", date(2017, 1, 10), "GATECH")})

# MFT-200: demergers, schemes of arrangement and rights issues carry no share-count
# factor in NSE's feed, so each left its ex-date drop in the panel (demerger median
# open/previous close 0.71). Their factor is the first close on or after the
# ex-date over the last close before it, which sets the ex-day return to zero: its
# error is that day's real move (liquid median |close/open| 1.2%). The ex-date OPEN
# is worse: NSE's special pre-open misprices it (demerger median |close/open| 4.9%;
# SIEMENS 2025-04-07 opened 2,450 and closed 2,812). A demerger or arrangement is
# adjusted only at or below 0.90, the 0.1%
# tail of ordinary liquid overnight gaps (MFT-200 evidence), so a small spin-off
# is left alone rather than erasing a real overnight move. A rights issue's factor
# is clipped to its theoretical ex-rights range: the subject gives the ratio and
# premium but not the face value, so the subscription price is premium + Rs 1..10.
IMPLIED_MAX_FACTOR = 0.90

# MFT-211: NSE's 2016-19 feed abbreviates 14 face-value splits as "Fv Splt Frm Rs 10
# To Rs 2", which corporate_actions.classify reads as "other", so each left a false
# -50% to -90% day (JSWSTEEL 2017-01-04, KARURVYSYA, ICIL, KPRMILL in the liquid
# 500). Read here, behind a flag, because the nightly refresh rebuilds the live panel
# with the defaults; the fix applies only with the approved re-score.
# MFT-201: NSE's action feed has no split rows for ETF units (INF ISINs), so 33
# unit splits (NIFTYBEES/GOLDBEES/BANKBEES 2019-12-19, 1:10 to 1:100) left -90% to
# -99% days. A split is read from the bhavcopy: the close falls to <= 0.6 of the
# last close while traded units at least double (units multiply; a real crash, EBANK
# 2020-03-27, traded 0.27x). The factor is the close ratio, as MFT-200, because AMC
# split ratios are set from NAV and are not always round (AXISGOLD 1:83).
ETF_SPLIT_MAX_RATIO = 0.6
ETF_SPLIT_MIN_VOLUME_RATIO = 2.0
# AMCs split gold ETFs 1:100 (GOLDBEES 2019-12-19 reads 0.00998), below the 0.01
# floor that guards share-count parses; half of it still refuses a 1:200 misread.
ETF_SPLIT_MIN_FACTOR = 0.005
_ABBREVIATED_SPLIT = re.compile(r"fv\s*splt\s*frm\s*" + _FACE, re.IGNORECASE)
RIGHTS_FACE_VALUE_RANGE = (1.0, 10.0)
_RIGHTS_RATIO = re.compile(r"rights(?:\s*issue)?\W*(\d+)\s*:\s*(\d+)", re.IGNORECASE)
_RIGHTS_PREMIUM = re.compile(r"pre?m(?:ium)?\s*(?:of\s*)?(?:rs|re)?\.?\s*([\d.]+)", re.IGNORECASE)


@dataclass
class Entity:
    """One company's continuous trading history, across any ISIN changes."""
    entity_id: str
    symbol: str
    isins: list[str] = field(default_factory=list)
    first_date: date | None = None
    last_date: date | None = None


def build_identity_chains(frame: pd.DataFrame) -> tuple[dict[tuple[str, str], str], list[Entity]]:
    """Map (symbol, isin) -> entity_id, linking ISIN changes within one symbol.

    Keyed on the symbol because that is what survives a split, and split into
    separate entities where the symbol's trading is interrupted, because that is
    what distinguishes a reassigned ticker from a re-ISINed company.
    """
    mapping: dict[tuple[str, str], str] = {}
    entities: list[Entity] = []

    for symbol, rows in frame.groupby("symbol", sort=False):
        seen = rows[["date", "isin"]].drop_duplicates().sort_values("date")
        current: Entity | None = None
        previous_day: date | None = None
        previous_isin: str | None = None
        for day, isin in zip(seen["date"], seen["isin"]):
            gap = None if previous_day is None else (day - previous_day).days
            # A new entity ONLY when the ISIN changes after a long absence. An
            # unchanged ISIN with a gap is just an illiquid name that did not
            # print for a while -- treating that as a new company shattered every
            # microcap into dozens of fragments sharing one id, which silently
            # collapsed 10,335 "entities" into 3,885 panel columns.
            reassigned = (previous_isin is not None and isin != previous_isin
                          and gap is not None and gap > MAX_IDENTITY_GAP_DAYS)
            if current is None or reassigned:
                current = Entity(entity_id=f"{symbol}:{isin}", symbol=str(symbol),
                                 isins=[], first_date=day, last_date=day)
                entities.append(current)
            assert current is not None
            if isin not in current.isins:
                current.isins.append(str(isin))
            current.last_date = day
            mapping[(str(symbol), str(isin))] = current.entity_id
            previous_day = day
            previous_isin = str(isin)

    # An id collision would silently merge two companies' prices into one column,
    # which is worse than any survivorship bias this module exists to remove.
    ids = [e.entity_id for e in entities]
    if len(ids) != len(set(ids)):
        duplicated = sorted({i for i in ids if ids.count(i) > 1})[:5]
        raise ValueError(f"entity ids are not unique, e.g. {duplicated}")
    return mapping, entities


def link_renames(entities: list[Entity], *, max_gap_days: int = 400) -> dict[str, str]:
    """Map each entity to its canonical (latest) identity across RENAMES.

    The other half of the identity problem, and it fails in the opposite
    direction to the ISIN half. Keying on the symbol links a company across a
    split; it does NOT link one across a rename, so ADANIGAS -> ATGL reads as a
    death followed by a new listing. CLAUDE.md records both errors together:
    "ISIN-based counts splits as deaths, symbol-based counts renames as deaths."

    A rename is detectable because the ISIN survives it: the same ISIN stops
    trading under one symbol and resumes under another. `max_gap_days` is
    deliberately generous -- ADANIGAS resumed the next session but 8KMILES took
    four months -- and the constraint that does the work is the shared ISIN, not
    the gap.

    Returns only the entries that actually move, so an unrenamed entity is absent
    from the mapping rather than mapped to itself.
    """
    owners: dict[str, list[Entity]] = defaultdict(list)
    for entity in entities:
        for isin in entity.isins:
            owners[isin].append(entity)

    successor: dict[str, str] = {}
    for entity in entities:
        if entity.last_date is None:
            continue
        for isin in entity.isins:
            for other in owners[isin]:
                if other.entity_id == entity.entity_id or other.first_date is None:
                    continue
                delta = (other.first_date - entity.last_date).days
                if 0 <= delta <= max_gap_days:
                    successor[entity.entity_id] = other.entity_id
                    break
            if entity.entity_id in successor:
                break

    # Follow chains to their end: a company renamed twice must land on the last
    # identity, not the middle one. Bounded so a cycle cannot hang the build.
    canonical: dict[str, str] = {}
    for start in successor:
        seen = {start}
        node = start
        while node in successor and successor[node] not in seen:
            node = successor[node]
            seen.add(node)
        if node != start:
            canonical[start] = node
    return canonical


def trades_across(entity: Entity, ex_date: date) -> bool:
    """True when the entity printed both before and on/after the ex-date, so the
    action's price jump sits inside its column."""
    return (entity.first_date is not None and entity.last_date is not None
            and entity.first_date < ex_date <= entity.last_date)


def adjustment_factors(
    actions: Iterable[CorporateAction],
    entities: list[Entity],
) -> dict[str, list[tuple[date, float]]]:
    """Adjustable actions per entity, matched on ISIN first and symbol second,
    each constrained to entities that trade across the ex-date.

    ISIN is the reliable key, but it is not unique over time: NSE keeps a
    company's original ISIN on later actions, and a re-listed or reassigned
    entity can share it with a dead one. Matching the ISIN alone once sent
    SSWL's 2022 split and CUPID's 2026 split to a dead entity and left the live
    one with a -79.5% / -77.2% day (MFT-173). The symbol is the fallback, for an
    action announced before a split under the pre-split ISIN.
    """
    by_isin: dict[str, list[Entity]] = defaultdict(list)
    by_symbol: dict[str, list[Entity]] = defaultdict(list)
    for entity in entities:
        for isin in entity.isins:
            by_isin[isin].append(entity)
        by_symbol[entity.symbol].append(entity)

    # Keyed on kind too: NSE files some bonus + split pairs as two rows on one
    # ex-date, both at 0.5 (LINC 2024-12-20). De-duplicating on (date, factor)
    # alone applied one and left a false -50% day (MFT-180). A re-worded repeat
    # of the same action still collapses.
    out: dict[str, set[tuple[date, str, float]]] = defaultdict(set)
    for action in actions:
        if not action.adjustable or action.factor is None:
            continue
        if not (MIN_ADJUSTMENT_FACTOR <= action.factor <= MAX_ADJUSTMENT_FACTOR):
            continue
        if (action.isin, action.ex_date, action.symbol) in EXCLUDED_ACTIONS:
            continue
        owners = [e for e in by_isin.get(action.isin, []) if trades_across(e, action.ex_date)]
        if not owners:
            owners = [e for e in by_symbol.get(action.symbol, []) if trades_across(e, action.ex_date)]
        # An action no entity trades across moves no return in any column: nothing to apply.
        for entity in owners:
            out[entity.entity_id].add((action.ex_date, action.kind, float(action.factor)))

    return {entity_id: sorted((ex_date, factor) for ex_date, _, factor in events)
            for entity_id, events in out.items()}


def abbreviated_splits(actions: Iterable[CorporateAction]) -> list[CorporateAction]:
    """`actions` with each "Fv Splt Frm Rs X To Rs Y" row re-read as the split it is."""
    out = []
    for action in actions:
        match = (_ABBREVIATED_SPLIT.search(action.subject or "")
                 if action.kind in ("other", "split") and action.factor is None else None)
        if match and float(match.group(1)) > 0.0 and float(match.group(2)) > 0.0:
            action = replace(action, kind="split", factor=float(match.group(2)) / float(match.group(1)))
        out.append(action)
    return out


def etf_split_factors(frame: pd.DataFrame) -> dict[str, list[tuple[date, float]]]:
    """MFT-201 factors for ETF/MF unit splits, from `frame` rows labelled `entity`."""
    units = frame[frame["isin"].astype(str).str.startswith("INF")].sort_values(["entity", "date"])
    previous = units.groupby("entity")[["close", "volume"]].shift()
    ratio = units["close"] / previous["close"]
    volume_ratio = units["volume"] / previous["volume"]
    hits = units[(ratio <= ETF_SPLIT_MAX_RATIO) & (ratio > 0.0) & (volume_ratio >= ETF_SPLIT_MIN_VOLUME_RATIO)]
    out: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for entity, day, factor in zip(hits["entity"], hits["date"], ratio[hits.index]):
        if factor >= ETF_SPLIT_MIN_FACTOR:
            out[entity].append((day, float(factor)))
    return dict(out)


def rights_terms(subject: str) -> tuple[int, int, float] | None:
    """(new, held, premium) from "Rights 23:49 @ Premium Rs 45/-" (or "@ Prem Rs 40",
    "At Par"), or None when the ratio or price is absent or the issue is not equity."""
    if is_non_equity_issue(subject):
        return None
    ratio, premium = _RIGHTS_RATIO.search(subject or ""), _RIGHTS_PREMIUM.search(subject or "")
    at_par = "at par" in (subject or "").lower()
    if not ratio or not (premium or at_par):
        return None
    new, held = int(ratio.group(1)), int(ratio.group(2))
    try:
        value = float(premium.group(1).rstrip(".")) if premium else 0.0
    except ValueError:
        return None
    return (new, held, value) if new > 0 and held > 0 and value >= 0.0 else None


def implied_action_factors(
    frame: pd.DataFrame,
    actions: Iterable[CorporateAction],
    entities: list[Entity],
    existing: dict[str, list[tuple[date, float]]],
) -> dict[str, list[tuple[date, float]]]:
    """MFT-200 factors for demergers, schemes of arrangement and rights issues,
    from `frame` rows labelled with their `entity`. One factor per entity and
    ex-date; never on an ex-date that already carries a bonus/split factor."""
    closes = frame.pivot_table(index="date", columns="entity", values="close", aggfunc="last").sort_index()
    by_isin: dict[str, list[Entity]] = defaultdict(list)
    by_symbol: dict[str, list[Entity]] = defaultdict(list)
    for entity in entities:
        for isin in entity.isins:
            by_isin[isin].append(entity)
        by_symbol[entity.symbol].append(entity)

    out: dict[str, dict[date, float]] = defaultdict(dict)
    for action in actions:
        arrangement = "scheme of arrangement" in (action.subject or "").lower()
        if action.kind not in ("demerger", "rights") and not arrangement:
            continue
        if action.kind in ADJUSTABLE or (action.isin, action.ex_date, action.symbol) in EXCLUDED_ACTIONS:
            continue
        terms = rights_terms(action.subject) if action.kind == "rights" else None
        if action.kind == "rights" and terms is None:
            continue
        owners = [e for e in by_isin.get(action.isin, []) if trades_across(e, action.ex_date)]
        if not owners:
            owners = [e for e in by_symbol.get(action.symbol, []) if trades_across(e, action.ex_date)]
        for entity in owners:
            eid = entity.entity_id
            if eid not in closes.columns or action.ex_date in out[eid]:
                continue
            if any(ex == action.ex_date for ex, _ in existing.get(eid, [])):
                continue
            before = closes[eid][closes.index < action.ex_date].dropna()
            after = closes[eid][closes.index >= action.ex_date].dropna()
            if before.empty or after.empty or before.iloc[-1] <= 0.0:
                continue
            previous = float(before.iloc[-1])
            implied = float(after.iloc[0]) / previous
            if not np.isfinite(implied) or implied <= 0.0:
                continue
            if terms is not None:
                new, held, premium = terms
                low, high = (min(1.0, (held * previous + new * (premium + face)) / ((held + new) * previous))
                             for face in RIGHTS_FACE_VALUE_RANGE)
                factor = min(max(implied, low), high)
                if factor >= 1.0:
                    continue
            elif implied <= IMPLIED_MAX_FACTOR:
                factor = implied
            else:
                continue
            if factor >= MIN_ADJUSTMENT_FACTOR:
                out[eid][action.ex_date] = factor
    return {eid: sorted(events.items()) for eid, events in out.items() if events}


def adjusted_close_panel(
    frame: pd.DataFrame,
    mapping: dict[tuple[str, str], str],
    factors: dict[str, list[tuple[date, float]]],
) -> pd.DataFrame:
    """Wide panel of back-adjusted closes, one column per entity.

    Back-adjustment walks each action from the newest backwards, scaling every
    price strictly BEFORE the ex-date. Applying it on or after the ex-date would
    double-count: the market has already repriced by then, which is what an
    ex-date means.
    """
    frame = frame.copy()
    keys = list(zip(frame["symbol"].astype(str), frame["isin"].astype(str)))
    frame["entity"] = [mapping.get(k, f"{k[0]}:{k[1]}") for k in keys]

    wide = frame.pivot_table(index="date", columns="entity", values="close", aggfunc="last")
    wide.index = pd.to_datetime(wide.index)
    wide = wide.sort_index()

    index_dates = wide.index.date
    for entity, events in factors.items():
        if entity not in wide.columns:
            continue
        column = wide[entity].to_numpy(copy=True)
        for ex_date, factor in sorted(events, reverse=True):
            before = index_dates < ex_date
            column[before] = column[before] * factor
        wide[entity] = column
    return wide


def turnover_panel(frame: pd.DataFrame, mapping: dict[tuple[str, str], str]) -> pd.DataFrame:
    """Wide panel of daily turnover in rupees.

    Deliberately NOT adjusted. Turnover is rupees that changed hands and a split
    does not rewrite it, so applying a price factor here would corrupt the one
    quantity in the archive that is already point-in-time correct.
    """
    frame = frame.copy()
    keys = list(zip(frame["symbol"].astype(str), frame["isin"].astype(str)))
    frame["entity"] = [mapping.get(k, f"{k[0]}:{k[1]}") for k in keys]
    wide = frame.pivot_table(index="date", columns="entity", values="turnover", aggfunc="sum")
    wide.index = pd.to_datetime(wide.index)
    return wide.sort_index()


def validate_against_lake(
    closes: pd.DataFrame,
    lake_root: Path,
    *,
    sample: int = 40,
    tolerance: float = 0.005,
    entities: list[Entity] | None = None,
) -> dict[str, Any]:
    """Compare daily returns against the Upstox lake for names in both sources.

    Two independent routes to the same number: Upstox back-adjusts at the vendor
    and this panel back-adjusts from NSE's own action record. Where they disagree
    on a RETURN, one of them is wrong, and the presumption is against the new one.

    Levels are deliberately not compared. Both are back-adjusted to their own
    latest date, and the two lakes end on different dates, so their levels differ
    by a constant that says nothing about correctness.
    """
    from data.research.bar_backtester import load_bars

    directories = sorted((lake_root / "intraday_days_1").glob("NSE_EQ_*"))
    if not directories:
        return {"checked": 0, "note": "daily lake not found"}

    # Every ISIN an entity has held, not only the one in its column id: matching on the
    # id suffix alone skipped every re-ISINed name, BAJFINANCE included (MFT-173).
    isin_to_entity: dict[str, str] = {}
    for entity in entities or []:
        if entity.entity_id in closes.columns:
            for isin in entity.isins:
                isin_to_entity.setdefault(isin, entity.entity_id)
    for entity in closes.columns:
        isin_to_entity.setdefault(str(entity).split(":", 1)[-1], str(entity))

    results = []
    for directory in directories:
        isin = directory.name.removeprefix("NSE_EQ_")
        entity = isin_to_entity.get(isin)
        if entity is None:
            continue
        try:
            frames = load_bars([directory.name], lake_root=lake_root, unit="days", interval=1)
        except Exception:
            continue
        lake = frames.get(directory.name)
        if lake is None or lake.empty:
            continue
        theirs = lake["close"]
        theirs.index = pd.DatetimeIndex(theirs.index).tz_localize(None).normalize()
        theirs = theirs[~theirs.index.duplicated(keep="first")]
        ours = closes[entity].dropna()
        common = ours.index.intersection(theirs.index)
        if len(common) < 250:
            continue
        a = ours.loc[common].pct_change(fill_method=None).dropna()
        b = theirs.loc[common].pct_change(fill_method=None).dropna()
        both = pd.concat([a, b], axis=1, join="inner").dropna()
        if len(both) < 250:
            continue
        diff = (both.iloc[:, 0] - both.iloc[:, 1]).abs()
        results.append({"entity": entity, "n": int(len(both)),
                        "max_abs_diff": float(diff.max()),
                        "frac_over_tol": float((diff > tolerance).mean())})
        if len(results) >= sample:
            break

    if not results:
        return {"checked": 0, "note": "no overlapping names with enough history"}
    table = pd.DataFrame(results)
    return {
        "checked": int(len(table)),
        "median_max_abs_diff": float(table["max_abs_diff"].median()),
        "names_with_any_return_off_by_more_than_tol": int((table["frac_over_tol"] > 0).sum()),
        "worst": table.sort_values("max_abs_diff", ascending=False).head(5).to_dict("records"),
    }


def load_frame(root: Path, series: tuple[str, ...] = DEFAULT_SERIES) -> pd.DataFrame:
    """Bhavcopy rows for `series`, one row per (date, isin).

    A name prints in one series a day; on the rare day it prints in two, the row
    from the earliest series in `series` (EQ first) wins, so the panel never
    depends on file order."""
    frame = pd.DataFrame(list(iter_rows(root, series)))
    if len(series) > 1 and not frame.empty:
        rank = {s: i for i, s in enumerate(series)}
        frame = (frame.assign(_rank=frame["series"].map(rank))
                 .sort_values(["date", "isin", "_rank"], kind="stable")
                 .drop_duplicates(["date", "isin"], keep="first")
                 .drop(columns="_rank").reset_index(drop=True))
    return frame


def build(
    *,
    bhavcopy_root: Path = BHAVCOPY_ROOT,
    actions_root: Path = ACTIONS_ROOT,
    series: tuple[str, ...] = TRADABLE_SERIES,
    implied_actions: bool = True,
    abbreviated_split_rows: bool = True,
    etf_splits: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame, list[Entity], dict[str, list[tuple[date, float]]]]:
    frame = load_frame(bhavcopy_root, series)
    mapping, entities = build_identity_chains(frame)

    # Fold renames into the canonical identity BEFORE anything is panelled, so no
    # downstream consumer ever sees ADANIGAS die and ATGL list in its place.
    renames = link_renames(entities)
    if renames:
        mapping = {key: renames.get(value, value) for key, value in mapping.items()}
        surviving = {e.entity_id: e for e in entities}
        for old, new in renames.items():
            gone, keeps = surviving.get(old), surviving.get(new)
            if gone is None or keeps is None:
                continue
            for isin in gone.isins:
                if isin not in keeps.isins:
                    keeps.isins.append(isin)
            if gone.first_date and (keeps.first_date is None or gone.first_date < keeps.first_date):
                keeps.first_date = gone.first_date
            surviving.pop(old, None)
        entities = list(surviving.values())

    actions = load_actions(actions_root)
    if abbreviated_split_rows:
        actions = abbreviated_splits(actions)
    factors = adjustment_factors(actions, entities)
    if implied_actions or etf_splits:
        labelled = frame.assign(entity=[mapping.get(k, f"{k[0]}:{k[1]}") for k in
                                        zip(frame["symbol"].astype(str), frame["isin"].astype(str))])
        extra = implied_action_factors(labelled, actions, entities, factors) if implied_actions else {}
        for entity_id, events in (etf_split_factors(labelled) if etf_splits else {}).items():
            extra[entity_id] = extra.get(entity_id, []) + events
        for entity_id, events in extra.items():
            factors[entity_id] = sorted(factors.get(entity_id, []) + events)
    closes = adjusted_close_panel(frame, mapping, factors)
    turnover = turnover_panel(frame, mapping)
    return closes, turnover, entities, factors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bhavcopy-root", type=Path, default=BHAVCOPY_ROOT)
    parser.add_argument("--actions-root", type=Path, default=ACTIONS_ROOT)
    parser.add_argument("--lake-root", type=Path, default=Path("research/data/lake/normalized/market_data"))
    parser.add_argument("--out", type=Path, default=Path("research/data/lake/reference/pit_panel"))
    parser.add_argument("--no-write", action="store_true")
    # MFT-202 (2026-10-01): the approved package is the default, so the nightly
    # refresh keeps it. The pre-package panel: --series EQ --no-implied-actions
    # --no-abbreviated-splits --no-etf-splits.
    parser.add_argument(
        "--series", default=",".join(TRADABLE_SERIES),
        help="comma-separated bhavcopy series, highest priority first (MFT-199). "
             f"Default {','.join(TRADABLE_SERIES)}; {','.join(DEFAULT_SERIES)} is the pre-MFT-202 panel.")
    parser.add_argument(
        "--implied-actions", action=argparse.BooleanOptionalAction, default=True,
        help="adjust demergers, schemes of arrangement and rights issues from the "
             "ex-date price (MFT-200).")
    parser.add_argument(
        "--abbreviated-splits", action=argparse.BooleanOptionalAction, default=True,
        help="read NSE's 'Fv Splt Frm Rs X To Rs Y' rows as splits (MFT-211).")
    parser.add_argument(
        "--etf-splits", action=argparse.BooleanOptionalAction, default=True,
        help="adjust ETF/MF unit splits read from the bhavcopy (MFT-201).")
    args = parser.parse_args(argv)
    series = tuple(s.strip() for s in args.series.split(",") if s.strip())

    closes, turnover, entities, factors = build(
        bhavcopy_root=args.bhavcopy_root, actions_root=args.actions_root, series=series,
        implied_actions=args.implied_actions, abbreviated_split_rows=args.abbreviated_splits,
        etf_splits=args.etf_splits)

    multi_isin = [e for e in entities if len(e.isins) > 1]
    print(f"entities: {len(entities):,}  ({len(multi_isin)} span more than one ISIN)")
    print(f"panel: {closes.shape[0]:,} sessions x {closes.shape[1]:,} entities")
    print(f"entities with an adjustment applied: {len(factors):,}")
    for entity in multi_isin[:5]:
        print(f"   chained {entity.symbol:14s} {' -> '.join(entity.isins)}")

    report = validate_against_lake(closes, args.lake_root, entities=entities)
    print("\nvalidation against the Upstox lake (daily RETURNS, not levels):")
    print(json.dumps(report, indent=2, sort_keys=True, default=str))

    if not args.no_write:
        # npz, not parquet: no parquet engine is installed in this venv, and a
        # silent write failure here would leave a study reading a stale panel.
        # `liquid_universe.load_panel` reads this format already.
        args.out.mkdir(parents=True, exist_ok=True)
        for name, panel in (("adjusted_close", closes), ("turnover", turnover)):
            save_panel(panel, args.out / f"{name}.npz")
        entity_rows = [
            {"entity_id": e.entity_id, "symbol": e.symbol, "isins": e.isins,
             "first_date": str(e.first_date), "last_date": str(e.last_date)}
            for e in sorted(entities, key=lambda x: x.entity_id)
        ]
        (args.out / "entities.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in entity_rows), encoding="utf-8")
        print(f"\nwrote {args.out}/adjusted_close.npz, turnover.npz, entities.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
