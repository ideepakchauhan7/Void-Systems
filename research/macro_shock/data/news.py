"""News coverage and sentiment by theme, from GDELT 2.0 event files.

Each 15-minute GDELT export lists the events its crawler coded in that window,
with CAMEO codes, actor and action-geo countries, the Goldstein conflict scale,
the average tone of the articles, and a source URL. A theme rule (config
`news_themes`) tags rows by those fields and by phrases in the URL slug; the
tagged rows are aggregated per slot and kept, never the raw rows.

Sentiment is GDELT's article tone (lexicon-based), weighted by article count.
Each theme's article URLs are also kept as headline text (the slug,
"israel-strikes-iran-nuclear-sites" -> "israel strikes iran nuclear sites"), so a
Transformer encoder (models/text.py, FinBERT) can score sentiment over the same
history.
Coverage is a theme's share of all coded articles, so the growth of GDELT's own
crawl does not read as a rising theme. Both are timestamped by when the slot's
file was published, so they are point-in-time.

The GDELT DOC API would be simpler but answers 429 to every request from this
host (2026-09-29); the static files have no such limit.
"""
from __future__ import annotations

import io
import re
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from macro_shock import TZ

COLS = {7: "a1", 17: "a2", 28: "root", 29: "quad", 30: "goldstein", 33: "articles", 34: "tone", 53: "geo", 60: "url"}
ALL = "_all"


def compile_rules(rules: list[dict]) -> list[tuple[dict, list[re.Pattern]]]:
    return [(r, [re.compile(" (?:" + "|".join(re.escape(p) for p in group) + ") ") for group in r.get("url", [])])
            for r in rules]


def normalise(text: pd.Series) -> pd.Series:
    return " " + text.fillna("").str.lower().str.replace(r"[^a-z0-9]+", " ", regex=True) + " "


def masks(frame: pd.DataFrame, compiled) -> dict[str, pd.Series]:
    text = normalise(frame["url"])
    quad = pd.to_numeric(frame["quad"], errors="coerce")
    root = pd.to_numeric(frame["root"], errors="coerce")
    out = {}
    for rule, groups in compiled:
        m = pd.Series(True, index=frame.index)
        if "quad" in rule:
            m &= quad.isin(rule["quad"])
        if "root" in rule:
            m &= root.isin(rule["root"])
        if "geo" in rule:
            m &= frame["geo"].isin(rule["geo"])
        if "actors" in rule:
            m &= frame["a1"].isin(rule["actors"]) | frame["a2"].isin(rule["actors"])
        if "actor_pair" in rule:
            a, b = rule["actor_pair"]
            m &= ((frame["a1"] == a) & (frame["a2"] == b)) | ((frame["a1"] == b) & (frame["a2"] == a))
        for g in groups:
            m &= text.str.contains(g)
        out[rule["name"]] = m
    return out


def headlines_from_urls(url: pd.Series) -> pd.Series:
    """The URL's last path segment as words; None unless it has at least three
    real words and few 1-2 letter fragments (hex ids like "a f ed cdebea" are junk)."""
    seg = url.fillna("").str.lower().str.rstrip("/").str.rsplit("/", n=1).str[-1]
    words = seg.str.replace(r"\.(html?|php|aspx?|cms|ece)$", "", regex=True).str.replace(r"[^a-z]+", " ", regex=True).str.strip()
    long_words = words.str.count(r"\b[a-z]{3,}\b")
    return words.where((long_words >= 3) & (words.str.count(r"\b[a-z]{1,2}\b") * 2 <= long_words))


def aggregate(frame: pd.DataFrame, compiled, slot: pd.Timestamp, max_texts: int = 30) -> tuple[list[dict], list[dict]]:
    art = pd.to_numeric(frame["articles"], errors="coerce").fillna(1.0)
    tone = pd.to_numeric(frame["tone"], errors="coerce").fillna(0.0)
    gold = pd.to_numeric(frame["goldstein"], errors="coerce").fillna(0.0)
    text = headlines_from_urls(frame["url"])
    rows, texts = [], []
    for name, m in [(ALL, pd.Series(True, index=frame.index))] + list(masks(frame, compiled).items()):
        a = art[m]
        rows.append({"slot": slot, "theme": name, "events": int(m.sum()), "articles": float(a.sum()),
                     "tone_w": float((tone[m] * a).sum()), "gold_w": float((gold[m] * a).sum())})
        if name != ALL and m.any():
            top = a.groupby(text[m]).sum().nlargest(max_texts)
            texts += [{"slot": slot, "theme": name, "text": t, "articles": float(w)} for t, w in top.items()]
    return rows, texts


def fetch_slot(url_tpl: str, slot: pd.Timestamp, timeout: float = 60.0) -> pd.DataFrame | None:
    """One GDELT export as a frame of the columns we keep; None if GDELT has no file."""
    try:
        raw = urllib.request.urlopen(url_tpl.format(slot=slot.strftime("%Y%m%d%H%M%S")), timeout=timeout).read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        try:
            frame = pd.read_csv(z.open(z.namelist()[0]), sep="\t", header=None, usecols=list(COLS),
                                dtype=str, quoting=3, on_bad_lines="skip")
        except pd.errors.EmptyDataError:
            return None
    return frame.rename(columns=COLS)


def _slot_rows(cfg: dict, compiled, slot: pd.Timestamp) -> tuple[list[dict], list[dict]] | None:
    for attempt in range(3):
        try:
            frame = fetch_slot(cfg["gdelt"]["url"], slot)
            return None if frame is None else aggregate(frame, compiled, slot)
        except (OSError, ValueError, zipfile.BadZipFile):
            if attempt == 2:
                return None
    return None


def gdelt_dir(cfg: dict, kind: str = "agg") -> Path:
    return cfg["runtime"] / "raw" / "gdelt" / kind


def _write(cfg: dict, name: str, results) -> None:
    for i, kind in enumerate(("agg", "text")):
        rows = [r for res in results if res for r in res[i]]
        if rows:
            path = gdelt_dir(cfg, kind) / f"{name}.parquet"
            path.parent.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(rows).to_parquet(path)


def backfill(cfg: dict, start: str, end: str, every_minutes: int | None = None, log=print) -> None:
    """Month-partitioned, resumable. A finished month is never refetched; the
    current month is rewritten on each run."""
    every = every_minutes or cfg["gdelt"]["backfill_every_minutes"]
    compiled = compile_rules(cfg["news_themes"])
    stop = min(pd.Timestamp(end, tz="UTC"), pd.Timestamp.now(tz="UTC").floor("15min"))
    first = pd.Timestamp(start).to_period("M").start_time
    for month in pd.date_range(first, stop.tz_localize(None), freq="MS").tz_localize("UTC"):
        month_end = month + pd.offsets.MonthBegin(1)
        done = all((gdelt_dir(cfg, k) / f"{month:%Y%m}.parquet").exists() for k in ("agg", "text"))
        if done and month_end <= stop:
            continue
        slots = pd.date_range(max(month, pd.Timestamp(start, tz="UTC")), min(month_end, stop),
                              freq=f"{every}min", inclusive="left")
        with ThreadPoolExecutor(cfg["gdelt"]["workers"]) as ex:
            results = list(ex.map(lambda s: _slot_rows(cfg, compiled, s), slots))
        _write(cfg, f"{month:%Y%m}", results)
        log(f"gdelt {month:%Y-%m}: {sum(r is not None for r in results)}/{len(slots)} slots")


def poll_latest(cfg: dict, days: int = 3) -> None:
    """Live: every 15-minute slot of the last `days` (the features need a full
    24 h window), kept in one live file per kind and refetched only when missing."""
    compiled = compile_rules(cfg["news_themes"])
    path = gdelt_dir(cfg) / "live.parquet"
    have = set(pd.to_datetime(pd.read_parquet(path)["slot"], utc=True)) if path.exists() else set()
    now = pd.Timestamp.now(tz="UTC").floor("15min")
    wanted = pd.date_range(now - pd.Timedelta(days=days), now - pd.Timedelta(minutes=15), freq="15min")
    todo = [s for s in wanted if s not in have]
    with ThreadPoolExecutor(cfg["gdelt"]["workers"]) as ex:
        results = list(ex.map(lambda s: _slot_rows(cfg, compiled, s), todo))
    old = [load_kind(cfg, k, ["live"]) for k in ("agg", "text")]
    new = [pd.DataFrame([r for res in results if res for r in res[i]]) for i in range(2)]
    for kind, o, n in zip(("agg", "text"), old, new):
        both = pd.concat([o, n], ignore_index=True)
        if len(both):
            both["slot"] = pd.to_datetime(both["slot"], utc=True)
            both = both[both["slot"] >= now - pd.Timedelta(days=days)]
            (gdelt_dir(cfg, kind)).mkdir(parents=True, exist_ok=True)
            both.to_parquet(gdelt_dir(cfg, kind) / "live.parquet")


def load_kind(cfg: dict, kind: str, names: list[str] | None = None) -> pd.DataFrame:
    files = sorted(gdelt_dir(cfg, kind).glob("*.parquet"))
    if names is not None:
        files = [f for f in files if f.stem in names]
    if not files:
        return pd.DataFrame()
    frame = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    frame["slot"] = pd.to_datetime(frame["slot"], utc=True)
    return frame


def load(cfg: dict) -> pd.DataFrame:
    frame = load_kind(cfg, "agg")
    if frame.empty:
        return pd.DataFrame(columns=["slot", "theme", "events", "articles", "tone_w", "gold_w"])
    return frame.drop_duplicates(["slot", "theme"], keep="last")


def hourly(long: pd.DataFrame, cfg: dict) -> dict[str, pd.DataFrame]:
    """Per rule and per top-level theme: articles, tone_w and gold_w on a regular
    UTC hourly grid. Backfill samples one slot an hour and live polls four; every
    feature below is a ratio, so the sampling rate cancels."""
    long = long.assign(hour=long["slot"].dt.floor("h"))
    theme_of = {r["name"]: r["theme"] for r in cfg["news_themes"]}
    by_theme = long[long["theme"] != ALL].assign(theme=lambda f: f["theme"].map(theme_of))
    out = {}
    for label, frame in (("rule", long), ("theme", pd.concat([long[long["theme"] == ALL], by_theme]))):
        wide = frame.pivot_table(index="hour", columns="theme", values=["articles", "tone_w", "gold_w"], aggfunc="sum")
        out[label] = wide.asfreq("h").fillna(0.0) if len(wide) else wide
    return out


def _stats(wide: pd.DataFrame, name: str) -> pd.DataFrame:
    art = wide["articles"][name]
    art24 = art.rolling(24, min_periods=12).sum()
    share = art24 / wide["articles"][ALL].rolling(24, min_periods=12).sum().replace(0.0, np.nan)
    base = share.rolling(24 * 60, min_periods=24 * 20)
    tone24 = wide["tone_w"][name].rolling(24, min_periods=12).sum() / art24.replace(0.0, np.nan)
    tone72 = wide["tone_w"][name].rolling(72, min_periods=36).sum() / art.rolling(72, min_periods=36).sum().replace(0.0, np.nan)
    return pd.DataFrame({
        "z": (share - base.mean().shift(1)) / base.std().shift(1),
        "tone": tone24,
        "tone_chg": tone24 - tone24.shift(24),
        "tone_ma3d": tone72,
        "tone_dev": tone24 - tone24.rolling(24 * 60, min_periods=24 * 20).mean().shift(1),
    })


def features(cfg: dict, long: pd.DataFrame | None = None) -> pd.DataFrame:
    """Model features per top-level theme, with available_at = end of the hour."""
    long = load(cfg) if long is None else long
    if long.empty:
        return pd.DataFrame(columns=["available_at"])
    wide = hourly(long, cfg)["theme"]
    cols = {}
    for theme in sorted({r["theme"] for r in cfg["news_themes"]}):
        if theme not in wide["articles"]:
            continue
        s = _stats(wide, theme)
        cols[f"news_{theme}_z"] = s["z"]
        cols[f"sent_{theme}"] = s["tone"]
        cols[f"sent_{theme}_chg1d"] = s["tone_chg"]
        cols[f"sent_{theme}_ma3d"] = s["tone_ma3d"]
    frame = pd.DataFrame(cols)
    frame["available_at"] = (frame.index + pd.Timedelta(hours=1)).tz_convert(TZ)
    return frame.reset_index(drop=True)


def spike_events(cfg: dict, long: pd.DataFrame | None = None) -> pd.DataFrame:
    """A rule's coverage share crossing spike_z[0] opens an event; severity by the
    z level reached at that hour; sign from tone vs its own 60-day norm."""
    long = load(cfg) if long is None else long
    cols = ["ts", "theme", "sub_theme", "severity", "direction", "region", "value", "source", "description"]
    if long.empty:
        return pd.DataFrame(columns=cols)
    wide = hourly(long, cfg)["rule"]
    levels = cfg["gdelt"]["spike_z"]
    cooldown = cfg["gdelt"]["cooldown_hours"]
    rows = []
    for rule in cfg["news_themes"]:
        if rule["name"] not in wide["articles"]:
            continue
        s = _stats(wide, rule["name"])
        last = None
        for hour, z in s["z"][s["z"] >= levels[0]].items():
            if last is not None and hour - last < pd.Timedelta(hours=cooldown):
                continue
            last = hour
            tone_dev = s.at[hour, "tone_dev"]
            rows.append({"ts": (hour + pd.Timedelta(hours=1)).tz_convert(TZ), "theme": rule["theme"],
                         "sub_theme": rule["sub_theme"], "severity": int(np.searchsorted(levels, z, side="right")),
                         "direction": -1 if (pd.notna(tone_dev) and tone_dev < 0) else 1,
                         "region": rule["region"], "value": float(z), "source": "news",
                         "description": f"GDELT {rule['name']} coverage z={z:.1f}"})
    return pd.DataFrame(rows, columns=cols)


def headlines(cfg: dict) -> pd.DataFrame:
    """Live audit only: RSS headlines tagged by the URL-phrase rules. Not a model
    input, because no history of them exists to train or backtest on."""
    import feedparser

    compiled = [(r, g) for r, g in compile_rules(cfg["news_themes"]) if g]
    rows = []
    for feed in cfg.get("rss_feeds", []):
        for entry in feedparser.parse(feed).entries[:50]:
            text = normalise(pd.Series([f"{entry.get('title', '')} {entry.get('summary', '')}"]))
            tags = [r["sub_theme"] for r, groups in compiled if all(text.str.contains(g).iloc[0] for g in groups)]
            rows.append({"feed": feed, "published": entry.get("published", ""), "title": entry.get("title", ""),
                         "link": entry.get("link", ""), "tags": sorted(set(tags))})
    return pd.DataFrame(rows)
