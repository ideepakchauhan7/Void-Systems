"""Survivorship-free panels for the A1 morning study, from the NSE bhavcopy archive (every company that
traded, including later-delisted ones), in the same dict layout as a1_data.load().

* identity: pit_panel's chains + renames (same as pit_panel.build), so columns match the official
  adjusted-close panel (research/data/lake/reference/pit_panel/adjusted_close.npz);
* prices: raw bhavcopy OHLC scaled by that day's (adjusted close / raw close) factor; rawpx = raw close;
* tradable: a day counts only in the EQ series (BE/BZ are trade-for-trade: no intraday at all);
* universe: liquid-500 on bhavcopy turnover (liquid_universe defaults) minus names with a missing,
  zero-volume, locked (high == low) or non-EQ day in the trailing 126 sessions; impossible prints dropped.
Cached in runtime/a1_explore_cache/pit_<end>.pkl.
"""
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from data.research.bhavcopy_backfill import TRADABLE_SERIES
from data.research.earnings_signal import MAX_SESSION_MOVE, names_with_impossible_prints
from data.research.liquid_universe import UniverseParams, load_panel, select_universe
from data.research.pit_panel import BHAVCOPY_ROOT, build_identity_chains, link_renames, load_frame

PIT = Path("research/data/lake/reference/pit_panel")
CACHE_DIR = Path("runtime/a1_explore_cache")


def build(end_date: str) -> dict:
    end = pd.Timestamp(end_date)
    frame = load_frame(BHAVCOPY_ROOT, TRADABLE_SERIES)
    # Company shares only (INE ISINs), as the study's universe was defined; ETFs (INF) are also outside
    # NSE's pre-open call auction, so their "open" is not an auction price.
    frame = frame[(pd.to_datetime(frame["date"]) <= end) & frame["isin"].astype(str).str.startswith("INE")]
    mapping, entities = build_identity_chains(frame)
    renames = link_renames(entities)
    mapping = {k: renames.get(e, e) for k, e in mapping.items()}
    frame["entity"] = [mapping.get(k, f"{k[0]}:{k[1]}") for k in zip(frame["symbol"].astype(str), frame["isin"].astype(str))]
    frame["date"] = pd.to_datetime(frame["date"])

    def wide(col, agg="last"):
        return frame.pivot_table(index="date", columns="entity", values=col, aggfunc=agg).sort_index()

    ro, rh, rl, rc, v, to = (wide(x) for x in ("open", "high", "low", "close", "volume", "turnover"))
    eq = frame.assign(is_eq=(frame["series"] == "EQ").astype(float)).pivot_table(
        index="date", columns="entity", values="is_eq", aggfunc="max").reindex_like(rc).fillna(0.0) > 0
    adj = load_panel(PIT / "adjusted_close.npz").reindex(index=rc.index, columns=rc.columns)
    factor = adj / rc
    o, h, l, c = (x * factor for x in (ro, rh, rl, rc))
    n = c.notna().sum(axis=1)
    cal = n[n >= 0.5 * n.rolling(250, min_periods=1).max()].index
    o, h, l, c, v, to, rc, eq = (x.reindex(cal) for x in (o, h, l, c, v, to, rc, eq))
    on_leg = (o / c.shift(1) - 1).abs() > MAX_SESSION_MOVE
    day_leg = (c / o - 1).abs() > MAX_SESSION_MOVE
    impossible = set(names_with_impossible_prints(c)) | set(c.columns[(on_leg | day_leg | (o <= 0)).any()])
    keep = [x for x in c.columns if x not in impossible]
    o, h, l, c, v, to, rc, eq = (x[keep] for x in (o, h, l, c, v, to, rc, eq))
    member = select_universe(to.where(c.notna()), UniverseParams())
    listed = c.notna().cummax() & c.bfill().notna()
    bad = (listed & c.isna()) | (c.notna() & (v.fillna(0) <= 0)) | (c.notna() & (h == l)) | (c.notna() & ~eq)
    clean = bad.astype(float).rolling(126, min_periods=126).sum().shift(1) == 0
    gap = (o / c.shift(1) - 1) * 1e4
    delisted = int((c.apply(pd.Series.last_valid_index) < cal[-1] - pd.Timedelta(days=30)).sum())
    return dict(o=o, h=h, l=l, c=c, v=v, elig=member & clean, gap=gap, rawpx=rc, eq_today=eq,
                impossible=sorted(impossible), delisted_names=delisted)


def load_pit(end_date: str, refresh: bool = False) -> dict:
    cache = CACHE_DIR / f"pit_{end_date}.pkl"
    if cache.exists() and not refresh:
        return pickle.loads(cache.read_bytes())
    d = build(end_date)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(pickle.dumps(d))
    return d


if __name__ == "__main__":
    d = load_pit("2026-10-09", refresh=True)
    e = d["elig"]
    print(f"{d['c'].shape[1]} entities ({d['delisted_names']} stopped trading > 30 days before the end), "
          f"{len(d['c'])} sessions {d['c'].index[0].date()} -> {d['c'].index[-1].date()}; eligible/day median "
          f"{int(e.sum(axis=1).median())}; ever-eligible that later stopped trading: "
          f"{int((e.any() & (d['c'].apply(pd.Series.last_valid_index) < d['c'].index[-1] - pd.Timedelta(days=30))).sum())}")
