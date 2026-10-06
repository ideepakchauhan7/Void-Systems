"""MFT-233: input producer for an approved MFT-181 forward cell. No orders.

Runs after the nightly PIT panel refresh and hands immutable snapshots to
`forward_ledger.capture`, which stamps their actual arrival:

- a mark for every official session not yet marked (closes at 15:30 IST);
- a decision after the last official session of each month, from the frozen rule.

Calendar: weekdays minus NSE's announced holidays (`nse_holidays_announced.json`),
so a missing bhavcopy cannot redefine which days were sessions; it fails closed.

Prices are split-continuous: each name's PIT-adjusted close divided by its own
adjusted close on its first forward session, times 100. The ratio is the same in
every panel version, so a split or bonus moves neither price nor P&L. Costs depend
only on notional, so the level is immaterial. If a later panel changes a price
already captured (an action corrected after the fact), that name is declared a
structural event and the ledger stops rather than book a false return.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from data.research import forward_ledger as ledger

HOLIDAYS = Path("research/data/universe/nse_holidays_announced.json")
MARK_TIME = "15:30"
IST = "Asia/Kolkata"
MOMENTUM_SIGNAL = "research/data/research/momentum_signal.py"


def official_sessions(start: str, holidays: Path = HOLIDAYS) -> tuple[list[str], str]:
    """NSE equity sessions from `start` through the announced horizon, and that horizon."""
    announced = json.loads(holidays.read_text())
    days = pd.bdate_range(start, announced["announced_through"])
    closed = set(announced["holidays"])
    return [str(d.date()) for d in days if str(d.date()) not in closed], str(announced["announced_through"])


def month_ends(sessions: list[str], horizon: str) -> set[str]:
    """Last session of each month; the horizon's month only if the horizon closes it."""
    ends = {d for d, nxt in zip(sessions, sessions[1:]) if nxt[:7] != d[:7]}
    if sessions and pd.Timestamp(horizon).is_month_end and sessions[-1][:7] == horizon[:7]:
        ends.add(sessions[-1])
    return ends


def ist_day(stamp) -> str:
    return str(ledger.timestamp(stamp).tz_convert(IST).date())


def momentum_inputs(rule: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Adjusted closes and PIT universe membership, as the frozen study builds them."""
    from data.research.liquid_universe import UniverseParams, select_universe
    from data.research.momentum_study import load_closes_pit, pit_notional_panel

    closes, _ = load_closes_pit()
    turnover = pit_notional_panel().reindex_like(closes)
    membership = select_universe(turnover, UniverseParams(target_size=int(rule["params"]["universe_size"])))
    return closes, membership


def momentum_decision(closes: pd.DataFrame, membership: pd.DataFrame, day: pd.Timestamp,
                      rule: dict) -> tuple[dict[str, float], list[str]]:
    from data.research.momentum_signal import MomentumParams, momentum_positions

    params = rule["params"]
    closes, membership = closes.loc[:day], membership.loc[:day]
    positions = momentum_positions(closes, membership, pd.DatetimeIndex([day]), MomentumParams(
        formation_months=int(params["formation_months"]), skip_months=int(params["skip_months"]),
        construction=params["construction"], leg=params["leg"], gross_notional=1.0))
    weights = positions.loc[day]
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False).loc[day]
    universe = sorted(str(n) for n in closes.columns[eligible & closes.loc[day].notna()])
    return {str(n): float(w) for n, w in weights[weights != 0].items()}, universe


def continuous_prices(closes: pd.DataFrame, day: pd.Timestamp, names, start: pd.Timestamp) -> dict[str, float]:
    window = closes.loc[start:day, [n for n in names if n in closes.columns]]
    anchors = window.bfill().iloc[0]
    today = window.loc[day]
    priced = today.notna() & (anchors > 0)
    return {str(n): float(100.0 * today[n] / anchors[n]) for n in today.index[priced]}


def _snapshot(out: Path, kind: str, payload: dict, now: pd.Timestamp) -> dict:
    # One file per captured row: several marks can share one night's arrival time.
    stamp = ledger.timestamp(payload[f"{kind}_at"]).strftime("%Y%m%dT%H%M%S")
    path = out / "snapshots" / f"{kind}_{stamp}_{now.strftime('%Y%m%dT%H%M%S%f')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True, allow_nan=False))
    return {**payload, "inputs": {str(path): {"sha256": ledger.digest(path), "published_at": now.isoformat()}}}


def _calendar(out: Path, protocol: dict, sessions: list[str], through: str, now: pd.Timestamp) -> dict:
    root = Path(protocol["frozen_rule"]["calendar_root"])
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"sessions_{through}_{now.strftime('%Y%m%dT%H%M%S%f')}.json"
    path.write_text(json.dumps({"sessions": sessions, "complete_through": through,
                                "published_at": now.isoformat()}, sort_keys=True))
    return {"path": str(path), "sha256": ledger.digest(path)}


def run(out: Path, *, now=None, inputs=None, holidays: Path = HOLIDAYS) -> dict:
    """Capture every due mark, then at most one due decision. Idempotent per night."""
    now = ledger.timestamp(now or datetime.now(timezone.utc))
    protocol = ledger.load_protocol(out)  # an unapproved or changed protocol stops here
    rule = protocol["frozen_rule"]
    if rule["signal"] != MOMENTUM_SIGNAL:
        raise ValueError(f"No producer for signal {rule['signal']}")
    closes, membership = (inputs or momentum_inputs)(rule)
    start = ist_day(protocol["forward_start"])
    sessions, horizon = official_sessions(start, holidays)
    if ist_day(now) > horizon:
        raise ValueError(f"NSE holidays are announced only through {horizon}; refresh {holidays}")
    panel_days = {str(d.date()) for d in closes.index}
    marks = ledger.read_rows(out / "marks.jsonl", "mark_at")
    decisions = ledger.read_rows(out / "decisions.jsonl", "decision_at")
    last_mark = ist_day(next(reversed(marks))) if marks else None
    published = [d for d in sessions if d in panel_days and d <= ist_day(now)]
    through = published[-1] if published else None
    due = [d for d in sessions if through and (last_mark or "") < d <= through]
    missing = [d for d in due if d not in panel_days]
    if missing:
        raise ValueError(f"Official sessions without a published bhavcopy: {missing}")

    # Held names come from the last decision, the benchmark from the last two
    # (one may be awaiting entry); the day's own universe keeps a mark non-empty
    # before the first decision.
    recent = set().union(*[r["universe"] for r in decisions.values()][-2:])
    eligible = membership.reindex(index=closes.index, columns=closes.columns).fillna(False)
    anchor = pd.Timestamp(start)
    captured = {"marks": [], "decision": None}
    for day in due:
        when = pd.Timestamp(day)
        names = recent | set(closes.columns[eligible.loc[when]])
        prices = continuous_prices(closes, when, sorted(names), anchor)
        events = []
        if marks:
            previous = next(reversed(marks.values()))
            again = continuous_prices(closes, pd.Timestamp(ist_day(previous["mark_at"])), previous["prices"], anchor)
            events = sorted(n for n, p in previous["prices"].items()
                            if n not in again or abs(again[n] - p) > 1e-9 * max(1.0, abs(p)))
        mark_at = pd.Timestamp(f"{day} {MARK_TIME}", tz=IST)
        payload = {"mark_at": mark_at.isoformat(), "prices": prices, "structural_events": events,
                   "calendar": _calendar(out, protocol, sessions, day, now)}
        row = ledger.capture(out, "mark", _snapshot(out, "mark", payload, now), now=now)
        marks[row["mark_at"]] = row
        captured["marks"].append(day)

    ends = month_ends(sessions, horizon)
    closed_months = [d for d in published if d in ends]
    latest_end = closed_months[-1] if closed_months else None
    decided = ist_day(next(reversed(decisions))) if decisions else ""
    if latest_end and decided < latest_end and last_mark_after(marks, latest_end):
        weights, universe = momentum_decision(closes, membership, pd.Timestamp(latest_end), rule)
        payload = {"decision_at": now.isoformat(), "weights": weights, "universe": universe}
        ledger.capture(out, "decision", _snapshot(out, "decision", payload, now), now=now)
        captured["decision"] = latest_end
    return {"alpha_name": protocol["alpha_name"], "complete_through": through, **captured,
            "orders_emitted": 0}


def last_mark_after(marks: dict, day: str) -> bool:
    """The month-end close must be marked before its decision, so entry is the next close."""
    return bool(marks) and ist_day(next(reversed(marks))) >= day


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cell", required=True)
    args = parser.parse_args()
    from strategies import cell_manifests
    print(json.dumps(run(Path(cell_manifests()[args.cell]["forward_ledger"])), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
