#!/usr/bin/env python3
"""Proxy test of five order-flow scalps on 1-minute NIFTY / BANKNIFTY futures.

A MEASUREMENT, NOT A STUDY. It emits no candidate document, writes nothing to
research/data/analytics/, and spends no trial budget. If any cell here looks
alive, the honest next step is a pre-declared hypothesis family under MFT-016 --
not a document derived from this output.

WHY A PROXY
The desk has no trade-level history (Upstox serves nothing finer than 1-minute
bars; NSE bars vendors from reselling ticks). Buy/sell volume is therefore
ESTIMATED by bulk volume classification (Easley, Lopez de Prado, O'Hara 2012):
a bar's volume is split by Phi(r / sigma), r its log return and sigma the
trailing 1-minute return volatility. On 1-minute bars that makes signed volume
close to a function of the bar's own return, so S1 and S5 are, in substance,
short-horizon momentum rules. That is a limitation of the proxy, stated first.

THE FIVE RULES, fixed here before the data was read. Every constant is below and
none may be edited after a run without saying so in the report.

  S1 OFI momentum      3-bar flow ratio > 0.6 and rising twice, close breaks the
                       prior 3-bar high. Exit on flow < 0.3, target 8 / stop 5
                       bps, 4 bars.
  S2 absorption fade   3 bars of aggressive flow (|ratio| > 0.3) with net progress
                       under half a 3-bar sigma, pinned within 3 bps of PDH/PDL/
                       VWAP; trigger is a strong opposite-flow bar. Stop 1 bp past
                       the zone extreme, target 8, 5 bars.
  S3 sweep fade        a bar pierces PDH/PDL/opening-range extreme on 2x median
                       volume, price closes back inside within 3 bars on a strong
                       opposite-flow bar. Stop 1 bp past the sweep extreme,
                       target 8, 5 bars.
  S4 delta divergence  15-bar move of >= 15 bps to a new 15-bar extreme while
                       session CVD fails to confirm the prior swing, within 5 bps
                       of PDH/PDL/ORH/ORL. Target 8 / stop 5, 5 bars.
  S5 one-lot tape      2-bar buy:sell > 2:1 (ratio > 1/3) agreeing with price,
                       within 5 bps of PDH/PDL/VWAP. Target 6 / stop 5, 5 bars,
                       max 3 trades a day.

Round numbers are dropped from the level sets because the continuous series is
rebuilt from returns and its levels are synthetic. The bid/ask imbalance half of
S5 is dropped because no quote history exists. Both are losses of fidelity, not
tuning.

EXECUTION MODEL
Signal on bar t's close, entry at bar t+1's open. Stop is checked before target
inside a bar (conservative); a bar that opens through the stop exits at its
open. Entries only 09:20-11:14 and 13:30-15:09. Sessions under 300 bars
(Muhurat, truncated days) are dropped.

UNITS
Everything is in bps of the underlying. The strategies trade 1 lot of an ATM
option; at delta 0.5 an 8 bp futures move is ~10 premium points on NIFTY. Cost is
converted the same way: (statutory + spread) as a fraction of premium, times the
measured premium/spot ratio 0.575%, divided by delta. Gamma and theta are
ignored; over five minutes both are small against the spread.

PREDICTION, recorded before the first run
Bulk-classified flow on 1-minute bars carries little beyond the bar's own return,
and 1-5 minute futures returns have near-zero autocorrelation (A13 found ~1 bp
per session cross-sectionally; bank pairs 0.53 bps at 9-minute holds). Expected:
gross expectancy within about +/-1 bp of zero for all five, below the 0.9-3.2 bp
cost range, and hit rates indistinguishable from the random-entry baseline with
the same exit geometry. Expected verdict: no rule clears cost at any spread.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.india_costs import InstrumentClass, round_trip_cost  # noqa: E402

ROOT = Path("research/data/lake/normalized/futures/intraday_minutes_1")
UNDERLYINGS = ("NSE_FUT_Nifty_50", "NSE_FUT_Nifty_Bank")

SIGMA_BARS = 375
MIN_SESSION_BARS = 300
WINDOWS = (("09:20", "11:14"), ("13:30", "15:09"))
OR_END = "09:44"

DELTA = 0.5
PREMIUM_OVER_SPOT = 0.00575
REF_PREMIUM_INR = 140.0 * 65
HALF_SPREADS_BPS_OF_PREMIUM = {"tick_floor": 3.5, "abdi_ranaldo": 32.3, "corwin_schultz": 102.7}

S1 = dict(window=3, entry=0.6, exit=0.3, target=8.0, stop=5.0, bars=4)
S2 = dict(window=3, flow=0.3, progress_sigmas=0.5, near=3.0, trigger=0.3, target=8.0, bars=5)
S3 = dict(volume_mult=2.0, volume_lookback=20, reclaim_bars=3, trigger=0.3, target=8.0, bars=5)
S4 = dict(lookback=15, move=15.0, near=5.0, target=8.0, stop=5.0, bars=5)
S5 = dict(window=2, ratio=1.0 / 3.0, near=5.0, target=6.0, stop=5.0, bars=5, per_day=3)
STOP_BUFFER_BPS = 1.0
RANDOM_TRADES = 4000
SEED = 20260923


def phi(z: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + np.vectorize(math.erf)(z / math.sqrt(2.0)))


def load(name: str, root: Path = ROOT) -> pd.DataFrame:
    frame = pd.read_json(root / name / "date=continuous" / "continuous.jsonl", lines=True)
    stamps = pd.to_datetime(frame["ts"])
    if stamps.dt.tz is not None:
        stamps = stamps.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    frame.index = stamps
    frame = frame.sort_index()[["open", "high", "low", "close", "volume", "oi_change"]]
    session = frame.index.normalize()
    counts = frame.groupby(session)["close"].transform("size")
    return frame[counts.to_numpy() >= MIN_SESSION_BARS]


def features(frame: pd.DataFrame) -> pd.DataFrame:
    """Bulk-classified flow, CVD, VWAP and levels. Nothing uses bar t+1."""
    f = frame.copy()
    session = f.index.normalize()
    first = ~pd.Series(session, index=f.index).duplicated().to_numpy()
    r = np.log(f["close"]).diff().to_numpy().copy()
    r[first] = np.nan
    sigma = pd.Series(r, index=f.index).rolling(SIGMA_BARS, min_periods=100).std().shift(1).to_numpy()
    z = np.where(np.isfinite(r) & (sigma > 0), r / np.where(sigma > 0, sigma, 1.0), 0.0)
    flow = 2.0 * phi(z) - 1.0
    f["sigma_bps"] = sigma * 1e4
    f["flow"] = flow
    f["signed"] = flow * f["volume"].to_numpy()
    g = f.groupby(session)
    f["cvd"] = g["signed"].cumsum()
    typical = (f["high"] + f["low"] + f["close"]) / 3.0
    f["vwap"] = (typical * f["volume"]).groupby(session).cumsum() / f["volume"].groupby(session).cumsum()
    daily = f.groupby(session).agg(high=("high", "max"), low=("low", "min"))
    prev = daily.shift(1)
    f["pdh"] = prev["high"].reindex(session).to_numpy()
    f["pdl"] = prev["low"].reindex(session).to_numpy()
    in_or = f.index.strftime("%H:%M") <= OR_END
    orng = f[in_or].groupby(session[in_or]).agg(high=("high", "max"), low=("low", "min"))
    after_or = f.index.strftime("%H:%M") > OR_END
    f["orh"] = np.where(after_or, orng["high"].reindex(session).to_numpy(), np.nan)
    f["orl"] = np.where(after_or, orng["low"].reindex(session).to_numpy(), np.nan)
    f["med_vol"] = g["volume"].transform(
        lambda v: v.rolling(S3["volume_lookback"], min_periods=5).median().shift(1))
    hhmm = f.index.strftime("%H:%M")
    f["tradable"] = np.zeros(len(f), dtype=bool)
    for start, end in WINDOWS:
        f["tradable"] |= (hhmm >= start) & (hhmm <= end)
    f["session_id"] = pd.factorize(session)[0]
    return f


def flow_ratio(signed: np.ndarray, volume: np.ndarray, i: int, window: int) -> float:
    lo = i - window + 1
    v = volume[lo:i + 1].sum()
    return float(signed[lo:i + 1].sum() / v) if v > 0 else 0.0


def s1_direction(a: dict[str, np.ndarray], i: int) -> int:
    """S1 entry on bar i: +1 / -1, or 0. Shared with mtf_context_study so both test one predicate."""
    w = S1["window"]
    r0 = flow_ratio(a["signed"], a["volume"], i, w)
    r1 = flow_ratio(a["signed"], a["volume"], i - 1, w)
    r2 = flow_ratio(a["signed"], a["volume"], i - 2, w)
    for d in (+1, -1):
        prior = a["high"][i - 3:i].max() if d > 0 else a["low"][i - 3:i].min()
        if d * r0 > S1["entry"] and d * r0 > d * r1 > d * r2 and d * (a["close"][i] - prior) > 0:
            return d
    return 0


def near(price: float, levels: list[float], bps: float) -> bool:
    return any(np.isfinite(lv) and abs(price / lv - 1.0) * 1e4 <= bps for lv in levels)


@dataclass
class Trade:
    strategy: str
    underlying: str
    entry_ts: pd.Timestamp
    direction: int
    pnl_bps: float
    reason: str
    exit_index: int


def run_trade(a: dict[str, np.ndarray], i: int, direction: int, target: float, stop: float,
              bars: int, flow_exit: float | None = None, flow_window: int = 3) -> tuple[float, int, str] | None:
    """Enter at bar i+1's open; walk forward in the same session."""
    sid = a["session_id"]
    n = len(sid)
    if i + 1 >= n or sid[i + 1] != sid[i] or stop <= 0:
        return None
    entry = a["open"][i + 1]
    last = i + 1
    for j in range(i + 1, min(i + 1 + bars, n)):
        if sid[j] != sid[i]:
            break
        last = j
        open_move = direction * (a["open"][j] / entry - 1.0) * 1e4
        if j > i + 1 and open_move <= -stop:
            return open_move, j, "stop_gap"
        adverse = direction * ((a["low"][j] if direction > 0 else a["high"][j]) / entry - 1.0) * 1e4
        favour = direction * ((a["high"][j] if direction > 0 else a["low"][j]) / entry - 1.0) * 1e4
        if adverse <= -stop:
            return -stop, j, "stop"
        if favour >= target:
            return target, j, "target"
        if flow_exit is not None and j >= flow_window - 1:
            ratio = flow_ratio(a["signed"], a["volume"], j, flow_window)
            if direction * ratio < flow_exit:
                return direction * (a["close"][j] / entry - 1.0) * 1e4, j, "flow"
    return direction * (a["close"][last] / entry - 1.0) * 1e4, last, "time"


def signals(f: pd.DataFrame, name: str) -> list[Trade]:
    a = {c: f[c].to_numpy() for c in f.columns if c != "tradable"}
    tradable = f["tradable"].to_numpy()
    sid = a["session_id"]
    ts = f.index
    trades: list[Trade] = []
    busy = {s: -1 for s in ("S1", "S2", "S3", "S4", "S5")}
    s5_today: dict[int, int] = {}
    sweeps: list[tuple[int, int, float]] = []  # (bar, direction to fade, extreme)

    def take(code: str, i: int, direction: int, target: float, stop: float, bars: int, **kw) -> None:
        out = run_trade(a, i, direction, target, stop, bars, **kw)
        if out is None:
            return
        pnl, exit_index, reason = out
        trades.append(Trade(code, name, ts[i], direction, pnl, reason, exit_index))
        busy[code] = exit_index

    for i in range(S4["lookback"] + 1, len(f)):
        if sid[i - 1] != sid[i]:
            sweeps.clear()
        # Every rule reaches back at most 4 bars except S4, which checks its own.
        if sid[i - 4] != sid[i]:
            continue
        close, high, low = a["close"][i], a["high"][i], a["low"][i]
        sigma = a["sigma_bps"][i]
        levels_pdv = [a["pdh"][i], a["pdl"][i], a["vwap"][i - 1]]
        pools = [a["pdh"][i], a["pdl"][i], a["orh"][i], a["orl"][i]]

        # S3 bookkeeping runs every bar so a sweep outside the window can still
        # be faded inside it.
        sweeps[:] = [s for s in sweeps if i - s[0] <= S3["reclaim_bars"]]
        spike = np.isfinite(a["med_vol"][i]) and a["volume"][i] >= S3["volume_mult"] * a["med_vol"][i]
        for pool in pools:
            if not (np.isfinite(pool) and spike):
                continue
            if high > pool and a["close"][i - 1] <= pool:
                sweeps.append((i, -1, pool))
            if low < pool and a["close"][i - 1] >= pool:
                sweeps.append((i, +1, pool))

        if not tradable[i] or not np.isfinite(sigma):
            continue

        # S1
        if busy["S1"] < i:
            d = s1_direction(a, i)
            if d:
                take("S1", i, d, S1["target"], S1["stop"], S1["bars"],
                     flow_exit=S1["exit"], flow_window=S1["window"])

        # S2: absorption over bars i-3..i-1, trigger on bar i
        if busy["S2"] < i:
            lo, hi = i - S2["window"], i
            ratio = flow_ratio(a["signed"], a["volume"], hi - 1, S2["window"])
            progress = abs(a["close"][hi - 1] / a["close"][lo - 1] - 1.0) * 1e4
            quiet = progress < S2["progress_sigmas"] * math.sqrt(S2["window"]) * sigma
            for d_fade, zone_extreme in ((-1, a["high"][lo:hi + 1].max()), (+1, a["low"][lo:hi + 1].min())):
                aggressive = -d_fade * ratio > S2["flow"]
                trigger = d_fade * a["flow"][i] > S2["trigger"]
                if quiet and aggressive and trigger and near(zone_extreme, levels_pdv, S2["near"]):
                    stop = d_fade * -1 * (zone_extreme / a["open"][min(i + 1, len(f) - 1)] - 1.0) * 1e4 + STOP_BUFFER_BPS
                    take("S2", i, d_fade, S2["target"], stop, S2["bars"])
                    break

        # S3: fade a recent sweep once price is back inside on opposite flow
        if busy["S3"] < i:
            for bar, d_fade, pool in list(sweeps):
                if bar == i:
                    continue
                back_inside = (close < pool) if d_fade < 0 else (close > pool)
                if back_inside and d_fade * a["flow"][i] > S3["trigger"]:
                    extreme = a["high"][bar:i + 1].max() if d_fade < 0 else a["low"][bar:i + 1].min()
                    stop = -d_fade * (extreme / a["open"][min(i + 1, len(f) - 1)] - 1.0) * 1e4 + STOP_BUFFER_BPS
                    take("S3", i, d_fade, S3["target"], stop, S3["bars"])
                    sweeps.remove((bar, d_fade, pool))
                    break

        # S4: extended move to a new extreme without CVD confirmation
        if busy["S4"] < i:
            lb = S4["lookback"]
            if sid[i - lb] == sid[i]:
                move = (close / a["close"][i - lb] - 1.0) * 1e4
                for d_rev in (+1, -1):
                    if -d_rev * move < S4["move"]:
                        continue
                    window_lows = a["low"][i - lb:i] if d_rev > 0 else a["high"][i - lb:i]
                    new_extreme = (low <= window_lows.min()) if d_rev > 0 else (high >= window_lows.max())
                    swing = i - lb + (int(np.argmin(window_lows[:-2])) if d_rev > 0
                                      else int(np.argmax(window_lows[:-2])))
                    diverges = d_rev * (a["cvd"][i] - a["cvd"][swing]) > 0
                    if new_extreme and diverges and near(close, pools, S4["near"]):
                        take("S4", i, d_rev, S4["target"], S4["stop"], S4["bars"])
                        break

        # S5
        if busy["S5"] < i and s5_today.get(sid[i], 0) < S5["per_day"]:
            ratio = flow_ratio(a["signed"], a["volume"], i, S5["window"])
            change = close / a["close"][i - S5["window"]] - 1.0
            for d in (+1, -1):
                if d * ratio > S5["ratio"] and d * change > 0 and near(close, levels_pdv, S5["near"]):
                    before = len(trades)
                    take("S5", i, d, S5["target"], S5["stop"], S5["bars"])
                    if len(trades) > before:
                        s5_today[sid[i]] = s5_today.get(sid[i], 0) + 1
                    break
    return trades


def random_baseline(f: pd.DataFrame, target: float, stop: float, bars: int) -> dict[str, float]:
    a = {c: f[c].to_numpy() for c in f.columns if c != "tradable"}
    idx = np.flatnonzero(f["tradable"].to_numpy())
    rng = np.random.default_rng(SEED)
    pnl = []
    for i in rng.choice(idx, size=min(RANDOM_TRADES, len(idx)), replace=False):
        out = run_trade(a, int(i), int(rng.choice([-1, 1])), target, stop, bars)
        if out:
            pnl.append(out[0])
    p = np.array(pnl)
    return {"n": len(p), "hit": float((p > 0).mean()), "mean_bps": float(p.mean())}


def cost_underlying_bps() -> dict[str, float]:
    statutory = round_trip_cost(REF_PREMIUM_INR, InstrumentClass.EQUITY_OPTIONS) / REF_PREMIUM_INR
    return {k: (statutory + 2.0 * hs / 1e4) * PREMIUM_OVER_SPOT / DELTA * 1e4
            for k, hs in HALF_SPREADS_BPS_OF_PREMIUM.items()}


def summarise(pnl: np.ndarray, costs: dict[str, float]) -> dict[str, object]:
    n = len(pnl)
    if n == 0:
        return {"n": 0}
    mean, sd = float(pnl.mean()), float(pnl.std(ddof=1)) if n > 1 else 0.0
    return {
        "n": n, "hit": round(float((pnl > 0).mean()), 3),
        "gross_bps": round(mean, 3), "t": round(mean / (sd / math.sqrt(n)), 2) if sd > 0 else 0.0,
        **{f"net_{k}": round(mean - c, 3) for k, c in costs.items()},
    }


def information_coefficients(f: pd.DataFrame) -> dict[str, float]:
    ratio = pd.Series(f["signed"]).rolling(3).sum() / pd.Series(f["volume"]).rolling(3).sum()
    out = {}
    session = f.index.normalize()
    for h in (1, 3, 5):
        fwd = f["close"].groupby(session).shift(-h) / f["open"].groupby(session).shift(-1) - 1.0
        mask = f["tradable"].to_numpy() & np.isfinite(fwd.to_numpy()) & np.isfinite(ratio.to_numpy())
        out[f"ic_h{h}"] = round(float(pd.Series(ratio[mask]).rank().corr(pd.Series(fwd[mask]).rank())), 4)
    return out


def demo() -> None:
    idx = pd.date_range("2025-01-01 09:15", periods=6, freq="min")
    a = {"open": np.array([100, 100, 100, 99.9, 100, 100.0]),
         "high": np.array([100, 100.2, 100.1, 99.95, 100, 100.0]),
         "low": np.array([100, 99.9, 99.94, 99.9, 100, 100.0]),
         "close": np.array([100, 100, 100, 99.9, 100, 100.0]),
         "session_id": np.zeros(6, dtype=int),
         "signed": np.zeros(6), "volume": np.ones(6)}
    # Bar 1 touches both +20 bps (target 8) and -10 bps (stop 5): stop must win.
    assert run_trade(a, 0, +1, 8.0, 5.0, 3)[2] == "stop"
    # A bar that OPENS through the stop exits at its open, not at the stop.
    a["low"][1] = 100.0; a["high"][1] = 100.0; a["low"][2] = 100.0; a["high"][2] = 100.0
    pnl, _, reason = run_trade(a, 1, +1, 50.0, 5.0, 3)
    assert reason == "stop_gap" and pnl < -5.0
    assert phi(np.array([0.0]))[0] == 0.5
    assert idx.size == 6
    print("demo ok")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args(argv)
    if args.demo:
        demo()
        return 0

    costs = cost_underlying_bps()
    print("round-trip cost, bps of underlying:", {k: round(v, 2) for k, v in costs.items()})
    report: dict[str, object] = {"costs_underlying_bps": costs, "cells": {}, "baselines": {}, "ic": {}}
    all_trades: list[Trade] = []
    for name in UNDERLYINGS:
        f = features(load(name))
        report["ic"][name] = information_coefficients(f)
        trades = signals(f, name)
        all_trades += trades
        sessions = f["session_id"].to_numpy()
        half = sessions.max() // 2
        for code in ("S1", "S2", "S3", "S4", "S5"):
            mine = [t for t in trades if t.strategy == code]
            pnl = np.array([t.pnl_bps for t in mine])
            early = np.array([t.pnl_bps for t in mine if sessions[f.index.get_loc(t.entry_ts)] <= half])
            late = np.array([t.pnl_bps for t in mine if sessions[f.index.get_loc(t.entry_ts)] > half])
            cell = summarise(pnl, costs)
            cell["early"] = summarise(early, costs).get("gross_bps")
            cell["late"] = summarise(late, costs).get("gross_bps")
            cell["exits"] = pd.Series([t.reason for t in mine]).value_counts().to_dict() if mine else {}
            report["cells"][f"{code}_{name}"] = cell
        report["baselines"][name] = {
            "8/5/5": random_baseline(f, 8.0, 5.0, 5), "6/5/5": random_baseline(f, 6.0, 5.0, 5)}

    for code in ("S1", "S2", "S3", "S4", "S5"):
        pooled = np.array([t.pnl_bps for t in all_trades if t.strategy == code])
        report["cells"][f"{code}_pooled"] = summarise(pooled, costs)

    print(f"\n{'cell':32s} {'n':>6s} {'hit':>6s} {'gross':>7s} {'t':>6s} "
          f"{'net@tick':>9s} {'net@AR':>8s} {'net@CS':>8s} {'early':>7s} {'late':>7s}")
    for key, c in report["cells"].items():
        if not c.get("n"):
            print(f"{key:32s} {0:>6d}")
            continue
        print(f"{key:32s} {c['n']:>6d} {c['hit']:>6.3f} {c['gross_bps']:>7.2f} {c['t']:>6.2f} "
              f"{c['net_tick_floor']:>9.2f} {c['net_abdi_ranaldo']:>8.2f} {c['net_corwin_schultz']:>8.2f} "
              f"{str(c.get('early', '')):>7s} {str(c.get('late', '')):>7s}")
    print("\nrandom-entry baselines:", json.dumps(report["baselines"]))
    print("rank IC of 3-bar flow ratio vs forward return:", json.dumps(report["ic"]))
    for key, c in report["cells"].items():
        if c.get("exits"):
            print(f"  exits {key}: {c['exits']}")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
