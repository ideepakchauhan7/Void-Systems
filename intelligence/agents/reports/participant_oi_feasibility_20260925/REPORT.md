# NSE participant positioning: source feasibility audit

> Follow-up completed: [continuous 2019–2025 coverage and timing audit](continuous_2019_2025/REPORT.md). The figures below describe the earlier 67-date sample; the shared raw directory now includes the full collection.

25 September 2026. **Conditional go for completing the data; no-go for a point-in-time-certified backtest.** This is a source audit, not an alpha study. No returns were examined, candidate documents emitted, families registered, or runtime settings changed.

## Verified result

| Check | Observed result |
|---|---|
| Frozen sample | 67 dates requested; 66 public CSVs downloaded |
| Sample range | 2 January 2012 through 24 September 2026; **not continuous coverage** |
| Internal dates, schema, participants and nonnegative integer counts | All 66 downloaded files passed |
| Index-futures long/short counts | Participant sums and market long/short equality passed on all 66 files |
| Entire table arithmetic | 37 passed; 29 failed exact reconciliation in options or cross-product totals |
| Discrepancy size | Every observed discrepancy was one contract; the cause is unverified and nothing was corrected or tolerated away |
| Missing source | 3 January 2011 returned HTTP 404; this establishes neither a holiday nor the archive's start date |
| Schema variation | Four raw header variants; `CLIENT_TYPE` versus `Client Type`, whitespace, title quoting and date punctuation vary |
| Historical publication time and revision vintages | Unverified |
| Verification | Parser regression passed; all 66 cached files reproduced the online audit's parsed values, hashes and integrity verdicts offline |

The plan uses the first three locally archived cash-market sessions of each year from 2015–2025, plus blocks around March 2020, July 2024, March 2025 and September 2026. The 2015 block begins in June because that is where the local calendar starts. Five explicit boundary/recent probes supplement it. The cash-market calendar is a sampling aid, not an independently certified F&O calendar. No missing download is silently called a holiday. The July block surrounds the *bhavcopy* schema transition; it does not presume that participant OI changed format on that date.

The index-futures finding is a **field-level consistency observation**, not a waiver of the 29 full-table failures or a `RESEARCH_CLEAN` classification. The complete report is retained with each exact discrepancy.

## The timing issue that matters

The official [NSE post-trade technical specification](https://archives.nseindia.com/content/press/EOD_FAO.pdf), dated 3 January 2013, lists participant OI at approximately **16:22 on the next day** on PDF page 6. This is an old FTP-service schedule, not verified current public-website timing. It directly prevents us from assuming that every historical report was available before the next session's open.

The CSV contains its observation date but no publication or revision timestamp. The 2 January 2012 sample's HTTP `Last-Modified` is 17 January 2019; that could reflect migration or another server operation, and cannot recover the original publication. The 24 September 2026 sample has a same-day `Last-Modified` of 13:33:02 UTC (19:03:02 IST), but our first retrieval was on 25 September. Neither header proves first availability or preserves earlier versions.

**A two-session lag is a conservative diagnostic assumption, not proof of point-in-time validity.** Any historical predictive screen must declare that limitation. A clean candidate would still need historical availability/vintage evidence or enough prospectively timestamped observations. This audit found no primary-source guarantee of current public-website publication timing.

## What the data can and cannot represent

- The report contains contract counts by Client, DII, FII and Pro, aggregated across index futures, stock futures and options. It has no index symbol, expiry, strike, lot size, notional or option delta.
- FII index-futures positioning can be tested as a broad market predictor. It cannot be described as exact NIFTY positioning, cash investment flow or dealer gamma.
- Changes can reflect expiry, roll, changing contract sizes or changing product composition. A normalized long/short ratio reduces scale dependence but does not remove these effects.
- A position change is not signed executed volume, and an institutional short can hedge another asset. Institutional activity is not automatically informed direction.
- OI and participant volume are separately listed on the current [NSE derivatives reports page](https://www.nseindia.com/all-reports-derivatives). This audit downloaded **OI only**; it did not verify the volume archive.

## Recommended next bounded step

Complete a session-reconciled **2019–2025 OI panel**, aligned to the already assembled F&O contract panel, and retain an explicit missing-date manifest. Keep full-table defects visible and evaluate only the predeclared futures fields. Establish publication/vintage limitations before choosing a historical entry timestamp. This is data work; no return inspection is needed.

The [single-hypothesis proposal](HYPOTHESIS_PROPOSAL.md) asks whether a five-session increase in normalized FII index-futures positioning predicts subsequent five-session NIFTY excess returns after a two-session lag. It is **review-only and untested**. Approval under MFT-016 is required before formal research in a new family; the operator's instruction for this bounded feasibility audit did not approve a seventeenth family. No threshold, sign-flip or parameter grid is proposed.

The existing momentum forward specification remains untouched. No schedule, observer run, trading control or data-quality signal was changed.

## Evidence and reproduction

- `sample_plan.json`: frozen date list and selection reasons.
- `audit.json`: URLs, retrieval timestamps, HTTP metadata, SHA-256 hashes, normalized counts and exact integrity failures for every requested date.
- `raw/`: 66 original CSVs, individual provenance metadata, and the official timing PDF plus its hash.
- `offline_audit.json`: independent cached reparse, with the uncached 2011 probe still unresolved.
- `summary.json`: bounded verdict, verification counts and hashes binding this report's audit, sample plan and script.
- `probe_sources.py`: stdlib acquisition/parser with the repository JSON writer and calendar helper. No new dependencies.

From the repository root:

```bash
PYTHONPATH=research:intelligence .venv/bin/python intelligence/agents/reports/participant_oi_feasibility_20260925/probe_sources.py --demo
PYTHONPATH=research:intelligence .venv/bin/python intelligence/agents/reports/participant_oi_feasibility_20260925/probe_sources.py --offline
```

Omit `--offline` to retry unavailable sources; existing CSVs are reused and hash-checked, not silently replaced. Rerunning the audit changes its check timestamps; `summary.json` binds the original completed run and must be regenerated before claiming it describes another run. This directory is local audit evidence, not a committed or promoted strategy result.
