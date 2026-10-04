"""MFT-208: the universe fingerprint hashes the names priced inside the window,
not every panel column, so it ignores later listings and catches a real change."""
import numpy as np
import pandas as pd

from data.research.overnight_study import priced_universe_fingerprint, universe_fingerprint


def _panel(columns: dict[str, list[float]]) -> pd.DataFrame:
    return pd.DataFrame(columns, index=pd.date_range("2026-01-01", periods=3))


def test_a_name_with_no_price_in_the_window_is_not_in_the_universe() -> None:
    priced = _panel({"A": [1.0, 2.0, 3.0], "B": [1.0, np.nan, 2.0]})
    later_listing = priced.assign(C=np.nan)
    assert priced_universe_fingerprint(later_listing) == priced_universe_fingerprint(priced)
    # The old basis moved with the unpriced column: the defect.
    assert universe_fingerprint(list(later_listing.columns)) != universe_fingerprint(list(priced.columns))


def test_a_change_of_priced_names_changes_the_fingerprint() -> None:
    a_b = _panel({"A": [1.0, 2.0, 3.0], "B": [np.nan, np.nan, 2.0]})
    a_only = _panel({"A": [1.0, 2.0, 3.0], "B": [np.nan, np.nan, np.nan]})
    assert priced_universe_fingerprint(a_b) != priced_universe_fingerprint(a_only)
    assert priced_universe_fingerprint(a_b) == universe_fingerprint(["A", "B"])
