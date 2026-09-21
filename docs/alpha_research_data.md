# Alpha Research Data System

VOID SYSTEMS collects a broad research universe but keeps the live/paper
execution universe intentionally small. The broad universe is for alpha
research, ranking, feature generation, and backtesting. The trading engine
should only consume explicitly promoted instruments from `config.yaml`.

## Daily Pipeline

Run the local/offline build from the current instrument master:

```bash
ops/scripts/research_data_pipeline.sh --offline
```

Run the full collector pass when network and credentials are available:

```bash
ops/scripts/research_data_pipeline.sh
```

Inspect the latest run and lake watermarks:

```bash
ops/scripts/research_data_status.sh
```

Inspect the institutional/corporate/macro/sentiment coverage contract:

```bash
ops/scripts/research_data_coverage.sh
```

Build the full-market instrument universe and batch files for all available
segments:

```bash
ops/scripts/research_all_universe.sh --requested-scope=all
```

Apply the safe active recording scope to `config.yaml` from that full universe:

```bash
ops/scripts/research_all_universe.sh --requested-scope=all --write-config-scope=tier_a
```

Record the complete universe through rotating paper/observe-only batches:

```bash
ops/scripts/full_universe_batch_recorder.sh \
  --scope=all \
  --duration-sec=60
```

For a quick first run or resume test:

```bash
ops/scripts/full_universe_batch_recorder.sh \
  --scope=all \
  --duration-sec=60 \
  --max-batches=5
```

Start the full-universe recorder as a detached market-hours process:

```bash
ops/scripts/start_full_universe_batch_recorder.sh \
  --wait-for-market-open \
  --scope=all \
  --duration-sec=60
```

Monitor it with:

```bash
ops/scripts/full_universe_batch_recorder_status.sh
```

Run a resumable institutional-flow, corporate-events, and macro smoke backfill:

```bash
ops/scripts/research_data_backfill.sh \
  --start=2026-05-01 \
  --end=2026-05-12 \
  --limit-windows=1 \
  --limit-days=5
```

Scale the same command to older ranges once the recent smoke output is clean.
The runner stores completion state in
`data/lake/catalog/backfill.sqlite`, so interrupted multi-year jobs can resume.

Run only the macro/economic adapters:

```bash
ops/scripts/research_data_backfill.sh \
  --mode=macro \
  --start=2026-05-01 \
  --end=2026-05-12 \
  --no-resume
```

Run only the sentiment/news adapter pass:

```bash
ops/scripts/research_data_backfill.sh \
  --mode=sentiment \
  --start=2026-05-01 \
  --end=2026-05-12 \
  --no-resume
```

Build the local alpha feature store from the latest lake partitions:

```bash
ops/scripts/research_feature_store.sh
```

Generate ranked alpha baskets, backtest experiment manifests, and a review-only
promotion gate from that feature store:

```bash
ops/scripts/research_candidate_pipeline.sh
```

Run the generated backtest manifests and produce a review-only scorecard:

```bash
ops/scripts/research_backtest_scorecard.sh --timeout-sec=60
```

The pipeline writes:

- `data/universe/research_universe_latest.json`
- `data/universe/all_market_universe_latest.json`
- `data/market_data/recording_batches/YYYYMMDD/{all,tier_a,tier_b,tier_a_b}/batch_*.json`
- `data/market_data/full_universe_live_ticks/YYYYMMDD/{all,tier_a,tier_b,tier_a_b}/batch_*/YYYYMMDD/ticks.jsonl`
- `agents/signals/research_universe.json`
- `agents/signals/research_all_market_universe.json`
- `data/universe/instrument_catalog.sqlite`
- `data/lake/catalog/catalog.sqlite`
- `data/analytics/research/data_requirements_registry.json`
- `data/analytics/research/data_coverage_latest.json`
- `agents/signals/research_data_coverage.json`
- `data/analytics/research/backfills/research_backfill_*.json`
- `data/analytics/research/alpha_feature_store_YYYYMMDD.json`
- `data/analytics/research/alpha_candidates_YYYYMMDD.json`
- `data/analytics/research/alpha_experiment_plan_YYYYMMDD.json`
- `data/analytics/research/alpha_backtest_scorecard_YYYYMMDD.json`
- `agents/proposals/alpha_candidates/promotion_gate_YYYYMMDD.json`
- `agents/proposals/alpha_candidates/backtest_scorecard_YYYYMMDD.json`
- `data/lake/catalog/backfill.sqlite`
- `data/lake/raw/options/static_chains/date=YYYYMMDD/chains.jsonl`
- `data/lake/raw/options/nse_index_chain_*/date=YYYYMMDD/snapshot*.jsonl`
- `data/lake/raw/options/nse_equity_chain_*/date=YYYYMMDD/snapshot*.jsonl`
- `data/lake/raw/alternative/fii_dii/date=YYYYMMDD/snapshot*.jsonl`
- `data/lake/raw/alternative/news_rss/date=YYYYMMDD/news*.jsonl`
- `data/lake/raw/features/alpha_feature_store/date=YYYYMMDD/snapshot_*.json`
- `data/lake/raw/features/alpha_candidate_baskets/date=YYYYMMDD/snapshot_*.json`
- `data/lake/raw/features/alpha_experiment_plan/date=YYYYMMDD/snapshot_*.json`
- `data/lake/raw/features/alpha_promotion_gate/date=YYYYMMDD/snapshot_*.json`
- `data/lake/raw/features/alpha_backtest_scorecard/date=YYYYMMDD/snapshot_*.json`
- `data/lake/normalized/ohlc/day/date=YYYYMMDD/ohlc_day*.jsonl`
- `data/lake/normalized/features/alpha_market_daily/date=YYYYMMDD/snapshot_*.jsonl|parquet`
- `data/lake/normalized/features/alpha_symbol_daily/date=YYYYMMDD/snapshot_*.jsonl|parquet`
- `data/analytics/research/research_data_pipeline_YYYYMMDD.json`

## Universe Tiers

- Tier A: live tick/L2 recording and paper-candidate pool.
- Tier B: research collection pool for OHLC, options, news, macro, FII/DII joins.
- Tier C: catalog-only archive until promoted by liquidity, event activity, or research value.

## Data Scope

The universe manager classifies and ranks:

- NSE cash and BSE cash
- ETFs and index-arb instruments
- Index futures and options
- Stock futures and options
- Commodity derivatives
- Currency derivatives
- Indices and macro indicators

The full-market universe is used as the research source of truth. Direct live
WebSocket subscription to every instrument is intentionally not enabled in one
shot; the all-market recorder uses generated batch files, while `config.yaml`
can safely carry the active Tier-A set for today’s paper session.

The full-universe batch recorder creates a temporary paper config for each
batch, sets `observe_only=true`, keeps live execution disabled, and records
ticks into per-batch folders. It writes its manifest to
`runtime/full_universe_batch_recorder/*/manifest.json` and
`agents/signals/full_universe_batch_recorder.json`.

The data-requirements registry tracks all broader alpha inputs:

- Institutional flow: FII/DII cash, FII derivatives, long/short ratios, mutual
  fund flows, promoter pledging, bulk/block deals, insider activity.
- Corporate events: earnings dates/results/surprises, revenue/PAT growth,
  dividends, splits/bonus/rights, board meetings, M&A, promoter activity,
  AGM/EGM dates.
- Macro/economic: RBI policy, CPI/WPI/IIP/GDP/PMI/GST/trade deficit, INR/USD,
  G-Sec yields, credit spreads, crude/gold, Fed/NFP/US CPI.
- Sentiment/news: NSE/BSE filings, SEBI orders, market news, analyst actions,
  management guidance, social/search trends, Economic Survey, Union Budget.

The first backfill runner handles:

- NSE participant derivative archives for FII OI/volume history.
- Locally derived FII index-futures net, FII options net, and FII long/short ratio.
- NSE bulk/block-deal windows.
- NSE corporate results, corporate actions, board meetings, and announcement
  windows.
- Keyword-derived promoter pledging/trades, M&A news, AGM/EGM, and earnings-date
  candidate datasets from collected corporate windows.
- Promoter-pledging endpoint probes, SEBI RSS ingestion for order/circular/insider
  headline monitoring, and AMFI monthly-index discovery for mutual-fund flow
  backfill planning.
- Current-day NSE bulk/block large-deal snapshots as a safe live source while
  the historical large-deal endpoint path is retried/refined separately.
- RBI homepage snapshots for repo rate, INR/USD, and listed G-Sec yields.
- RBI/Fed/BLS RSS ingestion for monetary-policy and US macro event streams.
- Discovery indexes for MOSPI CPI/IIP/GDP, WPI release archives, and Commerce
  trade-release pages so downstream adapters can resolve dated PDFs/files.
- Derived RBI MPC-minutes rows from the collected RBI policy feed.
- PIB release-index discovery for monthly India foreign-trade / trade-balance
  releases.
- EIA Brent daily spot rows parsed from the official historical table.
- IBJA benchmark gold snapshots for 999/995/916/750/585 purity with the
  current 30-day archive link carried forward when present.
- A transparent RBI rate-spread proxy dataset:
  nearest-10Y G-Sec yield minus policy repo rate, kept separate from a true
  corporate credit-curve adapter.
- Sentiment source alignment for NSE corporate announcements and SEBI
  order/circular RSS, plus BSE recent corporate-announcement snapshots from
  the public mobile corporates surface.
- Research-facing sentiment feature summaries written to
  `data/analytics/research/sentiment_feature_snapshot_YYYYMMDD.json` and
  `agents/signals/research_sentiment_features.json`.
- A research-only alpha feature store built from the latest lake state:
  `data/analytics/research/alpha_feature_store_YYYYMMDD.json`,
  `agents/signals/research_alpha_features.json`, market-level factor snapshots,
  and symbol-level event rankings for downstream alpha screening/backtests.
- A review-only alpha candidate pipeline that ranks event baskets, emits
  `backtest_runner` experiment manifests, and records a paper-promotion gate
  requiring positive after-cost results across multiple windows before any
  config or paper-mode change is discussed.
- A scorecard runner that executes supported local backtests, parses
  `summary.json`, applies per-experiment acceptance thresholds, and keeps all
  outcomes advisory. Failed or blocked experiments are reported as research
  status, not runtime trading faults.

The static option-chain collector builds CE/PE chains by underlying, expiry,
strike, segment, and instrument key. Dynamic pricing, tick, and OHLC collectors
then join onto those chain definitions.

## Safety

The research pipeline does not place orders, call kill switch endpoints, reload
trading config, or mutate the running paper engine. It writes research artifacts
only.

Data-lake files are immutable per run. If an API has a bad minute, that failed
run does not overwrite the previous successful artifact; consumers should read
the latest dataset watermark from `data/lake/catalog/catalog.sqlite`.
