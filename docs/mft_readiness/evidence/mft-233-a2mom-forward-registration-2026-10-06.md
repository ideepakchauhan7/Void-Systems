# MFT-233: a2mom_12m1_quintile_longonly registered for the MFT-181 shadow forward test (2026-10-06)

**Approval.** Head of Trading (Deepak Chauhan), in session chat on 2026-10-06. He was shown the unsigned draft, its open items and the steps to go live, and replied "do it". The protocol is signed under that approval by `infrastructure/ops/scripts/sign_forward_protocol.py`, run at his instruction. This record exists before the signature, and its SHA-256 is pinned inside the protocol.

## What is registered

- **Protocol:** `docs/mft_readiness/promotion_evidence_pack/evidence/a2mom_mft181_protocol_draft_20261006.json`, unchanged except for the signature fields. Signed copy: `intelligence/agents/reports/forward_ledgers/a2mom_12m1_quintile_longonly/promotion_protocol.json`.
- **forward_start: 2026-10-07 09:15 IST.** Nothing captured before it counts. The first decision comes after the 2026-10-30 close (the last session of October).
- **Rule:**
  - 12-1 momentum, top quintile of the liquid-500 PIT universe, long only, monthly, ₹5M;
  - sized on equity with a 0.5% cash reserve;
  - entry at the next close; equity delivery costs at Flattrade rates + DP, plus 2 bps slippage;
  - scored on net selection excess over an equal-weighted hold of its own universe.
- **Screen:** `backtest_a2mom_12m1_quintile_longonly_20261001.json`. The forward screen passes 10/10. Deflated P 0.8723 is advisory under MFT-181.
- **Judgement (MFT-203, slow book):**
  - futility if t < −1.0 at 12 decisions, < 0 at 24, or < 0.5 at 36;
  - efficacy at t ≥ 2.7 at 36 decisions (not before six months), or t ≥ 2.0 at 60; 60 without efficacy is a final fail;
  - BH q = 0.05 across forward strategies;
  - interim risk stops only: 25% drawdown, 7% worst session, −12.5% trailing-year selection excess.
- **Activation:** `activation_allowed: false`. Shadow only: no orders, no strategy registration (MFT-022 unchanged), no capital.

## Accepted with the approval

1. **MFT-234 item 1 is not applied.** The forward ledger keeps its own buy-and-hold accounting and benchmark, and takes only target weights from `momentum_signal.py`, so the backtest's constant-notional defect does not reach the forward measurement.
2. **Pinned sources are frozen:**
   - `momentum_signal.py`, `momentum_study.py`, `liquid_universe.py`, `pit_panel.py`, `forward_producer.py`;
   - `forward_ledger.py`, `bar_backtester.py`, `india_costs.py`, `india_transaction_costs.h`.

   An edit to any of them stops this ledger (capture fails closed). Continuing would need a new rule identity and a new approval; a judged identity cannot be re-registered.
3. **Holds:** a held name with an unadjustable structural event (demerger, rights, suspension, delisting, or a corrected price history) stops the ledger until resolved by a new protocol.
4. **Calendar:** NSE announces holidays through 2026-12-31. `nse_holidays_announced.json` must be refreshed before 2027, or the producer stops (fail-closed).
