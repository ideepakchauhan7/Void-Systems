# Participant OI: continuous 2019–2025 coverage and timing audit

25 September 2026. **All 1,729 expected source reports are downloaded. The normalized panel contains 1,727 sessions, with two source defects quarantined. Historical publication timing and revision vintages remain unverified.** This completes the requested collection and timing investigation; it does not establish a profitable or point-in-time-certified strategy.

## Coverage

The frozen date list is the existing F&O contract panel's 1,729 unique sessions, 1 January 2019 through 31 December 2025. Each date has six contract rows in that panel, and its dates match the local cash-market archive exactly. This is reconciliation to the existing source calendar, not a new independent exchange-calendar certification.

| Year | Expected and downloaded sessions | Parsed sessions passing index-futures arithmetic |
|---|---:|---:|
| 2019 | 244 | 244 |
| 2020 | 250 | 250 |
| 2021 | 248 | 247 |
| 2022 | 248 | 248 |
| 2023 | 245 | 245 |
| 2024 | 246 | 245 |
| 2025 | 248 | 248 |
| **Total** | **1,729** | **1,727** |

`index_futures_counts.csv` has **6,908 rows**, one for each of four participant categories on each parsed session. It retains source hashes, first retrieval timestamps, full-table and futures-field status. Historical publication timestamps are blank; `point_in_time_verified` is false on every row. These counts are aggregate NSE index futures, not symbol-specific NIFTY positions or notional exposures.

There are **zero missing downloads**. The 19 September 2025 file initially returned 404, then succeeded on retry. The second official archive host also returned it with an identical SHA-256. It was not reclassified as a holiday or filled from an adjacent session. The collector supports a recorded fallback to that official host for 404s and verifies cached source URL/hash provenance.

## Data defects retained

| Date | Defect | Treatment |
|---|---|---|
| 8 June 2021 | Header gives only `Jun 08`, omitting the year. Both official archive hosts return the same incomplete header. | Raw file retained; excluded from normalized panel. The year is not silently inferred from the filename or HTTP metadata. |
| 22 February 2024 | An extra, unlabelled value `6850707` appears in the FII row after the 15 declared columns. | Raw file retained; excluded. Although the value equals that row's long-plus-short total, the audit does not invent a column definition or discard the value. |

Of the 1,727 parsed reports, **793 pass full-table arithmetic and 934 fail exact reconciliation**, with discrepancies of one or two contracts in options or combined totals. All 1,727 pass the narrower index-futures checks: nonnegative integer counts, participant sums and market long/short equality. The full-table failures remain attached to the rows. This is not a `RESEARCH_CLEAN` classification, a tolerance waiver or a promotion-gate change.

Three genuine formatting variations were handled in the shared parser: Indian/international grouping with zero-only decimal suffixes, spaces around date punctuation, and empty trailing CSV columns. Fractional/negative counts, unknown fields, nonempty extra columns, missing years and mismatched report dates still fail. Original bytes remain untouched. No forward fill or return-based exclusion was used; a later diagnostic must invalidate any input window crossing a quarantined session.

## Timing finding

**The public sources examined do not close historical point-in-time validity.** The detailed [timing evidence](TIMING.md) distinguishes the old FTP schedule, the currently linked specification, actual current-day availability and HTTP metadata.

Across all 1,729 sources, `Last-Modified` falls on the report's date in IST for 1,556 files and on a later date for **173 files**. One report dated 15 January 2024 carries a modification date of 15 January 2025. These are server modification timestamps, not a history of first release or proof of actual data revisions; they cannot recover original vintages. See `verification.json` for exact counts and examples.

The 25 September 2026 report was available by the recorded retrieval at **20:51:21 IST that day**. That is one observed availability bound, not a historical publication SLA. A two-session delay remains an assumption for a separately approved diagnostic and cannot certify original-vintage data.

## Decision and next boundary

The data-completion work is done, with the two explicit exclusions above. Further downloads of the same public archive will not establish historical first-publication times. Closing that issue needs original timestamped vintages or authoritative availability/revision evidence covering the test period. Prospective captures can support future evidence but cannot certify the past.

The existing [one-hypothesis proposal](../HYPOTHESIS_PROPOSAL.md) remains **unapproved and untested**. Formal positioning research would open a new family under MFT-016 and requires named approval. This audit examined no returns, changed no gates or runtime settings, issued no signals and left momentum's frozen forward specification untouched. It did not contact providers, buy data or create a recurring job.

## Verification and artifacts

The entire archive was reparsed offline. Source hashes, normalized values and all integrity verdicts matched; the online/offline normalized CSV hashes are identical. Runnable regression checks cover formatting, missing/duplicate dates, negative/fractional counts, source-host fallback, cache tampering and the separation of futures arithmetic from full-table cleanliness. Syntax checks also pass.

- `session_plan.json`: frozen sessions and the source F&O panel hash.
- `manifest.json`: explicit completeness flags, exclusions and code/data hashes. Download completeness is true; date/schema completeness, futures-series completeness and point-in-time validity remain false.
- `audit.json`: every source URL, timestamp, hash, parsed count and exact discrepancy.
- `index_futures_counts.csv`: normalized counts for 1,727 sessions; consult the manifest before use.
- `offline_audit.json`, `offline_manifest.json`, `offline_index_futures_counts.csv`: reproduction evidence.
- `verification.json`: annual counts, matching-panel hash and HTTP timestamp analysis.
- `../raw/`: original CSVs and per-file provenance, shared with the earlier bounded audit.
- `alternate_*.csv` and metadata: the second official host checks.
- `current_publication_observation.json`, `current_linked_EOD_FAO.pdf` and metadata: timing-source evidence.

Reproduce from the repository root:

```bash
PYTHONPATH=research:intelligence .venv/bin/python intelligence/agents/reports/participant_oi_feasibility_20260925/probe_sources.py --demo
PYTHONPATH=research:intelligence .venv/bin/python intelligence/agents/reports/participant_oi_feasibility_20260925/full_history.py --demo
PYTHONPATH=research:intelligence .venv/bin/python intelligence/agents/reports/participant_oi_feasibility_20260925/full_history.py --offline
```

Omit `--offline` for resumable collection. The two-worker collector reuses hash-checked sources and does not replace existing bytes. `verification.json` records this completed comparison; audit check timestamps change on reruns. Artifacts are local research evidence, not a registered or promoted strategy.
