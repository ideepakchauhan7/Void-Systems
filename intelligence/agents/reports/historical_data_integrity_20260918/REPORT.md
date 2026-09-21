# Historical Daily Candle Integrity

Status: **BLOCKED_DATA_CONTAMINATION**

Scanned 4,291,838 rows across 2,442 NSE equity datasets.
Confirmed 97,405 vendor rows before any NSE history for 385 instruments.
Flagged another 33,159 rows across 36 instruments where an older same-symbol entity exists; those remain blocked pending corporate-action identity proof.

The alpha quality signal remains blocked. Existing derived files were not deleted or promoted.

## Largest confirmed violations

| Symbol | Instrument | NSE first trade | Rows | Vendor date range |
|---|---|---:|---:|---|
| VGL | NSE_EQ|INE273D01027 | 2025-12-01 | 2,534 | 2015-09-01 to 2025-11-28 |
| GVT&D | NSE_EQ|INE200A01026 | 2025-01-06 | 2,311 | 2015-09-01 to 2025-01-03 |
| KERNEX | NSE_EQ|INE202H01019 | 2024-03-11 | 2,050 | 2015-09-01 to 2024-03-07 |
| SIL | NSE_EQ|INE173A01025 | 2024-03-11 | 2,037 | 2015-09-01 to 2024-03-07 |
| RUCHINFRA | NSE_EQ|INE413B01023 | 2024-03-26 | 2,032 | 2015-09-01 to 2024-03-22 |
| KALYANIFRG | NSE_EQ|INE314G01014 | 2024-02-22 | 1,961 | 2015-09-02 to 2024-02-21 |
| BETA | NSE_EQ|INE351Y01019 | 2025-11-24 | 1,812 | 2017-10-12 to 2025-11-21 |
| SHRIPISTON | NSE_EQ|INE526E01018 | 2023-05-22 | 1,644 | 2016-06-09 to 2023-05-19 |
| TNTELE | NSE_EQ|INE141D01018 | 2023-11-22 | 1,603 | 2015-09-01 to 2023-11-21 |
| ADL | NSE_EQ|INE0CHO01012 | 2024-03-11 | 1,551 | 2015-09-01 to 2024-03-07 |
| VEEDOL | NSE_EQ|INE484C01030 | 2021-10-18 | 1,512 | 2015-09-01 to 2021-10-14 |
| WIPL | NSE_EQ|INE215F01023 | 2024-04-22 | 1,467 | 2017-04-18 to 2024-04-19 |
| RMDRIP | NSE_EQ|INE219Y01026 | 2025-07-30 | 1,445 | 2017-10-04 to 2025-07-29 |
| HAVISHA | NSE_EQ|INE293B01029 | 2024-04-23 | 1,402 | 2018-04-12 to 2024-04-22 |
| GUJRAFFIA | NSE_EQ|INE610B01024 | 2024-04-29 | 1,331 | 2017-12-13 to 2024-04-26 |
| ANTGRAPHIC | NSE_EQ|INE414B01021 | 2022-08-23 | 1,310 | 2015-09-02 to 2022-08-22 |
| INNOVANA | NSE_EQ|INE403Y01018 | 2024-12-17 | 1,308 | 2017-12-12 to 2024-12-16 |
| REGENCERAM | NSE_EQ|INE277C01012 | 2024-03-13 | 1,268 | 2015-09-01 to 2024-03-12 |
| THOMASCOTT | NSE_EQ|INE480M01011 | 2023-02-22 | 1,251 | 2015-09-03 to 2023-02-21 |
| MODIRUBBER | NSE_EQ|INE832A01018 | 2024-03-11 | 1,246 | 2018-06-20 to 2024-03-07 |
| SOLEX | NSE_EQ|INE880Y01017 | 2025-10-08 | 1,233 | 2018-02-05 to 2025-10-07 |
| THEJO | NSE_EQ|INE121N01019 | 2023-10-10 | 1,199 | 2016-01-11 to 2023-10-09 |
| GICL | NSE_EQ|INE947T01022 | 2026-03-23 | 1,086 | 2016-10-19 to 2026-03-20 |
| KOTYARK | NSE_EQ|INE0J0B01017 | 2026-03-12 | 1,082 | 2021-11-02 to 2026-03-11 |
| TARACHAND | NSE_EQ|INE555Z01020 | 2024-04-16 | 1,039 | 2018-03-23 to 2024-04-15 |

## Repair control

`intraday_backfill.py` now clips each NSE equity request to its independently observed first-trade date and blocks malformed, pre-listing, or out-of-window vendor rows before any write. Ambiguous predecessor histories fail closed.

A clean rebuild must replace the affected derived dataset files before the historical quality gate is rerun.

## Counterfactual gate result

Excluding all 130,564 rows before the independently observed entity start raises day coverage from 0.9628 to 0.9870, but the unchanged 0.99 research threshold still fails. Classification remains `PARTIAL` and `alpha_allowed` remains false.

Comparing the filtered vendor lake directly with instrument-specific NSE bhavcopy observations also fails: 84,140 official instrument-days are missing and 230,723 vendor instrument-days do not match the mapped NSE entity. Therefore a date filter alone cannot make this lake research-clean, and no canonical signal was promoted.
