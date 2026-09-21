# Terminal holdings audit — 18 September 2026

[Certain] **The five largest remaining raw-book positions are fresh BE-series holdings blocked by the diagnostic's EQ-only exit rule.** They account for ₹11.32 lakh, or **93.55%**, of the ₹12.10 lakh terminal mark in the next-close / 4 bps scenario. The earlier description of this exposure as a broader survivorship problem was too strong. The saved reconciliation queue already flagged these BE names; this audit verifies the exchange rows, quantifies the distinction, and tests conditional recovery.

[Certain] All dates and prices below refer to the frozen archive ending **4 September 2026**, not current quotes. NSE defines BE as trade-for-trade with no transaction netting; it does not describe BE as a blanket prohibition on selling existing settled holdings. The model's decision to exclude every BE execution is a diagnostic policy, not an exchange rule. Sources: [NSE trade-for-trade review](https://www.nseindia.com/static/regulations/movement-securities-periodic-review), [NSE series legend](https://www.nseindia.com/static/market-data/legend-of-series).

| Holding | Last EQ observation | Next archive: BE | Terminal close | Raw residual | Implied shares | % terminal daily volume |
|---|---|---|---:|---:|---:|---:|
| STLTECH | 13 May 2026 | 14 May 2026 | ₹748.90 | ₹400,661.50 | 535 | 0.1810% |
| BLISSGVS | 2 July 2026 | 3 July 2026 | ₹671.00 | ₹214,049.00 | 319 | 0.0917% |
| DIACABS | 3 August 2026 | 4 August 2026 | ₹331.80 | ₹177,844.80 | 536 | 0.0467% |
| HFCL | 2 September 2026 | 3 September 2026 | ₹231.44 | ₹174,968.64 | 756 | 0.0172% |
| MTARTECH | 24 June 2026 | 25 June 2026 | ₹7,161.00 | ₹164,703.00 | 23 | 0.0103% |

[Certain] Each terminal row has the same mapped ISIN, a positive BE price and traded volume. Every implied quantity is whole. The last possible EQ purchase precedes the terminal date by at least two archived sessions; no modeled successor event grants these names. Those checks support an accounting sensitivity, but do not prove demat settlement, available buyers, order execution, or realizable liquidity. Implied shares are reconstructed as marked value divided by the terminal raw close, not taken from a broker ledger.

## Conditional recovery, not a new backtest

[Certain] The [protocol](protocol.json) fixed three haircuts before calculating recovery: 0%, 1%, and 5%. For each saved book, assume only these same five holdings can be sold at the terminal BE close less the haircut, ordinary per-scrip delivery costs, and the scenario's slippage. Write every other residual mark to zero. The table shows the resulting cash-equivalent CAGR; it does **not** record an order, change the saved ledgers, or establish realizable returns.

| Next-close / 4 bps | Raw | Risk-adjusted | Benchmark |
|---|---:|---:|---:|
| Original CAGR including all terminal marks | 28.00% | 26.45% | 16.26% |
| Write all terminal marks to zero | 26.59% | 24.82% | 15.64% |
| Recover selected five, 0% haircut plus fees/slippage | 27.91% | 26.16% | 15.87% |
| Recover selected five, 1% haircut plus fees/slippage | 27.89% | 26.14% | 15.86% |
| Recover selected five, 5% haircut plus fees/slippage | 27.84% | 26.09% | 15.85% |
| Selected five as share of terminal residual | 93.55% | 81.98% | 36.11% |
| Other marks written off in these sensitivities | ₹78,068.79 | ₹237,845.63 | ₹220,897.27 |

[Certain] Under the 5% haircut, the raw book has ₹1,075,615.59 of assumed gross proceeds, ₹1,782.10 of modeled sell costs including 4 bps slippage, and ₹1,073,833.50 of conditional net recovery. This is arithmetic under the stated recovery assumption, not an execution forecast. The complete output includes all nine parent books and all 27 recovery cases without selecting the best case.

[Certain] The remaining raw-book names without any terminal row are **MEGH (₹51,705.50)** and **JPASSOCIAT (₹25,622.96)**. The corresponding risk-adjusted names are **TATAMTRDVR (₹162,185.15)** and **INOXLEISUR (₹74,292.10)**. Absence from the terminal archive alone does not distinguish a merger, suspension, identifier change, or delisting. Small residuals in other names also remain separately visible. The benchmark has ₹215,108.62 of absent-row exposure, so it requires the same corporate-action work as the strategy books.

[Certain] One correction to the prior successor report: the 2,661 raw holding-days removed were **not all reclassified as blackout days**. The successor ledger separately records 71 raw blackout holding-days. Most of the reduction comes from recognizing successor holdings and permitting later EQ exits. The underlying saved numbers are unchanged.

## Decision and next test

[Certain] **Status remains BLOCKED.** This closes the classification question for the largest five residuals; it does not close settlement, execution, dividend, corporate-action, or quality gates. In particular, terminal recovery does not correct the historical holding path: an EQ-only replay may hold a BE stock beyond its intended exit and earn gains or losses the intended strategy would not have earned. A terminal-only improvement cannot be used as evidence of alpha.

[Likely] The next useful implementation is a separate, predeclared **sell-only BE replay** for existing settled inventory. It should keep entries and signals frozen, model settlement and successor delivery explicitly, carry inventory when exit evidence is insufficient, and show conservative fill/cost sensitivities across all books. Its purpose is to measure the artificial holding-duration effect. Buying BE stocks or selecting a favorable exit policy would be a different study.

[Certain] Verification: all nine books' category totals reconcile to their saved residual marks; all selected positions pass the declared whole-share, age and 1% daily-volume arithmetic screens; per-scrip fee and full-write-off self-checks pass; input hashes are unchanged. Original daily ledgers, code, config, quality signals and candidate rankings were not edited. Source rows, archive hashes, the complete classifications and calculations are in [audit.json](audit.json); [audit.py](audit.py) reproduces them.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=research:intelligence .venv/bin/python intelligence/agents/reports/momentum_validation_20260917/reconciliation/terminal_audit_20260918/audit.py
```
