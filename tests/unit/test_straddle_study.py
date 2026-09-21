from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from data.research.straddle_study import (
    GRID,
    Straddle,
    build_straddles,
    evaluate,
    t_stat,
    walk_forward,
)


def chain_for(expiry: str, spot: float, strikes: list[float], sessions: list[str],
              premium: float = 300.0, drift: float = -50.0) -> list[dict]:
    """One expiry's chain: each strike quoted as CE+PE on every session, with the
    premium decaying by `drift` per session."""
    rows = []
    for i, ts in enumerate(sessions):
        for k in strikes:
            for side in ("CE", "PE"):
                rows.append({
                    "expiry": expiry, "entry_date": sessions[0], "spot_at_entry": spot,
                    "instrument_key": f"{expiry}|{k}|{side}", "trading_symbol": f"N {k} {side}",
                    "strike": k, "option_type": side, "lot_size": 75,
                    "ts": ts, "open": 0.0, "high": 0.0, "low": 0.0,
                    "close": max(1.0, premium / 2 + drift * i), "volume": 100.0,
                })
    return rows


def frame(rows: list[dict]) -> pd.DataFrame:
    f = pd.DataFrame(rows)
    f["ts"] = pd.to_datetime(f["ts"])
    return f


SESSIONS = ["2025-06-16", "2025-06-17", "2025-06-18", "2025-06-19", "2025-06-20", "2025-06-23"]


# --------------------------------------------------------------------------
# strike selection must not use hindsight
# --------------------------------------------------------------------------


def test_the_strike_is_chosen_from_spot_at_entry_not_at_expiry() -> None:
    """Picking the strike nearest where the index FINISHED would select the
    option with hindsight -- for a short-vol study that is the difference
    between measuring a premium and measuring the past."""
    # Spot at entry is 24,000; the chain also carries a strike at 25,000 which is
    # where the index would have to end for that strike to be the ATM one.
    chain = frame(chain_for("2025-06-23", spot=24_000.0,
                            strikes=[23_800.0, 23_900.0, 24_000.0, 24_100.0, 25_000.0],
                            sessions=SESSIONS))

    built = build_straddles(chain, entry_offset=5, strike_offset=0)

    assert len(built) == 1
    assert built[0].strike == pytest.approx(24_000.0)
    assert built[0].spot_at_entry == pytest.approx(24_000.0)


def test_strike_offset_moves_off_the_money_in_the_declared_direction() -> None:
    strikes = [23_800.0, 23_900.0, 24_000.0, 24_100.0, 24_200.0]
    chain = frame(chain_for("2025-06-23", 24_000.0, strikes, SESSIONS))

    below = build_straddles(chain, entry_offset=5, strike_offset=-1)[0]
    above = build_straddles(chain, entry_offset=5, strike_offset=+1)[0]

    assert below.strike == pytest.approx(23_900.0)
    assert above.strike == pytest.approx(24_100.0)


def test_entry_offset_selects_the_right_session() -> None:
    chain = frame(chain_for("2025-06-23", 24_000.0, [24_000.0], SESSIONS))

    far = build_straddles(chain, entry_offset=5, strike_offset=0)[0]
    near = build_straddles(chain, entry_offset=1, strike_offset=0)[0]

    assert far.entry_date == SESSIONS[0]
    assert near.entry_date == SESSIONS[-2]
    assert far.exit_date == near.exit_date == SESSIONS[-1]


def test_an_offset_beyond_the_available_history_is_skipped() -> None:
    chain = frame(chain_for("2025-06-23", 24_000.0, [24_000.0], SESSIONS[:2]))
    assert build_straddles(chain, entry_offset=5, strike_offset=0) == []


def test_a_strike_offset_off_the_end_of_the_chain_is_skipped() -> None:
    chain = frame(chain_for("2025-06-23", 24_000.0, [24_000.0], SESSIONS))
    assert build_straddles(chain, entry_offset=5, strike_offset=+3) == []


def test_a_leg_missing_its_pair_is_skipped() -> None:
    rows = [r for r in chain_for("2025-06-23", 24_000.0, [24_000.0], SESSIONS)
            if r["option_type"] == "CE"]
    assert build_straddles(frame(rows), entry_offset=5, strike_offset=0) == []


# --------------------------------------------------------------------------
# denomination: the trap A2 exposed
# --------------------------------------------------------------------------


def test_edge_is_denominated_in_underlying_notional_not_premium() -> None:
    """A straddle earning a tenth of a 2%-of-notional premium is 20 bps of
    notional, not 1,000. Denominating in premium would clear the >10 bps gate
    while saying nothing about whether the desk can be paid."""
    s = Straddle(expiry="E", entry_date="2025-06-16", exit_date="2025-06-23",
                 strike=24_000.0, spot_at_entry=24_000.0,
                 entry_premium=480.0,     # 2% of spot
                 exit_premium=432.0)      # decayed a tenth of the premium

    result = evaluate([s], gross_notional=50_000_000.0, slippage_bps=0.0)

    # 10% of a 2% premium = 0.2% of notional = 20 bps.
    assert float(result["gross_bps"].iloc[0]) == pytest.approx(20.0, rel=1e-6)
    assert float(result["premium_pct_of_spot"].iloc[0]) == pytest.approx(0.02)


def test_a_short_straddle_loses_when_premium_rises() -> None:
    s = Straddle("E", "2025-06-16", "2025-06-23", 24_000.0, 24_000.0, 480.0, 720.0)
    result = evaluate([s], gross_notional=50_000_000.0, slippage_bps=0.0)
    assert float(result["gross_bps"].iloc[0]) < 0.0


def test_costs_are_charged_on_premium_and_stay_small_against_notional() -> None:
    """The correction to CLAUDE.md, pinned: statutory option cost per unit of
    underlying exposure is a fraction of a basis point, not 24."""
    s = Straddle("E", "2025-06-16", "2025-06-23", 24_000.0, 24_000.0, 480.0, 432.0)

    result = evaluate([s], gross_notional=50_000_000.0, slippage_bps=0.0)
    cost_bps = float(result["cost_bps"].iloc[0])

    assert 0.0 < cost_bps < 1.5
    # And more slippage costs more, monotonically.
    wide = evaluate([s], gross_notional=50_000_000.0, slippage_bps=100.0)
    assert float(wide["cost_bps"].iloc[0]) > cost_bps
    assert float(wide["net_bps"].iloc[0]) < float(result["net_bps"].iloc[0])


# --------------------------------------------------------------------------
# plumbing
# --------------------------------------------------------------------------


def test_walk_forward_splits_chronologically() -> None:
    rows = pd.DataFrame({
        "entry_date": [f"2025-01-{d:02d}" for d in range(1, 21)],
        "net_bps": [10.0] * 10 + [-10.0] * 10,
    })
    wf = walk_forward(rows)
    assert wf["train_mean_bps"] == pytest.approx(10.0)
    assert wf["test_mean_bps"] == pytest.approx(-10.0)
    assert wf["test_n"] == 10


def test_t_stat_guards_degenerate_input() -> None:
    assert np.isnan(t_stat(pd.Series([1.0])))
    assert np.isnan(t_stat(pd.Series([5.0] * 20)))
    assert t_stat(pd.Series(np.linspace(1.0, 3.0, 50))) > 0.0


def test_the_grid_is_declared_and_distinct() -> None:
    assert len(GRID) == 9
    assert len(set(GRID)) == 9
