# Momentum net-alpha validation — 17 September 2026

[Certain] **Decision: BLOCKED_DIAGNOSTIC_ONLY.** Both existing momentum strategies survive the declared cost and execution-delay checks in this retrospective, price-only simulation. Unresolved holdings, omitted corporate-action cashflows, and global PARTIAL data quality prevent a profitability or activation claim.

[Certain] The original five-fold results reproduced exactly: raw momentum Sharpe **1.290112747752299**, risk-adjusted momentum **1.3320822097954004**. This reproduces the old accounting; it does not validate its economic assumptions.

[Certain] The new replay covers **1,392 sessions, 15 January 2021–4 September 2026**, with ₹50 lakh starting capital in each book. It preserves the existing 12-month formation, one-month skip, monthly top-quintile selection and target-500 point-in-time liquidity universe. The benchmark equally weights that same eligible universe. No factors or parameters were added or optimized.

| Execution / slippage per side | Book | Net price CAGR | Benchmark CAGR | Annualized mean monthly excess | Max drawdown |
|---|---|---:|---:|---:|---:|
| same close 2bps | raw | 28.71% | 16.36% | 10.64 pp/year | 27.83% |
| same close 2bps | risk adjusted | 26.86% | 16.36% | 8.84 pp/year | 25.60% |
| next close 2bps | raw | 27.75% | 16.28% | 9.98 pp/year | 28.28% |
| next close 2bps | risk adjusted | 26.06% | 16.28% | 8.31 pp/year | 26.35% |
| next close 4bps | raw | 27.59% | 16.24% | 9.89 pp/year | 28.35% |
| next close 4bps | risk adjusted | 25.89% | 16.24% | 8.21 pp/year | 26.42% |

[Certain] Excess above is 12 times the average paired monthly strategy-minus-benchmark return, **not the difference in CAGRs or factor-adjusted alpha**. The same-close case is an optimistic timing diagnostic. Both delayed cases use the next session’s closing price; none measures actual bid/ask execution.

[Certain] For next-close / 4 bps, the conditional 95% block-bootstrap intervals for annualized excess are **4.18–15.73 pp** (raw) and **3.35–13.07 pp** (risk-adjusted). These use 69 monthly observations including boundary stubs, fixed three-month circular blocks, 2,000 draws and seed 17. They do not correct for prior strategy selection or data defects. These dates were previously examined and are not a fresh holdout.

[Certain] Accounting holds share exposure between rebalances, trades integer raw shares, carries cash without interest, deducts costs per executed order and reserves 1% of liquid equity. Missing prices permit stale valuation but prohibit fills. Locked holdings cannot be allocated again. Terminal liquidation sells only executable whole shares; fractional entitlements remain explicitly unresolved.

[Certain] Fees reuse the canonical delivery model with a disclosed validation-only exchange-rate correction, residual IPFT and ₹20 DP per scrip sell day plus GST. The [Upstox fee schedule](https://upstox.com/brokerage-charges/) was checked on 17 September 2026. This is a present-day cost counterfactual across history, not reconstructed historical contract notes; personal income tax is excluded. Immediate reuse of sale proceeds remains an unvalidated buying-power assumption.

| Next-close / 2 bps unresolved evidence | Raw | Risk-adjusted | Benchmark |
|---|---:|---:|---:|
| Final residual marked holdings (₹ lakh) | 13.46 | 15.17 | 4.15 |
| Held missing-price name-days | 8750 | 7730 | 22555 |
| Blocked sale attempts | 435 | 386 | 1126 |
| Held dividend records lacking cashflow accounting | 644 | 677 | 3143 |
| Held rights records lacking cashflow accounting | 6 | 4 | 26 |
| Held demerger records lacking cashflow accounting | 5 | 4 | 30 |

[Certain] Residual marks combine stale holdings and fractional entitlements; they are not cash proceeds. Writing all residual holdings down to zero at the final date in both strategy and benchmark reduces next-close / 4 bps CAGRs to **26.01% raw, 23.98% risk-adjusted and 15.50% benchmark**; annualized mean excess becomes **9.33 pp and 7.40 pp**. This isolated terminal sensitivity does not repair missing distributions, historical suspensions or corporate transitions.

[Certain] The input audit streamed 2,783 raw bhavcopy archives: no conflicting mapped cells or adjusted observations without raw prices were found. The 40-name PIT-versus-vendor comparison nevertheless found discrepancies above 0.5 percentage points for **AKG, RELIANCE and GEOJITFSL**, with maximum daily-return differences of **40.58, 4.53 and 2.24 pp**. A zero median discrepancy does not clear these exceptions. Five raw and three risk-adjusted orders exceeded 1% of realized daily turnover in the delayed scenarios; this is an ex-post diagnostic, not a capacity pass.

[Likely] The next useful research step is **price and entitlement reconciliation**, starting with those three discrepancy names and the largest residual holdings listed in validation.json. Resolve symbol/ISIN transitions, stale endpoints, cash dividends, rights, demergers and fractional settlements; then rerun this frozen protocol. More factor mining before this would compound uncertainty. A future untouched holdout is declared for exchange sessions strictly after 17 September 2026; this report starts no session or monitor.

[Certain] Verification: **29 tests passed**; all nine daily ledgers reconcile P&L, cash and costs; input/source/protocol hashes match; protected quality signals, candidate rankings, requirements and config hashes remain unchanged. Peak replay memory was **1,121 MiB** under a 3 GiB address-space cap. The graph was refreshed after code edits. The initial diagnostic result is retained in validation_before_cash_reserve_review.json; the final validation.json includes the locked-holding allocation correction, with unchanged factor parameters.

Artifacts: [protocol](protocol.json), [full results and holdings](validation.json), [accounting verification and write-off sensitivity](verification.json), [environment](environment.txt). Nine scenario/book CSV files contain the daily ledgers.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=research:intelligence .venv/bin/python -u -m data.research.momentum_net_validation
PYTHONPATH=research:intelligence .venv/bin/python -m pytest -q tests/unit/test_momentum_net_validation.py tests/unit/test_momentum_signal.py
```
