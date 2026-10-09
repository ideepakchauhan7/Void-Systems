"""MFT-250: margin snapshot picks the right legs and studies read the newest one."""
import json

from data.research import margin_snapshot as ms


def test_structure_selection_self_check() -> None:
    ms.demo()


def test_latest_future_margin_reads_the_newest_complete_snapshot(tmp_path) -> None:
    def snap(day, margin, price):
        return {"fetched_at": f"{day}T14:30:00+05:30", "front_future": {
                    "trading_symbol": "NIFTY FUT", "price": price, "notional_per_lot_inr": price * 65},
                "structures": {"long_future_front": {"final_margin_inr": margin, "legs": []}}}
    (tmp_path / "margins_20261008.json").write_text(json.dumps(snap("2026-10-08", 160_000.0, 22_000.0)))
    (tmp_path / "margins_20261009.json").write_text(json.dumps(snap("2026-10-09", 164_600.0, 22_538.1)))
    (tmp_path / "margins_20261010.json").write_text(json.dumps({"structures": {"long_future_front": {"error": "401"}}}))
    margin, notional, source = ms.latest_future_margin(tmp_path)
    assert (margin, notional) == (164_600.0, 22_538.1 * 65)
    assert "margins_20261009.json" in source
    assert ms.latest_future_margin(tmp_path / "missing") is None
