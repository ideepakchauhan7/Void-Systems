# Review-only proposal: delayed FII index-futures positioning

**Status: NOT APPROVED; NOT RUN.** This is a proposed predictive experiment, not a candidate document or an instruction to trade. Family registration and the complete study specification require named, dated Head-of-Trading approval under MFT-016. No returns were examined in the source audit.

**Question:** Does an increase in FII index-futures net-long share over five exchange sessions predict higher NIFTY excess returns over the following five sessions, after allowing two sessions for report availability?

**Mechanism and prediction:** Persistent institutional allocation could carry information beyond recent price movement. The proposed directional prediction is positive. The skeptical prior is that these aggregate, delayed counts predominantly reflect hedging and recent returns; the incremental predictive effect may be indistinguishable from zero. This must be falsified before designing an executable strategy.

**One signal:** For report session t, define `q_t = (FII index-futures long - short) / (long + short)` and `x_t = q_t - q_(t-5)`. Require positive denominators and all six intervening session reports; missing or invalid futures fields make the observation ineligible, with no forward fill. This is aggregate NSE index-futures positioning, not NIFTY-specific exposure.

**Proposed target and timing:** Five-session NIFTY cash-index open-to-open excess return over the contemporaneously available cash-rate accrual, beginning at session t+2's open and ending at t+7's open. Session offsets use the exchange calendar, not weekdays. Entry must also be after any verified availability timestamp. Without original availability/vintage evidence, this remains a delayed *diagnostic* and cannot pass the point-in-time gate. The old FTP schedule motivates the lag but does not certify it. An index return is a forecasting target, not an executable fill.

**Proposed sample:** Complete 2019–2025 history; 2019–2022 development and 2023–2025 untouched chronological test. Preassign every fifth exchange session from the first eligible 2019 session as a decision slot, with no overlapping holdings and no replacement of missing slots. Purge boundary-crossing targets and embargo at least five sessions. Count decision dates, not participants or index constituents, as observations. Check that the realised sample still meets existing requirements.

**Controls:** Compare the predictor with a preregistered model using lagged five-session NIFTY returns and an expiry-calendar indicator, fitted only in development. Test whether positioning adds out-of-sample information, rather than merely repeating momentum. Product-mix and lot-size changes require an explicit data limitation; the aggregate CSV cannot fully correct them. Fix the control definition, cash-rate source and inference method before any return inspection.

**Stop rule:** If the declared positive effect lacks out-of-sample evidence beyond controls, close this specification. Do not invert the sign, search new thresholds, switch participant categories or shorten the publication lag to rescue it. No return-based threshold or trading rule is selected in this proposal.

**What a positive screen would still lack:** A separately specified tradable instrument and sizing consistent with the existing capital assumption, full transaction/roll/financing costs, drawdown and regime evidence, the existing multiple-testing and promotion gates, and verified availability timing. A positive forecast is not yet a profitable strategy.

**Approval scope if pursued:** One new positioning hypothesis family and this one primary signal/horizon, with the final preregistration completed before testing. No approval to alter gates, buy data, allocate capital, start sessions or activate trading is implied.
