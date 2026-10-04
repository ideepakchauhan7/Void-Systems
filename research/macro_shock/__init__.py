"""Macro-shock NIFTY reaction pipeline.

A standalone pipeline: its own config, its own venv (research/macro_shock/.venv),
and its own outputs under runtime/macro_shock/. It shares only data plumbing with
the rest of the repo (the candle lake loader and the transaction-cost model).
Orders go to Upstox: the sandbox by default, live only behind the gates in
live/broker.py. See README.md.
"""
from __future__ import annotations

from pathlib import Path

import yaml

TZ = "Asia/Kolkata"
PACKAGE = Path(__file__).resolve().parent
REPO = PACKAGE.parents[1]


def _merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        base[k] = _merge(dict(base.get(k) or {}), v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return base


def load_config(path: str | Path | None = None, overlays: list | tuple = ()) -> dict:
    """The default config, deep-merged with each overlay file in order
    (config/improvements/*.yaml are overlays)."""
    cfg = yaml.safe_load(Path(path or PACKAGE / "config" / "default.yaml").read_text())
    for o in overlays:
        op = Path(o)
        op = op if op.exists() else PACKAGE / "config" / "improvements" / f"{o}.yaml"
        cfg = _merge(cfg, yaml.safe_load(op.read_text()) or {})
    cfg["overlays"] = [str(o) for o in overlays]
    cfg["runtime"] = REPO / cfg["runtime_dir"]
    return cfg
