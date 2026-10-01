# MFT-202: the one re-score, protocol fixed before any run (2026-10-01)

Under the MFT-199–204 approval and the MFT-211 addendum (Head of Trading, session chat, 2026-10-01). Committed before the panel is promoted or any study is re-run.

## 1. Panel promotion
- Back up `research/data/lake/reference/pit_panel/` to `runtime/mft202_panel_backup_20261001/`.
- `pit_panel.py` defaults become the package: series `EQ,BE,BZ`, implied demerger/arrangement/rights factors, abbreviated splits and ETF splits. The nightly refresh, which runs the defaults, then keeps the package. The old panel stays reachable through `--series EQ --no-implied-actions --no-abbreviated-splits --no-etf-splits`.
- Rebuild the live panel with the defaults.
- Record a holdout amendment for the `pit_panel.py` hash **and** the panel-data change (not hash-only), with 0 decisions recorded.

## 2. Documents (the re-score of record), all `--end-date 2026-09-04`, ₹5M, current cost model (Flattrade + DP)
Run from the repo root with `AGENT_TEST_MODE=true PYTHONPATH=intelligence:research:infrastructure .venv/bin/python -m data.research.<module>`:
1. `momentum_study --price-source pit --capital 5000000 --end-date 2026-09-04` (12 cells)
2. `momentum_confirmation_study --end-date 2026-09-04`
3. `momentum_riskadjusted_study --end-date 2026-09-04`, then again with `--confirm`
4. `momentum_ensemble_study --end-date 2026-09-04`
5. `residual_momentum_study --end-date 2026-09-04`
6. `beta_hedged_momentum_study --end-date 2026-09-04` (12 cells; Upstox lake, as before)

That is the A2 pool: 29 trials (MFT-204). Every document now emits `deflation_series.periods`, so the pool's effective trial count applies. Score with the committed ranker; data quality is bypassed in scratch only for the reading, as MFT-193 did. a2mom's candidate-scoped route is re-derived separately (MFT-212).

## 3. Sensitivity at the 10 MFT-197 end dates (not documents; `intelligence/agents/reports/mft202_rescore_20261001/`)
- End dates: 2026-01-31, 02-28, 03-31, 04-30, 05-31, 06-30, 07-31, 08-31, 09-04, 09-16.
- At each end date, run a2mom's cell (`momentum_study` restricted to `12m1_quintile_longonly`) to a scratch output directory.
- Score it against the **pinned 09-04 pool's benchmark and effective trial count**, as MFT-197 held SR0 fixed. Re-running all 29 trials at 10 dates would itself be 290 new trials.

## 4. Executing-broker reading (the kill criterion)
- The pilot executes through Upstox until MFT-190. **Upstox's published schedule** (upstox.com/brokerage-charges, read 2026-10-01; corrected by the Head of Trading in session chat the same day) charges for equity delivery:
  - **brokerage of ₹20 per executed order, on buy and sell**, plus 18% GST, so ₹23.6 per order;
  - **DP of ₹20 + GST per scrip per day, only on sells**, i.e. when shares are debited from demat (CDSL ₹3.5 + Upstox ₹16.5). It is not charged per order, so a split sale of one scrip on one day pays it once.
- **The current cost model already charges DP of ₹20 + GST once per sold scrip.** Every study sells a scrip once per rebalance day, so its "per sell order" equals "per scrip per day" here. **Upstox's extra over the model is therefore the brokerage alone**, ₹23.6 per order on each side.
- It enters as extra bps per side, Δ = 23.6 / typical leg notional × 10⁴, through the ranker's own cost-stress shift: `shift = (10 + Δ − s₀) · F / 10⁴ / σ`, with s₀, F and σ from the document's `cost_sensitivity` and `deflation_series`.
- Typical leg notional = ₹5,000,000 / the document's `instruments_held` (106 in the current document, so Δ ≈ 5.0 bps per side).

**Correction, 2026-10-01, before any scoring:** an earlier draft named only Upstox's brokerage and did not state its DP charge or basis. The arithmetic (Δ ≈ 5.0 bps per side) is unchanged; the reasoning above is now explicit.

## 5. Kill criterion (fixed 2026-10-01 in the approval; restated)
**The a2mom pilot route ends** if its stressed P at the executing broker's rates is **below 0.90 at 2026-09-04**, **or below 0.87 at 6 or more of the 10 end dates**. No further re-scoring after this.

The outcome is accepted in either direction. It is recorded in research log 135, the evidence pack and Linear.
