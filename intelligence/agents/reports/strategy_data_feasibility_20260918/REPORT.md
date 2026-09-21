# Additional strategy data feasibility — 18 September 2026

[Certain] This audit found usable official samples beyond the local broker-history window. It establishes source feasibility, not a profitable strategy or a complete historical dataset. No strategy was promoted or activated.

[Likely] The next acquisition priority should be **NSE index-futures calendar spreads**, followed by **index-reconstitution flows**. These are distinct hypotheses in the supplied strategy catalogue and now have concrete source evidence. Momentum cleanup need not block their data research.

## Follow-up coverage audit completed

[Certain] The bounded audit now passes on **31 of 31 selected dates**, spanning every year from 2019 through 2025: the first three January dates present in the local cash-market archive for each year, plus the ten weekdays from 1–12 July 2024. All downloaded F&O files match the requested internal trading date and contain three distinct expiries each for NIFTY and BANKNIFTY, with positive closes. That gives 186 index-futures contract observations across 23 legacy and eight UDiFF files. Raw payloads and hashes are retained in `raw/` and `coverage_probes.json`.

[Certain] Both sides of the **8 July 2024 format transition** parsed successfully; the change is documented on the [NSE derivatives reports page](https://www.nseindia.com/all-reports-derivatives). No selected date returned an unresolved 404. The collector records a 404 as an unresolved archive gap, never as proof of a holiday.

[Certain] This checks short date blocks across seven years, **not seven years of continuous coverage**. Candidate January dates came from local CM filenames; this is not an independently certified F&O session calendar. No price continuity, fill quality, cost model, or profitability claim follows from this audit.

[Likely] The immediate next milestone is a complete, session-reconciled 2019–2025 NIFTY/BANKNIFTY contract panel. Then freeze one calendar-spread specification and run a net-cost diagnostic before expanding trials. Index-rebalance event collection remains the second research track.

Reproduce the bounded audit from the repository root:

```bash
PYTHONPATH=research:intelligence .venv/bin/python intelligence/agents/reports/strategy_data_feasibility_20260918/probe_sources.py --coverage
```

## What was actually obtained

[Certain] `source_probes.json` records source URLs, local filenames, byte counts and SHA-256 hashes. Five files were downloaded; ZIP contents were parsed, not merely checked for successful HTTP responses.

| Official sample | Verified contents | What this establishes |
|---|---|---|
| [NSE F&O, 2 January 2019](https://nsearchives.nseindia.com/content/historical/DERIVATIVES/2019/JAN/fo02JAN2019bhav.csv.zip) | 40,010 contract rows; NIFTY and BANKNIFTY each have three simultaneous futures expiries | Historical contract-level data exists well before the local broker window |
| [NSE F&O, 21 February 2025](https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_20250221_F_0000.csv.zip) | 40,227 contract rows; three expiries for each index, with lot-size fields in the newer schema | Both legacy and newer files can supply separate futures legs |
| [Index review, 18 February 2020](https://www.niftyindices.com/Press_Release/ind_prs18022020.pdf) | Dated constituent-change announcement | An original announcement can be retained as a point-in-time event source |
| [Index changes, 13 May 2020](https://www.niftyindices.com/Press_Release/ind_prs13052020.pdf) | Describes deferrals and revised review arrangements | Announcements cannot be reduced to a final membership list |
| [Index review, 21 February 2025](https://www.niftyindices.com/Press_Release/ind_prs21022025.pdf) | Dated constituent changes and effective dates | A second period of official event evidence is available |

[Certain] The runnable probe verifies archive trade dates against filenames, unique symbol/expiry rows, three expiries per index, and positive closing prices. These checks cover the sampled files only. Two trading dates do **not** prove continuous history, clean prices, executable spreads, or sufficient observations.

## Strategy-by-strategy decision

The evidence column describes tested sources. Research requirements and priority judgments are explicitly conditional.

| Strategy family | Source evidence and status | Remaining requirement | Decision |
|---|---|---|---|
| Index-futures calendar spread | **[Certain] Downloaded and parsed:** official 2019 and 2025 bhavcopies contain concurrent expiries | Continuous daily coverage; historical lot sizes and expiry changes; liquidity and margin history; costs for both legs; synchronized executable prices for execution validation | **[Likely] First acquisition priority.** Test whether a near/far residual after carry adjustment predicts subsequent spread changes |
| Index-reconstitution flows | **[Certain] Downloaded:** official dated announcements; amendment also verified online | Full announcement/revision registry; publication-time discipline; survivorship-safe symbol mapping, adjusted prices and tradability; adequate independent rebalance cycles | **[Likely] Second priority.** Test announcement-to-rebalance flows, with post-event reversal registered separately |
| Event-conditioned options volatility | **[Certain] F&O daily archives and an official historical order/trade subscription route exist** | Verify historical option quote reconstruction, synchronized option/underlying prices, event timestamps, contract changes, hedging costs and stale-price handling | **[Likely] Conditional research.** Daily archives permit screening; executable volatility evidence needs more |
| Sector/factor residual basket reversion | **[Certain] Identified in the supplied taxonomy; no additional dataset was downloaded for it here** | PIT sector/universe membership, corporate actions, tradable short legs, realistic turnover costs; distinct hypothesis from previously rejected pairs/reversal studies | **[Likely] Reserve candidate**, pending a genuinely different preregistered residual model |
| Order-book imbalance / market making | **[Certain] NSE lists historical order-and-trade data**, but no full depth history was obtained | Coverage and sequence completeness, order-book reconstruction, timestamps, queues and fill validation | **[Certain] Source identified, feasibility unverified.** Candles cannot replace these inputs |
| PEAD, fundamentals, news/NLP | **[Certain] Not independently source-tested in this audit** | Original publication timestamps, revisions, actual-versus-consensus vintages and corporate-event coverage | **[Likely] Keep conditional**, rather than declare unavailable or substitute current snapshots |
| Dealer, borrow and institutional-flow signals | **[Certain] Not independently source-tested in this audit** | PIT positioning/borrow history and a defensible mapping from published aggregates to the proposed signal | **[Likely] Low priority** until the signal is observable; open interest alone does not establish dealer direction |

[Certain] NSE's [historical data subscription page](https://www.nseindia.com/static/market-data/eod-historical-data-subscription) lists historical order-and-trade data and sample/specification links. This verifies a source route, not its coverage, price, entitlement, or suitability for a particular fill model. No subscription was purchased or vendor contacted. MCX is outside this audit.

## Two traps that change the experiment

[Certain] **A futures roll series is not a calendar-spread dataset.** The existing `research/data/research/futures_series.py` constructs an active-contract series. A calendar study needs near and far contracts alive on the same date. Daily closes may reflect different trading times, so their difference is a screening mark, not an executable two-leg fill.

[Certain] **Index-event revisions must remain time ordered.** The original February 2020 announcement scheduled the YESBANK/SHREECEM change for 27 March. The [16 March amendment](https://www.niftyindices.com/Press_Release/ind_prs16032020.pdf) accelerated it to 19 March, effective after the 18 March close. A backtest that uses the revised schedule before 16 March leaks future information. Announcement dates alone also do not establish intraday availability; use a conservative subsequent-session entry unless publication timing is verified.

## Concrete next experiment

1. **[Likely] Build and audit the daily contract panel first.** Target 2019–2025 initially; download with a missing-date manifest and preserve original files/hashes. Verify every required session and both archive schemas. Missing files must remain missing, never silently forward-filled.
2. **[Likely] Freeze a small calendar-spread hypothesis before reading its returns.** Use NIFTY as the primary market and BANKNIFTY as a separate replication. Specify expiry selection, carry inputs, entry lag, holding horizon, liquidity limits and the trial count in advance. Report gross spread P&L, all-leg costs, margin/capital denominator and exposure separately.
3. **[Certain] Keep execution claims gated.** Daily data can falsify an economic hypothesis; positive daily-close results still need synchronized quote or conservative delay evidence, cost stress, purged out-of-sample validation and the existing statistical/paper gates.
4. **[Likely] Build the versioned index-event registry alongside data collection.** Retain original and revised releases, avoid treating overlapping indices or amendments as independent events, and count independent rebalance cycles before spending effort on a backtest.

## Reproduce the source probe

From `/home/deepak/void-systems`:

```bash
PYTHONPATH=research:intelligence .venv/bin/python intelligence/agents/reports/strategy_data_feasibility_20260918/probe_sources.py
```

[Certain] Existing raw files are reused; missing files require network access. The probe is bounded to five samples. It is not a historical backfill, data-quality certification, or alpha test. `promotion_allowed` remains `false`.

## A9 primary result

[Certain] The complete source panel contains **1,729 sessions and 10,374 contract rows** from 2019–2025: 1,359 legacy sessions, 369 UDiFF sessions, and one separately preserved official contract-history API supplement for 30 March 2021. The default collector refuses to build a complete panel when a required source is absent.

[Certain] The preregistered A9 specification in `A9_PRIMARY_SPEC.md` produced 156 non-overlapping trades and was **REJECTED_PRIMARY**. At 2 bps slippage per fill, 12.21 bps of statutory charges plus 8 bps of slippage total **20.21 bps** per round trip on the one-leg denominator. Gross mean was below 1 bp, so costs dominate before any synchronized-quote penalty:

| Market | Era | Trades | Gross mean | Net mean | Net t-stat |
|---|---:|---:|---:|---:|---:|
| NIFTY | 2019–2022 research | 47 | +0.36 bps | −19.85 bps | −29.15 |
| NIFTY | 2023–2025 OOS | 29 | −0.06 bps | −20.26 bps | −20.72 |
| BANKNIFTY | 2019–2022 research | 44 | +1.16 bps | −19.05 bps | −17.23 |
| BANKNIFTY | 2023–2025 OOS | 36 | −1.84 bps | −22.05 bps | −18.32 |

[Certain] Exact gross/net statistics and the 4 bps-per-fill stress are in `a9_primary_diagnostic.json`; individual trades are in `a9_primary_trades.csv`. Per the frozen specification, no threshold, lookback, holding-period, or sign-flip rescue grid was run. This rejects the specified daily-close carry mean-reversion rule; it does not prove that every calendar-spread model is impossible.

[Certain] The follow-up [A7 source audit](A7_SOURCE_AUDIT.md) found that a full registry would still leave only about 22 scheduled NIFTY 50 review dates over 2015–2025. Treating constituent legs as independent would inflate the sample. No A7 backtest was run; the strategy remains structurally blocked under the current sample gate.

[Certain] The catalogue's next untested label is also stale: “A14 expiry-cycle effects” was later reused by the approved betting-against-beta family, and the corpus is frozen at 16 families. Running expiry-cycle effects now would require a fresh named hypothesis-family approval. The active evidence path therefore returns to the already-approved A2 long-only momentum candidates and their unresolved execution/accounting checks.
