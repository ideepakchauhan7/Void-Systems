# MFT-241 dividend announcement → ex-date PIT audit

**Decision (2026-10-11): no registration request.** This read-only audit narrows ex-date availability to conservative, timestamped announcement matches. It does not establish a tradable edge. No prices, returns, P&L, candidate signal, or orders were read or generated.

## Sources and match rule

The [reproducible audit](mft-241-dividend-pit-2026-10-11/audit.py) reads 44 local quarterly NSE corporate-action JSONL files, 3,954 backfilled announcement Parquet windows from the `date=20261010` snapshot, and `research/data/lake/reference/pit_panel/turnover.npz`. The [event-level output](../../../research/data/analytics/research/mft241_dividend_pit_audit_20261011.json) records source hashes, exact symbol+ISIN, per-share payout amounts, announcement sequence IDs, first *detected* exchange dissemination timestamp, latest full-payout-known timestamp, first subsequent PIT session, and ex-date. Historical timestamp metadata is treated as IST; its presence does not prove the data was retrievable by our system at that time.

The match requires the same explicit rupee-per-share amount set and any stated interim/final/special type on one issuer announcement date, within 120 calendar days and after the preceding ex-date. The entry ceiling is the first PIT panel session **after the full payout was known**, strictly before ex-date. The prior-60-session top-500 mean rupee-turnover screen is a liquidity proxy, not an executable-size or SSF test. We exclude revised/cancelled ex-date wording, dividend updates/cancellations, another dividend filing within the window, a nearby ex-date with the same amount, earlier matching dividend text in another filing category, and intervening revision-like dividend, record-date or book-closure filings. These conservative filters can discard valid events; they do not prove all surviving identities.

| Ex-date year | Raw dividend events | Prior-60-session liquid proxy after amount parse | Unique amount/date group | Surviving stock events | Distinct announcement dates | Distinct ex-dates |
|---|---:|---:|---:|---:|---:|---:|
| 2016 | 1,114 | 301 | 0 | 0 | 0 | 0 |
| 2017 | 1,123 | 376 | 0 | 0 | 0 | 0 |
| 2018 | 1,146 | 371 | 0 | 0 | 0 | 0 |
| 2019 | 1,171 | 460 | 0 | 0 | 0 | 0 |
| 2020 | 1,013 | 433 | 11 | 7 | 7 | 5 |
| 2021 | 1,229 | 465 | 59 | 41 | 35 | 37 |
| 2022 | 1,361 | 478 | 217 | 180 | 55 | 72 |
| 2023 | 1,460 | 495 | 163 | 117 | 73 | 77 |
| 2024 | 1,524 | 497 | 168 | 105 | 63 | 68 |
| 2025 | 1,620 | 526 | 295 | 257 | 88 | 109 |

The complete timestamp-coverage period 2021–2025 has **700 stock events on 314 distinct announcement dates and 363 distinct ex-dates**. The full 2016–2025 matched total is 707 events; 2016–2019 have no `exchdisstime` on dividend filings, and only 103 of 934 such filings in 2020 have it. An earlier availability-only scope counted 4,693 liquid-proxy ex-date events across 1,453 ex-dates; those are not validated announcement matches. Even 314 is a date-level *ceiling*: correlated issuers, market regimes, purge gaps and chronological validation can reduce independent observations further.

## MFT-193 power and cost gate

Using `deflated_gate_power` in `intelligence/agents/research/alpha_statistics.py`, n=314 announcement dates, 62.8 dates/year over five years, and required P=0.95:

| Illustrative annual SR0 | Power if true annual net IR = 0.5 | Power if true annual net IR = 0.8 |
|---:|---:|---:|
| 0.00 (optimistic new-family floor) | 29.75% | 55.46% |
| 0.05 (sensitivity only) | 7.78% | 22.66% |
| 0.10 (sensitivity only) | 1.04% | 5.06% |

No SR0 row is a frozen family ruling. Power above 20% in an optimistic cell does not clear registration while independence, family pool, and edge are unverified. The configured NSE equity-delivery cost is **24.60812 bps** for a ₹1 lakh cash buy/sell round trip. MFT-239's proposed 2× hurdle would require **≥49.21624 bps gross** before spread and impact; it is a proposal, not a binding gate. The [Indian cash-dividend announcement study](https://research.iimb.ac.in/fac_pubs/20/) reports a brief announcement reaction, but supplies no quantified announcement-to-ex-date gross run-up that clears this hurdle. There is no source-backed cost-covering prior and no return estimate here.

## Checks and remaining limit

The audit completed with source hashes and an assert-based self-check for all retained events' identities, sequence IDs, timestamp order, and pre-ex-date sessions; sampled matched filings supported payout amounts, and known record-date revision cases were excluded. Exchange backfill timing, malformed text, missing or hidden revisions, order-book depth, and actual fill cost remain unverified. This is a source-identity ceiling for possible later research, **not a candidate or promotion**.
