# Upstream research reuse

`third_party/UPSTREAMS.md` records the immutable source pins and licenses. These
VOID-owned entry points keep upstream execution behind data and authority gates:

- `tradingagents_void_adapter.py` accepts a JSON snapshot, validates quality,
  identity, expiry, timestamps, and causal bar availability, then temporarily
  routes the upstream market analyst's tools to that snapshot. It runs only a
  market analyst and the upstream advisory debate on a loopback Ollama endpoint.
  A bad snapshot writes a `REVIEW` artifact without loading the upstream graph.
- `ppo_budget_env.py` models validated strategy sleeves. Observation row `t`
  selects budget multipliers for the next return interval `t`; rewards are log
  changes in net equity. Input sleeve returns include their own fill-level costs;
  the optional bps charge is only for changes in controller allocation. Each
  observation includes causal portfolio-state values and missingness, and every
  proposed budget requires a full-book feasibility callback; a failed check
  retains the prior budget. `project_budget` caps each sleeve and total book.
- `ppo_budget_training.py` has no import-time training. It trains the preregistered
  5-seed, 2-learning-rate CPU grid only when explicitly called. Training data,
  validation, and untouched forward holdout must be supplied as separate frozen
  partitions; `purged_chronological_split` supplies separated train, inner
  validation, outer, and final holdout indices. Policy archives are hash-checked,
  and a frozen risk-policy hash is recorded and checked during validation.

## Snapshot contract

The adapter expects `schema_version: 1`, `instrument`, timezone-aware
`decision_time` and `expires_at`, `instrument_type: equity`, one supported
`horizon`, `quality_state: RESEARCH_CLEAN`, scoped `quality_evidence`, SHA-256
`source_hashes`, `feature_snapshot_id`, a non-empty list of timestamped OHLCV
`bars`, and a `features` object. Every bar must be available by
`decision_time`. The caller must include event availability/revision evidence
in feature lineage; the adapter does not make publication timestamps tradable
by assumption.

The current adapter is a research integration for archived equity-style OHLCV
snapshots. Futures contract/roll accounting and executable options quote and
multi-leg accounting remain separate instrument-ledger work and are not implied
by this adapter. The upstream sentiment agent fetches live StockTwits/Reddit
data, so it is deliberately not selected; use VOID's already-causal sentiment
features in the PPO/environment inputs instead.

The RL source's original `train_model.py` is intentionally never imported: it
loads data and trains at module import, and its original environment trades at
the same close and rewards sale proceeds. The VOID wrapper reuses the SB3 PPO
API and candidate-grid approach while keeping the pinned source unchanged.

## Dependency gate

The project interpreter is `.venv/bin/python` with exact NumPy/Pandas pins. The
upstream RL requirements request Pandas 2.2.3 and older Torch/SB3/Gymnasium
versions, so VOID uses the current CPU-only compatible set pinned in
`intelligence/agents/requirements.txt`: Gymnasium 1.1.1, SB3 2.6.0, and Torch
2.6.0+cpu. The complete existing requirements set resolved without changing any
VOID pin. Install through the official PyTorch CPU index and PyPI in the same
`.venv`; do not create a second environment. With `uv`, run this command; the
exact `torch==2.6.0+cpu` pin selects the intended CPU build from the alternate
index:

```sh
uv pip install --python .venv/bin/python --index-url https://pypi.org/simple \
  --extra-index-url https://download.pytorch.org/whl/cpu --index-strategy unsafe-best-match \
  -r intelligence/agents/requirements.txt
```
