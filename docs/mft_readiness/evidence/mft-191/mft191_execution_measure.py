"""MFT-191 step 1 (scratch measurement, no documents): how would a2mom's rebalance
legs execute? For every historical rebalance leg inside the minute lake's span:

  participation  = |leg rupees| / name's rupee volume in a window
  timing         = side-signed (window VWAP - official-close proxy) in bps

The backtest fills at the next session's close. NSE's official close is the VWAP of
15:00-15:29, so `last30` is the close proxy; `day` is a full-session VWAP; `open30`
the first half hour. Impact is a square-root estimate, 1.0 x sigma_daily x
sqrt(participation) (ponytail: textbook coefficient, not calibrated to NSE; it only
ranks windows).
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path("/home/deepak/void-systems")
sys.path[:0] = [str(REPO / "research"), str(REPO / "intelligence")]
from data.research.liquid_universe import UniverseParams, rebalance_dates, select_universe  # noqa: E402
from data.research.momentum_signal import MomentumParams, momentum_positions  # noqa: E402
from data.research.momentum_study import load_closes_pit, pit_notional_panel  # noqa: E402

LAKE = REPO / "research/data/lake/normalized/market_data/intraday_minutes_1"
CAPITAL = 5_000_000.0
END = "2026-09-04"  # the pin every A2 document uses

closes, _ = load_closes_pit(end=END)

turnover = pit_notional_panel(end=END).reindex_like(closes)
membership = select_universe(turnover, UniverseParams(target_size=500))
decisions = pd.DatetimeIndex([d for d in rebalance_dates(closes.index) if d >= pd.Timestamp("2022-02-01")])
params = MomentumParams(formation_months=12, skip_months=1, construction="quintile", leg="longonly",
                        gross_notional=CAPITAL)
pos = momentum_positions(closes, membership, decisions, params).fillna(0.0)
trades = pos.diff().fillna(pos)  # rupees per name per decision; + buy, - sell
sessions = closes.index
daily_sigma = closes.pct_change().rolling(60).std()

legs = []
for decision in decisions:
    i = sessions.searchsorted(decision, side="right")
    if i >= len(sessions):
        continue
    exec_day = sessions[i]
    row = trades.loc[decision]
    for name, rupees in row[row.abs() > 1.0].items():
        before = float(pos.shift(1).fillna(0.0).loc[decision, name])
        kind = "entry_exit" if before == 0.0 or float(pos.loc[decision, name]) == 0.0 else "resize"
        legs.append((decision, exec_day, name, float(rupees), float(daily_sigma.loc[decision, name]), kind))
legs = pd.DataFrame(legs, columns=["decision", "exec_day", "name", "rupees", "sigma", "kind"])
print(legs.groupby("kind")["rupees"].agg(lambda x: (len(x), round(x.abs().median()), round(x.abs().sum()/1e6, 1))))
print(f"{len(decisions)} rebalances, {len(legs)} legs, median |leg| Rs {legs.rupees.abs().median():,.0f}")

WINDOWS = {"open30": (555, 585), "day": (555, 930), "last30": (900, 930)}  # minute-of-day [start, end)


def minute_stats(name: str, days: set) -> dict:
    folder = LAKE / name
    if not folder.is_dir():
        return {}
    frames = [pd.read_parquet(p, columns=["ts", "close", "volume"]) for p in folder.rglob("*.parquet")]
    if not frames:
        return {}
    df = pd.concat(frames, ignore_index=True).drop_duplicates("ts").reset_index(drop=True)
    ts = pd.to_datetime(df["ts"])
    df["day"] = ts.dt.tz_localize(None).dt.normalize()
    keep = df["day"].isin(days)
    df = df[keep].copy()
    ts = ts[keep]
    df["mod"] = (ts.dt.hour * 60 + ts.dt.minute).values
    df["value"] = df["close"] * df["volume"]
    out = {}
    for day, g in df.groupby("day"):
        rec = {}
        for w, (a, b) in WINDOWS.items():
            s = g[(g["mod"] >= a) & (g["mod"] < b)]
            vol = s["volume"].sum()
            rec[w + "_value"] = s["value"].sum()
            rec[w + "_vwap"] = s["value"].sum() / vol if vol > 0 else np.nan
        out[day] = rec
    return out


rows = []
for name, g in legs.groupby("name"):
    stats = minute_stats(name, set(g["exec_day"]))
    for leg in g.itertuples():
        s = stats.get(leg.exec_day)
        if s:
            rows.append({**leg._asdict(), **s})
m = pd.DataFrame(rows)
covered = len(m) / len(legs)
side = np.sign(m["rupees"])
ref = m["last30_vwap"]
out = {"legs": len(legs), "legs_in_minute_lake": len(m), "coverage": round(covered, 3)}
full = m
for kind in ("entry_exit", "resize"):
  m = full[full["kind"] == kind]
  side = np.sign(m["rupees"]); ref = m["last30_vwap"]; out[kind] = {"legs": len(m)}
  for w in WINDOWS:
    part = m["rupees"].abs() / m[w + "_value"]
    impact = 1e4 * m["sigma"] * np.sqrt(part)
    timing = side * (m[w + "_vwap"] - ref) / ref * 1e4
    w_ = m["rupees"].abs()
    out[kind][w] = {
        "participation_median_pct": round(100 * part.median(), 4),
        "participation_p95_pct": round(100 * part.quantile(0.95), 4),
        "impact_bps_notional_weighted": round(float((impact * w_).sum() / w_.sum()), 2),
        "timing_vs_close_bps_mean": round(float((timing * w_).sum() / w_.sum()), 2),
        "timing_vs_close_bps_sd": round(float(timing.std()), 2),
    }
import json  # noqa: E402

print(json.dumps(out, indent=1))
