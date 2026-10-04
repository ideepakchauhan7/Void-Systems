# Historical instrument lifecycle manifest

`instrument_lifecycle.py` validates a versioned exchange lifecycle manifest and derives expected daily sessions. The historical quality gate accepts it with `--lifecycle-manifest`; without the option, the existing audit behavior is unchanged. Supplying an invalid manifest rejects the audit, while a valid but incomplete universe mapping keeps it `PARTIAL`.

The manifest is a mapping layer over archived, authoritative evidence. It cannot infer an active interval from the first or last observed candle. The archived source file is required beside or below the manifest, and its SHA-256 must match. Dates use `YYYYMMDD`; interval end dates are inclusive.

Required manifest shape:

```json
{
  "schema_version": "void-instrument-lifecycle-v1",
  "source": {
    "name": "exchange source name",
    "version": "source or retrieval version",
    "retrieved_at": "2026-10-03T12:00:00+05:30",
    "evidence_file": "official-lifecycle-source.csv",
    "sha256": "<sha256 of the archived source file>"
  },
  "coverage": {"start_date": "20150101", "through_date": "20261001"},
  "universe_instrument_keys": ["NSE_EQ|<VOID instrument key>"],
  "sessions_by_segment": {
    "NSE_EQ": ["20261001"]
  },
  "instruments": [{
    "instrument_key": "NSE_EQ|<VOID instrument key>",
    "segment": "NSE_EQ",
    "mapping": {
      "status": "mapped",
      "source": "instrument mapping source",
      "version": "mapping version",
      "record_id": "mapping evidence row ID",
      "observed_at": "2026-10-03T12:00:00+05:30"
    },
    "active_intervals": [{
      "start_date": "20150101",
      "end_date": "20261001",
      "source_record_id": "listing interval evidence row ID"
    }],
    "suspensions": []
  }]
}
```

The example instrument key and hash are placeholders, not a usable source manifest. `universe_instrument_keys` is the reviewed target universe; any key without a lifecycle row is reported as unresolved. Session dates must come from the authoritative exchange calendar, including explicit evidence for holidays/closures, rather than from the observed candle set. Each instrument needs explicit active interval evidence and a source-backed mapping. Documented suspensions are excluded from expected sessions only when they fall inside an active interval.

Run a read-only daily audit with:

```bash
PYTHONPATH=research .venv/bin/python -m data.research.historical_data_quality_gate \
  --unit days --interval 1 --lifecycle-manifest /path/to/verified-lifecycle.json --no-write
```

The manifest and evidence file must first be archived and reviewed. Do not pass a partial source as complete coverage, and do not promote or rewrite the canonical quality signal as part of lifecycle validation.
