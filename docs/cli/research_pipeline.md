# Phase 3 research pipeline and boundaries

## Current command path

1. `data sources list/show/validate` reads `source_registry.py`'s declarative dataset requirements. The collector implementation and its credentials must be checked separately.
2. `data ingest plan/run` uses a single concrete adapter, `data.research.intraday_backfill`, with dates, symbols and finite instrument/window/request caps. The plan invokes that adapter's offline resolver. A run writes the normal research lake and saves its summary under its run ID; it never changes execution mode or configuration.
3. `data quality check` calls `audit_session_data` for ticks or `audit_historical_lake` for a bounded candle window and instrument set. Its report is run-local and is **not** a governing `research_data_quality.json` promotion.
4. `data features build` calls the existing local-lake feature calculations only when the two governing quality signals are `RESEARCH_CLEAN` with `alpha_allowed=true`. Output stays in the run directory.
5. `universe build` calls `UniverseManager` with redirected run-local report, SQLite, lake and signal paths. Existing approved and paper scopes are only inspected by `show/validate`.
6. `research run` calls `rank_candidates` on one registered pool's existing evidence corpus. With `--execute-study`, the `a2_momentum` adapter first runs the existing PIT momentum study with an explicit panel end date and writes its evidence into the run directory. The ranker sees both new evidence and the full historical trial pool, so a remeasurement does not erase earlier trials. The ranking report is run-local, and a clean platform data gate is required. No paper or live deployment follows.
7. `backtest run` preflights the Python mirror of the C++ factory, then invokes the C++ replay runner for observe-only or paper diagnostics. These results are marked `DIAGNOSTIC_NO_ALPHA` and are excluded by `backtest_scorecard.py`'s alpha preflight.

The CLI run manifest records the code commit, worktree dirty state, config hash, command status and artifacts. The quality report records its thresholds and metrics; the feature snapshot records its as-of date and source-row coverage; the universe report records its input hash; the backtest run records replay/config hashes and summary. Runs are immutable by ID. The existing research modules remain authoritative for calculations.

## Missing adapters

- There is no generic connector registry or safe enable/disable action. Dataset requirements should not be mistaken for active collectors.
- Each registered strategy pool lists study modules with different input contracts. The current A2 adapter uses the PIT panel and an end date; it does not offer a universal arbitrary start/end window. Other pools still need bounded study adapters with exact cell/pool, data scope, feature definitions and universe fingerprint under the run ID.
- The C++ factory has no alpha strategy. Generated experiment names in old plans cannot be replayed as alpha. They fail the scorecard preflight; the diagnostic runner has no promotion path.
- Current quality signals block alpha. Clean tick and historical evidence plus the existing strategy, risk, paper and human review gates are required before later lifecycle phases.

## Script migration

Use `mft` for source discovery, bounded backfill planning, read-only quality inspection, run-local feature/universe artifacts, A2 PIT study evidence, existing-evidence ranking, and diagnostic replay. Keep other study-specific scripts and their wrappers until each has a tested adapter with explicit data scope and provenance. Keep report-promotion, strategy registration, paper session controls and live controls on their existing approval paths; no Phase 3 CLI alias should imply they are safe to invoke generically.
