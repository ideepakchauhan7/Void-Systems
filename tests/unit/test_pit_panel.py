from __future__ import annotations

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from data.research.corporate_actions import CorporateAction
from data.research.pit_panel import (
    Entity,
    adjusted_close_panel,
    adjustment_factors,
    build_identity_chains,
    link_renames,
    turnover_panel,
)


def rows(records: list[tuple[str, str, str, float, float]]) -> pd.DataFrame:
    """(date, symbol, isin, close, turnover)."""
    return pd.DataFrame(
        [{"date": date.fromisoformat(d), "symbol": s, "isin": i,
          "close": c, "turnover": t} for d, s, i, c, t in records]
    )


def sessions(start: str, n: int) -> list[str]:
    return [(pd.Timestamp(start) + pd.Timedelta(days=k)).strftime("%Y-%m-%d") for k in range(n)]


# --------------------------------------------------------------------------
# identity: splits, reassignment, illiquidity
# --------------------------------------------------------------------------


def test_an_isin_change_within_one_symbol_is_the_same_company() -> None:
    """A split issues a new ISIN. BAJFINANCE went INE296A01016 -> INE296A01032
    and is alive and enormous; counting that as a death is how the naive
    survivorship measure read 43.6% against a real rate near 0.45%/yr."""
    days = sessions("2020-01-01", 6)
    frame = rows([(d, "ACME", "INE_OLD" if k < 3 else "INE_NEW", 100.0, 1e7)
                  for k, d in enumerate(days)])
    mapping, entities = build_identity_chains(frame)
    assert len(entities) == 1
    assert entities[0].isins == ["INE_OLD", "INE_NEW"]


def test_a_symbol_reassigned_after_a_long_gap_is_a_different_company() -> None:
    """The opposite error. A ticker freed by a delisting can be handed to someone
    else, and merging those two price series would be worse than any survivorship
    bias this module removes."""
    early = [(d, "ZZZ", "INE_FIRST", 100.0, 1e7) for d in sessions("2018-01-01", 3)]
    late = [(d, "ZZZ", "INE_SECOND", 50.0, 1e7) for d in sessions("2022-01-01", 3)]
    mapping, entities = build_identity_chains(rows(early + late))
    assert len(entities) == 2
    assert {e.isins[0] for e in entities} == {"INE_FIRST", "INE_SECOND"}


def test_an_illiquid_name_that_stops_printing_is_not_shattered() -> None:
    """The bug this caught in the field: gating a new entity on ANY gap split
    every microcap into fragments that shared one id, silently collapsing 10,335
    entities into 3,885 panel columns. An unchanged ISIN with a gap is one
    company that did not trade."""
    days = sessions("2020-01-01", 3) + sessions("2020-06-01", 3)
    frame = rows([(d, "THIN", "INE_SAME", 10.0, 1e5) for d in days])
    _, entities = build_identity_chains(frame)
    assert len(entities) == 1


def test_entity_ids_are_unique_or_the_build_fails_loudly() -> None:
    days = sessions("2020-01-01", 4)
    frame = rows([(d, "OK", "INE_A", 10.0, 1e5) for d in days])
    mapping, entities = build_identity_chains(frame)
    assert len({e.entity_id for e in entities}) == len(entities)
    assert mapping[("OK", "INE_A")] == entities[0].entity_id


# --------------------------------------------------------------------------
# identity: renames
# --------------------------------------------------------------------------


def test_a_rename_is_linked_through_the_surviving_isin() -> None:
    """ADANIGAS -> ATGL, ADANITRANS -> ADANIENSOL. The symbol changes and the
    ISIN does not, which is exactly what makes it detectable."""
    old = Entity("ADANIGAS:INE399L01023", "ADANIGAS", ["INE399L01023"],
                 date(2018, 1, 1), date(2021, 1, 12))
    new = Entity("ATGL:INE399L01023", "ATGL", ["INE399L01023"],
                 date(2021, 1, 13), date(2026, 1, 1))
    assert link_renames([old, new]) == {old.entity_id: new.entity_id}


def test_a_rename_chain_lands_on_the_last_identity() -> None:
    """Renamed twice must resolve to the end of the chain, not the middle."""
    a = Entity("A:INE1", "A", ["INE1"], date(2016, 1, 1), date(2018, 1, 1))
    b = Entity("B:INE1", "B", ["INE1"], date(2018, 1, 2), date(2020, 1, 1))
    c = Entity("C:INE1", "C", ["INE1"], date(2020, 1, 2), date(2026, 1, 1))
    resolved = link_renames([a, b, c])
    assert resolved[a.entity_id] == c.entity_id
    assert resolved[b.entity_id] == c.entity_id


def test_an_unrelated_company_is_not_linked() -> None:
    a = Entity("A:INE1", "A", ["INE1"], date(2016, 1, 1), date(2018, 1, 1))
    b = Entity("B:INE2", "B", ["INE2"], date(2018, 1, 2), date(2026, 1, 1))
    assert link_renames([a, b]) == {}


def test_a_long_dormant_isin_is_not_linked_as_a_rename() -> None:
    a = Entity("A:INE1", "A", ["INE1"], date(2016, 1, 1), date(2016, 6, 1))
    b = Entity("B:INE1", "B", ["INE1"], date(2024, 1, 1), date(2026, 1, 1))
    assert link_renames([a, b], max_gap_days=400) == {}


# --------------------------------------------------------------------------
# corporate-action adjustment
# --------------------------------------------------------------------------


def test_a_split_makes_the_return_continuous() -> None:
    """RELIANCE's 1:1 bonus prints a naive -49.8% in raw bhavcopy data. After
    adjustment the return across the ex-date must be ordinary."""
    days = sessions("2024-10-25", 6)
    prices = [2000.0, 2000.0, 2000.0, 1000.0, 1000.0, 1000.0]   # 1:1 on the 4th
    frame = rows([(d, "RIL", "INE_R", p, 1e9) for d, p in zip(days, prices)])
    mapping, entities = build_identity_chains(frame)
    action = CorporateAction(isin="INE_R", symbol="RIL",
                             ex_date=date.fromisoformat(days[3]),
                             kind="bonus", factor=0.5, subject="Bonus 1:1")
    factors = adjustment_factors([action], entities)
    panel = adjusted_close_panel(frame, mapping, factors)
    returns = panel.iloc[:, 0].pct_change().dropna()
    assert returns.abs().max() < 1e-9


def test_adjustment_applies_strictly_before_the_ex_date() -> None:
    """On the ex-date the market has already repriced. Scaling that day too
    would double-count the action."""
    days = sessions("2024-01-01", 4)
    frame = rows([(d, "X", "INE_X", 100.0, 1e7) for d in days])
    mapping, entities = build_identity_chains(frame)
    action = CorporateAction("INE_X", "X", date.fromisoformat(days[2]),
                             "split", 0.5, "Face Value Split")
    panel = adjusted_close_panel(frame, mapping, adjustment_factors([action], entities))
    values = panel.iloc[:, 0].tolist()
    assert values[:2] == pytest.approx([50.0, 50.0])
    assert values[2:] == pytest.approx([100.0, 100.0])


def test_an_isin_shared_with_a_dead_entity_adjusts_the_one_trading_across_the_ex_date() -> None:
    """MFT-173: NSE keeps a company's original ISIN on later actions, and matching the
    ISIN alone (last entity wins) sent SSWL's 2022 split to a dead entity, leaving the
    live one a -79.5% day. The live one is listed first so a last-wins lookup fails."""
    live = Entity("SSWL:INE_NEW", "SSWL", ["INE_NEW", "INE_OLD"], date(2021, 1, 1), date(2026, 9, 25))
    dead = Entity("SSWL:INE_OLD", "SSWL", ["INE_OLD"], date(2015, 9, 1), date(2016, 3, 31))
    split = CorporateAction("INE_OLD", "SSWL", date(2022, 11, 10), "split", 0.2, "Face Value Split")
    assert adjustment_factors([split], [live, dead]) == {"SSWL:INE_NEW": [(date(2022, 11, 10), 0.2)]}
    early = CorporateAction("INE_OLD", "SSWL", date(2016, 1, 5), "bonus", 0.5, "Bonus 1:1")
    assert adjustment_factors([early], [live, dead]) == {"SSWL:INE_OLD": [(date(2016, 1, 5), 0.5)]}
    # No entity prints on both sides: the jump is in no column, so nothing is applied.
    gap = CorporateAction("INE_OLD", "SSWL", date(2018, 6, 1), "split", 0.5, "Face Value Split")
    assert adjustment_factors([gap], [live, dead]) == {}
    # The symbol fallback is held to the same span rule.
    renamed = CorporateAction("INE_GONE", "SSWL", date(2023, 2, 1), "split", 0.5, "Face Value Split")
    assert adjustment_factors([renamed], [live, dead]) == {"SSWL:INE_NEW": [(date(2023, 2, 1), 0.5)]}


def test_a_same_day_bonus_and_split_filed_as_two_rows_both_apply() -> None:
    """MFT-180: LINC 2024-12-20 carries 'Bonus 1:1' and a 10 -> 5 split as two rows,
    both 0.5. De-duplicating on (date, factor) kept one and left a false -50% day.
    The same action re-worded still collapses to one."""
    linc = Entity("LINC:INE802B01019", "LINC", ["INE802B01019"], date(2015, 9, 1), date(2026, 9, 25))
    ex = date(2024, 12, 20)
    bonus = CorporateAction("INE802B01019", "LINC", ex, "bonus", 0.5, "Bonus 1:1")
    split = CorporateAction("INE802B01019", "LINC", ex, "split", 0.5, "Face Value Split From Rs 10/- To Rs 5/-")
    reworded = CorporateAction("INE802B01019", "LINC", ex, "bonus", 0.5, "Bonus - 1:1")
    assert adjustment_factors([bonus, split, reworded], [linc]) == {linc.entity_id: [(ex, 0.5), (ex, 0.5)]}


def test_a_named_exclusion_is_not_applied() -> None:
    """MFT-173 option (b): NSE's GATECH 'Bonus 1:4' ex 2017-01-10 has no footprint in
    the raw bhavcopy, so it is excluded by name. Any other action on the ISIN still applies."""
    stampede = Entity("STAMPEDE:INE224E01028", "STAMPEDE", ["INE224E01028"], date(2015, 9, 1), date(2019, 1, 1))
    row = CorporateAction("INE224E01028", "GATECH", date(2017, 1, 10), "bonus", 0.8, " Bonus 1:4")
    assert adjustment_factors([row], [stampede]) == {}
    other = CorporateAction("INE224E01028", "GATECH", date(2018, 1, 10), "bonus", 0.8, " Bonus 1:4")
    assert adjustment_factors([other], [stampede]) == {"STAMPEDE:INE224E01028": [(date(2018, 1, 10), 0.8)]}


def test_an_absurd_factor_is_refused_rather_than_applied() -> None:
    """A parse failure must not silently rewrite eleven years of prices."""
    days = sessions("2024-01-01", 3)
    frame = rows([(d, "X", "INE_X", 100.0, 1e7) for d in days])
    _, entities = build_identity_chains(frame)
    absurd = CorporateAction("INE_X", "X", date.fromisoformat(days[1]),
                             "split", 1e6, "garbage")
    assert adjustment_factors([absurd], entities) == {}


def test_turnover_is_never_adjusted() -> None:
    """Rupees are rupees whatever the share count. Applying a price factor to
    turnover would corrupt the one quantity in the archive that is already
    point-in-time correct."""
    days = sessions("2024-01-01", 3)
    frame = rows([(d, "X", "INE_X", 100.0, 5e7) for d in days])
    mapping, _ = build_identity_chains(frame)
    panel = turnover_panel(frame, mapping)
    assert panel.to_numpy().ravel().tolist() == pytest.approx([5e7] * 3)


# --------------------------------------------------------------------------
# consuming the panel: momentum_study.load_closes_pit and friends
# --------------------------------------------------------------------------


def _write_pit_panel(root, entities, closes_df, turnover_df) -> None:
    from data.research.liquid_universe import save_panel

    root.mkdir(parents=True, exist_ok=True)
    save_panel(closes_df, root / "adjusted_close.npz")
    save_panel(turnover_df, root / "turnover.npz")
    (root / "entities.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in entities), encoding="utf-8")


def test_load_closes_pit_relabels_entities_and_folds_isins(tmp_path) -> None:
    """A study keys on NSE_EQ_<isin> and the calendar joins on the ISIN in each
    filing, but the panel is one column per company. `load_closes_pit` relabels
    to NSE_EQ_<first_isin> and `pit_isin_aliases` folds a post-split ISIN onto it,
    so a split neither drops an event nor double-weights the cross-section."""
    from data.research.momentum_study import (
        load_closes_pit,
        pit_isin_aliases,
        pit_notional_panel,
    )

    idx = pd.to_datetime(sessions("2024-01-01", 30))
    entities = [
        {"entity_id": "SPLIT:INE_OLD", "symbol": "SPLIT", "isins": ["INE_OLD", "INE_NEW"],
         "first_date": "2024-01-01", "last_date": "2024-01-30"},
        {"entity_id": "PLAIN:INE_P", "symbol": "PLAIN", "isins": ["INE_P"],
         "first_date": "2024-01-01", "last_date": "2024-01-30"},
    ]
    closes_df = pd.DataFrame({"SPLIT:INE_OLD": 100.0, "PLAIN:INE_P": 50.0}, index=idx)
    turnover_df = pd.DataFrame({"SPLIT:INE_OLD": 9e7, "PLAIN:INE_P": 3e7}, index=idx)
    _write_pit_panel(tmp_path, entities, closes_df, turnover_df)

    closes, frames = load_closes_pit(tmp_path, min_names_per_date=1)
    assert set(closes.columns) == {"NSE_EQ_INE_OLD", "NSE_EQ_INE_P"}
    assert closes.index.tz is None
    # close * synthetic volume reconstructs the real rupee turnover
    frame = frames["NSE_EQ_INE_OLD"]
    assert (frame["close"] * frame["volume"]).round().tolist() == pytest.approx([9e7] * 30)

    alias = pit_isin_aliases(tmp_path)
    assert alias["NSE_EQ_INE_NEW"] == "NSE_EQ_INE_OLD"
    assert alias["NSE_EQ_INE_OLD"] == "NSE_EQ_INE_OLD"

    notional = pit_notional_panel(tmp_path, min_names_per_date=1)
    assert set(notional.columns) == {"NSE_EQ_INE_OLD", "NSE_EQ_INE_P"}
    assert notional["NSE_EQ_INE_OLD"].iloc[0] == pytest.approx(9e7)


# --------------------------------------------------------------------------
# MFT-200 implied factors; MFT-211 abbreviated splits
# --------------------------------------------------------------------------


def _implied(prices: list[float], action: CorporateAction, existing=None):
    from data.research.pit_panel import implied_action_factors
    days = sessions("2024-01-01", len(prices))
    frame = rows([(d, "X", "INE_X", p, 1e7) for d, p in zip(days, prices)])
    mapping, entities = build_identity_chains(frame)
    labelled = frame.assign(entity=[mapping[(s, i)] for s, i in zip(frame["symbol"], frame["isin"])])
    return frame, mapping, implied_action_factors(labelled, [action], entities, existing or {})


def test_a_demerger_is_adjusted_on_its_ex_date_close() -> None:
    """The ex-day close over the last close before it: the ex-day return becomes
    zero, rather than inheriting the special pre-open's mispriced open."""
    action = CorporateAction("INE_X", "X", date(2024, 1, 3), "demerger", None, "Demerger")
    frame, mapping, factors = _implied([100.0, 100.0, 57.0, 58.0], action)
    assert factors == {"X:INE_X": [(date(2024, 1, 3), pytest.approx(0.57))]}
    panel = adjusted_close_panel(frame, mapping, factors)
    assert panel.iloc[:, 0].pct_change().iloc[2] == pytest.approx(0.0)


def test_a_small_spin_off_or_merger_is_left_alone() -> None:
    """Above 0.90 a drop is inside ordinary overnight moves; adjusting it would erase
    a real return. Arrangements are read from their subject, not classify()."""
    arrangement = CorporateAction("INE_X", "X", date(2024, 1, 3), "other", None, "Scheme Of Arrangement")
    assert _implied([100.0, 100.0, 95.0], arrangement)[2] == {}
    assert _implied([100.0, 100.0, 60.0], arrangement)[2]["X:INE_X"][0][1] == pytest.approx(0.60)


def test_a_rights_factor_is_clipped_to_its_theoretical_range() -> None:
    """1:1 at premium 40 on a 100 close: ex-rights 70.5-75 (face value Rs 1-10)."""
    from data.research.pit_panel import rights_terms
    rights = CorporateAction("INE_X", "X", date(2024, 1, 3), "rights", None, "Rights 1:1 @ Premium Rs 40/-")
    assert rights_terms(rights.subject) == (1, 1, 40.0)
    assert _implied([100.0, 100.0, 50.0], rights)[2]["X:INE_X"][0][1] == pytest.approx(0.705)
    assert _implied([100.0, 100.0, 73.0], rights)[2]["X:INE_X"][0][1] == pytest.approx(0.73)
    assert _implied([100.0, 100.0, 99.0], rights)[2]["X:INE_X"][0][1] == pytest.approx(0.75)
    no_price = CorporateAction("INE_X", "X", date(2024, 1, 3), "rights", None, "Rights 2:7")
    assert _implied([100.0, 100.0, 50.0], no_price)[2] == {}
    assert rights_terms("Rights 1:50 @ Premium Rs 175 With 6 Warrants For 50 Equity Shares") is None


def test_no_implied_factor_on_an_ex_date_that_already_has_a_split() -> None:
    action = CorporateAction("INE_X", "X", date(2024, 1, 3), "demerger", None, "Demerger")
    existing = {"X:INE_X": [(date(2024, 1, 3), 0.5)]}
    assert _implied([100.0, 100.0, 30.0], action, existing)[2] == {}


def test_an_abbreviated_face_value_split_is_read_as_a_split() -> None:
    """MFT-211: "Fv Splt Frm Rs 10 To Re 1" (JSWSTEEL 2017-01-04) classified as other."""
    from data.research.pit_panel import abbreviated_splits
    raw = CorporateAction("INE019A01020", "JSWSTEEL", date(2017, 1, 4), "other", None, "Fv Splt Frm Rs 10 To Re 1")
    agm = CorporateAction("INE019A01020", "JSWSTEEL", date(2017, 7, 4), "other", None, "Annual General Meeting")
    fixed, untouched = abbreviated_splits([raw, agm])
    assert (fixed.kind, fixed.factor) == ("split", pytest.approx(0.1)) and fixed.adjustable
    assert untouched is agm


def test_an_abbreviated_face_value_split_with_split_kind_and_missing_factor_is_repaired() -> None:
    """Repair historical rows already classified as split but lacking a parsed factor."""
    from data.research.pit_panel import abbreviated_splits
    raw = CorporateAction("INE040H01021", "SOLARINDS", date(2016, 7, 13),
                          "split", None, "Fv Splt Frm Rs 10 To Rs 2")
    unrelated = CorporateAction("INE040H01021", "SOLARINDS", date(2016, 7, 14),
                                "split", None, "Face Value Split")

    fixed, untouched = abbreviated_splits([raw, unrelated])

    assert fixed.kind == "split"
    assert fixed.factor == pytest.approx(0.2)
    assert fixed.adjustable
    assert untouched is unrelated


def test_an_etf_unit_split_is_read_from_price_and_volume() -> None:
    """MFT-201: NSE files no split rows for ETF units. A 1:100 split (GOLDBEES
    2019-12-19, 0.00998) is a fall to <= 0.6 with traded units at least doubling;
    a real ETF crash on thin volume (EBANK 2020-03-27, 0.27x) is not a split, and
    neither is an equity's drop."""
    from data.research.pit_panel import etf_split_factors
    days = sessions("2019-12-17", 3)
    frame = pd.DataFrame([
        {"date": date.fromisoformat(d), "isin": i, "entity": i, "close": c, "volume": v}
        for i, closes, volumes in [
            ("INF_GOLD", [3359.6, 3359.6, 33.53], [1e4, 1e4, 3.8e6]),
            ("INF_EBANK", [3810.0, 3810.0, 2238.7], [100.0, 100.0, 27.0]),
            ("INE_EQ", [100.0, 100.0, 10.0], [1e4, 1e4, 1e5]),
        ] for d, c, v in zip(days, closes, volumes)])
    factors = etf_split_factors(frame)
    assert list(factors) == ["INF_GOLD"]
    assert factors["INF_GOLD"] == [(date.fromisoformat(days[2]), pytest.approx(0.00998, abs=1e-4))]
