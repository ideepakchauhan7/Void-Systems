# A9 primary calendar-spread diagnostic — frozen 18 September 2026

This specification was written before inspecting strategy returns from the new 2019–2025 panel. It is one primary hypothesis, not a parameter search.

- **Primary market:** NIFTY index futures. **Replication:** BANKNIFTY, evaluated with identical rules.
- **Spread:** nearest versus second-nearest monthly futures expiry available on the same session.
- **State variable:** annualized log carry, `log(far close / near close) * 365 / calendar days between expiries`.
- **Signal:** z-score against the previous 10 observations for the same expiry pair. The current observation is excluded from its own mean and standard deviation.
- **Entry:** when z ≥ +1.5, buy near and sell far; when z ≤ −1.5, sell near and buy far. Signal uses day *t* close; entry is day *t+1* close.
- **Exit:** three sessions after entry. The near/far expiry pair must be unchanged from signal through exit and exit must precede near expiry.
- **Liquidity:** both legs must have at least 100 reported contracts on the signal day. No same-close volume is used to qualify the next-close entry.
- **Overlap:** at most one open trade per symbol.
- **Sizing:** equal ₹1,000,000 notional per leg for the diagnostic. Return is reported on both one-leg notional and two-leg gross capital. Historical lot granularity is not asserted.
- **Costs:** current canonical equity-futures statutory charges on all four orders, plus 2 bps slippage per fill. A 4 bps-per-fill stress is also reported. Daily close prices remain an economic screen, not executable quote evidence.
- **Out of sample:** 2019–2022 is the research era; 2023–2025 is the untouched reporting era. No parameter is selected from either era.
- **Economic screen:** NIFTY out-of-sample net mean must exceed 10 bps per round trip on one-leg notional with t ≥ 2.0 and at least 30 trades; BANKNIFTY out-of-sample mean must be positive. Passing this screen still does not pass DSR, purged walk-forward, capacity, synchronized quote, lot/margin, paper, or activation gates.

If the primary test fails, no threshold or holding-period rescue grid will be run under this specification.
