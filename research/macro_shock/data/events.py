"""The event database: one row per shock, timestamped by when it could be known.

Four sources, all but the last mechanical and outcome-blind:

* market  -- a driver (Brent, US VIX, the dollar, USD/INR, CNY, UST 10y, the
             Nasdaq-minus-S&P spread, India VIX, the Fed target) moves more than
             z_levels[0] trailing standard deviations in one observation;
* news    -- a GDELT theme's coverage share spikes (news.spike_events);
* calendar-- every scheduled macro print, with its surprise (macro.release_events);
* curated -- a hand list of well-known shocks (curated_events.yaml). Chosen
             with hindsight, so it is used for scenario analysis only and never
             as a model input unless `events.use_curated_in_features` is set.

Schema: ts (IST), theme, sub_theme, severity (0-3), direction (+1 good / -1 bad
for Indian equities), region, value, source, description.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from macro_shock import PACKAGE, TZ
from macro_shock.data import macro, news

COLUMNS = ["ts", "theme", "sub_theme", "severity", "direction", "region", "value", "source", "description"]


def market_shocks(cfg: dict, chg: dict[str, pd.DataFrame]) -> pd.DataFrame:
    spec = cfg["market_shocks"]
    levels = spec["z_levels"]
    rows = []
    for rule in spec["rules"]:
        f = chg.get(rule["series"])
        if f is None:
            continue
        x = f["chg1"]
        if rule.get("any_change"):
            z = x
            hit = x.fillna(0.0).abs() > 1e-9
            sev = np.clip(np.ceil(x.abs() / 0.25), 1, 3)   # 25 bp steps
        else:
            sd = x.rolling(spec["lookback"], min_periods=spec["lookback"] // 2).std().shift(1)
            z = x / sd
            hit = z.abs() >= levels[0]
            sev = pd.Series(np.searchsorted(levels, z.abs().fillna(0.0), side="right"), index=z.index)
        for idx in x.index[hit.fillna(False)]:
            up = x[idx] > 0
            rows.append({"ts": f.at[idx, "available_at"], "theme": rule["theme"],
                         "sub_theme": rule["up"] if up else rule["down"], "severity": int(sev[idx]),
                         "direction": int((1 if up else -1) * rule["equity_sign"]), "region": rule["region"],
                         "value": float(z[idx]), "source": "market",
                         "description": f"{rule['series']} {'up' if up else 'down'} {x[idx]:+.4f} (z={z[idx]:+.1f})"})
    return pd.DataFrame(rows, columns=COLUMNS)


def intraday_shocks(cfg: dict, minute: pd.DataFrame) -> pd.DataFrame:
    """NIFTY 5-minute moves beyond z_levels[0] trailing standard deviations
    (config `intraday_shocks`). The scale uses only bars strictly before the one
    tested; the event is stamped at that bar's close (label + 1 minute), so the
    earliest entry is the next bar."""
    spec = cfg.get("intraday_shocks") or {}
    if not spec.get("enabled") or minute is None or minute.empty:
        return pd.DataFrame(columns=COLUMNS)
    w = spec["window_minutes"]
    c = np.log(minute["close"])
    day = minute.index.normalize()
    r = c - c.groupby(day).shift(w)                        # within the session only: no overnight gap
    per_session = int(r.groupby(day).size().median())
    sd = r.rolling(spec["lookback_sessions"] * per_session, min_periods=5 * per_session).std().shift(1)
    z = r / sd
    hm = minute.index.hour * 60 + minute.index.minute
    lo, hi = (int(x[:2]) * 60 + int(x[3:]) for x in spec["session_window"])
    levels = spec["z_levels"]
    cand = z[(z.abs() >= levels[0]) & (hm >= lo) & (hm <= hi)].dropna()
    rows, last = [], None
    cool = pd.Timedelta(minutes=spec["cooldown_minutes"])
    for ts, zv in cand.items():
        if last is not None and ts.normalize() == last.normalize() and ts - last < cool:
            continue
        last = ts
        up = zv > 0
        rows.append({"ts": ts + pd.Timedelta(minutes=1), "theme": "intraday_shock",
                     "sub_theme": "nifty_jump_up" if up else "nifty_jump_down",
                     "severity": int(np.searchsorted(levels, abs(zv), side="right")),
                     "direction": 1 if up else -1, "region": "india", "value": float(zv), "source": "market",
                     "description": f"NIFTY {w}-min move {r[ts] * 100:+.2f}% (z={zv:+.1f})"})
    return pd.DataFrame(rows, columns=COLUMNS)


def curated(path: Path = PACKAGE / "data" / "curated_events.yaml") -> pd.DataFrame:
    rows = yaml.safe_load(path.read_text())["events"]
    frame = pd.DataFrame(rows)
    frame["ts"] = pd.to_datetime(frame["date"].astype(str) + " " + frame["time"]).dt.tz_localize(TZ)
    return frame.assign(value=np.nan, source="curated", direction=0)[COLUMNS]


def build(cfg: dict, chg: dict[str, pd.DataFrame], releases: dict[str, pd.DataFrame],
          news_long: pd.DataFrame, start: str = "2014-09-01", minute: pd.DataFrame | None = None) -> pd.DataFrame:
    parts = [market_shocks(cfg, chg), intraday_shocks(cfg, minute), news.spike_events(cfg, news_long),
             macro.release_events(cfg, releases), curated()]
    frame = pd.concat([p for p in parts if len(p)], ignore_index=True)
    frame["ts"] = pd.to_datetime(frame["ts"]).dt.tz_convert(TZ)
    return frame[frame["ts"] >= pd.Timestamp(start, tz=TZ)].sort_values("ts").reset_index(drop=True)


def for_features(cfg: dict, events: pd.DataFrame) -> pd.DataFrame:
    return events if cfg["events"]["use_curated_in_features"] else events[events["source"] != "curated"]
