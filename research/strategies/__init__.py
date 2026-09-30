"""Per-strategy pipelines (MFT-185).

The unit is the CELL: one frozen rule, one `alpha_name` (Head of Trading,
2026-09-30). Every cell has its own pipeline; cells are grouped into pool
folders only because a cell is deflated against the trials its pool ran.

A pool is one folder, `research/strategies/<slug>/strategy.json`:
  pools    the `study.strategy` labels whose documents are this pool's trials
           (a confirmation's label goes here too; it is pooled with its parent)
  studies  the study modules that emit those documents

Every cell is listed and rankable by its alpha_name without any file of its own.
A cell that passes the screen and is approved for forward testing gets a manifest,
`research/strategies/<slug>/cells/<alpha_name>.json`, declaring the rest of its
pipeline: universe, data-quality route, cost class, forward ledger, engine budget.
With a manifest, the cell's data quality is decided by its own route only.

Everything else is shared and imported, never copied: gate library
(intelligence/agents/research/alpha_candidate_ranker.py), costs (india_costs.py),
lake loaders, pit_panel. Study modules stay in research/data/research/ because the
a2mom forward holdout hashes them by path.

    python -m strategies list                 # pools, and every cell in them
    python -m strategies rank <slug>          # one pool's cells
    python -m strategies rank <alpha_name>    # one cell (deflated against its pool)
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_QUALITY_ROUTES = {"candidate_scoped_pit", "historical_lake"}


def load() -> dict[str, dict]:
    return {p.parent.name: json.loads(p.read_text()) for p in sorted(ROOT.glob("*/strategy.json"))}


def pools_for(slug: str) -> set[str]:
    return set(load()[slug]["pools"])


def slug_for_pool(pool: str) -> str | None:
    return next((slug for slug, m in load().items() if pool in m["pools"]), None)


def cell_manifests() -> dict[str, dict]:
    """alpha_name -> manifest (with `slug` added) for cells approved past the screen."""
    out = {}
    for path in sorted(ROOT.glob("*/cells/*.json")):
        if path.name.endswith(".dq.json"):
            continue
        manifest = json.loads(path.read_text())
        assert manifest["alpha_name"] == path.stem, path
        out[path.stem] = {**manifest, "slug": path.parent.parent.name}
    return out
