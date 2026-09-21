# Conditional dividend reconciliation — 18 September 2026

[Certain] **Gross dividend credit raises every book's return but slightly weakens momentum's excess return.** In the conservative next-close / 4 bps / 0.25%-participation case, raw annualized mean monthly excess falls from **9.65% to 9.49%**, while risk-adjusted excess falls from **8.26% to 8.11%** because the broad benchmark receives a larger proportional benefit.

[Certain] The replay credits only a single deduplicated NSE action with one explicit rupee-per-share amount and whole pre-ex-date shares. Ambiguous, revised, canceled, percentage-only, duplicate, mixed-action and fractional records receive zero. A non-spendable gross receivable enters NAV on ex-date and becomes cash on the first archived session at least 30 calendar days later; this is a declared proxy because the action archive lacks issuer payment dates.

| Next-close / 4 bps / Case B | Raw | Risk-adjusted | Benchmark |
|---|---:|---:|---:|
| CAGR before dividend credit | 27.02% | 25.73% | 16.11% |
| CAGR with conditional dividend credit | **27.77%** | **26.47%** | **16.98%** |
| CAGR change | +0.74 pp | +0.75 pp | +0.87 pp |
| Gross eligible dividends | ₹390,887.77 | ₹387,777.22 | ₹361,233.24 |
| Eligible entitlement records | 569 | 590 | 2,878 |
| Cash released by sample end | ₹375,792.17 | ₹379,532.67 | ₹348,337.92 |
| Terminal dividend receivable | ₹15,095.60 | ₹8,244.55 | ₹12,895.32 |

[Certain] Raw excess remains positive at **9.49 pp/year**, with a paired three-month block-bootstrap interval of **3.68 to 15.11 pp**. Risk-adjusted excess is **8.11 pp**, interval **3.15 to 12.95 pp**. These reused, inspected dates do not establish an independent forecast.

[Certain] MEGH and INOX Leisure successor entitlements are included before dividends are evaluated. The raw terminal book no longer contains a stale corporate-action position. The risk-adjusted book still contains Tata Motors DVR because holder-specific trust sales, withholding and fractional cash prevent deterministic account-level conversion.

[Certain] Verification: all **18** regenerated BE ledgers reproduced before dividends; all 18 dividend ledgers are finite, cash-funded and independently reconcile P&L, inventory, BE proceeds and dividend receivables; **47 targeted tests passed**; peak RSS was **1,088 MiB** under the 3 GiB cap.

[Certain] Verdict remains `BLOCKED_CONDITIONAL_DIVIDEND_DIAGNOSTIC`. Gross amounts omit investor-specific tax and withholding. Actual payment dates, Tata Motors DVR, benchmark legacy transitions, the global `PARTIAL` quality signal, and a forward holdout remain unresolved. No candidate, configuration, quality signal or factory registration changed.

Artifacts: [machine-readable results](results.json), [predeclared protocol](protocol.json).

```bash
PYTHONPATH=research:intelligence .venv/bin/python -u -m data.research.momentum_reconciliation --dividends
PYTHONPATH=research:intelligence .venv/bin/python -m pytest -q tests/unit/test_momentum_reconciliation.py tests/unit/test_momentum_be_exits.py tests/unit/test_momentum_net_validation.py tests/unit/test_momentum_signal.py
```
