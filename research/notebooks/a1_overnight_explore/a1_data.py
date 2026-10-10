"""A1 overnight exploration: shared data (SCRATCH research, not evidence).

Reads the lake, bhavcopy, earnings, corporate actions, insider and delivery files ONLY up to
EXPLORE_END. 2024-01-01 onward is the sealed holdout and must not be read here.

Universe: point-in-time liquid-500 (liquid_universe defaults) minus names with a missing,
zero-volume or locked (high == low) day in the trailing 126 sessions; names with an impossible
print are dropped (earnings_signal rule). Panels are cached in runtime/a1_explore_cache/.

    from a1_data import load; d = load()
"""
import json
import os
import pickle
import re
from pathlib import Path

import numpy as np
import pandas as pd

from data.research.bar_backtester import DEFAULT_LAKE_ROOT, load_bars
from data.research.bhavcopy_backfill import DEFAULT_ROOT as BHAV, parse, raw_path, stored_days
from data.research.delivery_backfill import DEFAULT_ROOT as DROOT, parse as dparse, raw_path as draw
from data.research.earnings_signal import MAX_SESSION_MOVE, names_with_impossible_prints
from data.research.liquid_universe import UniverseParams, select_universe
from data.research.pit_panel import build_identity_chains

EXPLORE_END = "2023-12-31"
CLEAN_LOOKBACK = 126
CACHE_DIR = Path("runtime/a1_explore_cache")
REF = Path("research/data/lake/reference")


def _norm(idx):
    idx = pd.to_datetime(idx)
    return (idx.tz_localize(None) if idx.tz is not None else idx).normalize()


def _flag(c):
    return pd.DataFrame(False, index=c.index, columns=c.columns)


def build(end_date: str = EXPLORE_END) -> dict:
    end = pd.Timestamp(end_date)
    keys = sorted(x.replace("NSE_EQ_", "NSE_EQ|", 1) for x in os.listdir(DEFAULT_LAKE_ROOT / "intraday_days_1")
                  if x.startswith("NSE_EQ_INE"))
    fr = load_bars(keys, lake_root=DEFAULT_LAKE_ROOT, unit="days", interval=1, end=end_date)

    def wide(col):
        w = pd.DataFrame({k: f[col] for k, f in fr.items() if len(f)})
        w.index = _norm(w.index)
        return w.groupby(level=0).last()

    o, h, l, c, v = (wide(x) for x in ("open", "high", "low", "close", "volume"))
    assert c.index.max() <= end, "holdout leaked"
    n = c.notna().sum(axis=1)
    cal = n[n >= 0.5 * n.rolling(250, min_periods=1).max()].index
    o, h, l, c, v = (x.reindex(cal) for x in (o, h, l, c, v))
    on_leg = (o / c.shift(1) - 1).abs() > MAX_SESSION_MOVE
    day_leg = (c / o - 1).abs() > MAX_SESSION_MOVE
    impossible = set(names_with_impossible_prints(c)) | set(c.columns[(on_leg | day_leg | (o <= 0)).any()])
    o, h, l, c, v = (x.drop(columns=sorted(impossible)) for x in (o, h, l, c, v))

    member = select_universe((c * v).where(c.notna()), UniverseParams())
    listed = c.notna().cummax() & c.bfill().notna()
    bad = (listed & c.isna()) | (c.notna() & (v.fillna(0) <= 0)) | (c.notna() & (h == l))
    clean = bad.astype(float).rolling(CLEAN_LOOKBACK, min_periods=CLEAN_LOOKBACK).sum().shift(1) == 0
    elig = member & clean                                       # decided at the close of date d
    gap = (o / c.shift(1) - 1) * 1e4                            # night ENDING on date t, bps

    # raw (unadjusted) bhavcopy closes, linked through pit_panel identity chains
    rows = []
    for day in stored_days(BHAV):
        if day <= end.date():
            rows.extend(parse(raw_path(BHAV, day).read_bytes(), day, ("EQ",)))
    bf = pd.DataFrame(rows)
    assert pd.to_datetime(bf["date"]).max() <= end, "holdout leaked"
    mapping, entities = build_identity_chains(bf)
    bf["entity"] = [mapping[(str(s), str(i))] for s, i in zip(bf["symbol"], bf["isin"])]
    rawc = bf.pivot_table(index="date", columns="entity", values="close", aggfunc="last")
    rawc.index = pd.to_datetime(rawc.index)
    by_isin = {i: e.entity_id for e in entities for i in e.isins}
    by_sym = {e.symbol: e.entity_id for e in sorted(entities, key=lambda e: e.last_date)}
    master = json.load(open("research/data/reference_data/instruments.json"))["instruments"]
    sym_now = {r["instrument_key"]: r["symbol"] for r in master if r["segment"] == "NSE_EQ"}
    link = {}
    for k in c.columns:
        ent = by_isin.get(k.split("|", 1)[1]) or by_sym.get(sym_now.get(k, ""))
        if ent is not None and ent in rawc.columns:
            link[k] = ent
    rawpx = pd.DataFrame({k: rawc[e] for k, e in link.items()}).reindex(index=c.index, columns=c.columns)
    inv = {}
    for k, e in link.items():
        inv.setdefault(e, k)
    ent_key = inv.get
    cal_idx = c.index

    # results timestamps (row d = the night that STARTS at the close of d)
    ev = pd.read_json(REF / "earnings/earnings_events.jsonl", lines=True)
    ev["ts"] = pd.to_datetime(ev["announced_at"], errors="coerce")
    ev = ev[ev.ts.notna() & (ev.ts <= end)]
    ev["key"] = ev["isin"].map(by_isin).map(ent_key)
    res_tonight, res_today = _flag(c), _flag(c)
    t_open, t_close = pd.Timestamp("09:15").time(), pd.Timestamp("15:30").time()
    for key, ts in zip(ev.key, ev.ts):
        if not isinstance(key, str) or key not in c.columns:
            continue
        day, t, j = ts.normalize(), ts.time(), c.columns.get_loc(key)
        if t >= t_close:
            pos = cal_idx.searchsorted(day, side="right") - 1
            if pos >= 0:
                res_tonight.iat[pos, j] = True
        elif t < t_open:
            pos = cal_idx.searchsorted(day, side="left") - 1
            if pos >= 0:
                res_tonight.iat[pos, j] = True
        elif day in cal_idx:
            res_today.at[day, key] = True

    # corporate actions: ex-dividend amount (Rs/share) and bonus/split flags, on the night ending on the ex-date
    acts = pd.concat(pd.read_json(p, lines=True) for p in sorted((REF / "corporate_actions/raw").glob("actions_*.jsonl")))
    acts = acts.drop_duplicates(["isin", "exDate", "subject"])
    acts["ex"] = pd.to_datetime(acts["exDate"], format="%d-%b-%Y", errors="coerce")
    acts = acts[acts.ex.notna() & (acts.ex <= end)]
    acts["key"] = acts["isin"].map(by_isin).map(ent_key)
    acts = acts[acts.key.isin(c.columns)]
    subj = acts["subject"].astype(str)
    div_rs = pd.DataFrame(0.0, index=c.index, columns=c.columns)
    bonus_split = _flag(c)
    # Only amounts that follow the word "dividend" ("... / Rights 1:16 @ Premium Rs 554" is not one), and an
    # amount repeated in two rows for the same ISIN and ex-date counts once (NSE files AGM/Dividend twice).
    amount = re.compile(r"dividend\W{0,4}(?:of\s*)?(?:rs|re|inr)\.?\s*([\d]+(?:\.\d+)?)", re.IGNORECASE)
    unparsed = 0
    seen_amounts: set = set()
    for key, ex, s in zip(acts.key, acts.ex, subj):
        pos = cal_idx.searchsorted(ex, side="left") - 1
        if pos < 0 or pos + 1 >= len(cal_idx) or cal_idx[pos + 1] != ex:
            continue
        j = c.columns.get_loc(key)
        low = s.lower()
        if "dividend" in low:
            vals = [float(x.rstrip(".")) for x in amount.findall(s)]
            row_key = (key, ex, tuple(sorted(vals)))
            if vals and row_key not in seen_amounts:
                seen_amounts.add(row_key)
                div_rs.iat[pos, j] += sum(vals)
            else:
                unparsed += 1
        if "bonus" in low or "split" in low or "splt" in low:
            bonus_split.iat[pos, j] = True

    # insider market purchases disclosed (usable from the first close at/after disclosure, for 5 sessions)
    ins = pd.read_json(REF / "insider/insider_events.jsonl", lines=True)
    ins["ts"] = pd.to_datetime(ins["disclosed_at"], errors="coerce")
    ins = ins[ins.ts.notna() & (ins.ts <= end) & (ins.direction == 1)
              & ins.acq_mode.astype(str).str.contains("market", case=False)]
    ins["key"] = ins.symbol.map(by_sym).map(ent_key)
    insider = _flag(c)
    for key, ts in zip(ins.key, ins.ts):
        if not isinstance(key, str) or key not in c.columns:
            continue
        known = ts if ts.time() < t_close else ts + pd.Timedelta(days=1)
        pos = cal_idx.searchsorted(known.normalize(), side="left")
        insider.iloc[pos:pos + 5, c.columns.get_loc(key)] = True

    # delivery % (MTO file arrives in the evening, so a model may use only d-1)
    drows = []
    for day in sorted(set(c.index.date)):
        p = draw(DROOT, day)
        if p.exists():
            for r in dparse(p.read_bytes(), ("EQ",)):
                drows.append((pd.Timestamp(day), r["symbol"], r["delivered"] / r["traded"] if r["traded"] else np.nan))
    dd = pd.DataFrame(drows, columns=["date", "symbol", "deliv"])
    sym_ent = bf.assign(date=pd.to_datetime(bf["date"]))[["date", "symbol", "entity"]].drop_duplicates(["date", "symbol"])
    dd = dd.merge(sym_ent, on=["date", "symbol"], how="inner")
    dd["key"] = dd.entity.map(ent_key)
    deliv = (dd.dropna(subset=["key"]).pivot_table(index="date", columns="key", values="deliv", aggfunc="last")
             .reindex(index=c.index, columns=c.columns))

    vx = load_bars(["NSE_INDEX|India VIX"], lake_root=DEFAULT_LAKE_ROOT, unit="days", interval=1, end=end_date)
    vix = None
    if vx:
        s = list(vx.values())[0]["close"]
        s.index = _norm(s.index)
        vix = s.groupby(level=0).last().reindex(c.index)

    return dict(o=o, h=h, l=l, c=c, v=v, elig=elig, gap=gap, rawpx=rawpx, res_tonight=res_tonight,
                res_today=res_today, div_rs=div_rs, bonus_split=bonus_split, insider=insider, deliv=deliv,
                vix=vix, impossible=sorted(impossible), sym_now=sym_now, div_unparsed=unparsed,
                isin_key={i: inv[e] for i, e in by_isin.items() if e in inv})


def load(refresh: bool = False, end_date: str = EXPLORE_END) -> dict:
    """Exploration panels by default. Only the frozen holdout run may pass a later end_date."""
    cache = CACHE_DIR / f"base_{end_date}.pkl"
    if cache.exists() and not refresh:
        return pickle.loads(cache.read_bytes())
    d = build(end_date)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(pickle.dumps(d))
    return d


if __name__ == "__main__":
    d = load(refresh=True)
    c, elig, gap = d["c"], d["elig"], d["gap"]
    g = gap.where(elig.shift(1, fill_value=False))
    print(f"{c.shape[1]} names after dropping {len(d['impossible'])}; sessions {len(c)} "
          f"({c.index[0].date()} -> {c.index[-1].date()}); eligible/night median {int(elig.sum(axis=1).median())}; "
          f"basket gap {g.mean(axis=1).mean():.2f} bps; raw prices {d['rawpx'].notna().any().sum()}; "
          f"ex-div nights {(d['div_rs'] > 0).sum().sum()} (unparsed {d['div_unparsed']})")
