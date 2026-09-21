"""Read-only classification and explicitly conditional terminal recovery.

Run from repo root with PYTHONPATH=research:intelligence .venv/bin/python <this file>.
"""
import csv
import io
import json
import math
import zipfile
from collections import defaultdict
from datetime import date
from pathlib import Path

from agents.shared.utils import read_json, write_json
from data.research.bhavcopy_backfill import DEFAULT_ROOT, raw_path, stored_days
from data.research.momentum_net_validation import digest, validation_cost
from data.research.momentum_study import PIT_PANEL_ROOT

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent


def conditional_proceeds(holdings, haircut, slip_bps, fees):
    if not math.isfinite(haircut) or not 0 <= haircut <= 1:
        raise ValueError("Haircut must be between zero and one")
    gross = costs = 0.0
    for value in holdings:
        if not math.isfinite(value) or value < 0:
            raise ValueError("Finite nonnegative marks required")
        amount = value * (1 - haircut)
        gross += amount
        costs += validation_cost(amount, True, slip_bps, fees)
    return {"gross_inr": gross, "sell_cost_inr": costs, "net_inr": gross - costs}


def main():
    protocol = read_json(OUT / "protocol.json")
    fees = read_json(ROOT / "protocol.json")
    source = ROOT / "reconciliation/successors/successor_reconciliation.json"
    report = read_json(source)
    assert protocol["promotion_allowed"] is False and report["promotion_allowed"] is False
    inputs = [source, ROOT / "protocol.json", OUT / "protocol.json", Path(__file__),
              PIT_PANEL_ROOT / "entities.jsonl",
              Path("research/data/research/momentum_net_validation.py"),
              Path("research/data/research/india_costs.py")]
    inputs += list((source.parent).glob("*_daily.csv"))
    inputs += [Path(line.split(maxsplit=1)[1]) for line in
               (ROOT / "protected_inputs.sha256").read_text().splitlines()]
    fingerprints = {str(p): digest(p) for p in inputs}
    entities = defaultdict(list)
    for line in (PIT_PANEL_ROOT / "entities.jsonl").read_text().splitlines():
        row = json.loads(line)
        entities["NSE_EQ_" + row["entity_id"].split(":", 1)[1]].append(row)
    days = stored_days(DEFAULT_ROOT)
    terminal_dates = {b["metrics"]["last"] for s in report["scenarios"].values() for b in s.values()}
    assert len(terminal_dates) == 1
    terminal = date.fromisoformat(terminal_dates.pop())
    assert terminal in days
    cache = {}

    def rows_for(day):
        if day not in cache:
            path = raw_path(DEFAULT_ROOT, day)
            fingerprints[str(path)] = digest(path)
            with zipfile.ZipFile(path) as archive:
                cache[day] = list(csv.DictReader(io.StringIO(archive.read(archive.namelist()[0]).decode())))
        return cache[day]

    def matching(day, isins):
        return [{"isin": r["ISIN"], "symbol": r.get("TckrSymb", r.get("SYMBOL")),
                 "series": r.get("SctySrs", r.get("SERIES")),
                 "close": float(r.get("ClsPric", r.get("CLOSE"))),
                 "volume": float(r.get("TtlTradgVol", r.get("TOTTRDQTY"))),
                 "turnover_inr": float(r.get("TtlTrfVal", r.get("TOTTRDVAL")))}
                for r in rows_for(day) if r.get("ISIN") in isins
                and r.get("FinInstrmTp", "STK") == "STK"]

    selected = {"NSE_EQ_" + isin for isin in protocol["selected_isins"]}
    grants = {e["successor"] for s in report["scenarios"].values() for b in s.values()
              for e in b["audit"]["successor_entitlements"]}
    assert selected.isdisjoint(grants)
    result = {"status": protocol["status"], "promotion_allowed": False,
              "terminal_date": str(terminal), "scenarios": {}, "selected_evidence": {}}
    for instrument in sorted(selected):
        assert len(entities[instrument]) == 1
        entity = entities[instrument][0]
        last_eq = date.fromisoformat(entity["last_date"])
        next_day = days[days.index(last_eq) + 1]
        eq_rows = matching(last_eq, entity["isins"])
        be_rows = matching(next_day, entity["isins"])
        assert any(r["series"] == "EQ" for r in eq_rows)
        assert len(be_rows) == 1 and be_rows[0]["series"] == "BE"
        age = days.index(terminal) - days.index(last_eq)
        assert age >= 2
        result["selected_evidence"][instrument] = {
            "symbol": entity["symbol"], "last_EQ_date": str(last_eq), "last_EQ_rows": eq_rows,
            "next_archive_date": str(next_day), "next_archive_rows": be_rows,
            "terminal_rows": matching(terminal, entity["isins"]),
            "sessions_since_last_possible_EQ_buy": age,
            "settlement_verified": False, "fills_verified": False}
    for scenario, books in report["scenarios"].items():
        slip = next(s["slippage_bps_per_side"] for s in fees["scenarios"] if s["name"] == scenario)
        result["scenarios"][scenario] = {}
        for label, book in books.items():
            categories, positions, recoverable = defaultdict(float), [], []
            for position in book["audit"]["final_unliquidated_positions"]:
                name, value = position["instrument"], position["marked_value_inr"]
                mapped = entities[name]
                rows = matching(terminal, mapped[0]["isins"]) if len(mapped) == 1 else []
                if len(mapped) != 1 or len(rows) > 1:
                    category = "AMBIGUOUS_IDENTITY_OR_ROWS"
                elif not rows:
                    category = "NO_TERMINAL_ROW_REQUIRES_EVENT_REVIEW"
                elif not math.isfinite(rows[0]["close"]) or rows[0]["close"] <= 0:
                    category = "INVALID_TERMINAL_PRICE"
                elif rows[0]["series"] == "BE" and position["last_price_date"] == str(terminal):
                    category = "FRESH_BE_MARK_EQ_ONLY_EXIT_BLOCK"
                else:
                    category = "OTHER_SERIES_OR_RESIDUAL_REQUIRES_REVIEW"
                categories[category] += value
                detail = {**position, "symbol": mapped[0]["symbol"] if len(mapped) == 1 else None,
                          "category": category, "terminal_rows": rows}
                if name in selected:
                    assert category == "FRESH_BE_MARK_EQ_ONLY_EXIT_BLOCK"
                    row = rows[0]
                    qty = value / row["close"]
                    assert math.isfinite(row["volume"]) and row["volume"] > 0
                    assert math.isclose(qty, round(qty), abs_tol=1e-6, rel_tol=0)
                    assert 0 < qty / row["volume"] <= .01
                    detail["implied_whole_shares"] = int(round(qty))
                    detail["percent_terminal_volume"] = qty / row["volume"] * 100
                    recoverable.append(value)
                positions.append(detail)
            total = book["audit"]["final_unliquidated_mark_inr"]
            assert math.isclose(sum(categories.values()), total, abs_tol=1e-6)
            metrics = book["metrics"]
            years = (date.fromisoformat(metrics["last"]) - date.fromisoformat(metrics["first"])).days / 365.25
            cash = book["audit"]["final_zero_recovery_equity_inr"]
            sensitivities = []
            for haircut in protocol["haircuts"]:
                recovery = conditional_proceeds(recoverable, haircut, slip, fees)
                equity = cash + recovery["net_inr"]
                sensitivities.append({"haircut": haircut, **recovery,
                    "conditional_terminal_cash_equivalent_inr": equity,
                    "conditional_cagr_pct": ((equity / fees["capital_inr"]) ** (1 / years) - 1) * 100})
            result["scenarios"][scenario][label] = {
                "categories_inr": dict(categories), "positions": positions,
                "selected_BE_mark_inr": sum(recoverable), "total_residual_inr": total,
                "selected_percent_of_residual": sum(recoverable) / total * 100,
                "other_marks_written_off_in_sensitivity_inr": total - sum(recoverable),
                "zero_recovery_cagr_pct": ((cash / fees["capital_inr"]) ** (1 / years) - 1) * 100,
                "original_marked_cagr_pct": metrics["book_cagr_pct"], "sensitivities": sensitivities}
    # Runnable accounting check: per-scrip fixed fees must not be collapsed into one sale.
    check = conditional_proceeds([10000, 20000], .05, 4, fees)
    assert check["gross_inr"] == 28500
    assert math.isclose(check["sell_cost_inr"], sum(validation_cost(v, True, 4, fees) for v in (9500, 19000)))
    assert conditional_proceeds([10000], 1, 4, fees)["net_inr"] == 0
    for path, fingerprint in fingerprints.items():
        assert digest(Path(path)) == fingerprint, path
    result["input_sha256"] = fingerprints
    result["verification"] = {"input_hashes_unchanged": True, "books_classified": 9,
                               "conditional_cases": 27, "accounting_self_check": "passed"}
    json.dumps(result, allow_nan=False)
    write_json(OUT / "audit.json", result)
    print(json.dumps({"report": str(OUT / "audit.json"), **result["verification"]}))


if __name__ == "__main__":
    main()
