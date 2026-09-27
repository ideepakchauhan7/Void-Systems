#!/usr/bin/env python3
"""Splits and bonuses inferred from raw bhavcopy prices alone (MFT-169, step 2).

The 2000-2015 bhavcopy has no ISIN before ~2011, its PREVCLOSE is the raw close
(checked on every 2015-2026 ex-date too: 417 of 417 raw, 0 adjusted, so there is
no free label), and NSE's corporate-actions API is thin before 2012. So the
adjustment for that era must come from the prices themselves. This module is that
rule, and the harness that measures it on 2015-2026, where the truth is known.

It adjusts nothing on its own authority. It is a method and its validation; no
study reads it, and nothing pre-2015 is used for a strategy here.

RUN 1 DESIGN (declared 2026-09-27, before any validation run; superseded by run 2 below)

Identity. The key is the SYMBOL. Renames are folded forward with NSE's
`symbolchange.csv` (a row under the old symbol dated on or before the change
date takes the new symbol; chains are followed). A key is cut into a new series
wherever it did not print for more than MAX_GAP_DAYS calendar days: without an
ISIN a reused ticker cannot be told from a suspension, and cutting is the side
that never splices two companies together.

Signal, per key and session t, against the key's previous own print:
  x  = (CLOSE_t / CLOSE_prev) / (1 + m_t)
  xo = (OPEN_t  / CLOSE_prev) / (1 + m_t)
where m_t is the cross-sectional MEDIAN close-to-close return of names that
printed on both t and the session before. A market-wide fall moves m_t and
leaves x near 1, so it cannot trigger.

  candidate     |log x| >= log(1/0.875)   (a 12.5% market-relative move)
  factor f      nearest in FACTORS in log distance
  price match   |log(x/f)| <= PRICE_TOL (0.05); UNIQUE if no other factor is
                also within PRICE_TOL
  open match    |log(xo/f)| <= OPEN_TOL (0.08): the stock opened at the
                adjusted level; a crash that trades through does not
  volume match  median share volume of the next VOL_POST own prints (from t)
                over the previous VOL_PRE prints moves by at least VOLUME_SHARE
                of the expected log jump 1/f, with >= MIN_VOL_OBS on each side

  ADJUST  price match (unique) AND open match AND volume match
  FLAG    not ADJUST, and either a big move (|log x| >= log(1/0.75), beyond an
          ordinary 20% band) or a price match with one of open/volume agreeing
  PASS    everything else: a genuine move, left alone

FACTORS: splits 1/2, 2/5, 1/5, 1/10; bonuses 1:1, 1:2, 2:1, 3:2, 1:3, 1:4,
1:5, 3:1, 4:1, 1:10, 2:3; consolidations x2, x5, x10. Fixed from standard
Indian practice before looking at the 2015-2026 factor distribution.

Known blind spot, by construction: a factor above 0.875 (1:10 bonus 0.909,
1:5 bonus 0.833 when the day's return lifts it past 0.875) is inside ordinary
volatility and passes through unadjusted. Rights and demergers have no clean
factor; they PASS or FLAG, which is exactly what pit_panel does with them too.

A FLAG is never adjusted and never silently passed. Its day return is NaN, and
`formation_signal` drops a name at a rebalance when any flag falls inside its
formation window -- the conservative direction.

CALIBRATION PROTOCOL (declared 2026-09-27, after run 1 failed and before any
parameter was changed)

Run 1 (the design above, run once over 2015-06 -> 2026-09-16) failed the bound
on coverage: flags voided ~16% of pit-valid names and gap cuts split 29% of
universe names. Its numbers stand as the record of the declared design.

From run 2 on:
  - detector and identity parameters are calibrated on 2015-06-01 -> 2020-12-31
    ONLY (diagnostics, hand checks and choices all read that half);
  - the PASS/FAIL verdict is read ONLY on 2021-01-01 -> 2026-09-16, with the
    parameters frozen before that half is scored;
  - the bound is unchanged: mean top-quintile membership difference <= 2% and
    mean formation-return rank correlation >= 0.99, both at a2mom rebalances;
  - level 1-3 numbers are reported for both halves; only the second decides.
The held-out half's formation windows reach back into 2020 for prices, which
is fine: prices are not parameters. Its events and rebalances are all 2021+.

RUN 2 RULE (calibrated on 2015-06 -> 2020-12, frozen before the held-out half
was scored; this is what `detect` now does)

What the calibration half showed about run 1:
  - 119 of 258 true events were FLAGGED. The volume test failed 80+ of them:
    volume x f had a median of 0.57 on flagged true events, because volume
    runs up into the record date and inflates the pre-window. A further ~22
    matched on the open but the close had moved > 5% on the day.
  - 231 of 372 adjustments were near no known action. 20 checked by hand
    were all genuine moves: 12 penny stocks moving one tick (Rs 0.05 on a
    Rs 0.10-0.35 price), 6 real -13% to -20% days matched to 0.833/0.8/0.75
    (KITEX, CENTRALBK, ALEMBICLTD, DHANI, TFCILTD...), and SADBHAV
    2020-05-26, a real -40% crash that gapped to 0.6 on 8.8x volume.
  - Deep-factor misses that were not in the API truth list were mostly
    real events the list lacks: ETF unit splits (NIFTYBEES, BANKBEES,
    GOLDBEES 2019-12-19; ICICIGOLD, NIFTY1) and demergers.
  - A shallow factor (0.75-0.909) was a real action for 19 of ~430
    open-matched candidates (4%); no bhavcopy field separates the rest.
  - Gaps: 3 of ~13,500 gaps > 1 session were ISIN reassignments, and all 3
    resumed > 25% away from the market; 1,347 run-1 splits were gap cuts on
    the same company (BE/T2T spells and suspensions).

So:
  - identity is never cut on a gap. At resumption the market move is taken
    over the whole gap, and the ordinary rule applies: an unexplained move
    beyond 25% is FLAGGED, which is how a reassignment shows up;
  - the factor is the one nearest the OPEN ratio xo (the open is the market's
    first print at the new basis; median open error on true events 0.02);
  - ADJUST when f <= 2/3 or f > 1 (DEEP), |log(xo/f)| <= 0.08, |log(x/f)| <=
    0.15, the pre-event close is >= Rs 5, and there is no contrary signal;
  - contrary signal: volume ratio x f < 0.25 (share volume collapsed, the
    demerger signature) or > 3 (a crash's volume); unknown volume is no veto;
  - FLAG when not adjusted and either the move is beyond 25% or a deep factor
    matched on the open; PASS otherwise. Shallow factors are never adjusted.
On the calibration half: 197 of 217 deep true events adjusted, against 15
adjustments near no known action (most of them ETF splits and demergers).

RUN 2 RESULT (held-out 2021-01 -> 2026-09-16, 69 rebalances): rank correlation
0.9961 (passes >= 0.99); top-quintile difference 2.75% of the quintile (FAILS
<= 2%; it is 0.55% of the universe). 156 of the 201 lost quintile slots are
names voided by a flag, 45 are rank errors from unadjusted shallow bonuses.

RUN 3 PROTOCOL (declared 2026-09-27, before any run-3 code change; the Head of
Trading chose "fix and re-validate" after run 2)

  - Calibration may read ALL of 2015-06-01 -> 2026-09-16: both run-2 halves
    have been seen, so neither can judge again.
  - The verdict is read ONLY on a FRESH reference, 2012-01-01 -> 2015-05-31:
    ISIN-era bhavcopy from `bhavcopy_pre2015`, adjusted exactly as pit_panel
    adjusts 2015-26 (pit_panel.build/main, pointed at scratch roots) with NSE
    corporate actions for 2011-01 -> 2015-05 fetched into a scratch root.
  - Only a2mom rebalances whose whole 12-1 formation window (273 sessions)
    lies inside the reference count: month-ends 2013-02-28 -> 2015-05-29,
    28 rebalances (from the archive's own session calendar).
  - The bound is unchanged and read strictly: mean top-quintile difference
    <= 2% OF THE PIT TOP QUINTILE (names in the reference's top quintile not
    in ours, over the quintile's size), and mean formation-return rank
    correlation >= 0.99.
  - Parameters are frozen before the fresh reference is scored, and it is
    scored once. 2015-26 numbers are reported for context only.
  - Scratch lives under runtime/mft169_scratch/; no lake root is written.
  - Added after the reference was built and BEFORE it was scored: its NSE
    feed for 2011-15 holds 197 adjustable actions, and pit_panel's parser
    cannot read 14 share-count subjects ("Face Value Split Rs 10 To Rs 2",
    "Bonus Issue 1 : 1", ...). Real equity ones inside the reference window:
    SYMPHONY 2012-02-15, 20MICRONS 2013-01-28, M&MFIN 2013-02-15, ASIANPAINT
    2013-07-30, GRUH 2014-06-09, SBIN 2014-11-20, CORPBANK 2015-01-22,
    GRANULES 2015-03-23. The reference therefore shows raw -50% to -90% days
    there, which counts against the detector wherever it is right. The
    VERDICT is still read on the reference exactly as pit_panel builds it; a
    SECONDARY reading that drops those entities from both sides is reported
    beside it and decides nothing.

RUN 3 RULE (calibrated on 2015-06 -> 2026-09-16, frozen before the reference
was scored)

(a) Flag voiding. `formation_signal` returns the printed 12-1 return and the
    range it could take if any subset of the flagged days in its window were
    a share-count change. A flag whose open sits on a standard factor
    (`open_ok`) is "action-like" and gets an unbounded range in its sign
    (ACTION_LIKE_MOVE); any other flag keeps its own size. `void_straddlers`
    drops a name at a rebalance only when that range crosses the top-quintile
    boundary; otherwise the printed value stands, which is what pit_panel
    itself shows for a real move. Evidence on 2015-26 (rebalances from
    2016-01, same detections):
        window voiding (run 2)            rank 0.9921  quintile diff 2.67%
        straddle, deep flags unbounded    rank 0.9896  quintile diff 1.60%
        straddle, open-matched unbounded  rank 0.9914  quintile diff 1.81%  <- chosen
        also flagging every shallow open match: quintile diff 7.16% (rejected)
    The remaining rank errors are led by names where pit_panel itself is
    short an action (BAJFINANCE 2016, JSWSTEEL/LTFOODS 2017 splits, the
    NIFTYBEES/BANKBEES/MON100 ETF splits) or keeps a demerger drop (STAR,
    ABIRLANUVO), and by unflagged shallow bonuses (CONCOR).
(b) Shallow bonuses (0.75-0.909) stay UNADJUSTED. Positive confirmation was
    searched on 2015-26 over open/close distance to the factor, volume x f
    band, day range (true events: median 0.041 vs 0.135) and market move,
    with locked-circuit days (range 0) removed: the best in-sample precision
    against the API list was 0.39 over all names (11 of 28) and 0.67 inside
    the a2mom universe (10 of 15), with 36 true shallow events in the
    universe. The false positives are real -13% to -20% days (HAL OFS
    2020-08-27, ADANIENSOL 2024-11-21, HONASA 2024-11-18), special dividends
    (HINDZINC 2016-04-06, ASTERDM 2024-04-23) and demergers (EDELWEISS
    2023-06-16). A false shallow adjustment lifts a real loser's formation
    return by 15-25%, the dangerous direction for a long-only winners book,
    so no rule was adopted.

RUN 3 RESULT (fresh reference 2012-01 -> 2015-05, 28 rebalances, scored once):
FAIL. Rank correlation 0.9875 (< 0.99), top-quintile difference 2.41% of the
reference quintile (> 2%). Secondary reading without the 8 unparsed-action
names: 0.9966 and 2.10% -- still over the quintile bound. 2015-26 context
(in-sample): 0.9914 and 1.81%.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.append(str(Path(__file__).resolve().parents[2]))

from data.research.bhavcopy_backfill import DEFAULT_ROOT, fetch, parse, raw_path, stored_days  # noqa: E402
from data.research.momentum_signal import (  # noqa: E402
    SESSIONS_PER_MONTH, TAIL_FRACTION, formation_returns, longonly_weights)

FACTORS = np.array([0.1, 0.2, 0.25, 1 / 3, 0.4, 0.5, 0.6, 2 / 3, 0.75, 0.8, 5 / 6, 10 / 11,
                    2.0, 5.0, 10.0])
CANDIDATE_LOG = math.log(1 / 0.875)
BIG_LOG = math.log(1 / 0.75)
# Run-2 parameters, calibrated on 2015-06-01 -> 2020-12-31 only (see protocol).
OPEN_TOL = 0.08          # |log(xo / f)|: the open sits at the adjusted level
CLOSE_TOL = 0.15         # |log(x / f)|: the close is an ordinary day away from it
DEEP_MAX = 2 / 3         # only factors <= 2/3 (or consolidations) are adjusted
MIN_PRICE = 5.0          # pre-event close; below it a 0.05 tick is >= 1% of price
VF_MIN, VF_MAX = 0.25, 3.0   # volume ratio x f outside this band vetoes an adjustment
VOL_PRE, VOL_POST, MIN_VOL_OBS = 20, 10, 5
ACTION_LIKE_MOVE = 20.0  # log units: "could be any size" for an action-like flag
MAX_GAP_DAYS = None      # run 1 cut at 30 days; run 2 never cuts on a gap alone
# Run 3: the verdict reference and its declared formation-window floor.
REFERENCE_PERIOD = ("2012-01-01", "2015-05-31")
# Equity share-count actions inside the reference that pit_panel's parser cannot
# read (declared before scoring; secondary reading only).
REFERENCE_UNPARSED = ("SYMPHONY", "20MICRONS", "M&MFIN", "ASIANPAINT", "GRUH", "SBIN",
                      "CORPBANK", "GRANULES")
SYMBOL_CHANGE_URL = "https://nsearchives.nseindia.com/content/equities/symbolchange.csv"


# ---------------------------------------------------------------- reading

def _no_isin_rows(payload: bytes, day: date, series: tuple[str, ...]) -> list[dict[str, Any]]:
    """Legacy rows before ISIN existed. `bhavcopy_backfill.parse` drops every row
    without an ISIN, which is every row before ~2011."""
    archive = zipfile.ZipFile(io.BytesIO(payload))
    text = archive.read(archive.namelist()[0]).decode("utf-8", "replace")
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        if (row.get("SERIES") or "").strip() not in series:
            continue
        vals = []
        for col in ("OPEN", "HIGH", "LOW", "CLOSE", "PREVCLOSE", "TOTTRDQTY", "TOTTRDVAL"):
            try:
                vals.append(float(str(row.get(col)).strip()))
            except (TypeError, ValueError):
                vals.append(float("nan"))
        out.append({"date": day, "isin": (row.get("ISIN") or "").strip(),
                    "symbol": (row.get("SYMBOL") or "").strip(),
                    "open": vals[0], "high": vals[1], "low": vals[2], "close": vals[3],
                    "prev_close": vals[4], "volume": vals[5], "turnover": vals[6]})
    return out


def load_raw(root: Path = DEFAULT_ROOT, *, series: tuple[str, ...] = ("EQ",)) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for day in stored_days(root):
        payload = raw_path(root, day).read_bytes()
        rows.extend(parse(payload, day, series) or _no_isin_rows(payload, day, series))
    frame = pd.DataFrame(rows)
    frame["date"] = pd.to_datetime(frame["date"])
    return frame


def load_symbol_changes(path: Path | None = None) -> pd.DataFrame:
    """(old, new, date) from NSE's headerless symbolchange.csv. Company names can
    hold commas, so the last three fields are taken from the right."""
    text = (path.read_bytes() if path else fetch(SYMBOL_CHANGE_URL) or b"").decode("utf-8", "replace")
    out = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.rsplit(",", 3)]
        if len(parts) < 4:
            continue
        try:
            when = datetime.strptime(parts[3], "%d-%b-%Y")
        except ValueError:
            continue
        out.append((parts[1].upper(), parts[2].upper(), pd.Timestamp(when)))
    return pd.DataFrame(out, columns=["old", "new", "date"])


# ---------------------------------------------------------------- identity

def assign_keys(frame: pd.DataFrame, changes: pd.DataFrame,
                max_gap_days: int | None = MAX_GAP_DAYS) -> pd.DataFrame:
    """Symbol-only identity: fold renames forward. With `max_gap_days` set, also
    cut at long gaps (run 1); None (run 2) never cuts on a gap alone -- a
    reassignment shows up instead as an unexplained jump at resumption, which
    `detect` flags."""
    by_old: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for old, rows in changes.sort_values("date").groupby("old"):
        by_old[old] = (rows["date"].to_numpy(), rows["new"].to_numpy())
    canon = frame["symbol"].to_numpy(dtype=object).copy()
    dates = frame["date"].to_numpy()
    for _ in range(10):                     # chains: A -> B -> C
        moved = False
        for sym, pos in pd.Series(canon).groupby(canon).indices.items():
            if sym not in by_old:
                continue
            when, new = by_old[sym]
            i = np.searchsorted(when, dates[pos], side="left")   # first change on/after the row
            hit = i < len(when)
            if hit.any():
                canon[pos[hit]] = new[i[hit]]
                moved = True
        if not moved:
            break
    out = frame.assign(canon=canon, _alias=frame["symbol"].to_numpy() != canon)
    out = (out.sort_values(["canon", "date", "_alias"])
              .drop_duplicates(["canon", "date"]).drop(columns="_alias"))
    if max_gap_days is None:
        out["key"] = out["canon"]
    else:
        gap = out.groupby("canon")["date"].diff().dt.days
        start = out["date"].where(gap.isna() | (gap > max_gap_days)).ffill()
        out["key"] = out["canon"] + "@" + start.dt.strftime("%Y%m%d")
    return out.reset_index(drop=True)


# ---------------------------------------------------------------- detector

def _volume_ratio(vol: np.ndarray, i: int, lo: int, hi: int) -> float:
    pre = vol[max(lo, i - VOL_PRE):i]
    post = vol[i:min(hi, i + VOL_POST)]
    if len(pre) < MIN_VOL_OBS or len(post) < MIN_VOL_OBS or np.median(pre) <= 0:
        return float("nan")
    return float(np.median(post) / np.median(pre))


def detect(frame: pd.DataFrame, key: str = "key") -> pd.DataFrame:
    """Adds x, xo, factor, outcome ('adjust' | 'flag' | '') per row (run-2 rule)."""
    f = frame.sort_values([key, "date"]).reset_index(drop=True)
    sessions = pd.DatetimeIndex(np.sort(f["date"].unique()))
    f["s"] = sessions.get_indexer(f["date"])
    first = f[key].ne(f[key].shift()).to_numpy()
    prev = f["close"].shift().where(~first)
    prev = prev.where(prev > 0)
    raw = f["close"] / prev
    prev_s = f["s"].shift().where(~first)
    consecutive = (f["s"] - prev_s).eq(1)
    # Market move over the same span as the name's own return: one session
    # normally, the whole gap when the name resumes after not printing.
    daily = raw.where(consecutive).groupby(f["s"]).median().reindex(range(len(sessions))).fillna(1.0)
    level = np.concatenate([[0.0], np.log(daily.to_numpy())[1:].cumsum()])
    span = level[f["s"].to_numpy()] - level[prev_s.fillna(0).astype(int).to_numpy()]
    mt = np.exp(span)
    x = (raw / mt).to_numpy()
    xo = (f["open"] / prev / mt).to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        lx, lxo = np.log(x), np.log(xo)
    f["x"], f["xo"] = x, xo
    f["factor"] = np.nan
    f["outcome"] = ""

    idx = np.flatnonzero(np.abs(np.nan_to_num(lx)) >= CANDIDATE_LOG)
    if idx.size:
        dist_open = np.abs(np.nan_to_num(lxo[idx], nan=99.0)[:, None] - np.log(FACTORS)[None, :])
        best = FACTORS[np.argmin(dist_open, axis=1)]
        opened = dist_open.min(axis=1) <= OPEN_TOL
        closed = np.abs(lx[idx] - np.log(best)) <= CLOSE_TOL
        deep = (best <= DEEP_MAX + 1e-9) | (best > 1.0)
        priced = prev.to_numpy()[idx] >= MIN_PRICE

        starts = np.flatnonzero(first)
        seg = np.cumsum(first) - 1
        ends = np.append(starts[1:], len(f))
        vol = f["volume"].to_numpy(dtype=float)
        vf = np.full(idx.size, np.nan)
        for n in np.flatnonzero(opened):
            i = idx[n]
            vf[n] = _volume_ratio(vol, i, starts[seg[i]], ends[seg[i]]) * best[n]
        contrary = (vf < VF_MIN) | (vf > VF_MAX)          # NaN compares False: no evidence, no veto

        adjust = deep & opened & closed & priced & ~contrary
        flag = ~adjust & ((np.abs(lx[idx]) >= BIG_LOG) | (deep & opened))
        with np.errstate(divide="ignore", invalid="ignore"):
            rng = (np.log(f["high"].to_numpy()[idx] / f["low"].to_numpy()[idx])
                   if {"high", "low"} <= set(f.columns) else np.full(idx.size, np.nan))
        for col, val in (("best", best), ("open_ok", opened), ("close_ok", closed),
                         ("deep", deep), ("vf", vf), ("d_open", dist_open.min(axis=1)),
                         ("d_close", np.abs(lx[idx] - np.log(best))), ("mkt", span[idx]),
                         ("rng", rng), ("prev", prev.to_numpy()[idx])):
            f.loc[idx, col] = val
        f.loc[idx[adjust], "factor"] = best[adjust]
        f.loc[idx[adjust], "outcome"] = "adjust"
        f.loc[idx[flag], "outcome"] = "flag"
    f["ret"] = np.where(f["outcome"] == "flag", np.nan,
                        raw.to_numpy() / f["factor"].fillna(1.0).to_numpy() - 1.0)
    return f


def adjusted_closes(f: pd.DataFrame, key: str = "key") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Back-adjusted closes (every price strictly before an ADJUST ex-date is
    scaled by its factor) and a FLAG panel holding each flagged day's
    market-relative log move (0 elsewhere), both dates x keys."""
    logg = np.log(f["factor"].fillna(1.0).to_numpy())
    grouped = pd.Series(logg).groupby(f[key].to_numpy())
    after = grouped.transform("sum").to_numpy() - grouped.cumsum().to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        move = np.nan_to_num(np.log(f["x"].to_numpy()))
    if "open_ok" in f:
        # A flag whose open sits on a standard factor looks like a share-count
        # change (vetoed, or a shallow/borderline factor): it could be worth
        # any adjustment, so it gets an unbounded move in its sign. A flag with
        # no factor on the open is a real-looking move and keeps its size.
        action_like = f["open_ok"] == True  # noqa: E712
        move = np.where(action_like, np.sign(move) * ACTION_LIKE_MOVE, move)
    move = np.where(f["outcome"] == "flag", move, 0.0)
    adj = f.assign(adj=f["close"].to_numpy() * np.exp(after), flagged=move)
    closes = adj.pivot(index="date", columns=key, values="adj")
    flags = adj.pivot(index="date", columns=key, values="flagged")
    return closes, flags


def formation_signal(closes: pd.DataFrame, flags: pd.DataFrame, formation_months: int = 12,
                     skip_months: int = 1) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """12-1 formation return as printed, plus the range it could take if any
    subset of the flagged days inside the window were a share-count change
    rather than a real move: (signal, low, high). No flag in the window means
    low == signal == high."""
    signal = formation_returns(closes, formation_months, skip_months)
    moves = flags.reindex_like(closes).fillna(0.0)
    window, skip = formation_months * SESSIONS_PER_MONTH, skip_months * SESSIONS_PER_MONTH
    up = moves.clip(lower=0.0).rolling(window, min_periods=1).sum().shift(skip)
    down = moves.clip(upper=0.0).rolling(window, min_periods=1).sum().shift(skip)
    base = np.log1p(signal)
    return signal, np.expm1(base - up), np.expm1(base - down)


def void_straddlers(signal: pd.Series, low: pd.Series, high: pd.Series,
                    tail_fraction: float = TAIL_FRACTION) -> pd.Series:
    """Drop a name at a rebalance only when its flagged days could carry it
    across the top-quintile boundary; otherwise keep the printed value, which
    is what pit_panel shows for a real move."""
    values = signal.dropna()
    if values.empty:
        return signal
    take = max(1, int(round(values.size * tail_fraction)))
    boundary = values.sort_values().iloc[-take]
    return signal.mask((low < boundary) & (high >= boundary) & (high > low))


# ---------------------------------------------------------------- validation

def _key_at(index: dict[str, np.ndarray], rows: pd.DataFrame, lookup: str, s_ex: int,
            reach: int = 5) -> str | None:
    pos = index.get(lookup)
    if pos is None:
        return None
    near = pos[np.abs(rows["s"].to_numpy()[pos] - s_ex) <= reach]
    if near.size == 0:
        return None
    return str(rows["key"].iat[near[np.argmin(np.abs(rows["s"].to_numpy()[near] - s_ex))]])


def _keyed_actions(actions, det: pd.DataFrame, sessions: pd.DatetimeIndex) -> pd.DataFrame:
    by_isin = det.groupby("isin").indices
    by_symbol = det.groupby("symbol").indices
    out = []
    for a in actions:
        s_ex = int(sessions.searchsorted(pd.Timestamp(a.ex_date)))
        if s_ex >= len(sessions):
            continue
        k = _key_at(by_isin, det, a.isin, s_ex) or _key_at(by_symbol, det, a.symbol, s_ex)
        out.append({"key": k, "s": s_ex, "ex_date": pd.Timestamp(a.ex_date), "isin": a.isin,
                    "kind": a.kind, "factor": a.factor if a.adjustable else None})
    return pd.DataFrame(out)


def _near(events: pd.DataFrame, key: str, s: int, reach: int = 1) -> pd.DataFrame:
    return events[(events["key"] == key) & ((events["s"] - s).abs() <= reach)]


def level1(det: pd.DataFrame, actions, sessions) -> tuple[dict[str, Any], pd.DataFrame]:
    keyed = _keyed_actions(actions, det, sessions)
    events = det.loc[det["outcome"] != "", ["key", "s", "date", "symbol", "x", "factor", "outcome"]]
    by_key = {k: g for k, g in events.groupby("key")}
    truth = keyed[keyed["factor"].notna()]
    unmatched = int(truth["key"].isna().sum())
    truth = (truth.dropna(subset=["key"]).drop_duplicates(["key", "s", "factor"])
             .groupby(["key", "s"]).agg(factor=("factor", "prod"), kind=("kind", lambda k: "+".join(sorted(set(k)))))
             .reset_index())
    xs = det.set_index(["key", "s"])["x"]
    rows = []
    for t in truth.itertuples(index=False):
        hits = _near(by_key.get(t.key, events.iloc[:0]), t.key, t.s)
        adj = hits[hits["outcome"] == "adjust"]
        x = float(xs.get((t.key, t.s), np.nan))
        if len(adj):
            status = "adjusted"
        elif len(hits):
            status = "flagged"
        elif np.isfinite(x) and abs(math.log(x)) >= CANDIDATE_LOG:
            status = "pass_candidate"
        else:
            status = "pass_below_threshold"
        err = float(abs(np.log(adj["factor"].iloc[0] / t.factor))) if len(adj) else None
        rows.append({"key": t.key, "s": t.s, "kind": t.kind, "true_factor": t.factor,
                     "status": status, "x": x, "log_factor_error": err})
    table = pd.DataFrame(rows)

    all_near = keyed.dropna(subset=["key"])
    by_akey = {k: g for k, g in all_near.groupby("key")}

    def attribute(ev: pd.DataFrame) -> dict[str, int]:
        counts: dict[str, int] = {}
        for e in ev.itertuples(index=False):
            near = _near(by_akey.get(e.key, all_near.iloc[:0]), e.key, e.s)
            kinds = set(near["kind"])
            kind = next((k for k in ("split", "bonus", "rights", "demerger") if k in kinds),
                        "dividend/other" if kinds else "none_known")
            counts[kind] = counts.get(kind, 0) + 1
        return counts

    truth_keys = {(r.key, r.s) for r in table.itertuples(index=False)}
    def is_true(e) -> bool:
        return any((e.key, e.s + d) in truth_keys for d in (-1, 0, 1))
    adjusted = events[events["outcome"] == "adjust"]
    tp_mask = np.array([is_true(e) for e in adjusted.itertuples(index=False)], dtype=bool)
    flags = events[events["outcome"] == "flag"]
    flag_true = np.array([is_true(e) for e in flags.itertuples(index=False)], dtype=bool)
    errors = table["log_factor_error"].dropna()
    report = {
        "true_adjustable_actions": int(len([a for a in actions if a.adjustable])),
        "true_events_found_in_eq_data": int(len(table)),
        "true_actions_not_in_eq_data": unmatched,
        "detected_adjust": int(len(adjusted)),
        "precision": float(tp_mask.mean()) if len(adjusted) else None,
        "recall_adjusted": float((table["status"] == "adjusted").mean()),
        "recall_adjusted_or_flagged": float(table["status"].isin(["adjusted", "flagged"]).mean()),
        "status_of_true_events": table["status"].value_counts().to_dict(),
        "misses_by_kind_and_status": {f"{k}|{s}": int(n) for (k, s), n in table[table["status"] != "adjusted"]
                                      .groupby(["kind", "status"]).size().items()},
        "misses_true_factor_counts": table[table["status"] != "adjusted"]["true_factor"]
            .round(3).value_counts().to_dict(),
        "factor_error": {"n": int(len(errors)), "exact_within_0.5pct": float((errors < 0.005).mean()) if len(errors) else None,
                         "max_log_error": float(errors.max()) if len(errors) else None},
        "false_positive_adjust_by_kind": attribute(adjusted[~tp_mask]),
        "flags_total": int(len(flags)),
        "flags_at_true_adjustable": int(flag_true.sum()),
        "flags_elsewhere_by_kind": attribute(flags[~flag_true]),
    }
    return report, keyed


def _pit_returns(closes: pd.DataFrame) -> pd.DataFrame:
    return closes / closes.ffill().shift() - 1.0


def level2(det: pd.DataFrame, pit_closes: pd.DataFrame, member: pd.DataFrame) -> dict[str, Any]:
    ret = _pit_returns(pit_closes)
    rows = det.dropna(subset=["pit"])
    di = ret.index.get_indexer(rows["date"])
    ci = ret.columns.get_indexer(rows["pit"])
    ok = (di >= 0) & (ci >= 0)
    rows, di, ci = rows[ok], di[ok], ci[ok]
    theirs = ret.to_numpy()[di, ci]
    inside = member.to_numpy()[di, ci]
    mine = rows["ret"].to_numpy()
    both = np.isfinite(theirs) & np.isfinite(mine)
    diff = np.abs(mine - theirs)
    worst = rows.assign(pit_ret=theirs, diff=diff)[both].nlargest(10, "diff")
    return {
        "name_days_pit_defined": int(np.isfinite(theirs).sum()),
        "name_days_compared": int(both.sum()),
        "share_diff_gt_1pct": float((diff[both] > 0.01).mean()),
        "share_diff_gt_1pct_in_universe": float((diff[both & inside] > 0.01).mean()),
        "share_pit_defined_but_ours_missing": float((np.isfinite(theirs) & ~np.isfinite(mine)).sum()
                                                    / max(np.isfinite(theirs).sum(), 1)),
        "worst": [{"key": r.key, "date": str(r.date.date()), "ours": round(float(r.ret), 4),
                   "pit": round(float(r.pit_ret), 4), "outcome": r.outcome}
                  for r in worst.itertuples(index=False)],
    }


def level3(det: pd.DataFrame, pit_closes: pd.DataFrame, member: pd.DataFrame,
           rebalances: pd.DatetimeIndex, *, void: str = "straddle",
           exclude: frozenset[str] = frozenset()) -> dict[str, Any]:
    """`void`: "straddle" (run 3) drops a flagged name only when it could cross
    the quintile boundary; "window" (run 2) drops it whenever a flag sits in
    its formation window. `exclude` drops reference columns from both sides."""
    closes, flags = adjusted_closes(det)
    closes = closes.reindex(pit_closes.index)
    ours, low, high = formation_signal(closes, flags.reindex(pit_closes.index))
    theirs = formation_returns(pit_closes, 12, 1)
    at = det.dropna(subset=["pit"]).groupby("date")
    rows = []
    for d in rebalances:
        eligible = member.loc[d] & pit_closes.loc[d].notna() & ~pit_closes.columns.isin(list(exclude))
        cols = eligible.index[eligible.to_numpy()]
        today = at.get_group(d) if d in at.groups else det.iloc[:0]
        link = today.drop_duplicates("pit").set_index("pit")["key"].reindex(cols)
        have = link.notna().to_numpy() & link.isin(ours.columns).to_numpy()
        mine, lo, hi = (pd.Series(np.nan, index=cols) for _ in range(3))
        for series, panel in ((mine, ours), (lo, low), (hi, high)):
            series[have] = panel.loc[d, link[have].to_numpy()].to_numpy()
        if void == "straddle":
            mine = void_straddlers(mine, lo, hi)
        else:
            mine = mine.mask(hi > lo)
        pit = theirs.loc[d, cols]
        both = mine.notna() & pit.notna()
        rho = mine[both].rank().corr(pit[both].rank()) if both.sum() > 2 else np.nan
        q_pit = longonly_weights(pit, "quintile", min_names=30) > 0
        q_mine = longonly_weights(mine, "quintile", min_names=30) > 0
        n_q = int(q_pit.sum())
        overlap = int((q_pit & q_mine).sum())
        rows.append({"date": d, "eligible": int(len(cols)), "pit_valid": int(pit.notna().sum()),
                     "ours_valid_of_pit_valid": float(both.sum() / max(pit.notna().sum(), 1)),
                     "rank_corr": rho, "quintile_size": n_q,
                     "quintile_diff_share": 1 - overlap / n_q if n_q else np.nan,
                     "quintile_diff_of_universe": (n_q - overlap) / max(pit.notna().sum(), 1)})
    t = pd.DataFrame(rows)
    worst = t.nsmallest(3, "rank_corr")
    return {
        "rebalances": int(len(t)),
        "rank_corr_mean": float(t["rank_corr"].mean()), "rank_corr_min": float(t["rank_corr"].min()),
        "quintile_diff_share_mean": float(t["quintile_diff_share"].mean()),
        "quintile_diff_share_max": float(t["quintile_diff_share"].max()),
        "quintile_diff_of_universe_mean": float(t["quintile_diff_of_universe"].mean()),
        "ours_valid_of_pit_valid_mean": float(t["ours_valid_of_pit_valid"].mean()),
        "worst_months": [{"date": str(r.date.date()), "rank_corr": round(float(r.rank_corr), 4),
                          "quintile_diff_share": round(float(r.quintile_diff_share), 4)}
                         for r in worst.itertuples(index=False)],
    }


def level4(keyed: pd.DataFrame, det: pd.DataFrame, member: pd.DataFrame) -> dict[str, Any]:
    """Rights and demergers: how often, how big, and what the detector did."""
    out: dict[str, Any] = {}
    lookup = det.set_index(["key", "s"])[["x", "outcome", "pit", "date"]]
    for kind in ("rights", "demerger"):
        rows = keyed[(keyed["kind"] == kind) & keyed["key"].notna()].drop_duplicates(["key", "s"])
        got = lookup.reindex(list(zip(rows["key"], rows["s"])))
        x = got["x"].to_numpy(dtype=float)
        inside = [bool(member.at[d, p]) if isinstance(p, str) and d in member.index and p in member.columns
                  else False for d, p in zip(got["date"], got["pit"])]
        finite = x[np.isfinite(x)]
        out[kind] = {
            "count": int(len(rows)), "per_year": rows["ex_date"].dt.year.value_counts().sort_index().to_dict(),
            "in_a2mom_universe_on_ex_date": int(sum(inside)),
            "ex_date_rel_ratio_quantiles": {q: round(float(np.quantile(finite, q)), 4)
                                            for q in (0.1, 0.25, 0.5, 0.75, 0.9)} if finite.size else {},
            "share_move_beyond_candidate": float((np.abs(np.log(finite)) >= CANDIDATE_LOG).mean()) if finite.size else None,
            "detector_outcome": got["outcome"].fillna("no_print").replace("", "pass").value_counts().to_dict(),
        }
    return out


def identity_risk(keyed: pd.DataFrame, member: pd.DataFrame) -> dict[str, Any]:
    pairs = keyed[["key", "canon", "pit"]].dropna().drop_duplicates(["key", "pit"])
    per_pit = pairs.groupby("pit")
    split = per_pit["key"].nunique()
    split = split[split > 1]
    rename_break = per_pit["canon"].nunique().reindex(split.index) > 1
    merged = pairs.groupby("key")["pit"].nunique()
    merged = merged[merged > 1]
    merged_pits = set(pairs[pairs["key"].isin(merged.index)]["pit"])
    ever = set(member.columns[member.any(axis=0).to_numpy()])
    return {
        "pit_entities": int(pairs["pit"].nunique()), "symbol_keys": int(pairs["key"].nunique()),
        "pit_entities_split_across_keys": int(len(split)),
        "split_by_unlinked_rename": int(rename_break.sum()),
        "split_by_gap_cut": int((~rename_break).sum()),
        "keys_merging_two_pit_entities": int(len(merged)),
        "a2mom_universe_names_ever": int(len(ever)),
        "universe_names_split": int(len(set(split.index) & ever)),
        "universe_names_split_by_unlinked_rename": int(len(set(rename_break[rename_break].index) & ever)),
        "universe_names_in_a_merged_key": int(len(merged_pits & ever)),
        "share_universe_names_affected": float(len((set(split.index) | merged_pits) & ever) / max(len(ever), 1)),
        "merged_examples": merged.index[:10].tolist(),
    }


def validate(frame: pd.DataFrame, changes: pd.DataFrame, *, pit_root: Path, actions_root: Path,
             end: str, period: tuple[str, str], window_floor: str,
             exclude_symbols: tuple[str, ...] = ()) -> dict[str, Any]:
    """Levels 1-4 and identity risk against the pit_panel-style reference at
    `pit_root`, on `period`. Rebalances count only when their whole 12-1
    formation window starts on or after `window_floor`. `exclude_symbols`
    gives the secondary level-3 reading with those names dropped from both
    sides (the reference's known defects); it never sets the verdict."""
    from data.research.corporate_actions import load_actions
    from data.research.liquid_universe import UniverseParams, rebalance_dates, select_universe
    from data.research.momentum_study import _pit_entity_maps, load_closes_pit, pit_notional_panel

    lo, hi = pd.Timestamp(period[0]), min(pd.Timestamp(period[1]), pd.Timestamp(end))
    frame = frame[frame["date"] <= hi]
    pit_closes, _ = load_closes_pit(pit_root, end=end)
    _, alias = _pit_entity_maps(pit_root)
    frame = frame.assign(pit=("NSE_EQ_" + frame["isin"]).map(alias))
    member = (select_universe(pit_notional_panel(pit_root, end=end), UniverseParams(target_size=500))
              .reindex(index=pit_closes.index, columns=pit_closes.columns).fillna(False))
    span = (SESSIONS_PER_MONTH * 13)
    index = pit_closes.index
    rebalances = pd.DatetimeIndex([
        d for d in rebalance_dates(index)
        if lo <= d <= hi and member.loc[d].any() and index.get_loc(d) >= span
        and index[index.get_loc(d) - span] >= pd.Timestamp(window_floor)])
    actions = [a for a in load_actions(actions_root) if lo <= pd.Timestamp(a.ex_date) <= hi]

    full = detect(assign_keys(frame, changes))
    sessions = pd.DatetimeIndex(np.sort(full["date"].unique()))
    by_pit = frame.dropna(subset=["pit"]).drop_duplicates(["pit", "date"]).assign(key=lambda d: d["pit"])
    variants = {"symbol_identity": full,
                "isin_identity_detector_only": detect(by_pit.assign(canon=by_pit["pit"])),
                "symbol_identity_no_adjustment": full.assign(factor=np.nan, outcome="")}
    raw = variants["symbol_identity_no_adjustment"]
    raw["ret"] = (raw["close"] / raw["close"].shift()).where(raw["key"].eq(raw["key"].shift())) - 1.0
    inside = lambda d: d[(d["date"] >= lo) & (d["date"] <= hi)]  # noqa: E731

    l1, keyed_actions = level1(inside(full), actions, sessions)
    pit_ret = _pit_returns(pit_closes)
    adj = inside(full)
    adj = adj[(adj["outcome"] == "adjust") & adj["pit"].notna()]
    di, ci = pit_ret.index.get_indexer(adj["date"]), pit_ret.columns.get_indexer(adj["pit"])
    ok = (di >= 0) & (ci >= 0)
    real = np.abs(pit_ret.to_numpy()[di[ok], ci[ok]]) > 0.40
    l1["adjusts_where_reference_shows_move_beyond_40pct"] = int(np.nansum(real))
    l1["adjusts_beyond_40pct_in_a2mom_universe"] = int(np.nansum(real & member.to_numpy()[di[ok], ci[ok]]))

    level3_runs = {n: level3(v, pit_closes, member, rebalances) for n, v in variants.items()}
    level3_runs["symbol_identity_run2_window_voiding"] = level3(full, pit_closes, member, rebalances,
                                                                void="window")
    excluded = frozenset(frame.loc[frame["symbol"].isin(exclude_symbols), "pit"].dropna())
    primary = level3_runs["symbol_identity"]
    report: dict[str, Any] = {
        "design": {"run": 3, "factors": [round(float(f), 4) for f in FACTORS],
                   "candidate_rel_move": 0.125, "big_rel_move": 0.25, "open_tol_log": OPEN_TOL,
                   "close_tol_log": CLOSE_TOL, "deep_max_factor": round(DEEP_MAX, 4),
                   "shallow_factors_adjusted": False, "min_price": MIN_PRICE,
                   "volume_x_factor_band": [VF_MIN, VF_MAX], "max_gap_days": MAX_GAP_DAYS,
                   "flag_voiding": "straddle: only when the flag could move the name across "
                                   "the top-quintile boundary; open-matched flags are unbounded"},
        "period": [str(lo.date()), str(hi.date())], "window_floor": window_floor,
        "rebalances": [str(d.date()) for d in rebalances],
        "reference_actions_in_period": {"all": len(actions),
                                        "adjustable": sum(a.adjustable for a in actions)},
        "level1_events": l1,
        "level2_returns": {n: level2(inside(v), pit_closes, member) for n, v in variants.items()},
        "level3_momentum": level3_runs,
        "level3_secondary_excluding_reference_defects": {
            "excluded_symbols": list(exclude_symbols), "excluded_reference_columns": len(excluded),
            "symbol_identity": level3(full, pit_closes, member, rebalances, exclude=excluded)},
        "level4_rights_demergers": level4(keyed_actions, inside(full), member),
        "identity_risk": identity_risk(full, member),
        "bound": {"quintile_diff_share_mean_max": 0.02, "rank_corr_mean_min": 0.99,
                  "quintile_diff_share_mean": primary["quintile_diff_share_mean"],
                  "rank_corr_mean": primary["rank_corr_mean"],
                  "pass": bool(primary["quintile_diff_share_mean"] <= 0.02
                               and primary["rank_corr_mean"] >= 0.99)},
    }
    return report


def spot_check(root: Path, symbols: list[str], changes: pd.DataFrame) -> list[dict[str, Any]]:
    det = detect(assign_keys(load_raw(root), changes))
    hits = det[(det["outcome"] != "") & (det["symbol"].isin(symbols) | det["canon"].isin(symbols))]
    return [{"symbol": r.symbol, "date": str(r.date.date()), "rel_ratio": round(float(r.x), 4),
             "factor": None if np.isnan(r.factor) else round(float(r.factor), 4), "outcome": r.outcome}
            for r in hits.sort_values(["canon", "date"]).itertuples(index=False)]


# ---------------------------------------------------------------- demo

def synthetic() -> pd.DataFrame:
    """40 names x 120 sessions: a 1:1 bonus, a 1:5 split, a crash that trades
    through, a market-wide 40% fall on one day for every name, a name that
    stops printing for 40 sessions and resumes, a 1:4 bonus with confirming
    volume and a same-size real fall on crash volume."""
    rng = np.random.default_rng(7)
    days = pd.bdate_range("2003-01-01", periods=120)
    rows = []
    for n in range(40):
        name = f"S{n:02d}"
        price, vol = 100.0 + n, 10_000.0
        for i, day in enumerate(days):
            move = 1 + rng.normal(0, 0.01)
            open_ = price * (1 + rng.normal(0, 0.003))
            v = vol * rng.uniform(0.8, 1.2)
            if i == 90:                                  # market-wide fall
                move *= 0.6
                open_ *= 0.6
            if name == "S01" and i == 60:                # 1:1 bonus
                move, open_ = 0.5 * move, 0.5 * open_
            if name == "S01" and i >= 60:
                v *= 2
            if name == "S02" and i == 60:                # 1:5 split (FV 10 -> 2)
                move, open_ = 0.2 * move, 0.2 * open_
            if name == "S02" and i >= 60:
                v *= 5
            if name == "S03" and i == 60:                # crash through the session
                move, open_ = 0.5, price * 0.97
                v *= 3
            price *= move
            if name == "S05" and i == 60:                # 1:4 bonus, confirmed volume
                move, open_ = 0.8 * move, 0.8 * open_
            if name == "S05" and i >= 60:
                v *= 1.25
            if name == "S06" and i == 60:                # same-size real fall, crash volume
                move, open_ = 0.8 * move, 0.8 * open_
                v *= 5
            if name == "S04" and 30 <= i < 70:           # suspended ~8 weeks, same company
                continue
            rows.append({"date": day, "symbol": name, "isin": "", "open": open_, "close": price,
                         "volume": v})
    return pd.DataFrame(rows)


def demo() -> None:
    det = detect(assign_keys(synthetic(), pd.DataFrame(columns=["old", "new", "date"])))
    events = det[det["outcome"] != ""].set_index("symbol")
    assert events.loc["S01", "outcome"] == "adjust" and abs(events.loc["S01", "factor"] - 0.5) < 1e-9
    assert events.loc["S02", "outcome"] == "adjust" and abs(events.loc["S02", "factor"] - 0.2) < 1e-9
    assert events.loc["S03", "outcome"] == "flag"
    assert len(events) == 3, events            # market-wide day, shallow moves: nothing
    assert det.loc[det["symbol"] == "S04", "key"].nunique() == 1   # a gap alone never splits
    closes, _ = adjusted_closes(det)
    for name in ("S01", "S02"):
        jump = closes[name].pct_change(fill_method=None).iloc[60]
        assert abs(jump) < 0.05, (name, jump)
    print("demo ok: bonus and split adjusted, crash flagged, market-wide fall ignored, gap kept")


def main(argv: list[str] | None = None) -> int:
    from data.research.corporate_actions import DEFAULT_ROOT as ACTIONS_ROOT
    from data.research.momentum_study import PIT_PANEL_ROOT, RESEARCH_PANEL_END

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--reference", action="store_true",
                        help="score the 2012-01 -> 2015-05 fresh reference (run-3 verdict); point "
                             "--root, --pit-root and --actions-root at the scratch build")
    parser.add_argument("--spot-check", type=Path, help="bhavcopy root to list detected events from")
    parser.add_argument("--symbols", default="RELIANCE,INFOSYSTCH,INFY")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--pit-root", type=Path, default=PIT_PANEL_ROOT)
    parser.add_argument("--actions-root", type=Path, default=ACTIONS_ROOT)
    parser.add_argument("--symbol-changes", type=Path, help="local symbolchange.csv (else fetched)")
    parser.add_argument("--frame-cache", type=Path, help="pickle of load_raw(--root), reused if present")
    parser.add_argument("--end", default=RESEARCH_PANEL_END)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)

    if args.demo:
        demo()
        return 0
    changes = load_symbol_changes(args.symbol_changes)
    if args.spot_check:
        for row in spot_check(args.spot_check, args.symbols.split(","), changes):
            print(json.dumps(row))
        return 0
    if not args.validate:
        parser.print_help()
        return 1
    if args.frame_cache and args.frame_cache.exists():
        frame = pd.read_pickle(args.frame_cache)
    else:
        frame = load_raw(args.root)
        if args.frame_cache:
            frame.to_pickle(args.frame_cache)
    if args.reference:
        report = validate(frame, changes, pit_root=args.pit_root, actions_root=args.actions_root,
                          end=REFERENCE_PERIOD[1], period=REFERENCE_PERIOD,
                          window_floor=REFERENCE_PERIOD[0], exclude_symbols=REFERENCE_UNPARSED)
    else:
        report = validate(frame, changes, pit_root=args.pit_root, actions_root=args.actions_root,
                          end=args.end, period=("2015-06-01", args.end), window_floor="2015-06-01")
    text = json.dumps(report, indent=2, default=str)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
