# Momentum Portfolio-Volatility Overlay

Status: **REJECTED_AS_ALPHA_EXTENSION**  
Promotion allowed: **false**

The frozen overlay used 63 prior sessions of the causal unscaled book, a 12% annualized volatility target, no leverage, and cash for unused exposure. The first 36 eligible monthly decisions calibrated a constant-exposure control. Evaluation began from equal cash on 2 May 2024 and ended 4 September 2026.

All books retained the reconciled point-in-time universe, successor shares, 0.25% BE participation with 100 bps extra BE slippage, gross dividends delayed 30 calendar days, integer shares, current delivery charges, and next-session execution.

## Results

| Scenario | Book | CAGR | Max drawdown | Daily Sharpe | Annualized excess vs benchmark | 95% block interval |
|---|---|---:|---:|---:|---:|---:|
| 2 bps | Raw base | 7.74% | 29.14% | 0.443 | 4.79% | -2.94% to 11.61% |
| 2 bps | Raw constant exposure | 4.91% | 19.00% | 0.412 | 0.79% | -6.91% to 8.33% |
| 2 bps | Raw dynamic overlay | 1.87% | 15.06% | 0.215 | -2.37% | -14.52% to 8.97% |
| 2 bps | Risk-adjusted base | 7.46% | 26.99% | 0.454 | 4.25% | -3.03% to 11.17% |
| 2 bps | Risk-adjusted constant exposure | 5.03% | 18.66% | 0.428 | 0.92% | -7.43% to 9.04% |
| 2 bps | Risk-adjusted dynamic overlay | 1.75% | 15.82% | 0.204 | -2.44% | -14.51% to 9.14% |
| 4 bps | Raw base | 7.61% | 29.19% | 0.438 | 4.73% | -2.99% to 11.55% |
| 4 bps | Raw constant exposure | 4.80% | 19.04% | 0.405 | 0.75% | -6.98% to 8.30% |
| 4 bps | Raw dynamic overlay | 1.77% | 15.10% | 0.207 | -2.40% | -14.52% to 8.92% |
| 4 bps | Risk-adjusted base | 7.32% | 27.05% | 0.448 | 4.19% | -3.08% to 11.10% |
| 4 bps | Risk-adjusted constant exposure | 4.95% | 18.69% | 0.422 | 0.90% | -7.46% to 9.06% |
| 4 bps | Risk-adjusted dynamic overlay | 1.64% | 15.86% | 0.196 | -2.47% | -14.51% to 9.12% |

The 2 bps benchmark CAGR was 3.20%; the 4 bps benchmark CAGR was 3.14%. Dynamic post-calibration exposure averaged 58.7% for raw momentum and 63.4% for risk-adjusted momentum. Frozen constant exposures were 62.7% and 67.3%, respectively.

## Verdict

The overlay reduced drawdown by holding more cash, but it did not improve risk-adjusted performance and lost to both the unchanged base and the constant-exposure control. Its annualized disadvantage versus the raw base was 7.16 percentage points at 2 bps and 7.13 points at 4 bps; the corresponding risk-adjusted disadvantages were 6.69 and 6.66 points. Every paired interval includes zero because the evaluation contains only 29 monthly observations, but the direction is consistently adverse.

Do not add this overlay as a candidate or tune the lookback and target on the same sample. The base momentum strategies remain research candidates subject to the existing global data-quality, forward-holdout, paper-validation, approval, and operational gates.
