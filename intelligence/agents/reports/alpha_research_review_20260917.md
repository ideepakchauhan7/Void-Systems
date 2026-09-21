# Alpha research review — 17 September 2026

[Certain] This session identified two existing strategies worth further validation and specified three untested extensions. It did **not** establish a new profitable alpha. The production research ranking is blocked by data quality, and the required Python environment is absent.

[Likely] The highest-value next step is to validate the existing long-only momentum results before spending more trials on new families. This review considers both cash equity and F&O; ₹5,000,000 is the existing studies' comparison notional, not a newly approved capital allocation.

**What the local evidence actually supports**

[Certain] Direct JSON inspection found 129 saved backtest documents, 115 distinct candidate names and 16 hypothesis families. The latest document per candidate was retained for this review. The four relevant documents represent two strategies plus their confirmations, not four independent alphas.

| Saved result, generated 16 September | Raw momentum | Volatility-adjusted momentum |
|---|---:|---:|
| Candidate | `a2mom_12m1_quintile_longonly` | `a2rav_12m1_quintile_longonly` |
| Stored walk-forward test Sharpe | 1.290 | 1.332 |
| Stored test span | 5.63 years | 5.63 years |
| Independent test observations | 71 | 71 |
| Median names held | 106 | 106 |
| Rupee drawdown / initial ₹5m gross | 31.81% | 29.20% |
| Full-sample, pre-cost annualized selection excess | 10.062 percentage points | 10.060 percentage points |
| Full-sample monthly excess t-statistic | 3.243 | 3.088 |

[Certain] These are **stored measurements, not reproduced results**. The drawdown percentages above divide rupee drawdown by initial gross; they are not peak-equity percentage drawdowns. The selection-excess figures subtract two annualized returns over 122 monthly periods. They are neither out-of-sample net alpha nor a forecast. The separate walk-forward statistics use the existing model's costs, which have the limitations below.

[Certain] Both strategies already have implementations. Their exact definitions, preserving the code rather than silently substituting a textbook convention, are:

```text
M(i,t) = P(i,t-21) / P(i,t-273) - 1
V(i,t) = sample_std(daily simple returns, 252 sessions ending t-21)
R(i,t) = M(i,t) / V(i,t)
```

[Certain] The code's “12-1” label means a full 252-session formation window ending 21 sessions ago; its starting price is 273 sessions ago. This differs from a conventional 252-to-21-session momentum definition. Volatility estimation accepts at least 126 observations; the adjusted factor excludes daily volatility below 0.005. At monthly rebalances, each strategy equal-weights the top quintile of eligible names in its point-in-time liquidity universe, targeting approximately 500 eligible names with hysteresis. Both are long-only cash books with market exposure.

[Likely] Use raw momentum as the simpler validation baseline and adjusted momentum as its challenger. The latter's slightly better stored Sharpe and drawdown do not prove superiority. Its reported 0.746 name-overlap statistic also argues against counting the pair as independent diversification.

Evidence: [raw result](/home/deepak/void-systems/research/data/analytics/backtest_a2mom_12m1_quintile_longonly_20260916.json), [adjusted result](/home/deepak/void-systems/research/data/analytics/backtest_a2rav_12m1_quintile_longonly_20260916.json), [factor definitions](/home/deepak/void-systems/research/data/research/momentum_signal.py:90), [adjusted implementation](/home/deepak/void-systems/research/data/research/momentum_riskadjusted_study.py:194).

**Reasons these are not ready for promotion**

1. [Certain] The persisted [ranked-candidate artifact](/home/deepak/void-systems/intelligence/agents/proposals/ranked_candidates.json) says `BLOCKED_DATA_QUALITY`. Both current signal files are `PARTIAL`; the daily audit dated 8 September reports day coverage of 0.962795 against 0.99 required. An older August `RESEARCH_CLEAN` report covers only 12 minute instruments and cannot certify the current corpus. The ranker reads the unscoped quality signal first and returns before scoring when it is blocked. The PIT panel exists, but this review has not established a current clean audit of that exact input lineage.
2. [Certain] Today's `CLAUDE.md` records four statistical `PAPER_TRADE` recommendations after approved gate change #14. That statement does not override the persisted global quality block. No new ranker run was performed here. [Likely] Calling the four “currently promotable” without this distinction overstates the evidence.
3. [Certain] The revised era gate tests positivity, pooled significance and a non-significant difference. Non-rejection of a difference is not proof of equivalence. Recomputed approximate 95% normal intervals for early-minus-late monthly excess are **−77.9 to +97.3 bps** for raw momentum and **−57.3 to +116.5 bps** for adjusted momentum. These broad intervals use rounded stored summaries and independent-period assumptions. The approved rule is unchanged; stronger stability claims need an economic tolerance and dependence-aware uncertainty analysis.
4. [Certain] `book_diagnostics` and adjusted `diagnostics` compute benchmarks and era statistics on the full rebalance calendar. `held_period_returns` uses price ratios without costs and excludes positions lacking a future endpoint price, then renormalizes surviving positions. [Likely] This can bias selection diagnostics when disappearing holdings have non-random returns; the direction and size are unmeasured. A survivorship-aware input panel alone does not settle terminal-loss handling.
5. [Certain] The research cost mirror has no DP-charge field. Upstox currently lists delivery DP charges of ₹20 per scrip per sell day, with GST on demat charges. Its published transaction rates effective 1 March 2026 also differ from the older exchange rates in the mirror. [Likely] The omitted delivery debit charge matters more for small orders than the exchange-rate difference. At an illustrative ₹50,000 exit, ₹23.60 is 4.72 bps; this is arithmetic, not an estimated annual strategy drag. Charge once per applicable scrip/day, not once per fill. Historical and current-cost stresses must use explicit effective dates. [Upstox tariff](https://upstox.com/brokerage-charges/).
6. [Certain] The source model already includes the 1 April 2026 STT increases: futures sell turnover 0.05%, options sale premium 0.15%. NSE confirms those rates. Options premium costs must not be compared directly with underlying-notional returns. [NSE STT schedule](https://www.nseindia.com/static/products-services/equity-derivatives-securities-transaction-tax).

[Certain] No cost constants, statistical gates, candidate documents, configuration or strategy registrations were modified. The canonical cost model is shared with C++; reconciling it requires coordinated changes rather than introducing another fee table.

**Three research specifications generated this session**

[Certain] These specifications are proposals, with no performance measurements. Parameter values below are proposed fixed research choices, not fitted results or runtime risk settings. They are not registered production candidates.

**1. Momentum with portfolio volatility scaling — first extension to consider**

[Certain] Moreira and Muir report benefits from reducing portfolio risk during high-volatility periods. Daniel and Moskowitz document momentum crashes associated with rebounds after market declines; their long-short evidence should not be assumed to transfer unchanged to this long-only book. [Volatility Managed Portfolios](https://www.nber.org/papers/w22208), [Momentum Crashes](https://www.nber.org/papers/w20439).

[Guessing] Scaling aggregate exposure may reduce this desk's momentum drawdowns. This differs from A2g, which changes stock selection by dividing each stock's formation return by its own volatility.

```text
Base holdings: unchanged raw momentum top quintile.
At each monthly decision, estimate annualized volatility from the previous
63 sessions of the causal base portfolio's returns, ending the prior session.
Exposure multiplier = min(1, 0.12 / estimated annualized volatility).
Require all 63 observations and a finite positive estimate; otherwise abstain.
Unallocated exposure remains cash; no leverage. Execute after decision time.
```

[Likely] Compare one fixed overlay against the unchanged base and a constant-exposure control matched using training data only. Give all controls the same cash-return convention, debit charges and executable timing. The hypothesis fails if the overlay's net advantage disappears against the risk-matched control or its tail loss is not improved. Use joint block resampling of monthly results, retaining serial dependence and every attempted specification. Count a run as another trial in the existing momentum family; do not optimize the 63-session window or 12% target after observing results.

**2. Quality-filtered momentum — data feasibility before backtesting**

[Certain] NSE Indices explicitly combines volatility-adjusted momentum with ROE, leverage and earnings-growth variability in its Total Market Momentum Quality 50 methodology. This establishes an implemented factor design, not evidence that this proposed variant will outperform. [NSE Indices methodology summary](https://www.niftyindices.com/indices/equity/strategy-indices/nifty-total-market-momentum-quality-50).

[Guessing] A quality filter may avoid fragile momentum winners. Proposed factor:

```text
Within each sector, Q = rank(ROE) - rank(debt/equity)
                       - rank(5-year annual EPS-growth variability).
Retain the upper half by Q; then apply the unchanged raw-momentum top quintile.
Monthly rebalance; use only filings disseminated before the decision cutoff.
```

[Likely] First prove coverage of original filing timestamps, restatement versions, historical sectors and delisted firms on a small dated sample. Define treatment of banks, negative equity and invalid EPS-growth denominators before any test. Use contemporaneous filings, not present-day screeners or revised financial histories. Require incremental net excess versus momentum-only and sector-matched controls. This opens a materially different hypothesis; keep it as a proposal until family governance and data requirements are settled. No paid feed was purchased or assumed available.

**3. NIFTY variance-premium timing — exploratory F&O direction**

[Certain] Bollerslev, Tauchen and Zhou find return predictability from implied-minus-realized variation, strongest around a quarterly horizon, with measurement quality important. India VIX estimates 30-calendar-day expected volatility from NIFTY option quotes. Neither fact proves profitable Indian option selling. [Original research](https://scholars.duke.edu/publication/732839), [NSE India VIX definition](https://www.nseindia.com/static/products-services/indices-indiavix-index).

[Guessing] A lagged variance-premium proxy may predict subsequent NIFTY excess returns:

```text
Proxy(t) = (IndiaVIX(t) / 100)^2 - trailing annualized realized variance(t).
Realized variance: five-minute squared log returns plus overnight squared
returns over the preceding 30 calendar days, annualized on that calendar span.
Primary target: NIFTY total return minus cash return over the next 63 sessions.
```

[Certain] This is a backward-realized proxy, not a direct estimate of expected future physical variance. Forward realized variance may be an evaluation label only; using it in the signal would leak future data.

[Likely] Freeze one predictor and one horizon. Compare an expanding-window forecast with the training-window historical-mean forecast; use purging and uncertainty estimates appropriate for overlapping 63-session labels. Report the forecast test separately from any strategy test. A later bounded directional exposure rule requires a separate predeclared trial with actual contract rolls, lot sizes, margin and costs. An index forecast is not an executable futures backtest. Existing unconditional straddle research already failed after costs, so unconditional premium selling is not a fresh discovery. Executable bid/ask history would be required before an options implementation.

**Concrete next evidence required**

[Likely] Preserve the two existing factors and validate their evidence in this order:

1. Restore the project's pinned `.venv`; audit the actual PIT input lineage and resolve the quality failure without relaxing thresholds or replacing the canonical signal with an unrelated clean report.
2. Reconcile current/effective-date costs, missing-price exits and corporate-action treatment; measure net strategy-minus-benchmark returns on the **same held-out dates**. Use actual integer shares and record cash residuals, turnover, sector exposure and liquidity limits.
3. Run a fixed execution stress on both existing constructions: next-session execution, measured spreads/impact, and a declared doubled-slippage stress. Report all outcomes; do not select a new winner by silently retuning.
4. Freeze a forward holdout after the last date used anywhere in selection or diagnostics. Five paper sessions can validate operational behavior, not establish the profitability of a monthly strategy. The existing approval and promotion chain remains separate.

[Certain] This session used `jq` to parse the saved corpus, count candidates/families and independently calculate drawdown ratios and era intervals. It inspected the existing implementations and current primary-source literature/tariffs. It did not substitute system Python for the missing pinned interpreter, regenerate historical tests, start a session or send any orders. The `.git` directory here is not a usable Git checkout, so no commit or clean-diff claim is made.

[Certain] The machine-readable [audit snapshot](/home/deepak/void-systems/intelligence/agents/reports/alpha_research_review_20260917.json) records the evidence boundary and blocking quality status. Its minimal runnable integrity check, from the repository root, is:

```bash
jq -e '.new_backtest_run == false and .activation_allowed == false and .corpus.unique_candidates == 115 and .corpus.family_count == 16 and .controlling_quality.classification == "PARTIAL" and (.shortlisted_evidence | length) == 4' intelligence/agents/reports/alpha_research_review_20260917.json
```

[Likely] Keep the search narrow: two existing factors to validate, one cheap extension to consider next, and two data-dependent proposals. A larger factor library would add trial-selection risk before resolving the evidence already available. Multiple-testing corrections address that selection problem; they do not certify data integrity or profitable execution. [Bailey and López de Prado, Deflated Sharpe Ratio](https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf).
