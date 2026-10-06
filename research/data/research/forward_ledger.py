"""MFT-182: immutable shadow captures and one fixed-horizon forward judgement.

No orders, registration, timers or approval writes. See docs/mft_readiness/
evidence/mft-182-2026-09-30.md for the protocol and capture contract.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
from scipy.stats import t as student_t

from agents.shared.utils import write_json
from data.research.bar_backtester import DEFAULT_SLIPPAGE_BPS
from data.research.india_costs import InstrumentClass, one_side

JUDGEMENTS = Path("intelligence/agents/reports/forward_assessments/judgements.jsonl")
COST_SOURCES = ("research/data/research/india_costs.py",
                "markets/strategies/costs/india_transaction_costs.h",
                "research/data/research/bar_backtester.py",
                "research/data/research/forward_ledger.py")
# MFT-203: slow books are judged at looks of (decisions, futility below, efficacy at or above).
SLOW_CALENDARS = {"monthly", "quarterly", "annual"}
SEQUENTIAL_LOOKS = ((12, -1.0, None), (24, 0.0, None), (36, 0.5, 2.7), (60, None, 2.0))
# MFT-233: a delivery account rebalances what it owns. Fixed-capital targets need
# cash it does not have after any loss larger than the reserve, which blocked the
# ledger long before the 25% drawdown stop could act.
SIZINGS = {"fixed_capital_target_weights", "equity_target_weights"}


def digest(path: Path) -> str:
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def payload_hash(row: dict) -> str:
    return hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def timestamp(value) -> pd.Timestamp:
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.tzinfo is None:
        raise ValueError("A timezone-aware timestamp is required")
    return stamp.tz_convert("UTC")


def number(value) -> float:
    if isinstance(value, bool):
        raise ValueError("Boolean is not an accounting value")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Non-finite forward accounting value")
    return value


def read_rows(path: Path, key: str, *, chained: bool = True) -> dict[str, dict]:
    if not path.exists():
        return {}
    rows, previous = {}, ""
    for line in path.read_text().splitlines():
        row = json.loads(line)
        seal = row.pop("payload_sha256")
        identity = str(row[key])
        if not row[key] or identity in rows or seal != payload_hash(row):
            raise ValueError(f"Duplicate or changed forward row: {identity}")
        if chained and row.get("previous_sha256") != previous:
            raise ValueError("Forward ledger chain is broken")
        row["payload_sha256"] = seal
        rows[identity], previous = row, seal
    return rows


def append_row(path: Path, row: dict, key: str) -> None:
    """Serialize appenders; verify the entire existing chain before writing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        existing = read_rows(path, key)
        if str(row[key]) in existing:
            raise ValueError(f"Forward row already captured: {row[key]}")
        row = {**row, "previous_sha256": next(reversed(existing.values()))["payload_sha256"]
               if existing else ""}
        row["payload_sha256"] = payload_hash(row)
        with path.open("a") as handle:
            handle.write(json.dumps(row, sort_keys=True, allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())


def rule_hash(protocol: dict) -> str:
    return payload_hash({k: v for k, v in protocol.items() if k != "approval"})


def load_protocol(out: Path) -> dict:
    protocol = json.loads((out / "promotion_protocol.json").read_text())
    if protocol.get("schema") != "MFT-181/v1":
        raise ValueError("Missing MFT-181 protocol")
    approval = protocol["approval"]
    start, approved = timestamp(protocol["forward_start"]), timestamp(approval["approved_at"])
    if (approval.get("name") != "Deepak Chauhan" or approval.get("role") != "Head of Trading"
            or approved >= start or approval.get("rule_sha256") != rule_hash(protocol)
            or digest(Path(approval["record"])) != approval["record_sha256"]):
        raise ValueError("Missing, changed or late named registration approval")
    rule = protocol["frozen_rule"]
    if any(not rule.get(key) for key in ("signal", "universe", "sizing", "rebalance_calendar", "cost_basis", "calendar_root")):
        raise ValueError("The complete rule must be frozen")
    if rule["sizing"] not in SIZINGS or rule["cost_basis"] != "next_close_delta_one_order_per_name":
        raise ValueError("Unsupported sizing or execution accounting rule")
    if rule["sizing"] == "equity_target_weights" and not 0 <= number(rule.get("cash_reserve_fraction", -1)) < 1:
        raise ValueError("Equity sizing must freeze a cash reserve fraction in [0, 1)")
    if protocol.get("activation_allowed") is not False or number(protocol["capital_inr"]) <= 0:
        raise ValueError("Shadow protocol must prohibit activation and specify positive capital")
    if protocol["book_class"] not in {"relative", "absolute"} or protocol["product"] not in {"delivery", "intraday"}:
        raise ValueError("Missing book class or product")
    if (protocol["leg"] == "longonly") != (protocol["book_class"] == "relative"):
        raise ValueError("Long-only books must use net own-universe selection excess")
    InstrumentClass(protocol["cost_class"])
    sources = protocol["frozen_source_sha256"]
    if not set(COST_SOURCES) <= sources.keys() or not sources.get(rule["signal"]):
        raise ValueError("Signal, ledger and cost sources must be pinned")
    for source, expected in sources.items():
        if digest(Path(source)) != expected:
            raise ValueError(f"Frozen forward source changed: {source}")
    backtest = protocol["backtest"]
    if digest(Path(backtest["path"])) != backtest["sha256"]:
        raise ValueError("Frozen screen document changed")
    from agents.research.alpha_candidate_ranker import evaluate_gates, forward_screen, load_evidence
    evidence = load_evidence(json.loads(Path(backtest["path"]).read_text()), backtest["path"])
    if evidence.name != protocol["alpha_name"] or evidence.gross_notional != protocol["capital_inr"]:
        raise ValueError("Screen candidate or capital differs from the registered rule")
    screen = forward_screen(evidence, evaluate_gates(evidence, backtest["deflated_sharpe"]))
    if not screen["passed"]:
        raise ValueError(f"Forward screen failed: {screen['failed_checks']}")
    from agents.research.alpha_statistics import deflated_gate_power
    power = protocol["gate_power"]
    required = .90 if protocol["leg"] == "longonly" and rule["rebalance_calendar"] in SLOW_CALENDARS else .95
    if deflated_gate_power(number(power["plausible_net_ir"]), int(power["n_observations"]),
                           number(power["observations_per_year"]), number(power["benchmark_sharpe"]), required) < .20:
        raise ValueError("MFT-193 gate power is below 20%")
    return protocol


def calendar_snapshot(row: dict, protocol: dict) -> dict:
    snapshot = row["calendar"]
    path = Path(snapshot["path"])
    if (not path.resolve().is_relative_to(Path(protocol["frozen_rule"]["calendar_root"]).resolve())
            or digest(path) != snapshot["sha256"]):
        raise ValueError("Changed or out-of-scope session calendar snapshot")
    calendar = json.loads(path.read_text())
    sessions = calendar["sessions"]
    if sessions != sorted(set(sessions)) or any(str(pd.Timestamp(d).date()) != d for d in sessions):
        raise ValueError("Calendar requires unique sorted session dates")
    day = str(timestamp(row["mark_at"]).tz_convert("Asia/Kolkata").date())
    if (calendar["complete_through"] < day or day not in sessions
            or timestamp(calendar["published_at"]) > timestamp(row["recorded_at"])):
        raise ValueError("Unpublished or incomplete market-session calendar")
    return calendar


def capture(out: Path, kind: str, payload: dict, *, now=None) -> dict:
    """Capture actual arrival, never backdate it. Inputs are local immutable snapshots."""
    protocol = load_protocol(out)
    fields = ({"decision_at", "weights", "universe", "inputs"} if kind == "decision" else
              {"mark_at", "prices", "structural_events", "calendar", "inputs"} if kind == "mark" else set())
    if set(payload) != fields:
        raise ValueError("Capture must contain exactly the declared decision or mark fields")
    judged = read_rows(JUDGEMENTS, "alpha_name").get(protocol["alpha_name"])
    if judged and (judged["status"] == "REJECT" or judged["protocol_sha256"] != rule_hash(protocol)):
        raise ValueError("A rejected strategy's capture cannot restart")
    status_path = out / "forward_assessment.json"
    if status_path.exists() and json.loads(status_path.read_text()).get("status") == "REJECT":
        raise ValueError("A stopped strategy's capture cannot restart")
    observed = timestamp(now or datetime.now(timezone.utc))
    stamp = timestamp(payload[f"{kind}_at"])
    if stamp < timestamp(protocol["forward_start"]) or stamp > observed:
        raise ValueError("Capture lies outside the registered forward interval")
    inputs = payload["inputs"]
    if not inputs:
        raise ValueError("Source snapshots with publication timestamps are required")
    for path, source in inputs.items():
        if timestamp(source["published_at"]) > observed or digest(Path(path)) != source["sha256"]:
            raise ValueError("Unpublished or changed input snapshot")
        if kind == "decision" and timestamp(source["published_at"]) > stamp:
            raise ValueError("Decision uses information published after its decision time")
        if kind == "mark" and timestamp(source["published_at"]) < stamp:
            raise ValueError("Market mark is dated after its publication")
    # The snapshot is the authoritative payload, rather than an unrelated hash receipt.
    if len(inputs) != 1 or json.loads(Path(next(iter(inputs))).read_text()) != {
            k: v for k, v in payload.items() if k != "inputs"}:
        raise ValueError("Input snapshot does not contain the captured payload")
    if kind == "decision":
        weights = {name: number(w) for name, w in payload["weights"].items()}
        gross = sum(abs(w) for w in weights.values())
        if weights and (gross <= 0 or gross > 1.00000001):
            raise ValueError("Target gross weights must be in (0, 1]")
        if protocol["leg"] == "longonly" and any(w < 0 for w in weights.values()):
            raise ValueError("Short weight in a long-only book")
        universe = payload["universe"]
        if weights and (len(set(universe)) != len(universe) or not set(weights) <= set(universe)):
            raise ValueError("Target holdings must belong to the frozen decision universe")
        if weights and protocol["book_class"] == "relative" and not universe:
            raise ValueError("Own-universe benchmark is missing")
    elif kind == "mark":
        if not payload["prices"] or any(number(p) <= 0 for p in payload["prices"].values()):
            raise ValueError("Every mark must contain finite positive prices")
        if "structural_events" not in payload:
            raise ValueError("Corporate actions, expiry and roll must be checked by the frozen input producer")
    else:
        raise ValueError("Expected decision or mark")
    path = out / f"{kind}s.jsonl"
    rows = read_rows(path, f"{kind}_at")
    if rows and stamp <= timestamp(next(reversed(rows))):
        raise ValueError("Captures must be chronological")
    row = {**payload, "recorded_at": observed.isoformat(), "protocol_sha256": rule_hash(protocol),
           "alpha_name": protocol["alpha_name"], "advisory_only": True, "orders_emitted": 0}
    if kind == "mark":
        calendar_snapshot(row, protocol)
    append_row(path, row, f"{kind}_at")
    return row


def replay(out: Path, protocol: dict) -> tuple[list[dict], pd.DataFrame]:
    """Reconcile holdings, cash, per-fill costs and the matched universe at every mark.

    A captured decision enters at the first mark strictly after its arrival.
    Entry earns no price return; the held quantities earn the next bar. Rebalances
    trade only the quantity delta in fractional units, sized on fixed tested capital
    or, for `equity_target_weights`, on the marked book net of the frozen cash
    reserve; returns are then measured on that base (MFT-233).
    """
    decisions = list(read_rows(out / "decisions.jsonl", "decision_at").values())
    marks = list(read_rows(out / "marks.jsonl", "mark_at").values())
    seal = rule_hash(protocol)
    for row in decisions + marks:
        if row["protocol_sha256"] != seal or row["alpha_name"] != protocol["alpha_name"]:
            raise ValueError("Capture belongs to another frozen rule")
        for path, snapshot in row["inputs"].items():
            if digest(Path(path)) != snapshot["sha256"]:
                raise ValueError(f"Captured input changed: {path}")
            fields = ("decision_at", "weights", "universe") if "decision_at" in row else (
                "mark_at", "prices", "structural_events", "calendar")
            if json.loads(Path(path).read_text()) != {k: row[k] for k in fields}:
                raise ValueError("Captured row differs from its immutable input snapshot")
    capital = number(protocol["capital_inr"])
    rule = protocol["frozen_rule"]
    equity_sized = rule["sizing"] == "equity_target_weights"
    reserve = number(rule["cash_reserve_fraction"]) if equity_sized else 0.0
    held, benchmark, previous = {}, {}, {}
    cash, equity, active, position, completed, daily = capital, capital, None, 0, [], []
    observed_sessions, first_held_day = set(), None
    for mark in marks:
        when, prices = timestamp(mark["mark_at"]), {n: number(p) for n, p in mark["prices"].items()}
        day = str(when.tz_convert("Asia/Kolkata").date())
        calendar = calendar_snapshot(mark, protocol)
        observed_sessions.add(day)
        if first_held_day is not None:
            expected = {d for d in calendar["sessions"] if first_held_day <= d <= day}
            if not expected <= observed_sessions:
                raise ValueError("Missing daily mark while holdings were open")
        required = set(held) | set(benchmark)
        if required & set(mark["structural_events"]):
            raise ValueError("Held structural event requires reconciled inputs before more forward evidence")
        if not required <= prices.keys():
            raise ValueError("Unpriced held name or benchmark member; no carry-forward marks")
        pnl = sum(q * (prices[n] - previous[n]) for n, q in held.items())
        control = sum(q * (prices[n] - previous[n]) for n, q in benchmark.items())
        if active:
            active["net_return"] += pnl / active["base"]
            active["benchmark_return"] += control / active["base"]
        before = cash + sum(q * prices[n] for n, q in held.items())
        scale = equity if equity_sized else capital  # the day's return base
        cost = 0.0
        pending = []
        while position < len(decisions) and timestamp(decisions[position]["recorded_at"]) < when:
            pending.append(decisions[position])
            position += 1
        if len(pending) > 1:
            raise ValueError("More than one decision before a mark: missing entry evidence")
        if pending:
            row = pending[0]
            if active:
                completed.append({**active, "completed_at": when.isoformat()})
            weights = row["weights"]
            names = set(weights) | set(row["universe"])
            if not names <= prices.keys():
                raise ValueError("Unpriced entry or decision universe")
            base = before * (1.0 - reserve) if equity_sized else capital
            target = {n: number(w) * base / prices[n] for n, w in weights.items()}
            for n in set(held) | set(target):
                delta = target.get(n, 0.0) - held.get(n, 0.0)
                notional = abs(delta) * prices[n]
                cost += one_side(notional, delta < 0, InstrumentClass(protocol["cost_class"]),
                                 slippage=notional * DEFAULT_SLIPPAGE_BPS / 1e4).total
                cash -= delta * prices[n]
            cash -= cost
            held = target
            first_held_day = (first_held_day or day) if held else None
            gross = sum(number(w) for w in weights.values())
            benchmark = ({n: gross * base / len(row["universe"]) / prices[n] for n in row["universe"]}
                         if protocol["book_class"] == "relative" and weights else {})
            active = ({"decision_at": row["decision_at"], "entered_at": when.isoformat(), "base": base,
                       "net_return": -cost / base, "benchmark_return": 0.0} if weights else None)
            if not weights and completed:
                completed[-1]["net_return"] -= cost / completed[-1]["base"]  # explicit terminal liquidation
        marked = cash + sum(q * prices[n] for n, q in held.items())
        if not math.isclose(marked, before - cost, abs_tol=1e-6, rel_tol=1e-10):
            raise ValueError("Cash and holdings fail to reconcile")
        if not math.isclose(marked - equity, pnl - cost, abs_tol=1e-6, rel_tol=1e-10):
            raise ValueError("Equity change does not equal net P&L")
        if cash < -1e-6 and protocol["product"] == "delivery":
            raise ValueError("Delivery shadow book has negative cash; sizing must reserve costs")
        equity, previous = marked, prices
        daily.append({"date": when, "book": (pnl - cost) / scale,
                      "universe": control / scale, "cost_inr": cost, "cash_inr": cash,
                      "equity_inr": equity})
    return completed, pd.DataFrame(daily).set_index("date") if daily else pd.DataFrame()


def t_statistic(values: list[float]) -> float:
    series = pd.Series(values, dtype=float)
    spread = series.std(ddof=1)
    return float(series.mean() / spread * math.sqrt(len(series))) if len(series) >= 2 and spread > 0 else 0.0


def sequential_look(values: list[float], completed: list[dict], horizon: pd.Timestamp):
    """MFT-203: the first look that ends the test, as (n, reason, required t), or None.

    Each look reads only the first n decisions of an append-only chain, so judging
    late gives the same answer as judging on the day. Efficacy never precedes the
    MFT-181 six-month horizon; 60 decisions without efficacy is a final fail.
    """
    for n, futility, efficacy in SEQUENTIAL_LOOKS:
        if len(values) < n:
            return None
        t_stat = t_statistic(values[:n])
        if efficacy is not None and t_stat >= efficacy and timestamp(completed[n - 1]["completed_at"]) >= horizon:
            return n, "efficacy", efficacy
        if futility is not None and t_stat < futility:
            return n, "futility", math.inf
    return n, "final_look", math.inf


def bh_passes(p_values: dict[str, float]) -> set[str]:
    ordered = sorted(p_values, key=p_values.get)
    limit = max((i for i, name in enumerate(ordered, 1) if p_values[name] <= .05 * i / len(ordered)), default=0)
    return set(ordered[:limit])


def risk_breach(daily: pd.DataFrame, protocol: dict):
    if daily.empty:
        return None
    sessions = daily[["book", "universe"]].groupby(daily.index.normalize()).sum()
    book = sessions.book
    curve = book.cumsum()
    lock = ((curve.cummax().clip(lower=0) - curve) >= .25) | (book <= (
        -.07 if protocol["product"] == "delivery" else -15000.0 / protocol["capital_inr"]))
    if protocol["book_class"] == "relative":
        # Before a full year, the available window may only stop, never promote.
        lock |= (sessions.book - sessions.universe).rolling(252, min_periods=1).sum() <= -.125
    breaches = sessions.index[lock]
    return breaches[0] if len(breaches) else None


def assess(out: Path, *, judgements: Path = JUDGEMENTS, write: bool = False, now=None) -> dict:
    """Reads are inert. Only the explicit assessor persists a first judgement."""
    if write:
        judgements.parent.mkdir(parents=True, exist_ok=True)
        with judgements.with_suffix(".cohort.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = assess(out, judgements=judgements, now=now)
            if result["status"] == "JUDGEMENT_DUE":
                append_row(judgements, result["provisional_judgement"], "alpha_name")
            result = assess(out, judgements=judgements, now=now)
            write_json(out / "forward_assessment.json", result)
            return result
    now = timestamp(now or datetime.now(timezone.utc))
    protocol = load_protocol(out)
    completed, daily = replay(out, protocol)
    if not daily.empty and daily.index.max() > now:
        raise ValueError("Future market mark in the forward ledger")
    history = read_rows(judgements, "alpha_name")
    name, seal = protocol["alpha_name"], rule_hash(protocol)
    prior = history.get(name)
    if prior and prior["protocol_sha256"] != seal:
        raise ValueError("A judged strategy cannot be re-registered")
    if prior:
        for filename, key, anchor in (("decisions.jsonl", "decision_at", "decision_anchor"),
                                     ("marks.jsonl", "mark_at", "mark_anchor")):
            rows = read_rows(out / filename, key)
            if prior[anchor] not in {r["payload_sha256"] for r in rows.values()}:
                raise ValueError("Judged evidence was truncated or rewritten")
    horizon = timestamp(protocol["forward_start"]) + pd.DateOffset(months=6)
    excess = [r["net_return"] - (r["benchmark_return"] if protocol["book_class"] == "relative" else 0.)
              for r in completed]
    sequential = protocol["frozen_rule"]["rebalance_calendar"] in SLOW_CALENDARS
    if sequential:
        look = sequential_look(excess, completed, horizon)
        terminal = completed[look[0] - 1]["completed_at"] if look else None
        reason, required_t = (look[1], look[2]) if look else (None, math.inf)
    else:
        terminal = next((r["completed_at"] for i, r in enumerate(completed, 1)
                         if i >= 30 and timestamp(r["completed_at"]) >= horizon), None)
        reason, required_t = "fixed_horizon", 2.0
    breach = risk_breach(daily, protocol)
    checkpoint = min([t for t in (timestamp(terminal) if terminal else None, breach) if t is not None], default=None)
    result = {"alpha_name": name, "protocol_sha256": seal, "completed_decisions": len(completed),
              "horizon_not_before": horizon.isoformat(), "orders_emitted": 0, "activation_allowed": False,
              "accounting_verified": True, "requires_your_approval": True,
              "forward_rule": "group_sequential_MFT-203" if sequential else "fixed_horizon_MFT-181",
              "latest_mark_at": daily.index.max().isoformat() if not daily.empty else None}
    if prior is None and checkpoint is not None:
        values = [v for v, r in zip(excess, completed) if timestamp(r["completed_at"]) <= checkpoint]
        t_stat = t_statistic(values)
        p_value = float(student_t.sf(t_stat, len(values) - 1)) if len(values) >= 2 else 1.0
        stopped = breach is not None and breach <= checkpoint
        raw = t_stat >= required_t and not stopped
        cohort = {k: r["p_value"] for k, r in history.items()
                  if now - pd.DateOffset(months=12) <= timestamp(r["judged_at"]) <= now}
        cohort[name] = p_value if not stopped else 1.0
        prior = {"alpha_name": name, "protocol_sha256": seal, "judged_at": now.isoformat(),
                 "checkpoint_at": checkpoint.isoformat(),
                 "n_decisions": len(values), "t_stat": t_stat, "p_value": cohort[name],
                 "status": "PASS" if raw and name in bh_passes(cohort) else "REJECT",
                 "reason": "risk_stop" if stopped else reason, "forward_rule": result["forward_rule"],
                 "cohort_p_values": cohort, "decisions_sha256": digest(out / "decisions.jsonl"),
                 "marks_sha256": digest(out / "marks.jsonl"),
                 "decision_anchor": next(reversed(read_rows(out / "decisions.jsonl", "decision_at").values()))["payload_sha256"],
                 "mark_anchor": next(reversed(read_rows(out / "marks.jsonl", "mark_at").values()))["payload_sha256"]}
        return {**result, "status": "JUDGEMENT_DUE", "provisional_judgement": prior,
                "paper_eligible": False}
    if prior is None:
        return {**result, "status": "ACCUMULATING", "paper_eligible": False}
    # The terminal look and its BH test are judged once. Later looks can only stop.
    passed = prior["status"] == "PASS" and breach is None
    return {**result, "status": "PASS" if passed else "REJECT", "judgement": prior,
            "bh_cohort_size": len(prior["cohort_p_values"]), "paper_eligible": passed}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cell", required=True)
    parser.add_argument("--capture", choices=("decision", "mark"))
    parser.add_argument("--input", type=Path)
    parser.add_argument("--write", action="store_true", help="Persist a due first judgement; no trading action")
    args = parser.parse_args()
    from strategies import cell_manifests
    out = Path(cell_manifests()[args.cell]["forward_ledger"])
    if args.capture:
        if args.input is None:
            parser.error("--capture requires --input")
        capture(out, args.capture, json.loads(args.input.read_text()))
    if args.write:
        result = assess(out, write=True)
    else:
        result = assess(out)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
