from __future__ import annotations

import pandas as pd
import pytest

from data.research.momentum_slippage_sweep import break_even, main, period_costs


def test_period_costs_charge_the_rebalance_to_the_period_it_opens() -> None:
    index = pd.bdate_range("2024-01-01", periods=6)
    costs = pd.Series([10.0, 1.0, 0.0, 20.0, 2.0, 99.0], index=index)
    out = period_costs(costs, [index[0], index[3], index[5]])
    # [d0, d3) -> keyed d3; [d3, d5) -> keyed d5; the last bar opens no period.
    assert out.to_dict() == {index[3]: 11.0, index[5]: 22.0}


def test_break_even_solves_the_linear_fit() -> None:
    assert break_even([2.0, 5.0, 10.0, 20.0], [96.0, 90.0, 80.0, 60.0]) == pytest.approx(50.0)
    assert break_even([2.0, 20.0], [3.0, 2.1], target=2.0) == pytest.approx(22.0)
    assert break_even([2.0, 20.0], [1.0, 2.0]) is None


def test_refuses_to_write_where_the_ranker_reads_candidates() -> None:
    with pytest.raises(SystemExit):
        main(["--out", "research/data/analytics/sweep.json"])
