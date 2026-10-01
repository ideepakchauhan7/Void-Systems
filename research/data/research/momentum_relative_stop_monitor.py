"""Shadow relative stop on the frozen a2mom forward holdout (MFT-157).

Reads the holdout's immutable decision ledger and measures the book's trailing
net excess over the equal-weighted hold of its own universe. The stop level is
the one calibrated in docs/mft_readiness/evidence/mft-046-portfolio-limits-2026-09-26.md:
-12.5% over 252 sessions fires within 3 years ~8% of the time if the edge is real
and ~42% if it is zero.

Since MFT-153 (approved 2026-09-26) this is the pilot's edge stop. A breach FREEZES
the pilot and recommends exit: the ranker's pilot status becomes
FROZEN_RECOMMEND_EXIT. It places no orders itself; liquidation is only ever the
Head of Trading's explicit portfolio flatten.
Before 252 forward sessions exist the window is everything observed so far, which
can only fire earlier than the calibrated rule, never later.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from agents.shared.utils import write_json
from data.research.bar_backtester import DEFAULT_SLIPPAGE_BPS
from data.research.india_costs import InstrumentClass, one_side
from data.research.liquid_universe import UniverseParams, select_universe
from data.research.momentum_forward_holdout import DEFAULT_OUT, IST, _load_ledger
from data.research.momentum_study import load_closes_pit, pit_notional_panel
from data.research.forward_ledger import digest, timestamp

STOP_LEVEL = -0.125
WINDOW_SESSIONS = 252


class UnpricedHolding(ValueError):
    """A held name has no usable close, e.g. it moved to NSE's BE series, which the
    EQ-only PIT panel omits (MFT-199). Pricing it at 0% would repeat the backtest's bias."""

    def __init__(self, names: list[str]):
        super().__init__(f"Unpriced held name(s): {', '.join(names)}")
        self.names = names


def drift(closes: pd.DataFrame, weights: pd.Series, start, end) -> tuple[pd.Series, pd.Series]:
    """Daily returns of `weights` set at close `start` and left to drift to `end`,
    and the drifted weights at `end`. Missing held prices fail closed."""
    window = closes.loc[start:end, weights.index]
    bad = window.isna().any() | (window <= 0).any()
    if bad.any():
        raise UnpricedHolding(sorted(map(str, bad[bad].index)))
    if window.empty or weights.empty or not weights.notna().all() or weights.sum() <= 0:
        raise ValueError("Invalid forward weights")
    value = (window / window.iloc[0] * weights).sum(axis=1)
    end_weights = window.iloc[-1] / window.iloc[0] * weights
    return (value / weights.sum()).pct_change(fill_method=None).iloc[1:], end_weights / end_weights.sum()


def rebalance_cost(old: pd.Series, new: pd.Series, equity_inr: float) -> float:
    """Statutory delivery cost plus slippage of moving `old` to `new`, as a fraction of equity."""
    delta = new.reindex(old.index.union(new.index), fill_value=0.0) - old.reindex(
        old.index.union(new.index), fill_value=0.0)
    total = 0.0
    for d in delta[delta != 0.0]:
        notional = abs(d) * equity_inr
        total += one_side(notional, d < 0, InstrumentClass.EQUITY_DELIVERY,
                          slippage=notional * DEFAULT_SLIPPAGE_BPS / 1e4).total
    return total / equity_inr


def book_and_universe(closes: pd.DataFrame, membership: pd.DataFrame, ledger: list[dict],
                      capital_inr: float) -> pd.DataFrame:
    """Daily net book and universe returns from the first ledger decision to the panel's end."""
    book, universe = [], []
    entries = []
    # An official close arrives after trading has ended. A target recorded by
    # the evening refresh can first enter at a later close, never that old close.
    close_times = pd.DatetimeIndex(closes.index).tz_localize(IST) + pd.Timedelta(hours=15, minutes=30)
    for row in ledger:
        if not row.get("recorded_at"):
            raise ValueError("Forward decision has no actual capture timestamp")
        after = closes.index[close_times > timestamp(row["recorded_at"])]
        if not after.empty:
            entries.append((row, after[0]))
    # A machine that was off for several months may capture several old targets
    # together. Only the latest target at one executable close can be entered.
    distinct_entries = {start: row for row, start in entries}
    superseded = len(entries) - len(distinct_entries)
    entries = [(row, start) for start, row in distinct_entries.items()]
    held, equity = pd.Series(dtype=float), capital_inr
    for k, (row, start) in enumerate(entries):
        end = entries[k + 1][1] if k + 1 < len(entries) else closes.index[-1]
        target = pd.Series({h["instrument"]: h["target_weight"] for h in row["holdings"]})
        target = target / target.sum()
        cost = rebalance_cost(held, target, equity)
        r, held = drift(closes, target, start, end)
        if not r.empty:
            r.iloc[0] -= cost
        members = membership.columns[membership.loc[pd.Timestamp(row["decision_date"])].to_numpy()]
        u, _ = drift(closes, pd.Series(1.0, index=members), start, end)
        book.append(r)
        universe.append(u.reindex(r.index).fillna(0.0))
        equity *= float((1 + r).prod())
    if not book:
        return pd.DataFrame(columns=["book", "universe"], dtype=float)
    returns = pd.DataFrame({"book": pd.concat(book), "universe": pd.concat(universe)})
    returns.attrs.update(decisions_entered=len(entries), complete_return_periods=max(0, len(entries) - 1),
                         targets_superseded_before_entry=superseded)
    return returns


def evaluate(returns: pd.DataFrame, stop: float = STOP_LEVEL, window: int = WINDOW_SESSIONS) -> dict:
    excess = returns["book"] - returns["universe"]
    trailing = (1 + excess).rolling(window, min_periods=1).apply(lambda x: x.prod(), raw=True) - 1
    breaches = trailing[trailing <= stop]
    return {
        "sessions_observed": int(len(excess)),
        "window_complete": bool(len(excess) >= window),
        "trailing_excess": round(float(trailing.iloc[-1]), 5) if len(trailing) else None,
        "cumulative_book_net": round(float((1 + returns["book"]).prod() - 1), 5),
        "cumulative_universe": round(float((1 + returns["universe"]).prod() - 1), 5),
        "first_breach_date": str(breaches.index[0].date()) if len(breaches) else None,
        "status": ("NO_FORWARD_DECISION_YET" if excess.empty
                   else "BREACHED" if len(breaches) else "WITHIN_LIMIT"),
    }


def run(out_dir: Path = DEFAULT_OUT) -> dict:
    protocol = json.loads((out_dir / "protocol.json").read_text(encoding="utf-8"))
    for source, expected in protocol["frozen_source_sha256"].items():
        if digest(Path(source)) != expected:
            raise ValueError(f"Frozen strategy source changed: {source}")
    ledger = sorted(_load_ledger(out_dir / "decisions.jsonl").values(), key=lambda r: r["decision_date"])
    returns = pd.DataFrame(columns=["book", "universe"], dtype=float)
    unpriced: list[str] = []
    if ledger:
        closes, _ = load_closes_pit()
        membership = select_universe(pit_notional_panel().reindex_like(closes), UniverseParams(target_size=500))
        try:
            returns = book_and_universe(closes, membership, ledger, float(protocol["capital_inr"]))
        except UnpricedHolding as exc:
            unpriced = exc.names
    snapshot = {
        "generated_at": datetime.now(IST).isoformat(),
        "alpha_name": protocol["alpha_name"],
        "stop_level": STOP_LEVEL,
        "window_sessions": WINDOW_SESSIONS,
        "decisions_used": returns.attrs.get("complete_return_periods", 0),
        "target_decisions_recorded": len(ledger),
        "decisions_entered": returns.attrs.get("decisions_entered", 0),
        "targets_superseded_before_entry": returns.attrs.get("targets_superseded_before_entry", 0),
        **evaluate(returns),
        **({"status": "BLOCKED_UNPRICED", "unpriced_instruments": unpriced} if unpriced else {}),
        "advisory_only": True,
        "orders_emitted": 0,
        "pilot_tier_approved": True,
        "on_breach": "Freeze the pilot and recommend exit (MFT-153): the ranker marks FROZEN_RECOMMEND_EXIT; "
                     "the Head of Trading decides, and liquidation is only the explicit portfolio flatten.",
    }
    write_json(out_dir / "relative_stop.json", snapshot)
    return snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    snapshot = run(args.out_dir)
    print(json.dumps(snapshot, indent=2, sort_keys=True))
    # Non-zero so the systemd unit shows failed: a blocked monitor is not "within limit".
    return 1 if snapshot["status"] == "BLOCKED_UNPRICED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
