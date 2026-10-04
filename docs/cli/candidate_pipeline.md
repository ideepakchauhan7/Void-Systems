# Candidate research adapter (Phase 7)

`mft pipeline run --name candidate_research [--max-per-bucket N]` adapts the existing candidate builder to an MFT run directory. MFT imports the builder functions in-process; it does not launch `infrastructure/ops/scripts/research_candidate_pipeline.sh`, whose direct invocation still writes canonical research outputs.

## Inputs and gates

The adapter reads the newest regular `alpha_feature_store_*.json` in `research/data/analytics/research/` (maximum 32 MiB and 100,000 symbol rows). It validates the feature-store date and schema, then requires:

1. Both current governing signals to permit alpha through `SystemService._quality`.
2. A date-matched quality report classified `RESEARCH_CLEAN` with `alpha_allowed: true`.

If either gate is unavailable or blocked, MFT writes the builder's quality-blocked report with empty candidate and experiment lists, and returns `BLOCKED`. Missing feature-store input returns `UNAVAILABLE`; malformed dates/schema or invalid limits return `BLOCKED`. `--max-per-bucket` is bounded to 1–100, default 25. There is no dirty-data override.

## Outputs and review boundary

All outputs are redirected under `runtime/mft/runs/<run_id>/`:

* `analytics/` candidate baskets and experiment plan
* `proposals/` promotion-gate report
* `signals/` complete review-only candidate payload
* `lake/` JSON lake snapshots, SQLite catalog, and lake manifest
* `pipeline.json` summary and the standard MFT manifest/event files

The adapter never writes canonical analytics, signal, proposal, or data-lake paths; never edits config; and never runs generated backtest commands. It checks each proposed runner strategy against the current engine factory. Unsupported strategies are marked `UNAVAILABLE_ENGINE_FACTORY` and their command lines are removed. `paper_enable_allowed` remains false. A completed run with unsupported experiments or no candidates returns `WARN`; failed data quality returns `BLOCKED` even though the blocked report is saved. The full `research_data` pipeline remains unavailable; only its run-local `universe`, `instrument_snapshot`, `option_static_chains`, `historical_ohlc`, and `alternative_research` stages are exposed. See [research_data_stage.md](research_data_stage.md).

## Validation scope

Tests create a temporary feature store and synthetic clean/partial quality signals, verify every adapter artifact is within the run directory, confirm unsupported strategy commands are removed, and check that partial quality produces no candidates. No live repository feature store or legacy pipeline script is run during implementation.
