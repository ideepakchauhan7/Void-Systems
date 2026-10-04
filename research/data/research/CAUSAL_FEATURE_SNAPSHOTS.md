# Causal event snapshot boundary

causal_snapshot_pipeline.py is the callable boundary for the approved local
event datasets. It reads the latest captured rows from:

- normalized NSE announcements
- normalized BSE and SEBI filings
- captured news RSS

The caller supplies the decision timestamp separately for each requested
horizon. DEFAULT_HORIZON_TTLS covers 5m, 15m, 60m, and 1d snapshots. The
pipeline writes an immutable analytics JSON artifact and a cataloged
features/causal_event_snapshots data-lake record. It does not publish a trading
signal or call any execution interface.

Example integration:

```python
from datetime import datetime, timezone
from data.research.causal_snapshot_pipeline import run_causal_snapshot_pipeline

decision = datetime.now(timezone.utc)
snapshots, analytics_path, lake_write, source_counts = run_causal_snapshot_pipeline(
    decision_times={horizon: decision for horizon in ("5m", "15m", "60m", "1d")}
)
```

The source adapter admits a row only when it has a timezone-aware publication
timestamp and a captured receipt time (received_at or the existing
collected_ns). For the current capture format, collected_ns is recorded when
the parsed row is assembled, so it is used as the conservative bound for both
receipt and processing completion. Date-only filing fields are rejected because
midnight conversion would falsely imply intraday availability. A BSE
published_display may be parsed as India Standard Time because it is an
exchange-local display field.

Current event captures do not consistently provide numeric sentiment scores
or validated instrument identifiers. The adapter therefore leaves sentiment
missing unless a source row carries a numeric score; keyword/theme counts are
not relabeled as sentiment. Instrument-scoped snapshots exclude unmapped rows.
No company-name-to-instrument resolver is included. Use market-wide snapshots
or add a reviewed source-specific mapping before creating instrument-scoped
snapshots.

The adapter reads only the latest local file per dataset using the existing
backfill loader. It does not fetch or rewrite sources, recover historical
receipt/processing times, infer late-arrival histories from publication dates,
or claim that retrospective source rows were available at past decisions.
Consequently, historic rows without captured timing evidence are omitted and
must remain diagnostic. Prospective capture coverage and instrument mapping
need separate evidence before snapshots can support strategy evaluation.
