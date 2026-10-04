# TradingAgents paired experiment scorecard

The scorecard compares the adapter's `market_only` path with `bull_bear_review` on the exact same archived snapshot. It summarizes advisory outputs only; it is not a trading or promotion gate.

`run_market_review()` writes one immutable JSON artifact per invocation. Pass the same `case_id` for both conditions, and invoke it once with `bull_bear_review=False` and once with `bull_bear_review=True`. Keep the instrument, decision time, snapshot, quick/deep model versions, and prompt version fixed across the pair. The adapter records graph-construction-plus-propagation wall time. If no trustworthy cost measurement exists, leave cost null; the scorecard reports it as unknown rather than zero.

After runs and blinded review annotations are available, generate a report with:

```bash
.venv/bin/python -m intelligence.agents.research.tradingagents_experiment_scorecard \
  --run-dir intelligence/agents/reports/upstream_reviews/ta_eval_20261003 \
  --reviews intelligence/agents/reports/upstream_reviews/ta_eval_20261003/reviewers.jsonl \
  --output intelligence/agents/reports/upstream_reviews/ta_eval_20261003/scorecard.json
```

Each non-empty line in the reviewer file is an annotation:

```json
{"schema_version":1,"run_id":"<artifact experiment.run_id>","reviewer_id":"reviewer-1","rating":"Hold"}
```

The evaluator rejects non-advisory artifacts, mismatched source revisions, duplicate case/condition rows, and pairs whose snapshot, model, or prompt versions differ. It reports p50/p95 latency, measured cost totals by currency and cost coverage, timeout/schema-failure/abstention rates, raw pairwise reviewer agreement, model-to-unambiguous-reviewer-consensus agreement, and paired rating/abstention changes. It does not chance-correct agreement or infer missing measurements.

`PREPARATION_ONLY` means no live-model run was scored (for example, tests use fixture artifacts). `MEASURED` means the report contains live-model runs; it does not mean the sample is complete, statistically sufficient, profitable, or eligible for deployment. The CLI does not initiate model calls or market-data capture.
