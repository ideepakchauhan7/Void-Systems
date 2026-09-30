# MFT-192 Proposal: one no-trade-band cell in the A2 pool (decision needed)

**Date:** 2026-09-30 · **Status:** PROPOSED. Nothing is implemented or run. **Asked for by:** Head of Trading (Deepak Chauhan), in session chat, 2026-09-30 ("Propose first"). **Source finding:** MFT-191 step 1 (`mft-191-2026-09-30.md` §3).

## Why
a2mom re-weights every name it keeps back to equal weight at each rebalance. Those re-weightings are 54% of its orders but 1.6% of the rupees traded (median ₹476). Since MFT-189, every sell from demat pays ₹20 + GST DP, so a median re-weighting sell costs ~5% of its value. That is ~₹7.7k/yr, **~15 bps/yr** on ₹5M, spent on keeping weights exactly equal.

## The cell (declared now; one value, no sweep)
- **Name:** `a2mom_12m1_quintile_longonly_band25`.
- **Rule:** identical to `a2mom_12m1_quintile_longonly` (12-1 formation, quintile, long-only, liquid-500 PIT, monthly, ₹5M, `--end-date 2026-09-04`, Flattrade costs), except for one thing. **At a rebalance, a name held both before and after is traded only if its re-weighting exceeds 25% of its target rupees.** Entries and exits always trade.
- **Why 25%:** at a ~₹45k target the band skips drifts under ~₹11k, which is nearly every measured re-weighting (median ₹476), while bounding each name's weight within ±25% of equal. The value is fixed here and will not be tuned after the run.
- **Code:** `momentum_positions` gains `no_trade_band: float = 0.0`. The default reproduces every existing A2 document byte for byte (a test pins this). `declared_cell()` adds the one new configuration, and the study emits one document with `confirms: null`. **It is a new trial in the A2 pool, not a confirmation.**

## Prediction (written before any run)
- Orders per rebalance fall by ~50% (re-weightings mostly skipped).
- Net selection excess rises by **+10 to +20 bps/yr** (DP saved); tracking drift from equal weight costs ≲ 5 bps/yr either way.
- Sharpe changes by a factor of 1.00–1.03. The band cell's own deflated P is 0.92–0.95.
- **Effect on the incumbent, computed now** (Flattrade pool, 17 → 18 trials): a2mom's P moves **0.9334 → 0.9217–0.9300** as the band cell's Sharpe ranges 0.95×–1.10× a2mom's. It stays above the 0.90 pilot floor in every case. The trial costs the incumbent 0.003–0.012 of P whatever the band cell scores.

## What it would and would not change
- **It does not change a2mom's frozen rule.** a2mom's forward holdout (MFT-154, frozen since 2026-09-17) keeps tracking the rule without a band. If the band cell were preferred, it would need its own registration and forward ledger under MFT-181, with its own clock.
- **Blocked by MFT-179** in practice: the A2 pool it joins should be the Flattrade-rate pool (branch `mft179-a2-flattrade`), which is waiting on the protocol decision.
