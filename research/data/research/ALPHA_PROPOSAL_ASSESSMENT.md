# Bounded alpha proposal assessment boundary

`alpha_proposal_batch.py` freezes allowlisted expressions and batch provenance.
`alpha_proposal_runner.py` interprets only the validated AST subset (no `eval`),
builds deterministic dollar-neutral cross-sectional targets, and runs VOID's
costed, purged walk-forward bar backtester. `alpha_proposal_assessment.py` links
the resulting evidence to the existing `alpha_candidate_ranker`.

The initial runner is deliberately a research prototype: it uses the OHLCV panels
provided by the caller, a fixed cross-sectional normalization, and a single
instrument cost class. It is not yet a family-specific economic hypothesis,
instrument-specific production study, or execution strategy. The AST operators
are `+`, `-`, `*`, `/`, unary signs, and `abs`, `log`, `rank`, `zscore`,
`rolling_mean`, and `rolling_std`; cross-sectional operations use the instrument
axis and rolling operations use prior bars with a full-window warm-up.

For a proposal to receive a scored assessment, its study must emit the ordinary
`data.research.bar_backtester` evidence document with:

```json
"proposal_provenance": {
  "batch_hash": "<frozen batch SHA-256>",
  "proposal_id": "<exact proposal_id>",
  "expression_sha256": "<SHA-256 of canonical expression>"
}
```

The existing ranker must then score that exact evidence file and include its current
`source_sha256` in the candidate row. The runner supplies this hash for older ranker
versions after the candidate verdict is written. The assessment helper checks the batch hash,
provenance, evidence path/hash, ranker source path, and current platform DQ status,
and writes a content-hashed evidence reference for review. A
ranker recommendation of `PAPER_TRADE` maps only to
`PAPER_ELIGIBLE_REQUIRES_REVIEW`; this helper never promotes a strategy or enables
execution.

If platform data quality is not `RESEARCH_CLEAN` with `alpha_allowed=true`, each
proposal is marked `BLOCKED_DATA_QUALITY`, even if supplied ranker artifacts claim
otherwise. Missing study or ranker artifacts remain pending. Expressions are never
passed to Python `eval` or compiled as executable code.

## Current integration limit

The runner refuses to backtest unless the supplied DQ report says
`RESEARCH_CLEAN` and `alpha_allowed=true`. The current platform DQ is `PARTIAL`,
so no real-data batch has been executed or promoted. Existing approved studies
have family-specific universes, point-in-time, cost, rebalance, and portfolio
construction rules; this generic prototype must not substitute for them. MFT-217
still needs clean-source coverage, explicit family semantics, ranker integration
against live VOID artifacts, and a reproducible full batch run before completion.
