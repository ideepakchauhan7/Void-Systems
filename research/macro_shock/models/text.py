"""Transformer text encoder: FinBERT sentiment over GDELT headline text, by theme.

ProsusAI/finbert (BERT fine-tuned on financial news) scores each headline as
p(positive) - p(negative). Scores are cached by text, so each unique headline is
encoded once; the hourly theme score is the article-weighted mean, turned into
the same point-in-time feature shape as the GDELT tone features
(`finbert_<theme>`, `_chg1d`, `_ma3d`, available at the end of the hour).
"""
from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

from macro_shock import TZ
from macro_shock.data import news

MODEL = "ProsusAI/finbert"


def _key(text: str) -> str:
    return hashlib.blake2b(text.encode(), digest_size=8).hexdigest()


def score_texts(texts: list[str], batch: int = 256) -> np.ndarray:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL).to(dev).eval()
    if dev == "cuda":
        model = model.half()
    labels = {v.lower(): k for k, v in model.config.id2label.items()}
    out = []
    with torch.inference_mode():
        for i in range(0, len(texts), batch):
            enc = tok(texts[i:i + batch], padding=True, truncation=True, max_length=48, return_tensors="pt").to(dev)
            p = torch.softmax(model(**enc).logits.float(), dim=-1).cpu().numpy()
            out.append(p[:, labels["positive"]] - p[:, labels["negative"]])
    return np.concatenate(out) if out else np.zeros(0)


def scores(cfg: dict, log=print, encode: bool = True) -> pd.DataFrame:
    """text-level scores for every headline on disk; only new texts are encoded
    (and none when encode=False: feature building never loads the model)."""
    texts = news.load_kind(cfg, "text")
    if texts.empty:
        return texts
    path = cfg["runtime"] / "cache" / "finbert_scores.parquet"
    cache = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=["key", "score"])
    texts["key"] = texts["text"].map(_key)
    todo = texts.drop_duplicates("key").loc[lambda f: ~f["key"].isin(cache["key"])]
    if len(todo) and encode:
        log(f"finbert: encoding {len(todo):,} new headlines")
        cache = pd.concat([cache, pd.DataFrame({"key": todo["key"].to_numpy(), "score": score_texts(todo["text"].tolist())})])
        path.parent.mkdir(parents=True, exist_ok=True)
        cache.to_parquet(path)
    return texts.merge(cache, on="key", how="inner")


def features(cfg: dict, scored: pd.DataFrame | None = None) -> pd.DataFrame:
    scored = scores(cfg, encode=False) if scored is None else scored
    if scored is None or scored.empty:
        return pd.DataFrame(columns=["available_at"])
    theme_of = {r["name"]: r["theme"] for r in cfg["news_themes"]}
    s = scored.assign(theme=scored["theme"].map(theme_of), hour=scored["slot"].dt.floor("h"),
                      w=scored["articles"], ws=scored["articles"] * scored["score"])
    wide = s.pivot_table(index="hour", columns="theme", values=["w", "ws"], aggfunc="sum").asfreq("h").fillna(0.0)
    cols = {}
    for theme in wide["w"].columns:
        w, ws = wide["w"][theme], wide["ws"][theme]
        s24 = ws.rolling(24, min_periods=12).sum() / w.rolling(24, min_periods=12).sum().replace(0.0, np.nan)
        cols[f"finbert_{theme}"] = s24
        cols[f"finbert_{theme}_chg1d"] = s24 - s24.shift(24)
        cols[f"finbert_{theme}_ma3d"] = ws.rolling(72, min_periods=36).sum() / w.rolling(72, min_periods=36).sum().replace(0.0, np.nan)
    frame = pd.DataFrame(cols)
    frame["available_at"] = (frame.index + pd.Timedelta(hours=1)).tz_convert(TZ)
    return frame.reset_index(drop=True)
