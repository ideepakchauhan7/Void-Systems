# ADR 0002: Portfolio mode — letting the engine hold a book across days

**Status:** ACCEPTED and IMPLEMENTED 2026-09-26 for:
- steps 1–2 (`163efc88`);
- step 3a, restart keeps a delivery book (`3ad0467e`);
- step 4, portfolio risk limits (`06275218`). These freeze the book, never liquidate; the values were approved and applied under MFT-046 on 2026-09-26 (`0ecbe06a`);
- step 5, a kill freezes the delivery book, liquidation is `POST /internal/portfolio/flatten`, and delivery orders are paced (`f37c84b3`). §6 was signed off in-session.

The authorization is `docs/mft_readiness/core_edit_authorizations/mft-152.md`. **Only step 3b is still PROPOSED:** broker holdings reconciliation, MFT-155.
**Deciders:** Deepak Chauhan (Head of Trading / Founder)

## Context

The research programme's firmest conclusion is about **holding period**. Every strategy tested that trades within a session or holds for minutes to hours died on costs: 30+ cells (A1, A3, A3b, A12, A13, the order-flow scalps). Everything that survived holds for days to months:

| Strategy | Hold |
|---|---|
| a2mom long-only momentum | ~3 months |
| A17 turn-of-month | 4 sessions |
| A8 PEAD | 5 sessions |

**The engine cannot hold a position overnight.** Four controls, each correct for an intraday desk, together make any held book impossible:

| Control | Where | Effect on a held book |
|---|---|---|
| `auto_eod_flatten: true` | `trading_system.h:1663`, window from `session_manager.h:205` (15:20 IST) | Every position is flattened every afternoon |
| `max_position_holding_time_sec: 7200` | `risk_gate.h:88` | After 2 hours a position may only be reduced; a monthly rebalance cannot add to a name bought last month |
| `allow_live_start_with_open_positions: false` | `StartupValidator.cpp:511` | Live start refuses whenever the broker reports the book the strategy is meant to hold |
| `daily_loss_limit: 15000` (0.30% of INR 5M) | `trading_system.h:356`, `:412` | Kill switch plus `flatten_all`. An equal-weight 100-name book moves ~1.2% a day, so it trips on roughly 4 sessions in 10 and liquidates the book at the worst moment |

The Upstox product is also engine-global (`upstox_product: "I"`, intraday, at `trading_system.h:137` and `StartupValidator.cpp:485`). Intraday (MIS) positions are auto-squared-off by the broker at the close anyway, so even with every control above disabled, a held book would still be closed by the broker.

The a2mom promotion pack (2026-09-21) says "no holding-time cap, no overnight guard". MFT-039 and MFT-040 landed afterwards and the pack was never revisited. **Had a2mom been registered, it would have been flattened at 15:20 on its first day.**

## Decision (proposed)

Add a **portfolio mode**: a per-strategy execution profile that a held book declares, alongside the existing intraday profile. **The intraday profile, and every control in it, is unchanged** and remains the default. Nothing loosens for intraday strategies.

A strategy registered with `profile: "portfolio"` gets:

1. **Delivery product.** Orders carry `product = "D"` (CNC). This moves from a global option to a field on `OrderIntent` (or on the strategy's registry entry), set by the profile, never by strategy code. The intraday profile keeps `"I"`.
2. **No EOD flatten and no holding-time cap** for that strategy's positions only. The engine tracks which positions belong to which profile; the intraday flatten and cap still apply to everything else.
3. **Start-up reconciliation instead of refusal.** At start, broker positions must equal the portfolio profile's expected holdings, taken from the order/fill journal (the existing `reconcile_journal_with_broker`). An exact match starts. Any unexplained position, whether in quantity, symbol or side, fails closed exactly as today. `allow_live_start_with_open_positions` stays false for the intraday profile.
4. **Portfolio risk limits in place of the intraday P&L stop.** For the portfolio profile, `daily_loss_limit` is replaced by limits that fit a held book:
   - **drawdown from peak** of the book's equity: a hard stop that moves to cash, sized for the pilot (see MFT-153);
   - **drawdown relative to the benchmark** (the equal-weighted universe the strategy is scored against): a stop that catches "the edge is gone" as distinct from "the market fell";
   - **a single-day circuit** at a multiple of the book's daily volatility (e.g. 4σ, ≈ 5%). This catches a malfunction, not normal market moves.

   Per-order and per-name caps (`max_order_value`, `max_symbol_notional`, `max_position_qty`, `max_gross_exposure`) apply unchanged. **No limit is raised by this ADR.** The portfolio limits are new fields, and their values need a MFT-046 record.
5. **Rebalance scheduling.** A monthly rebalance is ~100–140 orders. Under the 500/min and 2,000/30-min broker budgets it goes out in paced slices during a configured window. Limit orders use the existing paper-fill semantics. Unfilled residuals carry to the next session rather than crossing the spread.
6. **Kill switch semantics.** The kill switch still cancels everything and blocks new orders for every profile. For the portfolio profile it does **not** auto-liquidate: dumping a 100-name delivery book at market is itself the largest risk. Liquidation is a separate, explicit operator action (`POST /internal/flatten`, a new endpoint, audited like the other control actions under MFT-086). *This is the one place where the portfolio profile does less than the intraday one, and it needs explicit sign-off.*

## Alternatives considered

- **A separate Python rebalancer that places delivery orders directly.** Rejected. It breaks the two-plane invariant: every order goes `strategy → OrderIntent → IExecutionGateway → RiskGate → OMS`, and Plane 1 is the only thing that trades. The risk controls would have to be rebuilt outside the engine.
- **Turn the four controls off globally.** Rejected. It loosens the intraday desk for no reason, and one config file would then govern two incompatible risk models.
- **Hold overnight on intraday product with re-entry each morning.** Rejected. Costs about 2× round trips a day on a monthly book, plus gap risk, which defeats the reason held strategies survive costs.

## Consequences

- The strategy factory is unaffected until MFT-022 (registration still needs an approved pack). This ADR builds the ability to hold a book; it registers nothing.
- `prod_core_tests` needs profile-isolation tests: an intraday position is still flattened at 15:20 while a portfolio one is not; the cap still binds intraday; start-up reconciliation fails on a single unexplained share; the kill switch blocks orders for both profiles.
- MFT-102's paper sessions can then validate a held basket across several sessions, which is what the monthly candidate actually needs. The replay sessions agreed under MFT-134 cannot do that against today's engine.
- Paper mode must simulate delivery holdings across restarts (journal-backed positions). Today's paper book starts flat every session.

## Implementation plan (each step its own CORE-AUTH record)

1. `OrderIntent.product` plus a per-strategy profile in config; the gateway reads the product from the intent. Default `"I"`, so behaviour is unchanged.
2. Profile-scoped EOD flatten and holding cap.
3. Journal-backed start-up reconciliation for portfolio holdings (paper and live).
4. Portfolio risk limits (new fields; values via MFT-046).
5. Paced rebalance execution and the explicit flatten endpoint.

Estimated at several focused sessions. Steps 1–2 are small and testable on their own.
