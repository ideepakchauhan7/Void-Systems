"""Per-strategy pipelines (MFT-185).

A strategy is one folder, `research/strategies/<slug>/strategy.json`:
  pools    the `study.strategy` labels whose documents are this strategy's trials
           (a confirmation's label goes here too; it is pooled with its parent)
  studies  the study modules that emit those documents

Everything else is shared and imported, never copied: gate library
(intelligence/agents/research/alpha_candidate_ranker.py), costs (india_costs.py),
lake loaders, pit_panel. Study modules stay in research/data/research/ because the
a2mom forward holdout hashes them by path.

    python -m strategies list
    python -m strategies rank <slug>     # this strategy's documents only
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load() -> dict[str, dict]:
    return {p.parent.name: json.loads(p.read_text()) for p in sorted(ROOT.glob("*/strategy.json"))}


def pools_for(slug: str) -> set[str]:
    return set(load()[slug]["pools"])


def slug_for_pool(pool: str) -> str | None:
    return next((slug for slug, m in load().items() if pool in m["pools"]), None)
