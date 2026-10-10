"""A1 exploration: do NSE corporate announcements known at decision time predict tonight's gap?

Timing (row d = the night that starts at the close of d):
  in_session  - announced 09:15-15:30 on d (known at the close)
  post_close  - announced 15:30-16:00 on d (known before the post-close session ends, while the
                buy can still be done at the 15:30 closing price)
Per announcement category (NSE `desc`): excess gap tonight vs that night's eligible average,
BUILD (2016-2020) and CHECK (2021-2023), dividends added back gross.
"""
import numpy as np
import pandas as pd

from a1_data import load
from a1_events import read_platform

BUILD, CHECK = slice("2016-01-01", "2020-12-31"), slice("2021-01-01", "2023-12-31")

d = load()
c, gap, elig = d["c"], d["gap"], d["elig"]
Y = gap.where(elig.shift(1, fill_value=False)).shift(-1)
Y = Y + (d["div_rs"] / d["rawpx"] * 1e4).fillna(0.0).where(Y.notna())
exc = Y.sub(Y.mean(axis=1), axis=0)

an = read_platform("announcements_raw")
an["ts"] = pd.to_datetime(an["an_dt"], format="%d-%b-%Y %H:%M:%S", errors="coerce")
an["key"] = an["sm_isin"].map(d["isin_key"])
an = an.dropna(subset=["ts", "key"])
an = an[an.key.isin(c.columns) & (an.ts <= pd.Timestamp("2023-12-31 23:59"))]
an = an.drop_duplicates(["key", "ts", "desc"])
an["day"] = an.ts.dt.normalize()
t = an.ts.dt.hour * 60 + an.ts.dt.minute
an["window"] = np.select([(t >= 555) & (t < 930), (t >= 930) & (t < 960)], ["in_session", "post_close"], "other")
an = an[(an.window != "other") & an.day.isin(c.index)]
print(f"announcements usable: {len(an)} (in_session {int((an.window == 'in_session').sum())}, "
      f"post_close {int((an.window == 'post_close').sum())}); days covered {an.day.nunique()}")

tstat = lambda x: x.mean() / (x.std() / np.sqrt(len(x))) if len(x) > 2 else np.nan
top = an["desc"].value_counts().head(25).index
out = []
for window in ("in_session", "post_close"):
    sub = an[an.window == window]
    for cat in ["(any)"] + list(top):
        s = sub if cat == "(any)" else sub[sub["desc"] == cat]
        pairs = s[["day", "key"]].drop_duplicates()
        vals = pd.Series([exc.at[dy, k] for dy, k in zip(pairs.day, pairs.key)], index=pairs.day).dropna()
        b, ch = vals.loc[BUILD], vals.loc[CHECK]
        out.append(dict(window=window, category=cat[:45], n_build=len(b), build=b.mean(), t_build=tstat(b),
                        n_check=len(ch), check=ch.mean(), t_check=tstat(ch)))
pd.set_option("display.width", 200)
res = pd.DataFrame(out)
print(res.round(1).to_string(index=False))
