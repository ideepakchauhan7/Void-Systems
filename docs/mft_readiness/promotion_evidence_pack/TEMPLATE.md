<!--
MFT-021 candidate-to-factory promotion evidence pack template. Copy this file
to <candidate-alpha-name>.md in this same directory and fill in every section
BEFORE any change that adds the candidate's name to
strategies/base/strategy_factory.h. See README.md for the process, including
who may fill in "Approved by".

Every section is mandatory. A section that cannot be completed is a blocker,
not an item to defer — the same principle alpha_candidate_ranker.py applies to
a missing gate: absence of evidence is failure, not a small penalty. If a
required confirmation route does not exist (see Section 2, the A8 case), the
candidate is not promotable, and that is a correct outcome.

Delete this comment block in the copy; keep the section headers.
-->

# Promotion evidence pack — <candidate-alpha-name>

**Candidate:** `<alpha_name>` (`study.study` family: `<family>`)
**Backtest document(s):** `data/analytics/backtest_<...>.json`
**Assembled by:** <role / session>
**Date assembled:** <YYYY-MM-DD>
**Proposed factory name:** `<name to be added to strategy_factory.h>`

---

## 1. Nine-of-nine gate pass

`agents/research/alpha_candidate_ranker.py` must return
`recommendation: PAPER_TRADE` for this candidate — **all nine gates PASS**. Not
`MORE_RESEARCH` (which allows up to two failures), not `REJECT`.

- **Ranker run:** `<command>` on `<YYYY-MM-DD>`, output archived at `<path>`.
- **Data-quality signal it ran against:** `agents/signals/research_historical_data_quality.json`
  — must read `classification: RESEARCH_CLEAN` / `alpha_allowed: true`, current
  as of the run (not a stale snapshot, not `PARTIAL`). Record `generated_at` and
  `instruments`.
- **Corpus state at the run:** number of candidates, `n_families`, and the
  family-adjusted deflated-Sharpe threshold in force
  (`1 − (1 − 0.95)/F`; F is `FROZEN_HYPOTHESIS_FAMILY_COUNT = 14` unless a
  named Head of Trading approval has raised it — `CLAUDE.md` MFT-016).

Fill one row per gate with the ranker's own `detail` string:

| # | Gate | Threshold in force | Result (`detail`) | PASS? |
|---|---|---|---|---|
| 1 | `net_edge_bps` | `max(10 bps, 6.5%/yr × holding period)`, net of the full STT/stamp/GST/brokerage/exchange stack + spread + impact | | |
| 2 | `deflated_sharpe` | P(skill) ≥ `1 − (1 − 0.95)/F`; pooled against the parent family if `study.confirms` is set; newest document per `alpha_name` | | |
| 3 | `purged_walk_forward` | `walk_forward.purged == true`, `embargo_bars ≥ 1`, `train_sharpe > 0`, `test/train Sharpe ≥ 0.70` | | |
| 4 | `sample_size` | `≥ 30` observations AND `≥ 3.0` out-of-sample years; OR the short-span route: `≥ 1.0` year AND `≥ 120` distinct decision dates, both reported | | |
| 5 | `signal_half_life` | holding period `≤ 2×` measured half-life; half-life only reported if IC `t ≥ 2.0` | | |
| 6 | `capacity` | per-leg capacity `≥ gross_notional / instruments_held` (trimmed-decile basis for `≥ 30` legs; `execution_days` credit where worked over days); else `≥ 2%` of book — **at the book size in Section 3, not the ₹50M module default** | | |
| 7 | `point_in_time` | `point_in_time_data` attested — survivorship-free universe AND corporate-action-adjusted prices, no lookahead in the instrument master (`pit_panel` for daily bars; state the source) | | |
| 8 | `universe_benchmark` | positive excess over an equal-weighted hold of the candidate's own universe at `t ≥ 2.0`; OR declared not applicable with a stated reason (dollar-neutral book) | | |
| 9 | `era_stability` | effect present in both halves of the sample, weaker era `t ≥ 2.0`; OR declared not applicable with a stated reason | | |

**Corporate actions on held positions (MFT-053, MFT-176):** a candidate that holds across
sessions may not be approved unless a bonus, split, rights issue or demerger on a held name
is caught before the next session. The engine does not adjust for any of them, so the
position's mark and share count would otherwise be silently wrong. State the control in
force: today, the `basket_replay.py prepare` refusal and the broker reconciliation (MFT-155,
live). A candidate that is flat by every close needs nothing here; say so.

**Reproducibility:** state the exact commit and command that reproduce
`PAPER_TRADE` from the archived corpus plus this candidate's document.

---

## 2. Out-of-sample confirmation

A **separate, pre-declared** study on data the search never touched. A 9/9 on the
discovery sample is not sufficient — `CLAUDE.md` records A4 reaching 5/7 and its
confirmation (A4b) inverting the sign (+55 → −58 bps), and A8b showing a drift
that generalised but died on capacity and era. Re-reading the same sample cannot
clear `deflated_sharpe`; only fresh data can.

- **Confirmation type:** disjoint universe OR forward-in-time window. State which
  and why it is the right test for this candidate (a universe swap is weak for a
  candidate that selected nothing per name — `CLAUDE.md`, `earnings_confirmation_study.py`).
- **Lineage:** the confirmation document sets `study.confirms: <parent alpha_name>`,
  so the ranker scores it against the parent's trial pool (gate defect #11), not
  a permissive family-of-one. Confirm the ranker read the field (its
  `deflated_sharpe` detail names the parent).
- **Result:** net edge, test Sharpe, train Sharpe, and the gate that fails if any
  — reported even when the confirmation passes.
- **Non-inversion:** the sign and the direction must hold. A confirmation that
  inverts closes the candidate.
- **If no confirmation route exists** (e.g. A8: NSE's earnings record ends
  2025-02, no disjoint-universe test is meaningful, and re-analysis cannot help),
  the candidate **cannot complete this pack**. That is a correct block. Do not
  substitute a weaker artifact.

---

## 3. Capacity at the actual book size

The module default is ₹50M. The operator's book is small (`CLAUDE.md` Move 6
revised). Capacity must be shown at the size the desk will actually run.

- **Book size used:** ₹<...>, and its source (a stated operator decision, not an
  assumption).
- **Per-leg stake:** `gross_notional / instruments_held` = ₹<...> across `<K>`
  concurrent legs.
- **Per-leg capacity:** `capacity_inr` = ₹<...> (or `capacity_trimmed_inr` = ₹<...>
  for `≥ 30` legs, stating the trimmed fraction and `execution_days` credit).
  Margin over the per-leg stake: `<n>×`.
- **Whole-share-granularity floor:** state it (`CLAUDE.md`: below ~₹2M a
  ~135-name book holds ~20 shares/name and the backtest stops describing
  anything tradable). The book size used must clear it with margin.
- **Edge and capacity at the same universe size:** show that narrowing the
  universe to what capacity supports does **not** destroy the edge (the A8 shape:
  passes capacity at 500 names, +2.96 bps at 100). Both must hold together.

---

## 4. Cost-model parity

`strategies/costs/india_transaction_costs.h` is the single source of truth.
`data/research/india_costs.py` mirrors it (`tests/unit/test_india_costs.py`
fails if it drifts); the C++ paper path was aligned by MFT-047 and is locked by
MFT-056's `test_paper_gateway_fee_model_matches_backtest_cost_model` against the
canonical `3.99652` bps equity-intraday reference.

- **Instrument class:** `<EquityIntraday / EquityDelivery / EquityFutures /
  EquityOptions / ...>`.
- **Round-trip cost, three ways, at the child-order notional this strategy will
  actually trade** (brokerage is per-order and flat above the cap, so the number
  depends on how the book is sliced — see MFT-036):
  - `./build/test_india_transaction_costs` for that class: `<bps>`
  - `india_costs.py` mirror: `<bps>`
  - the candidate's own backtest cost line: `<bps>`
  - agreement within `<tolerance>` bps: yes / no.
- **Slippage assumption:** state the bps used and that it is an assumption — the
  desk has no quote data (`CLAUDE.md` A3/A11). If the candidate is spread-
  sensitive, state the sweep.
- **Brokerage regime:** state whether the per-leg notional sits above or below
  the flat-fee cap, and the slicing implication.

---

## 5. Instrument scope

- **`universe_fingerprint`:** `<value>` (two results are only comparable when
  this matches — `CLAUDE.md`).
- **Segment:** `<NSE_EQ / NSE_INDEX / F&O / MCX-NCD>`.
- **Universe construction:** point-in-time liquid universe, target size `<N>`,
  rebalance `<cadence>`, hysteresis buffer `<...>`; or the explicit list.
- **Instrument count validated:** `<N>` of `<M>` available.
- **Out-of-scope behaviour:** the strategy must **refuse** an instrument outside
  this scope (skip and count, per the MFT-109 precedent), never size it to zero
  silently. State the mechanism.
- **Explicit statement:** "This candidate is validated only for `<scope>`. Any
  extension requires a new pack."

---

## 6. Sizing rule

- **Rule:** `<fixed fraction / half-Kelly / per-name notional target / ...>`, with
  the exact parameter values.
- **Gross book:** ₹<...>. **Per-leg stake:** ₹<...>. **Rebalance cadence:** `<...>`.
- **Mapping onto `RiskGate` caps** (`config.yaml` / `ProdConfig`): the values of
  `max_position_qty`, `max_single_order_qty`, `max_order_value_paise`,
  `max_gross_exposure_paise`, `daily_loss_limit_paise` that bound this strategy,
  and the notional intent each one is approximating. `CLAUDE.md` (2026-09-05): a
  quantity cap cannot express a notional book — state the gap.
- **Known `RiskGate` limitations** to note explicitly: no per-name notional cap
  (MFT-038), no holding-time cap, no overnight guard. State how the strategy
  stays within intent despite these.
- **Mandatory controls** (if stat-arb): regime filter, half-Kelly sizing,
  z-stops, leg-risk exits — confirmed present and not bypassed.

---

## 7. Required paper evidence before registration

All on **current-date** evidence. State the artifact path and date for each.

| Link | Requirement | Artifact | Date | Status |
|---|---|---|---|---|
| Data quality (historical) | `historical_data_quality_gate` → `RESEARCH_CLEAN`, `alpha_allowed: true` | `agents/signals/research_historical_data_quality.json` | | |
| Data quality (live capture) | `data_quality_gate` → `RESEARCH_CLEAN` for any live-feature path | `data/analytics/research/data_quality_*.json` | | |
| Universe | `instrument_universe_agent --run-once` → approved universe; `paper_universe_tuner` → scope signal | `data/universe/approved_trading_universe_latest.json`, `agents/signals/paper_strategy_scope.json` | | |
| Paper validation | 5 full live-feed sessions via `ops/scripts/upstox_paper_validation.sh`, validated by `trading_firm --validate-upstox-paper-manifest` | `runtime/upstox_paper_validation_sessions.jsonl` | | |
| Reconciliation | Startup reconciliation + write-ahead journal + wall-clock audit evidenced and reviewed (MFT-049/063/064/065) | | | |
| Sandbox order-ack | Dry run against the broker sandbox (MFT-035, currently `Blocked`) | | | |
| Monitoring | Live dashboard + alerting confirmed against the PID and `/internal/health`, not just log freshness | | | |
| Risk gates | All `RiskGate` checks active; no check disabled for this strategy | | | |

**SEBI algo registration** (gate 7 of `CLAUDE.md`'s mid-frequency list) is a hard
**live** prerequisite, independent of code readiness — noted here, not a
blocker on registration itself.

**The registration act:** per MFT-022, the candidate's name is added to
`strategies/base/strategy_factory.h`, `is_supported_strategy()`, and
`config.yaml: strategy_registry` **only after this pack is approved**. The
factory is fail-safe (unknown names → `ObserveOnlyStrategy`), so an unapproved
name would not trade — but it would show as live on dashboards and board
reports, which is why `strategy_lifecycle_manager.py`'s `DEFAULT_REGISTRY` is
disabled (`CLAUDE.md` Working Rules). Registration follows approval, never
precedes it.

---

## Approval

| Field | Value |
|---|---|
| **Approved by** | *(real name and role — Head of Trading. Never a session or agent identity. See README.md.)* |
| **Date** | *(YYYY-MM-DD, before the factory edit)* |
| **Scope of approval** | *(the candidate, the instrument scope in Section 5, and paper-trading under its own name — not live activation)* |
| **Conditions / residual risk** | *(anything the approver requires be revisited — e.g. re-run Section 1 if the family count moves)* |
| **PR** | *(link to the factory-registration PR once opened)* |
