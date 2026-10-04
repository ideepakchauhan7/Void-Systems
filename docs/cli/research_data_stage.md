# `research_data` isolated stages

The MFT CLI's Phase 8 work isolates bounded stages of the legacy research-data pipeline. It is separate from `docs/mft_readiness/MASTER_PLAN.md`, whose Phase 9 is gated live activation. The available local-only stages are:

```bash
./mft pipeline run --name research_data --stage universe
./mft pipeline run --name research_data --stage instrument_snapshot
./mft pipeline run --name research_data --stage option_static_chains
./mft pipeline run --name research_data --stage universe --dry-run
```

Two collector stages make bounded read-only network requests only when explicitly selected:

```bash
./mft pipeline run --name research_data --stage historical_ohlc --instrument-key 'NSE_EQ|INE002A01018' --days 5 --interval day
./mft pipeline run --name research_data --stage alternative_research --index-symbol NIFTY --equity-symbol RELIANCE
```

`historical_ohlc` accepts 1–5 unique keys present in the snapshotted instrument reference, a 1–7 day range, and a fixed interval allowlist; it uses at most two concurrent requests and the existing Upstox credential adapter. Credentials and response error bodies are never included in the result. `alternative_research` selects one allowlisted index and one allowlisted equity option-chain symbol; optional FII/DII and RSS collectors require `--include-fii-dii` and `--include-news`. Network outputs are written only to the run-local lake. Both stages remain review-only and cannot promote quality or enable alpha.

Each stage snapshots `research/data/reference_data/instruments.json` into the MFT run. The universe stage also snapshots `research/data/market_data/stats.json` when present. Inputs are redacted before persistence; linked inputs, files larger than 32 MB, more than 100,000 instruments, malformed rows, duplicate keys, and non-finite JSON numbers are refused. The `universe` stage builds its report, signal, SQLite catalog, and lake master. The `instrument_snapshot` stage invokes only the existing `InstrumentSnapshotCollector`, writing its reference snapshot to the run-local lake. The `option_static_chains` stage invokes only the existing local `OptionChainCollector`, writing static option-chain summaries to the run-local lake. Outputs are under:

```text
runtime/mft/runs/<run-id>/research_data/
```

The three local stages invoke no network clients or shell scripts. The two network stages contact only the selected collector sources; no shell scripts or broad legacy pipeline are invoked. The universe signal is run-scoped and is not the canonical `intelligence/agents/signals/research_universe.json`. Results are review-only; they do not permit alpha, paper enablement, or orders.

Running `pipeline run --name research_data` without `--stage` remains unavailable. The legacy full pipeline also writes a source registry, coverage reports, a dated pipeline status, and a shared signal after running local and network collectors. Those outputs and the unbounded multi-source collection path remain unavailable; they must not be inferred from these individually selected adapters.
