"""MFT-250: a futures cell is sized on margin; P&L and risk stay on contract value."""
from data.research import margined_futures as mf


def test_margined_futures_self_check() -> None:
    mf.demo()


def test_capital_is_margin_and_exposure_is_contract_value() -> None:
    # One lot needs its margin, not its contract value; 10 lots fit INR 5M of margin
    # while carrying ~2.9x the capital in exposure.
    assert mf.MARGIN_PER_LOT_INR < mf.NOTIONAL_PER_LOT_INR / 5
    assert mf.LOTS_PER_LEG * mf.MARGIN_PER_LOT_INR <= 5_000_000.0
    assert 2.8 < mf.leverage(5_000_000.0) < 3.0
