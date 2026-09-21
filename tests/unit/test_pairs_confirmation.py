from __future__ import annotations

from pathlib import Path

import pytest

from data.research.overnight_study import load_universe_file
from data.research.pairs_confirmation_study import (
    CONFIRM_ENTRY_Z,
    CONFIRM_LOOKBACK,
    CONFIRM_SCREEN,
    CONFIRMATION_SECTORS,
    main,
)
from data.research.pairs_study import ENTRY_Z, LOOKBACKS, SCREENS, label_for

A4_UNIVERSE = Path("void-systems/research/data/universe/nifty50_daily_universe.txt")
CONFIRM_UNIVERSE = Path("void-systems/research/data/universe/confirmation50_daily_universe.txt")


# --------------------------------------------------------------------------
# the confirmation must actually be out of sample
# --------------------------------------------------------------------------


def test_the_two_universes_share_no_names() -> None:
    """The entire value of the test. One shared name and it stops being a
    confirmation on data the strategy was never searched over."""
    assert not set(load_universe_file(A4_UNIVERSE)) & set(load_universe_file(CONFIRM_UNIVERSE))


def test_an_overlapping_universe_is_refused_rather_than_run() -> None:
    """Pointing the confirmation at its own reference universe must fail loudly.
    A silently-in-sample 'confirmation' is worse than no confirmation."""
    assert main(["--universe-file", str(A4_UNIVERSE),
                 "--reference-universe", str(A4_UNIVERSE), "--dry-run"]) == 1


def test_both_universes_are_fifty_names() -> None:
    assert len(load_universe_file(A4_UNIVERSE)) == 50
    assert len(load_universe_file(CONFIRM_UNIVERSE)) == 50


# --------------------------------------------------------------------------
# nothing may be tuned
# --------------------------------------------------------------------------


def test_the_confirmed_cell_is_one_a4_actually_declared() -> None:
    """Guards against confirming a configuration that was never in the grid,
    which would be a new hypothesis wearing a confirmation's label."""
    assert CONFIRM_SCREEN in SCREENS
    assert CONFIRM_LOOKBACK in LOOKBACKS
    assert CONFIRM_ENTRY_Z in ENTRY_Z
    assert label_for(CONFIRM_SCREEN, CONFIRM_LOOKBACK, CONFIRM_ENTRY_Z) == "a4pairs_screen5_lb20_z25"


def test_the_confirmation_declares_exactly_one_cell() -> None:
    """A grid here would spend trial budget while reporting as a single test."""
    from data.research import pairs_confirmation_study as module

    for name in ("CONFIRM_SCREEN", "CONFIRM_LOOKBACK", "CONFIRM_ENTRY_Z"):
        assert not isinstance(getattr(module, name), (list, tuple, set))


# --------------------------------------------------------------------------
# the sector map, which is the one place judgement enters
# --------------------------------------------------------------------------


def test_every_declared_sector_can_form_a_pair() -> None:
    for name, members in CONFIRMATION_SECTORS.items():
        assert len(members) >= 2, f"{name} cannot form a pair"


def test_no_symbol_is_claimed_by_two_sectors() -> None:
    """A name in two groups would be paired with itself through a third name and
    double-count its exposure."""
    seen: set[str] = set()
    for members in CONFIRMATION_SECTORS.values():
        for symbol in members:
            assert symbol not in seen, f"{symbol} appears in two sectors"
            seen.add(symbol)


# --------------------------------------------------------------------------
# the universe file format
# --------------------------------------------------------------------------


def test_a_trailing_comment_is_stripped_from_a_universe_line(tmp_path: Path) -> None:
    """The confirmation file carries the trading symbol beside each ISIN key --
    a list of bare keys is unreviewable, and a universe nobody can check is how
    the wrong names get pinned into a study."""
    path = tmp_path / "u.txt"
    path.write_text(
        "# header\n"
        "NSE_EQ_INE001A01001    # ALPHA\n"
        "\n"
        "NSE_EQ_INE002A01002 # BETA\n",
        encoding="utf-8",
    )
    assert load_universe_file(path) == ["NSE_EQ_INE001A01001", "NSE_EQ_INE002A01002"]


def test_the_confirmation_universe_parses_to_clean_instrument_keys() -> None:
    keys = load_universe_file(CONFIRM_UNIVERSE)
    assert all(key.startswith("NSE_EQ_INE") for key in keys)
    assert all("#" not in key and " " not in key for key in keys)
