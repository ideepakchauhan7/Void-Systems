#!/usr/bin/env python3
"""Frozen, retrospective MTF proxy diagnostic. No candidates or activation.

Run --freeze before --run-once. One S1-entry/fixed-exit baseline versus its
completed-30-minute-candle filter; one-minute additional latency sensitivity.
All execution uses the existing conservative bar simulator. Costs are inherited
option-equivalent approximations, not measured option executions or returns.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "research"), str(ROOT / "intelligence")]
from agents.shared.utils import write_json
from data.research import orderflow_proxy_study as proxy

OUT = ROOT / "intelligence/agents/reports/mtf_context_20260924"
SOURCES = [Path(__file__), Path(proxy.__file__), ROOT / "research/data/research/india_costs.py"]
SPEC = {
    "hypothesis": "Completed 30-minute trend alignment improves S1-entry fixed-exit net expectancy.",
    "prediction": "The filter reduces activity but is unlikely to produce positive net expectancy.",
    "arms": ["baseline", "mtf30"],
    "underlyings": list(proxy.UNDERLYINGS),
    "entry": "Unchanged S1 entry: rising 3-bar bulk-classified flow >0.6 and prior 3-bar breakout.",
    "context": "Sign of last completed same-session 30-minute close/open return; bins anchored 09:15 IST; require all 30 minute bars; incomplete bin or doji blocks filtered entry.",
    "availability": "Timestamps label minute starts; at signal t close, decision time is t+1 minute. No overnight context carry. No entries before first complete 30-minute candle in either arm.",
    "exits": {"target_bps": 8.0, "stop_bps": 5.0, "bars": 4, "flow_exit": None},
    "execution": "Next-bar open, or one additional minute delay; pending entry reserves position. Independent nonoverlap per symbol/arm. Stop wins same-bar ties; gap stops use open. Time exit is precommitted fourth-bar close. No entry outside original windows, across a missing minute or across sessions.",
    "delays_extra_minutes": [0, 1],
    "split": "First half of intersection of eligible sessions diagnostic; exclude one boundary session; remaining sessions chronological evaluation. No tuning. History was already explored by prior five-rule study; this is NOT pristine out-of-sample evidence.",
    "quality": "Validate unique minute-start timestamps, finite positive OHLC, OHLC bounds, nonnegative volume. Exclude sessions with <300 bars; require contiguous five-bar formation and full execution path. No RESEARCH_CLEAN certification is asserted.",
    "costs": "Reuse all three existing option-equivalent cost scenarios unchanged. Fixed delta 0.5 and premium/spot 0.575%; no observed option quotes, variable Greeks, impact, historical lot-size or fills. A positive result cannot establish tradability.",
    "inference": "Paired daily equal-symbol-weight net PnL (zero on no-trade days); seeded 2000 circular five-session block bootstrap; report 95% CI. Sum-of-trade bps is an exposure-normalized diagnostic, not portfolio return.",
    "screen": "Further evidence only if >=100 filtered evaluation trades per symbol per delay; filtered net mean positive for BOTH symbols and BOTH temporal splits under ALL costs/delays; evaluation paired daily lift lower 95% CI >0 under ALL costs/delays. This is a diagnostic screen, never a promotion gate.",
    "trial_ledger": {"prior_proxy_rules_examined": 5, "new_signal_constructions": 2, "replay_configurations": 4, "instrument_replay_cells": 8, "cost_scenarios_per_cell": 3, "total_costed_cells_per_split": 24, "note": "One unfiltered fixed-exit construction and one filtered construction. Both counted; delays/costs are declared sensitivities. Retain every output. No new global ranker family or alpha candidate emitted; retain this search history for any future formal family."},
    "bootstrap_seed": 20260924,
    "promotion_allowed": False,
    "activation_allowed": False,
}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def inputs() -> list[Path]:
    return [ROOT / proxy.ROOT / n / "date=continuous/continuous.jsonl" for n in proxy.UNDERLYINGS]


def manifest() -> dict:
    return {str(p.relative_to(ROOT)): digest(p) for p in SOURCES + inputs()}


def completed_context(frame: pd.DataFrame) -> np.ndarray:
    """Attach a bin only at its close, including a zero for incomplete bins."""
    result = np.zeros(len(frame), dtype=int)
    for _, loc in frame.groupby(frame.index.normalize()).indices.items():
        day = frame.iloc[loc]
        anchor = day.index[0].normalize() + pd.Timedelta(hours=9, minutes=15)
        bins = ((day.index - anchor).total_seconds() // 1800).astype(int)
        groups = day.groupby(bins).agg(o=("open", "first"), c=("close", "last"), n=("close", "size"))
        ends = pd.DatetimeIndex([anchor + pd.Timedelta(minutes=30 * (b + 1)) for b in groups.index])
        signs = np.where(groups.n == 30, np.sign(groups.c - groups.o), 0).astype(int)
        which = ends.searchsorted(day.index + pd.Timedelta(minutes=1), side="right") - 1
        result[loc] = np.where(which >= 0, signs[np.maximum(which, 0)], 0)
    return result


def load_checked(name: str) -> tuple[pd.DataFrame, dict]:
    path = ROOT / proxy.ROOT / name / "date=continuous/continuous.jsonl"
    raw = pd.read_json(path, lines=True)
    idx = pd.DatetimeIndex(pd.to_datetime(raw.ts, utc=True)).tz_convert("Asia/Kolkata").tz_localize(None)
    if idx.has_duplicates or not idx.is_monotonic_increasing or not (idx == idx.floor("min")).all():
        raise ValueError(f"{name}: duplicate, unsorted or non-minute timestamps")
    raw.index = idx
    prices = raw[["open", "high", "low", "close"]]
    if not np.isfinite(prices.to_numpy()).all() or (prices <= 0).any().any():
        raise ValueError(f"{name}: invalid prices")
    # Continuous-series arithmetic can differ by one floating-point ULP.
    tolerance = prices.abs().max(axis=1) * 1e-12
    if ((raw.high + tolerance < prices.max(axis=1)) | (raw.low - tolerance > prices.min(axis=1))).any():
        raise ValueError(f"{name}: impossible OHLC")
    if not np.isfinite(raw.volume).all() or (raw.volume < 0).any():
        raise ValueError(f"{name}: invalid volume")
    counts = raw.groupby(idx.normalize()).close.transform("size")
    frame = raw.loc[counts >= proxy.MIN_SESSION_BARS, ["open", "high", "low", "close", "volume", "oi_change"]]
    minutes = frame.index.hour * 60 + frame.index.minute
    if ((minutes < 555) | (minutes > 940)).any():
        raise ValueError(f"{name}: unexpected session timestamps")
    gaps = (frame.index.to_series().diff() != pd.Timedelta(minutes=1)) & (frame.index.to_series().dt.normalize().diff() == pd.Timedelta(0))
    audit = {"raw_bars": len(raw), "retained_bars": len(frame), "excluded_short_sessions": int(raw.loc[counts < proxy.MIN_SESSION_BARS].index.normalize().nunique()), "sessions": frame.index.normalize().nunique(), "intraday_gaps": int(gaps.sum()), "first": str(idx.min()), "last": str(idx.max()), "quality_status": "DIAGNOSTIC_ONLY_NOT_CERTIFIED_RESEARCH_CLEAN"}
    return proxy.features(frame), audit


def replay(frame: pd.DataFrame, name: str) -> list[dict]:
    a = {c: frame[c].to_numpy() for c in frame.columns}
    ts = frame.index
    context = completed_context(frame)
    signals = []
    for i in range(5, len(frame) - 6):
        if (not a["tradable"][i] or not np.isfinite(a["sigma_bps"][i])
                or ts[i].time() < pd.Timestamp("09:44").time()
                or ts[i].normalize() != ts[i - 4].normalize()
                or ts[i] - ts[i - 4] != pd.Timedelta(minutes=4)):
            continue
        direction = proxy.s1_direction(a, i)
        if direction:
            signals.append((i, direction))
    rows = []
    for arm in SPEC["arms"]:
        for delay in SPEC["delays_extra_minutes"]:
            busy = -1
            for i, direction in signals:
                if i <= busy or (arm == "mtf30" and context[i] != direction):
                    continue
                entry, last = i + 1 + delay, i + delay + 4
                # Clock continuity matters: four observed rows need not be four minutes.
                if (ts[last].normalize() != ts[i].normalize()
                        or ts[last] - ts[i] != pd.Timedelta(minutes=last - i)
                        or not a["tradable"][entry]):
                    continue
                pnl, exit_i, reason = proxy.run_trade(a, i + delay, direction, 8.0, 5.0, 4)
                busy = exit_i
                rows.append({"symbol": name, "arm": arm, "delay": delay,
                             "session": str(ts[i].date()), "signal_ts": str(ts[i]),
                             "entry_ts": str(ts[entry]), "exit_bar_ts": str(ts[exit_i]),
                             "direction": direction, "context": int(context[i]),
                             "gross_bps": pnl, "reason": reason})
    return rows


def block_ci(values: np.ndarray) -> list[float | None]:
    if len(values) < 10:
        return [None, None]
    rng = np.random.default_rng(SPEC["bootstrap_seed"])
    n = len(values)
    starts = rng.integers(0, n, size=(2000, (n + 4) // 5))
    indices = ((starts[:, :, None] + np.arange(5)) % n).reshape(2000, -1)[:, :n]
    return [float(x) for x in np.quantile(values[indices].mean(axis=1), [0.025, 0.975])]


def evaluate(trades: pd.DataFrame, sessions: list[str], costs: dict) -> dict:
    cut = len(sessions) // 2
    splits = {"early": sessions[:cut], "evaluation": sessions[cut + 1:]}
    cells, paired = [], []
    eligible = True
    for split, days in splits.items():
        part = trades[trades.session.isin(days)]
        for delay in SPEC["delays_extra_minutes"]:
            for symbol in proxy.UNDERLYINGS:
                for arm in SPEC["arms"]:
                    group = part[(part.delay == delay) & (part.symbol == symbol) & (part.arm == arm)]
                    gross = float(group.gross_bps.mean()) if len(group) else None
                    cell = {"split": split, "symbol": symbol, "arm": arm, "delay": delay,
                            "n": len(group), "gross_bps": gross,
                            "net_bps": {k: gross - c if gross is not None else None for k, c in costs.items()}}
                    cells.append(cell)
                    if arm == "mtf30":
                        eligible &= bool(gross is not None and all(gross > c for c in costs.values()))
                        if split == "evaluation":
                            eligible &= len(group) >= 100
            for scenario, cost in costs.items():
                daily = {}
                for arm in SPEC["arms"]:
                    g = part[(part.arm == arm) & (part.delay == delay)]
                    daily[arm] = g.assign(net=g.gross_bps - cost).groupby("session").net.sum().reindex(days, fill_value=0).to_numpy() / len(proxy.UNDERLYINGS)
                lift = daily["mtf30"] - daily["baseline"]
                ci = block_ci(lift)
                paired.append({"split": split, "delay": delay, "cost": scenario,
                               "sessions": len(days), "baseline_daily_bps": float(daily["baseline"].mean()),
                               "mtf30_daily_bps": float(daily["mtf30"].mean()),
                               "lift_daily_bps": float(lift.mean()), "lift_95pct_block_ci": ci})
                if split == "evaluation":
                    eligible &= ci[0] is not None and ci[0] > 0
    return {"cells": cells, "paired_daily": paired, "split": {"early": [splits["early"][0], splits["early"][-1]], "embargo": sessions[cut], "evaluation": [splits["evaluation"][0], splits["evaluation"][-1]]},
            "verdict": "FURTHER_EVIDENCE_ONLY" if eligible else "STOP_NO_ROBUST_NET_EDGE",
            "promotion_allowed": False, "activation_allowed": False}


def report_markdown(result: dict) -> str:
    lines = ["# Frozen MTF context diagnostic", "", f"Verdict: **{result['verdict']}**", "",
             "One S1-entry/fixed-exit baseline versus alignment with the last completed 30-minute candle. All PnL is in bps of underlying exposure; option costs are approximate. No portfolio-return or live-readiness claim.", "",
             f"Chronological split: {result['split']}. Later data was previously explored; this is not a pristine holdout.", "",
             "## Evaluation results", "", "| Symbol | Extra delay | Arm | Trades | Gross | Net floor | Net middle | Net stress |", "|---|---:|---|---:|---:|---:|---:|---:|"]
    def number(x):
        return "n/a" if x is None else f"{x:.3f}"
    for c in result["cells"]:
        if c["split"] == "evaluation":
            vals = [c["gross_bps"], *c["net_bps"].values()]
            lines.append(f"| {c['symbol']} | {c['delay']} | {c['arm']} | {c['n']} | " + " | ".join(number(x) for x in vals) + " |")
    lines += ["", "## Paired daily comparison", "", "Positive lift can mean fewer losing trades. It does not by itself establish profitable entries. Equal weight across both indices; no-trade sessions included.", "", "| Extra delay | Cost | Baseline/day | Filter/day | Lift/day | 95% block interval |", "|---|---|---:|---:|---:|---|"]
    for c in result["paired_daily"]:
        if c["split"] == "evaluation":
            lines.append(f"| {c['delay']} | {c['cost']} | {c['baseline_daily_bps']:.3f} | {c['mtf30_daily_bps']:.3f} | {c['lift_daily_bps']:.3f} | {c['lift_95pct_block_ci']} |")
    lines += ["", "## Boundaries", "", "- Protocol, source/input hashes, full early/evaluation cells, all cost/delay sensitivities, and every trade are retained alongside this report.", "- Two signal constructions, four delay/arm replays, eight instrument cells and three cost scenarios each; prior five proxy rules disclosed in protocol. No parameter search or discarded variant.", "- These are candle-derived flow proxies on synthetic continuous futures. Price levels, option Greeks, lot sizes, actual spreads and fills are not validated execution evidence.", "- OHLC stop/target ties use stop first; planned time exits assume the fourth close. Missing-minute execution paths are rejected. Subminute latency cannot be measured from minute bars.", "- Basic input validation is not a RESEARCH_CLEAN certificate. No alpha candidates, global trial-counter changes, promotion, strategy registration or config changes.", "- A positive diagnostic would require fresh data and formal research/approval gates; a failed screen ends this frozen comparison without retuning.", "", "Reproduce: `.venv/bin/python research/data/research/mtf_context_study.py --run-once`", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--run-once", action="store_true")
    args = parser.parse_args()
    if args.freeze == args.run_once:
        parser.error("choose exactly one of --freeze or --run-once")
    path = OUT / "protocol.json"
    if args.freeze:
        if path.exists():
            raise FileExistsError("Protocol already frozen; do not overwrite a declaration")
        write_json(path, {"declared_at_utc": datetime.now(timezone.utc).isoformat(), "spec": SPEC, "sha256": manifest()})
        print(f"Frozen {path}")
        return
    protocol = json.loads(path.read_text())
    if protocol["spec"] != SPEC or protocol["sha256"] != manifest():
        raise ValueError("Frozen source/input/spec changed; refuse to run")
    rows, audit, sessions = [], {}, None
    for name in proxy.UNDERLYINGS:
        frame, audit[name] = load_checked(name)
        available = {str(s.date()) for s in frame.index.normalize().unique()}
        sessions = available if sessions is None else sessions & available
        rows.extend(replay(frame, name))
        print(f"Replayed {name}: {len(frame)} bars", flush=True)
    if sessions is None or len(sessions) < 40:
        raise ValueError("Insufficient shared session coverage")
    trades = pd.DataFrame(rows, columns=["symbol", "arm", "delay", "session", "signal_ts", "entry_ts", "exit_bar_ts", "direction", "context", "gross_bps", "reason"])
    result = evaluate(trades, sorted(sessions), proxy.cost_underlying_bps())
    result.update({"protocol_sha256": digest(path), "data_audit": audit, "trial_ledger": SPEC["trial_ledger"], "costs_underlying_bps": proxy.cost_underlying_bps(), "completed_at_utc": datetime.now(timezone.utc).isoformat()})
    if protocol["sha256"] != manifest():
        raise ValueError("Sources or data changed during execution")
    trades.to_csv(OUT / "trades.csv", index=False)
    write_json(OUT / "results.json", result)
    (OUT / "REPORT.md").write_text(report_markdown(result))
    print(result["verdict"], OUT / "REPORT.md")


if __name__ == "__main__":
    main()
