"""Forward-looking calendar: how far each decision sits from scheduled shocks.

Per calendar day: days to the next scheduled FOMC decision, RBI policy, Union
Budget, election count, weekly and monthly NIFTY expiry (clipped at `CAP`), and
days since the last one. Schedules are published in advance, so "days to" is
point-in-time; off-cycle decisions (scheduled_events.yaml `scheduled: false`)
only ever count for "days since", which uses events strictly before the day.

The FOMC statement lands at 23:30-00:30 IST, so its India date is the next day.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import yaml

from macro_shock import PACKAGE
from macro_shock.data.store import at

CAP = 30


def load(path=PACKAGE / "data" / "scheduled_events.yaml") -> dict[str, tuple[pd.DatetimeIndex, pd.DatetimeIndex]]:
    """kind -> (scheduled dates, all dates), as India dates."""
    out = {}
    for kind, items in yaml.safe_load(path.read_text()).items():
        rows = [i if isinstance(i, dict) else {"date": i} for i in items]
        d = pd.DatetimeIndex([pd.Timestamp(str(r["date"])) for r in rows])
        if kind == "fomc":
            d = d + pd.Timedelta(days=1)
        sched = pd.Series([r.get("scheduled", True) for r in rows], dtype=bool).to_numpy()
        out[kind] = (d[sched].sort_values(), d.sort_values())
    return out


def _to(days: pd.DatetimeIndex, events: pd.DatetimeIndex) -> np.ndarray:
    i = events.searchsorted(days, "left")                  # first event on or after the day
    ok = i < len(events)
    out = np.full(len(days), float(CAP))
    out[ok] = (events[i[ok]] - days[ok]).days
    return np.minimum(out, CAP)


def _since(days: pd.DatetimeIndex, events: pd.DatetimeIndex) -> np.ndarray:
    i = events.searchsorted(days, "left") - 1              # last event strictly before the day
    ok = i >= 0
    out = np.full(len(days), float(CAP))
    out[ok] = (days[ok] - events[i[ok]]).days
    return np.minimum(out, CAP)


def features(start, end, expiries: pd.DatetimeIndex) -> pd.DataFrame:
    days = pd.date_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize())
    kinds = load()
    ex = pd.DatetimeIndex(expiries).normalize().sort_values()
    monthly = pd.DatetimeIndex(pd.Series(ex).groupby(ex.to_period("M")).max().values)
    kinds["expiry_week"] = (ex, ex)
    kinds["expiry_month"] = (monthly, monthly)
    f = pd.DataFrame(index=days)
    for kind, (sched, every) in kinds.items():
        f[f"cal_to_{kind}"] = _to(days, sched)
        f[f"cal_since_{kind}"] = _since(days, every)
    return f.assign(available_at=at(days, 0, "00:00"))


if __name__ == "__main__":
    k = load()
    assert k["fomc"][0][0] == pd.Timestamp("2015-01-29")            # India date of the 2015-01-28 statement
    assert pd.Timestamp("2020-03-16") not in k["fomc"][0] and pd.Timestamp("2020-03-16") in k["fomc"][1]
    f = features("2026-09-28", "2026-10-08", pd.DatetimeIndex(["2026-09-29", "2026-10-06"]))
    assert f.loc["2026-10-07", "cal_to_rbi"] == 0 and f.loc["2026-10-05", "cal_to_rbi"] == 2
    assert f.loc["2026-10-08", "cal_since_rbi"] == 1 and f.loc["2026-10-07", "cal_since_rbi"] > 1
    assert f.loc["2026-09-30", "cal_since_expiry_week"] == 1 and f.loc["2026-09-29", "cal_to_expiry_week"] == 0
    print("ok")
