"""MFT-250: declare a NIFTY futures cell as a margined book (MFT-221 P4).

A futures position costs its margin, not its contract value: one NIFTY lot
(65 x ~22,275 = ~INR 14.5 lakh of exposure) needs ~INR 1.64 lakh posted. The
contract value is still what P&L, statutory charges and risk move on, so edge
stays measured per rupee of notional; only capital is counted on margin.

At LOTS_PER_LEG lots on an INR 5M book the exposure is ~2.9x the capital, so the
drawdown this module reports is on margin capital at that leverage, as P4(b)
requires before position_granularity may count lots against margin.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from data.research.bar_backtester import risk_block

# Fallback only: the first reading, Upstox /v2/charges/margin, product D,
# 2026-10-09 (MFT-250), long 1 lot of the front NIFTY future, lot 65, at 22,275.
# Studies use the newest margin_snapshot.py snapshot when one exists.
MARGIN_PER_LOT_INR = 164_258.0
NOTIONAL_PER_LOT_INR = 65 * 22_275.0
MARGIN_SOURCE = "Upstox /v2/charges/margin, product D, 2026-10-09: 1 lot (65) front NIFTY future at 22,275"
# Declared by the Head of Trading in session chat, 2026-10-09: the fewest lots
# position_granularity accepts (10 a leg).
LOTS_PER_LEG = 10


def margin_inputs() -> tuple[float, float, str]:
    """(margin a lot, contract value a lot, source): the newest daily snapshot
    (`margin_snapshot.py`), else the 2026-10-09 fallback reading."""
    from data.research.margin_snapshot import latest_future_margin
    return latest_future_margin() or (MARGIN_PER_LOT_INR, NOTIONAL_PER_LOT_INR, MARGIN_SOURCE)


def leverage(capital: float, notional_per_lot: float | None = None) -> float:
    """Exposure / capital at LOTS_PER_LEG lots, held constant through the sample."""
    return LOTS_PER_LEG * (notional_per_lot or margin_inputs()[1]) / capital


def margined_blocks(pnl_inr: pd.Series, *, capital: float, basis: str, net_edge_bps: float,
                    statutory_bps: float, slippage_bps_per_side: float, session_note: str) -> dict[str, Any]:
    """`margined_book`, `risk` (on margin capital) and `cost_sensitivity` for a
    one-instrument futures book. `pnl_inr` is the book's net P&L in rupees on
    `capital` at `leverage(capital)`, dated by session, over a sample that must
    span the 2020 crash for P4(b) to apply."""
    margin, notional, source = margin_inputs()
    lev = leverage(capital, notional)
    pnl = pnl_inr.groupby(pd.DatetimeIndex(pnl_inr.index).normalize()).sum().sort_index()
    risk = risk_block(pnl, capital, basis, "delivery")
    if risk is not None:
        risk.update(capital_basis="margin", leverage=round(lev, 4), session_basis=session_note)
    return {
        "margined_book": {
            "instrument_class": "equity_futures",
            "margin_per_lot_inr": margin,
            "notional_per_lot_inr": notional,
            "lots_per_leg": LOTS_PER_LEG,
            "leverage": round(lev, 4),
            "margin_source": source,
            "sample_start": str(pnl.index[0].date()),
            "sample_end": str(pnl.index[-1].date()),
        },
        "risk": risk,
        # Per rupee of notional, like the deflation series: one entry and one exit
        # fill per observation, each the full exposure.
        "cost_sensitivity": {
            "slippage_bps_per_side": slippage_bps_per_side,
            "fill_per_entry_notional": 2.0,
            "fill_turnover_per_observation": 2.0,
            "statutory_bps_per_round_trip": statutory_bps,
            "slippage_bps_per_round_trip": 2.0 * slippage_bps_per_side,
            "instrument_class": ["equity_futures"],
            "net_edge_bps_at_base": net_edge_bps,
        },
    }


def demo() -> None:
    """Self-check: 10 lots on INR 5M is ~2.9x; a -1% day on notional is -2.9% of margin capital."""
    days = pd.to_datetime(["2020-01-02", "2020-03-23", "2020-05-04"])
    assert 2.89 < leverage(5_000_000.0, NOTIONAL_PER_LOT_INR) < 2.90
    lev = leverage(5_000_000.0)
    pnl = pd.Series([0.0, -0.01 * lev * 5_000_000.0, 0.0], index=days)
    blocks = margined_blocks(pnl, capital=5_000_000.0, basis="b", net_edge_bps=1.0, statutory_bps=5.6,
                             slippage_bps_per_side=2.0, session_note="daily")
    assert abs(blocks["risk"]["worst_session_frac"] + 0.01 * lev) < 1e-12
    assert blocks["risk"]["capital_basis"] == "margin"
    assert blocks["margined_book"]["sample_start"] == "2020-01-02"
    book = blocks["margined_book"]
    assert book["lots_per_leg"] * book["margin_per_lot_inr"] <= 5_000_000.0 < book["lots_per_leg"] * book["notional_per_lot_inr"]
    print("margined_futures demo ok, leverage", round(lev, 4))


if __name__ == "__main__":
    demo()
