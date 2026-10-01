from __future__ import annotations

from datetime import date

import pytest

from data.research.corporate_actions import (
    ADJUSTABLE,
    UNADJUSTABLE,
    adjustment_factor,
    classify,
    load_actions,
    to_actions,
)


def row(**kw) -> dict:
    base = {"isin": "INE002A01018", "symbol": "RELIANCE",
            "exDate": "28-Oct-2024", "subject": "Bonus 1:1"}
    base.update(kw)
    return base


# --------------------------------------------------------------------------
# the factor convention, which is easy to invert by accident
# --------------------------------------------------------------------------


def test_a_one_for_one_bonus_halves_earlier_prices() -> None:
    """RELIANCE, ex-date 2024-10-28: the archive shows a previous close of
    2,655.70 against a close of 1,334.35. Halving the earlier price turns a naive
    -49.8% into +0.5%, which is a day's move rather than a catastrophe."""
    assert adjustment_factor("Bonus 1:1") == pytest.approx(0.5)
    assert 1334.35 / (2655.70 * 0.5) - 1 == pytest.approx(0.0049, abs=0.001)


def test_the_factor_is_never_inverted() -> None:
    """Inverted, every split would double a price instead of halving it and the
    panel would be worse than leaving it unadjusted."""
    for subject in ("Bonus 1:1", "Bonus 1:2",
                    "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"):
        assert adjustment_factor(subject) < 1.0


def test_a_bonus_shares_out_over_the_holding_plus_the_new_shares() -> None:
    """`a:b` is a new shares for every b HELD, so the holding becomes b + a."""
    assert adjustment_factor("Bonus 1:2") == pytest.approx(2 / 3)
    assert adjustment_factor("Bonus 2:1") == pytest.approx(1 / 3)
    assert adjustment_factor("Bonus 3:5") == pytest.approx(5 / 8)


def test_a_face_value_split_scales_by_the_face_values() -> None:
    """GPIL, ex 2024-10-04: Rs 5 to Re 1 turned a raw -80.2% into -1.2%."""
    subject = "Face Value Split (Sub-Division) - From Rs 5/- Per Share To Re 1/- Per Share"
    assert adjustment_factor(subject) == pytest.approx(0.2)
    assert 206.85 / (1046.65 * 0.2) - 1 == pytest.approx(-0.012, abs=0.002)


def test_re_and_rs_are_both_understood() -> None:
    """NSE writes one rupee as 'Re 1' and everything else as 'Rs'. Missing that
    would silently drop every split down to a one-rupee face value."""
    assert adjustment_factor(
        "Face Value Split (Sub-Division) - From Rs 2/- Per Share To Re 1/- Per Share"
    ) == pytest.approx(0.5)


def test_a_consolidation_needs_no_special_case() -> None:
    """A reverse split is the same arithmetic with the inequality reversed."""
    assert adjustment_factor(
        "Face Value Consolidation - From Re 1/- Per Share To Rs 10/- Per Share"
    ) == pytest.approx(10.0)


def test_the_older_subject_format_parses() -> None:
    """NSE used a terser wording in the earlier years, without the "Per Share"
    suffix and with a dash before a bonus ratio. Requiring the newer form left 22
    share-count actions unparsed on the first backfill, and an unparsed split is
    a -80% return left sitting in the panel."""
    assert adjustment_factor("Face Value Split From Rs 10 To Rs 1") == pytest.approx(0.1)
    assert adjustment_factor("Face Value Split From Rs 10 To Rs 5") == pytest.approx(0.5)
    assert adjustment_factor(
        "Face Value Split From Rs 10 To Re 1 (Record Date Revised)") == pytest.approx(0.1)


@pytest.mark.parametrize("subject, factor", [
    # every share-count format NSE's 2011-15 feed used that the parser missed
    # (MFT-172); each is a real equity action in that window
    ("Bonus Issue 1 : 1", 0.5),                                            # GRUH 2014
    ("Bonus Shares In The Ratio Of 1:1", 0.5),                             # MANAPPURAM 2011
    ("Face Value Split Rs.10/- To Rs.2/-", 0.2),                           # SYMPHONY 2012
    ("Face Value Split Rs 10 To Rs 5", 0.5),                               # 20MICRONS 2013
    ("Face Value Split Rs 10 To Rs 2", 0.2),                               # M&MFIN 2013
    ("Face Value Split Rs 10 To Re 1", 0.1),                               # ASIANPAINT 2013
    ("Face Value Split Rs.10/- To Re.1/- Per Share", 0.1),                 # SBIN 2014
    ("Face Valus Split (Sub-Division) - From Rs 10/- Per To Rs 2/- Per Share", 0.2),  # CORPBANK 2015
    ("Face Value Split Rs 10 To Rs 1", 0.1),                               # GRANULES 2015
])
def test_the_2011_2015_subject_formats_parse(subject: str, factor: float) -> None:
    assert adjustment_factor(subject) == pytest.approx(factor)


@pytest.mark.parametrize("subject", [
    "Scheme Of Arrangement - Bonus Debentures 6:1",
    "Annual General Meeting/Dividend Rs.3/- Per Share/Scheme Of Arrangement - "
    "Bonus Debentures 1:1 (Purpose Revised)",
    "Bonus Preference Shares 21:1",
    "Scheme Of Arrangement - Issue Of Bonus Debentures",
    "Scheme Of Arrangement - Bonus Ncrps 1:10",
    # a capital reduction is not a share-count change, even when it reads like a split
    "Capital Reduction Rs 10 To Rs 3.30 / Consolidation Rs 3.30 To Rs.10",
    "Capital Reduction -  From Rs 10/- To Rs 4/- Per Share",
    # a bonus of DVR shares issues a different security; the equity count is unchanged
    "Bon 1 Dvr : 20 Eq Shares",
])
def test_the_looser_patterns_still_refuse_non_equity_and_reductions(subject: str) -> None:
    """Loosening the ratio and face-value patterns for the old formats must not
    reach bonus debentures, NCRPS, preference shares or capital reductions."""
    assert adjustment_factor(subject) is None


def test_a_bonus_buried_in_a_combined_subject_parses() -> None:
    """One subject line can carry several actions at once."""
    assert adjustment_factor(
        "Annual General Meeting / Dividend - Rs 3/- Per Share / Bonus - 1:2"
    ) == pytest.approx(2 / 3)


@pytest.mark.parametrize("subject, factor", [
    # MFT-173: taking the bonus alone left BAJFINANCE at -79.6% on 2016-09-08.
    ("Bonus 1:1/Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share", 0.5 * 0.2),
    ("Bonus 4:1/Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 5/- Per Share", 0.2 * 0.5),
    ("Bonus 1:25/ Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 5/- Per Share", 25 / 26 * 0.5),
    ("Bonus 1:2/Face Value Split (Sub-Division) From Rs 2/- Per Share To Re 1/- Per Share", 2 / 3 * 0.5),
])
def test_a_bonus_and_a_split_in_one_subject_both_apply(subject: str, factor: float) -> None:
    assert adjustment_factor(subject) == pytest.approx(factor)


def test_a_fractional_face_value_parses() -> None:
    assert adjustment_factor(
        "Face Value Split - From Rs 10/- Per Share To Rs 0.5/- Per Share"
    ) == pytest.approx(0.05)


# --------------------------------------------------------------------------
# what must NOT be adjusted
# --------------------------------------------------------------------------


def test_a_dividend_is_not_adjusted_away() -> None:
    """A dividend is a real fall in the value of the share. Adjusting it away
    would silently convert a price-return panel into a total-return one."""
    assert classify("Dividend - Rs 5 Per Share") == "dividend"
    assert adjustment_factor("Dividend - Rs 5 Per Share") is None


def test_rights_and_demergers_are_flagged_not_adjusted() -> None:
    """Neither is a pure share-count change: rights need new money from the
    holder, and after a demerger the holder owns two things. No single factor
    makes such a series continuous."""
    assert classify("Rights 1:2 @ Premium Re 1/-") == "rights"
    assert classify("Demerger") == "demerger"
    for subject in ("Rights 1:2 @ Premium Re 1/-", "Demerger"):
        assert adjustment_factor(subject) is None
        assert classify(subject) in UNADJUSTABLE


def test_a_bonus_of_something_other_than_equity_is_never_adjusted() -> None:
    """NSE's feed carries "Bonus - 1 Debenture For 1 Equity Share Held" and
    "Bonus Ncrps 4:1". The holder receives a different instrument and the EQUITY
    share count does not change, so adjusting would halve a price that never
    moved. The ratio regexes happen not to match these today; this makes the
    refusal deliberate, so a later change to the pattern cannot start corrupting
    them silently."""
    for subject in ("Scheme Of Arangement- Bonus - 1 Debenture For 1 Equity Share Held",
                    "Scheme Of Arrangement - Bonus Ncrps 4:1",
                    "Bonus Ncrps 1:116",
                    "Bonus 1:1 of Preference Shares"):
        assert adjustment_factor(subject) is None, subject


def test_an_ordinary_equity_bonus_is_still_adjusted() -> None:
    """The non-equity guard must not swallow the normal case."""
    assert adjustment_factor("Bonus 1:1") == pytest.approx(0.5)


def test_an_unparseable_share_count_action_returns_none_not_one() -> None:
    """None means "could not be determined", 1.0 would mean "no adjustment
    needed". Confusing the two silently leaves a split in the series."""
    assert classify("Bonus issue of shares") == "bonus"
    assert adjustment_factor("Bonus issue of shares") is None


def test_an_unrelated_action_is_neither_adjusted_nor_flagged() -> None:
    assert classify("Interest Payment") == "other"
    assert adjustment_factor("Interest Payment") is None


def test_a_zero_or_negative_ratio_is_refused() -> None:
    assert adjustment_factor("Bonus 1:0") is None
    assert adjustment_factor("Face Value Split - From Rs 0/- Per Share To Rs 2/-") is None


# --------------------------------------------------------------------------
# rows to actions
# --------------------------------------------------------------------------


def test_an_action_carries_its_ex_date_and_isin() -> None:
    action = to_actions([row()])[0]
    assert action.ex_date == date(2024, 10, 28)
    assert action.isin == "INE002A01018"
    assert action.adjustable


def test_a_row_without_an_isin_or_date_is_dropped() -> None:
    assert to_actions([row(isin="")]) == []
    assert to_actions([row(exDate="")]) == []
    assert to_actions([row(exDate="2024-10-28")]) == []   # wrong format, not NSE's


def test_a_dividend_row_survives_but_is_not_adjustable() -> None:
    """It has to stay in the record: a study needs to know a dividend happened
    even though no price factor applies."""
    action = to_actions([row(subject="Dividend - Rs 5 Per Share")])[0]
    assert action.kind == "dividend"
    assert not action.adjustable


def test_actions_come_back_in_date_order() -> None:
    actions = to_actions([row(exDate="28-Oct-2024"), row(exDate="04-Oct-2024", isin="X"),
                          row(exDate="09-Oct-2024", isin="Y")])
    assert [a.ex_date.day for a in actions] == [4, 9, 28]


def test_the_same_action_in_two_windows_is_applied_once(tmp_path) -> None:
    """NSE windows are requested by filing date and repeat an action across
    adjacent ones. Applying a 1:1 bonus twice would quarter the price."""
    import json

    raw = tmp_path / "raw"
    raw.mkdir()
    for name in ("actions_20241001_20241231.jsonl", "actions_20250101_20250331.jsonl"):
        (raw / name).write_text(json.dumps(row()) + "\n", encoding="utf-8")

    actions = load_actions(tmp_path)
    assert len(actions) == 1


def test_two_different_actions_on_one_name_both_survive(tmp_path) -> None:
    """A company can split and pay a dividend in the same quarter."""
    import json

    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "actions_20241001_20241231.jsonl").write_text(
        json.dumps(row()) + "\n"
        + json.dumps(row(subject="Dividend - Rs 5 Per Share", exDate="15-Nov-2024")) + "\n",
        encoding="utf-8")
    assert len(load_actions(tmp_path)) == 2


def test_adjustable_kinds_are_exactly_the_share_count_ones() -> None:
    assert set(ADJUSTABLE) == {"bonus", "split"}
    assert set(UNADJUSTABLE) == {"rights", "demerger", "arrangement"}


def test_schemes_of_arrangement_are_their_own_kind_and_abbreviated_splits_stay_other() -> None:
    """MFT-212. pit_panel (hash-pinned) re-reads "Fv Splt Frm" by its "other" label."""
    assert classify("Scheme Of Arrangement") == "arrangement"
    assert classify("Demerger / Scheme Of Arrangement") == "demerger"
    # Labels the hash-pinned panel reads do not move (RADIOCITY 2023-01-13).
    assert classify("Scheme Of Arrangement - Bonus Ncrps 1:10") == "bonus"
    assert classify("Fv Splt Frm Rs 10 To Rs 2") == "other"
