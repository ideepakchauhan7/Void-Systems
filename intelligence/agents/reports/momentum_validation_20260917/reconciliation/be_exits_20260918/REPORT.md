# Historical sell-only BE replay — 18 September 2026

[Certain] **Conservative BE exits reduce the estimated return, and the result remains diagnostic-only.** The replay retains frozen EQ-only signals and purchases, six verified predecessor events through seven successor legs, whole-share exits, a three-session inventory quarantine, and non-spendable sale proceeds for three sessions.

[Certain] A scheduled zero target requests liquidation from the following archived session. The fill requires a unique BE row, independently verified adjustment basis, positive and internally consistent low/high/close, and current plus lagged volume. It uses the daily low, permits no BE purchase, and cancels the request if a later scheduled target becomes positive.

- [Certain] **Case A:** 1% participation cap and 25 bps extra BE cost.
- [Certain] **Case B:** 0.25% participation cap and 100 bps extra BE cost.

| Parent scenario | BE case | Raw CAGR | Risk-adjusted CAGR | Benchmark CAGR | Raw monthly excess | Risk-adjusted monthly excess |
|---|---|---:|---:|---:|---:|---:|
| Same close / 2 bps | A | 28.29% | 26.79% | 16.32% | 10.44 pp | 8.88 pp |
| Same close / 2 bps | B | 28.23% | 26.72% | 16.28% | 10.43 pp | 8.86 pp |
| Next close / 2 bps | A | 27.27% | 25.96% | 16.18% | 9.79 pp | 8.39 pp |
| Next close / 2 bps | B | 27.19% | 25.89% | 16.15% | 9.74 pp | 8.35 pp |
| Next close / 4 bps | A | 27.10% | 25.78% | 16.15% | 9.68 pp | 8.27 pp |
| Next close / 4 bps | B | **27.02%** | **25.73%** | **16.11%** | **9.65 pp** | **8.26 pp** |

[Certain] In conservative Case B, the raw book records 64 modeled sales across 52 instruments; the risk-adjusted book records 55 across 47; the benchmark records 106 across 90. The raw book retains only **one historical missing-price holding-day** after the MEGH and JPASSOCIAT paths are resolved. The risk-adjusted book retains 499, dominated by the excluded Tata Motors DVR transition; the benchmark retains 8,167 across many small legacy holdings.

| Next-close / 4 bps, Case B | Raw | Risk-adjusted | Benchmark |
|---|---:|---:|---:|
| Remaining marked inventory | ₹175,829.15 | ₹331,729.51 | ₹209,335.07 |
| Non-spendable BE proceeds | ₹175,613.75 | ₹168,744.33 | ₹20,561.07 |
| CAGR using terminal cash alone | 26.61% | 25.10% | 15.70% |

[Certain] Raw excess has a paired three-month block-bootstrap interval of **3.85 to 15.24 pp**; risk-adjusted excess has **3.33 to 13.10 pp**. These intervals reuse inspected history and assumed fills, so they do not prove forward profitability. Daily low and realized volume also do not prove historical closing liquidity, settlement, or successful order acknowledgement. Sources: [NSE trade-for-trade rules](https://www.nseindia.com/static/regulations/movement-securities-periodic-review), [NSE settlement cycles](https://www.nseindia.com/static/products-services/equity-market-settlement-cycle).

[Certain] Verification: all nine successor ledgers reproduced before BE exits; generated ledgers reconcile equity, P&L, cash, inventory and receivables; **47 targeted tests passed**; peak RSS was **1,044 MiB** under the 3 GiB cap. The lagged-volume loader now writes directly into its final NumPy storage, removing an unnecessary pandas copy without changing semantics.

[Certain] Verdict remains `BLOCKED_CONDITIONAL_EXECUTION_DIAGNOSTIC`. Tata Motors DVR, benchmark corporate transitions, actual settlement, the global `PARTIAL` quality signal, and a forward holdout remain unresolved.

Artifacts: [results and modeled sales](results.json), [predeclared protocol](protocol.json).

```bash
PYTHONPATH=research:intelligence .venv/bin/python -u -m data.research.momentum_reconciliation --be-exits
PYTHONPATH=research:intelligence .venv/bin/python -m pytest -q tests/unit/test_momentum_be_exits.py tests/unit/test_momentum_reconciliation.py tests/unit/test_momentum_net_validation.py tests/unit/test_momentum_signal.py
```
