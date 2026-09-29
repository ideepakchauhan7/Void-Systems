"""MFT-179: the chain verifier must fail a ledger that breaks an accounting identity."""
import pandas as pd

from data.research.momentum_chain_verify import ledger_failures


def _book():
    index = pd.to_datetime(["2021-01-15", "2021-01-18", "2021-01-19"])
    equity = [990.0, 1000.0, 1010.0]
    return pd.DataFrame({"equity": equity, "pnl": [-10.0, 10.0, 10.0], "cost": [10.0, 0.0, 1.0],
                         "turnover": [900.0, 0.0, 100.0], "cash": [90.0, 100.0, 60.0],
                         "orders": [3, 0, 1]}, index=index).rename_axis("date")


AUDIT = {"total_cost_inr": 11.0, "turnover_inr": 1000.0, "final_unliquidated_mark_inr": 950.0}


def test_a_consistent_ledger_passes():
    assert ledger_failures(_book(), AUDIT) == []


def test_each_broken_identity_is_reported():
    book = _book()
    book.loc[book.index[1], "pnl"] = 11.0
    assert ledger_failures(book, AUDIT) == ["pnl != change in equity"]
    book = _book()
    book.loc[book.index[2], "cash"] = -1.0
    assert "negative cash -1.000000" in ledger_failures(book, AUDIT)
    assert ledger_failures(_book(), {**AUDIT, "total_cost_inr": 12.0}) == ["total cost != audit"]
    assert ledger_failures(_book(), {**AUDIT, "final_unliquidated_mark_inr": 0.0}) == [
        "terminal equity != cash + mark + receivables"]
    # A BE receivable closes the terminal identity on execution ledgers.
    assert ledger_failures(_book(), {**AUDIT, "final_unliquidated_mark_inr": 900.0}, receivables=50.0) == []
