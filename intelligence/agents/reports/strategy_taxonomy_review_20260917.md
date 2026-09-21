# Strategy taxonomy review — 17 September 2026

[Certain] Reviewed `/home/deepak/mid_frequency_trading_strategies.md` as research material. Its checklist is not an instruction to activate strategies, procure data, or open new hypothesis families. No strategy was backtested, registered or activated in this review.

[Likely] The document is useful for finding different sources of information. Testing more variants of the same price patterns would add selection risk without necessarily adding independent bets. Priority below reflects research feasibility and incremental information, not expected profitability.

| Priority | Proposal | First decisive check | Main obstacle |
|---|---|---|---|
| 1 | Index reconstitution flows | Recover dated announcement and effective dates, actual additions/deletions and contemporaneous weights; count independent rebalance dates before any return test. | A7 was previously data/sample blocked. Many constituents on one date are not independent events; a present-day schedule cannot reconstruct historical membership. |
| 2 | NSE index-futures calendar spreads | Audit simultaneous near/far contract coverage, liquidity and lot/margin history; calculate the spread move needed to cover both legs at entry and exit. | A9 is already catalogued. A rolled continuous series cannot represent a concurrently held calendar spread. Existing history may not support a robust test; refresh coverage rather than assuming it. |
| 3 | Sector/factor-residual basket reversion | Specify one economic mechanism and a realizable short/hedge instrument; compare against the already-tested plain reversal and pairs controls. | Existing A4 pairs confirmation and A13 intraday reversal failed. Residualization is a different construction, not evidence of an edge. Corporate actions, historical sector exposures, borrow or futures costs still matter. |
| 4 | Event-conditioned options volatility relative value | Verify timestamped events and historical two-sided option quotes, then define one event/structure and realistic hedge/exit mechanics. | Existing unconditional variance-premium and intraday straddle studies failed after costs. More conditioning creates additional trials; IV minus backward realized volatility is not a guaranteed premium. |

[Certain] The current repository catalogue records tested momentum, reversal, pairs, earnings drift and variance-premium studies. Its older momentum status predates the latest validation and must not be treated as current: the latest momentum reconciliation remains BLOCKED_DIAGNOSTIC_ONLY. Legacy labels also collide—A14/A15 have been reused—so future proposals should use descriptive names until governance assigns identifiers.

[Likely] Hold other families behind their decisive data requirements:

- Order-book imbalance, iceberg detection, passive market making and queue models: historical quote/order events, ordering and executable-fill evidence. OHLCV cannot reconstruct queue position.
- Dispersion, volatility surfaces and cross-asset arbitrage: aligned multi-leg quotes, hedge instruments, capital and margin feasibility first.
- Analyst revisions, fundamentals, NLP and alternative data: historical publication timestamps and unrevised/as-published values, including dead companies. Current snapshots are not historical inputs.
- Dealer-gamma estimates: justify the inferred sign and ownership of option positions; aggregate open interest alone does not identify dealer inventory.
- Execution optimization: assess savings against the same parent orders and benchmark; it can improve net results without constituting an independent predictive factor.
- Commodity and international/capital-structure work: outside the current bounded India cash/F&O programme; this document does not silently expand scope.

[Certain] NSE Indices publishes an [index reconstitution calendar](https://www.niftyindices.com/resources/index-rebalancing-schedule) and [methodology](https://www.niftyindices.com/Methodology/Method_NIFTY_Equity_Indices.pdf). These are starting sources, not proof that sufficient point-in-time event history has been assembled. NSE also offers [historical order and trade data](https://www.nseindia.com/static/market-data/eod-historical-data-subscription); no purchase, price assumption or coverage claim is made here.

[Likely] Recommended sequence: finish successor-share/dividend accounting for the existing momentum baseline; independently perform a small index-event data feasibility audit. Proceed to one predeclared test only if the sample and tradability checks support it. Keep the existing statistical trial history and data-quality gates; none of this review establishes a new profitable alpha.

Local evidence reviewed: `docs/research_status.md` (dated catalogue), current research modules and saved study artifacts, `CLAUDE.md` research log/family rules, and `intelligence/agents/reports/momentum_validation_20260917/reconciliation/REPORT.md`. Memory supplied navigation only; no historical coverage estimate is asserted as current.
