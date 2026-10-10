"""A1 exploration: results board-meeting flags known in advance, and a reader for the platform's
corporate datasets (research/data/lake/normalized/corporate/<dataset>/, written by backfill.py or
import_to_platform.py; every window file, not just the newest).

A meeting counts only once its intimation timestamp is before the 15:30 close of the decision
date. Flags (row d = the night that starts at the close of d):
  meeting_day  - a results meeting is held on d (results usually land during or after it)
  meeting_eve  - a results meeting is held on the next session (results can land pre-open)
"""
from pathlib import Path

import pandas as pd

CORPORATE = Path("research/data/lake/normalized/corporate")


def read_platform(dataset: str) -> pd.DataFrame:
    """All rows of a platform corporate dataset, de-duplicated across re-imported windows."""
    frames = []
    for path in sorted((CORPORATE / dataset).rglob("*")):
        if path.suffix == ".parquet":
            frames.append(pd.read_parquet(path))
        elif path.suffix == ".jsonl" and path.stat().st_size:
            frames.append(pd.read_json(path, lines=True))
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    cols = [c for c in df.columns if c not in ("backfill_source", "window_start", "window_end", "collected_ns")]
    return df.drop_duplicates(subset=[c for c in cols if df[c].map(lambda x: isinstance(x, (str, int, float, type(None)))).all()])


def board_meeting_flags(c: pd.DataFrame, by_isin_key: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = read_platform("board_meetings")
    df = df[df["bm_purpose"].astype(str).str.contains("result", case=False)]
    df["meet"] = pd.to_datetime(df["bm_date"], format="%d-%b-%Y", errors="coerce")
    df["told"] = pd.to_datetime(df["bm_timestamp"], format="%d-%b-%Y %H:%M:%S", errors="coerce")
    df["key"] = df["sm_isin"].map(by_isin_key)
    df = df.dropna(subset=["meet", "told", "key"]).sort_values("told").drop_duplicates(["key", "meet"], keep="first")
    day, eve = (pd.DataFrame(False, index=c.index, columns=c.columns) for _ in range(2))
    idx = c.index
    close = pd.Timedelta(hours=15, minutes=30)
    for key, meet, told in zip(df.key, df.meet, df.told):
        if key not in c.columns:
            continue
        j = c.columns.get_loc(key)
        pos = idx.searchsorted(meet, side="left")
        if pos < len(idx) and idx[pos] == meet and told < meet + close:
            day.iat[pos, j] = True
        if pos >= 1 and told < idx[pos - 1] + close:
            eve.iat[pos - 1, j] = True
    return day, eve
