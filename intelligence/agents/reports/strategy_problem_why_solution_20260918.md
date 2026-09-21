# Strategy inventory: problems, reasons, and solutions

**Date:** 18 September 2026  
**Scope:** VOID SYSTEMS Indian equity and F&O research programme  
**Activation allowed:** No

[Certain] The trading engine currently has no deployable alpha strategy. Strategies below are separated by research status because several have been disproven, while others are blocked by data or validation requirements.

## Portfolio-level problems

| Problem | Why it matters | Solution |
|---|---|---|
| [Certain] No deployable alpha strategy | The engine only supports `observe_only`, `paper_smoke`, and `recovery_drill`. | Keep execution blocked. Register an alpha only after research, forward, paper, risk, and operational gates pass. |
| [Certain] Global data status is `PARTIAL` | The ranker must fail closed when the controlling dataset is not `RESEARCH_CLEAN`. | Refresh the point-in-time NSE panel, run the quality gate, and publish failures by field, date, and instrument. |
| [Certain] No independent forward evidence | Existing results reuse inspected historical data. | Keep the two momentum specifications frozen and collect at least 12 completed post-cutoff monthly decisions. |
| [Certain] Candidate concentration | Both surviving strategies are versions of the same long-only momentum effect and share many holdings. | Treat them as one alpha family. Use raw momentum as the baseline and risk-adjusted momentum as the challenger. |
| [Certain] No paper validation | Backtest fills do not prove order acknowledgement, settlement, slippage, reconciliation, or operational stability. | After forward evidence and clean data, run small internal paper books through the existing gateway and reconciliation controls. |
| [Likely] Current evidence is sensitive to execution assumptions | Monthly books hold many securities, including names affected by delivery charges and limited liquidity. | Replay fixed 2 bps and 4 bps scenarios, DP charges, participation limits, integer shares, and delayed settlement. Do not tune assumptions to preserve performance. |
| [Certain] Corporate-action handling is incomplete | Successor shares, trade-for-trade exits, and missing terminal prices can distort portfolio returns. | Complete unresolved corporate transitions, especially excluded or unpriced holdings, before accepting final performance. |
| [Certain] Promotion governance remains unresolved | Passing statistical gates does not authorize capital or live execution. | Require explicit named approval after the evidence package is complete. Keep activation separate from research ranking. |

## Raw cross-sectional momentum

| Problem | Why | Solution |
|---|---|---|
| [Certain] Historical performance is promising but retrospective | Stored walk-forward results were selected from an inspected candidate family. | Use the frozen `a2mom_12m1_quintile_longonly` specification in the forward observer without parameter changes. |
| [Certain] The forward ledger has zero decisions | Verified data ends before the 17 September 2026 cutoff. | Refresh the official point-in-time panel and rerun the observer after each completed month. |
| [Certain] The strategy has market exposure | A long-only momentum return can contain broad equity and breadth premiums. | Report selection excess against a contemporaneous investable benchmark alongside absolute return. |
| [Likely] Drawdowns remain material | Historical reconciliation showed drawdowns around the high-20% range. | Use exposure and capital limits at portfolio construction time. Do not revive the rejected volatility overlay. |
| [Certain] Operational status | It is a research candidate, not an executable strategy. | Make raw momentum the primary validation baseline, but keep it unregistered. |

## Risk-adjusted momentum

| Problem | Why | Solution |
|---|---|---|
| [Certain] It is highly related to raw momentum | The books have substantial name overlap and use the same formation horizon. | Treat it as a challenger within the same trial family. |
| [Certain] Its apparent advantage is small | A slightly higher stored Sharpe does not establish reliable superiority. | Compare it with raw momentum using the same forward dates, universe, costs, and capital. |
| [Certain] Missing-price exposure is larger | The conservative replay retained unresolved inventory dominated by a corporate transition. | Resolve the affected transition and recompute the frozen reconciliation. |
| [Likely] Per-stock volatility adjustment may exclude useful names | The filter requires adequate history and a minimum daily volatility. | Record exclusions every month and test whether coverage changes drive the result. Do not tune thresholds. |
| [Certain] Operational status | It remains blocked with raw momentum. | Promote at most one of the two after forward comparison; do not allocate to both as independent alpha. |

## Momentum extensions

| Strategy | Problem and why | Solution |
|---|---|---|
| Volatility-managed exposure | [Certain] It reduced drawdown by holding cash but lost return and did not improve risk-adjusted performance. | Close it as `REJECTED_AS_ALPHA_EXTENSION`. Do not tune the lookback or volatility target on the same sample. |
| Equal-weight momentum ensemble | [Certain] It adds complexity without establishing independent alpha. | Keep it closed unless forward results show complementary errors between the component books. |
| Beta-hedged momentum | [Certain] Existing variants did not become current candidates. | Archive the tested grid. Reopen only with a materially different hedge instrument or economic hypothesis. |
| Break-even/trade-for-trade exits | [Certain] These are execution diagnostics rather than a new alpha. | Finish unresolved settlement and corporate-action cases, then incorporate the conservative result into candidate evaluation. |
| Quality-filtered momentum | [Certain] Point-in-time fundamentals, restatements, historical sectors, and delisted-company coverage are missing. | Perform a small dated data audit before any backtest. Reject the proposal if as-published coverage cannot be reconstructed. |

## Rejected strategies

| Strategy | Problem and why | Solution |
|---|---|---|
| Overnight/intraday decomposition | [Certain] The effect exists but becomes negative after realistic costs. | Close it. Reopen only if a different instrument reduces costs enough to cross the hurdle before testing. |
| Gap fade and short-term reversal | [Certain] The apparent edge was concentrated in the opening minutes and failed multiple independent gates. | Keep retired. Do not spend money collecting quotes to rescue it. |
| Full-universe intraday reversal | [Certain] Gross spread was roughly one basis point per session, below the cost hurdle even before detailed execution modelling. | Close the family. |
| Same-sector pairs | [Certain] The selected pair configuration inverted in out-of-sample confirmation. | Reject the tested construction and grid. A future basket-residual strategy must be counted as a new hypothesis. |
| Multi-session variance premium | [Certain] Delta hedging exposed a real premium but consumed it through hedge costs. | Close the unconditional strategy. |
| Intraday short straddle | [Certain] Premium accrual was too small relative to the round-trip cost. | Close it. Event conditioning would be a separate hypothesis requiring quotes. |
| Insider-purchase drift | [Certain] Both tested variants produced negative net edge. | Close the family unless a new point-in-time signal supplies additional information beyond purchase identity. |
| Cash-and-carry basis | [Certain] Expected carry is below funding and transaction costs. | Do not backtest it. Recalculate only if financing, basis, or contract economics change materially. |
| MCX silver overnight | [Certain] The diagnostic did not establish an edge and commodities are outside the chosen scope. | Keep MCX closed. |

## Shelved strategy

| Strategy | Problem and why | Solution |
|---|---|---|
| Post-earnings announcement drift | [Certain] The five-day result passed most gates but failed the corrected deflated-Sharpe requirement. Historical NSE earnings coverage also ends too early for a fresh time confirmation. | Keep it shelved. Reopen only if a paid point-in-time earnings feed provides genuinely new event periods; retain the original family trial count. |

## Untested or data-blocked strategies

| Strategy | Problem and why | Solution |
|---|---|---|
| Index reconstitution flows | [Certain] Historical membership, announcement dates, effective dates, and weights are not assembled point in time. Event dates, rather than constituents, determine independent sample size. | Build a feasibility table of dated rebalances and changes. Run one predeclared test only if the event count and tradability clear minimum requirements. |
| Index-futures calendar spreads | [Certain] A continuous futures series cannot reproduce simultaneously held near and far contracts. | Audit concurrent contract coverage, quotes, lots, margin, and rollover costs before defining a test. |
| Sector/factor-residual basket reversion | [Certain] Plain pairs and reversal controls failed, while historical factor and sector exposures remain incomplete. | Define one residual model, one hedge, and one horizon. Test it against the failed controls only after point-in-time exposure coverage is proven. |
| Intraday VWAP reversion | [Likely] It has a weak prior and may reproduce the failed intraday reversal family. | Perform a zero-cost gross-edge screen with one fixed definition. Stop immediately if gross edge does not clear the cost hurdle. |
| Time-series momentum | [Certain] Available F&O history supplies too few independent observations. | Accumulate more history or obtain a longer point-in-time contract dataset. Do not lower the sample gate. |
| Expiry-cycle effects | [Certain] Data is available, but no declared test has been run. | Specify one effect, horizon, and control before opening the data. Charge it as a new family. |
| NSE/BSE dislocation | [Certain] Historical BSE data is absent. | Keep blocked until synchronized NSE and BSE quotes with executable timestamps are available. |
| Event-conditioned options volatility | [Certain] Historical two-sided option quotes and hedge execution evidence are missing. | Select one event class and option structure, then verify quote coverage before testing returns. |
| NIFTY variance-premium timing | [Likely] The proposed signal may forecast the index but does not establish a profitable option trade. | First test the lagged signal against subsequent index excess returns. Model options only if the predictive test survives. |

## Microstructure strategies

| Strategy | Problem and why | Solution |
|---|---|---|
| Order-book imbalance | [Certain] OHLCV bars cannot reconstruct bid/ask depth or queue ordering. | Capture synchronized L2 data prospectively for a fixed liquid universe. |
| Iceberg detection | [Certain] It requires order-event and replenishment sequences. | Keep blocked until historical or forward order-event data exists. |
| Passive market making | [Certain] Broker latency and order-rate limits make queue-sensitive profitability implausible, while fills cannot be inferred from bars. | Keep removed from the runtime strategy library. |
| Queue-position models | [Certain] Market-by-price snapshots do not reveal actual queue priority. | Require order-level data or conservative fill bounds; otherwise do not backtest. |
| Aggressive-flow signals | [Certain] Trade direction and synchronized quotes are missing from ordinary bars. | Capture trades and quotes with consistent timestamps before research. |
| Auction signals | [Likely] They require auction order, indicative-price, and imbalance history. | Audit NSE auction-data availability before opening a study. |

## Other idea-library families

| Family | Problem and why | Solution |
|---|---|---|
| Dispersion and volatility-surface relative value | [Certain] Synchronized multi-strike, multi-expiry quotes and realistic multi-leg hedging are unavailable. | Keep blocked pending a historical option-quote dataset. |
| Dealer gamma | [Certain] Open interest does not reveal who owns the position or the dealer's sign. | Require defensible position inference; do not treat aggregate open interest as dealer inventory. |
| Analyst revisions and fundamentals | [Certain] Current snapshots create publication and restatement look-ahead. | Require original publication timestamps and unrevised values. |
| News and NLP | [Certain] Historical timestamps, source latency, duplicates, and dead-company coverage are unverified. | Build a point-in-time news audit before model training. |
| Alternative data | [Certain] Data provenance, historical availability, and revision behaviour are unknown. | Evaluate each dataset with a dated coverage and survivorship audit before purchasing or testing it. |
| Execution optimization | [Certain] Execution savings are not an independent return forecast. | Measure it against identical parent orders using arrival-price shortfall and fill risk. |
| Cross-market/international strategies | [Certain] They exceed the current bounded Indian cash/F&O programme. | Keep outside scope until the existing candidates are resolved and capital scope is explicitly expanded. |

## Ordered execution plan

1. [Certain] Refresh and certify the point-in-time NSE dataset.
2. [Certain] Run the unchanged forward momentum observer.
3. [Certain] Resolve remaining corporate-action and settlement cases.
4. [Likely] Build the index-reconstitution feasibility table while forward data accumulates.
5. [Likely] Audit concurrent near/far futures history if index-event data fails.
6. [Certain] Start paper validation only after clean data and enough forward observations.
7. [Certain] Obtain named approval before strategy registration or capital allocation.

## Supporting evidence

- [Strategy factory](../../../markets/strategies/base/strategy_factory.h)
- [Research status](../../../docs/research_status.md)
- [Alpha research review](alpha_research_review_20260917.md)
- [Strategy taxonomy review](strategy_taxonomy_review_20260917.md)
- [Momentum forward holdout](momentum_forward_holdout_20260918/REPORT.md)
- [Momentum reconciliation](momentum_validation_20260917/reconciliation/REPORT.md)
- [BE exit replay](momentum_validation_20260917/reconciliation/be_exits_20260918/REPORT.md)
- [Volatility-overlay result](momentum_validation_20260917/reconciliation/volatility_overlay_20260918/REPORT.md)

[Certain] This report is a research and remediation register. It does not authorize promotion, paper allocation, strategy registration, or live trading.
