#!/usr/bin/env python3
"""Shadow ledger for A17 turn-of-month (MFT-149): forward evidence, no orders.

`tom_m1p3_long_niftyfut` failed era_stability and signal_half_life on history.
The only data it has never seen is the future, 12 windows a year. This records
each window as it completes, with the study's own code, so a later confirmation
can be run on data that did not exist when the rule was fixed.

What it is not: it places no orders, registers nothing in the strategy factory
(MFT-022 untouched) and emits no candidate document. A confirmation document
comes later, from a separate declared study, once enough windows exist.

RULES, FIXED 2026-09-26 BEFORE ANY FORWARD WINDOW EXISTED

* Only windows ENTERED on or after FORWARD_START count. Everything earlier was
  visible to the study, even the ones it did not score.
* Window, matched control and cost are imported from turn_of_month_study
  unchanged. Nothing is tuned.
* Returns are the NIFTY 50 index (the study's proxy). The study measured the
  front future ~10 bps a window below it, so read net_bps with that in mind.
* The session calendar is the realised one. Day -2 depends on the exchange's
  holiday list, which NSE publishes a year ahead, so this is not lookahead
  except for an unscheduled closure. Short sessions are excluded as in the study.
* Append-only. A window is written once, keyed by entry date, with the time it
  was recorded. Existing lines are never rewritten. Commit the file when a
  window lands, so git carries an independent timestamp too.

Run after the close each weekday (cron):
  intraday_backfill.py --instrument-keys "NSE_INDEX|Nifty 50" --unit days ... then this.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bar_backtester import DEFAULT_LAKE_ROOT, DEFAULT_SLIPPAGE_BPS  # noqa: E402
from data.research.fii_positioning_study import index_frame  # noqa: E402
from data.research.india_costs import InstrumentClass, round_trip_bps  # noqa: E402
from data.research.turn_of_month_study import (  # noqa: E402
    ALPHA_NAME,
    CAPITAL,
    trading_calendar,
    window_returns,
    windows,
)

FORWARD_START = pd.Timestamp("2026-09-26")
LEDGER = Path(f"intelligence/agents/reports/shadow_ledger/{ALPHA_NAME}.jsonl")
IST = ZoneInfo("Asia/Kolkata")


def completed_windows(close: pd.Series) -> pd.DataFrame:
    sessions = pd.DatetimeIndex(close.index)
    events = window_returns(windows(sessions), close)
    return events[events["entry_date"] >= FORWARD_START]


def read_ledger(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_new(events: pd.DataFrame, close: pd.Series, path: Path, *, slippage_bps: float) -> list[dict]:
    recorded = {row["entry_date"] for row in read_ledger(path)}
    cost_bps = round_trip_bps(CAPITAL, InstrumentClass.EQUITY_FUTURES) + 2.0 * slippage_bps
    now = datetime.now(IST).isoformat(timespec="seconds")
    new = []
    for row in events.itertuples():
        key = str(row.entry_date.date())
        if key in recorded:
            continue
        new.append({
            "alpha_name": ALPHA_NAME, "entry_date": key, "exit_date": str(row.exit_date.date()),
            "entry_close": float(close.iloc[row.entry_i]), "exit_close": float(close.iloc[row.exit_i]),
            "ret_bps": round(row.ret * 1e4, 3), "control_bps": round(row.control * 1e4, 3),
            "excess_bps": round((row.ret - row.control) * 1e4, 3),
            "net_bps": round(row.ret * 1e4 - cost_bps, 3), "cost_bps": round(cost_bps, 3),
            "price_source": "NSE_INDEX|Nifty 50 daily close (proxy for the front future)",
            "recorded_at": now,
        })
    if new:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            for record in new:
                handle.write(json.dumps(record, sort_keys=True) + "\n")
    return new


def summary(rows: list[dict]) -> str:
    if not rows:
        return "0 forward windows recorded"
    excess = pd.Series([r["excess_bps"] for r in rows])
    net = pd.Series([r["net_bps"] for r in rows])
    t = (excess.mean() / (excess.std(ddof=1) / math.sqrt(len(excess)))
         if len(excess) > 1 and excess.std(ddof=1) > 0 else float("nan"))
    return (f"{len(rows)} forward windows: mean net {net.mean():+.1f} bps, "
            f"mean excess over control {excess.mean():+.1f} bps (t = {t:+.2f})")


def demo(tmp: Path) -> None:
    sessions = trading_calendar(pd.bdate_range("2026-08-03", "2026-12-31"))
    close = pd.Series(range(100, 100 + len(sessions)), index=sessions, dtype=float)
    events = completed_windows(close)
    assert (events["entry_date"] >= FORWARD_START).all() and len(events) == 3  # Sep, Oct, Nov ends
    path = tmp / "ledger.jsonl"
    path.unlink(missing_ok=True)
    first = append_new(events.iloc[:2], close, path, slippage_bps=2.0)
    again = append_new(events, close, path, slippage_bps=2.0)
    assert len(first) == 2 and len(again) == 1, "each window is written exactly once"
    assert len(read_ledger(path)) == 3
    print("tom_shadow_ledger demo: all checks passed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lake-root", type=Path, default=DEFAULT_LAKE_ROOT)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--slippage-bps", type=float, default=DEFAULT_SLIPPAGE_BPS)
    parser.add_argument("--demo", type=Path, metavar="SCRATCH_DIR", help="synthetic self-check")
    args = parser.parse_args(argv)
    if args.demo:
        demo(args.demo)
        return 0

    idx = index_frame(args.lake_root)
    sessions = trading_calendar(pd.DatetimeIndex(idx.index))
    close = idx["close"].reindex(sessions)
    new = append_new(completed_windows(close), close, args.ledger, slippage_bps=args.slippage_bps)
    for record in new:
        print(f"recorded {record['entry_date']} -> {record['exit_date']}: net {record['net_bps']:+.1f} bps, "
              f"excess {record['excess_bps']:+.1f} bps")
    print(f"index through {sessions[-1].date()}; {summary(read_ledger(args.ledger))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
