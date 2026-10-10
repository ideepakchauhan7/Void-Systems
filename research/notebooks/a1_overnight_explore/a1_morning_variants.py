"""Strategy 2 variants, AFTER its holdout was opened (post-hoc: a chosen variant needs fresh forward data).

F&O membership is point-in-time: a stock counts as F&O on day t if it had a stock future in the NSE F&O
bhavcopy of the previous session (FUTSTK in the old layout, STF in the 2024+ layout). F&O stocks have no
fixed circuit band, so a short in one cannot lock at an upper circuit.
Variants (K = 10 unless noted), frozen score, Flattrade intraday costs, 2 bps impact a side, exit at the
day's close (minute data: exiting at 14:54 costs ~3 bps on 2024-26).
"""
import glob
import io
import zipfile

import numpy as np
import pandas as pd

exec(open("research/notebooks/a1_overnight_explore/a1_morning_holdout.py").read().split("lo_net =")[0])
from data.research.pit_panel import BHAVCOPY_ROOT, load_frame  # noqa: E402

FO_RAW = "research/data/lake/reference/fo_bhavcopy/raw"
sets = {}
for p in sorted(glob.glob(f"{FO_RAW}/*/fo_*.zip")):
    day = pd.Timestamp(p[-12:-4])
    if day < pd.Timestamp("2015-06-01") or day > pd.Timestamp(LAKE_END):
        continue
    z = zipfile.ZipFile(p)
    frame = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])), dtype=str, encoding="latin-1")
    if "INSTRUMENT" in frame.columns:
        sets[day] = set(frame.loc[frame["INSTRUMENT"].str.strip() == "FUTSTK", "SYMBOL"].str.strip())
    else:
        sets[day] = set(frame.loc[frame["FinInstrmTp"].str.strip() == "STF", "TckrSymb"].str.strip())
eqf = load_frame(BHAVCOPY_ROOT, ("EQ",))
eqf["date"] = pd.to_datetime(eqf["date"])
eqf = eqf[eqf["date"].isin(c.index)]
eqf["key"] = eqf["isin"].map(d["isin_key"]) if "isin_key" in d else "NSE_EQ|" + eqf["isin"]
fno_day = pd.DataFrame(False, index=c.index, columns=c.columns)
for day, grp in eqf.dropna(subset=["key"]).groupby("date"):
    syms = sets.get(day)
    if syms:
        keys = [k for k in grp.loc[grp["symbol"].isin(syms), "key"] if k in fno_day.columns]
        fno_day.loc[day, keys] = True
fno = fno_day.shift(1, fill_value=False)                   # known before the open: yesterday's F&O list
print(f"F&O stocks per day in the eligible universe (median): {int((fno & el).sum(axis=1)[fno.any(axis=1)].median())} "
      f"of {int(el.sum(axis=1).median())}")


def run(long_mask, short_mask, k=K):
    r = score.where(valid)
    longs_ = (r.where(long_mask).rank(axis=1, ascending=False, method="first") <= k) if long_mask is not None else None
    shorts_ = (r.where(short_mask).rank(axis=1, ascending=True, method="first") <= k) if short_mask is not None else None
    legs = [x for x in (longs_, shorts_) if x is not None]
    n = sum(x.sum(axis=1) for x in legs)
    stat = round_trip_bps(BOOK / (k * len(legs)), InstrumentClass.EQUITY_INTRADAY)
    tot = 0
    if longs_ is not None:
        tot = tot + (Yi - 0.5 * tick - 2 * IMPACT_SIDE).where(longs_).sum(axis=1)
    if shorts_ is not None:
        tot = tot + (-Yi - 0.5 * tick - 2 * IMPACT_SIDE).where(shorts_).sum(axis=1)
    return (tot / n)[n > 0] - stat


ALL = valid
variants = {
    "1 long-short, all stocks (frozen)": (ALL, ALL),
    "2 long all, SHORT ONLY F&O": (ALL, fno),
    "3 long-short, both F&O only": (fno, fno),
    "4 long-only, all stocks": (ALL, None),
    "5 long-only, F&O only": (fno, None),
    "6 short-only, F&O only": (None, fno),
    "7 short-only, all stocks": (None, ALL),
}
periods = (("2016-20", "2016-01-01", "2020-12-31"), ("2021-23", "2021-01-01", "2023-12-31"),
           ("2024-26*", "2024-01-01", LAKE_END), ("2026*", "2026-01-01", LAKE_END))
print("\nnet bps per stock-day (t) and Rs lakh per year on a Rs 10L book; * = holdout, already seen once")
print(f"{'variant':<36}" + "".join(f"{p[0]:>22}" for p in periods) + f"{'maxDD 24-26':>13}")
for name, (lm, sm) in variants.items():
    net = run(lm, sm)
    cells = []
    for _, a, b in periods:
        s = net.loc[a:b].dropna()
        cells.append(f"{s.mean():6.1f} ({tstat(s):4.1f}) Rs{s.mean() * 252 * BOOK / 1e9:5.2f}L")
    eq = (net.loc["2024-01-01":LAKE_END].fillna(0) / 1e4 * BOOK).cumsum()
    print(f"{name:<36}" + "".join(f"{x:>22}" for x in cells) + f"{100 * (eq - eq.cummax()).min() / BOOK:12.1f}%")
print("\nK sensitivity for variant 2 (long all, short F&O):")
for k in (5, 10, 20):
    net = run(ALL, fno, k)
    print(f"  K={k:<3} " + " | ".join(f"{p[0]} {net.loc[p[1]:p[2]].mean():6.1f} (t {tstat(net.loc[p[1]:p[2]].dropna()):4.1f})" for p in periods))
