# Promotion evidence pack — a2mom_12m1_quintile_longonly

**Candidate:** `a2mom_12m1_quintile_longonly` (`study.study` family: `A2 cross-sectional momentum, monthly rebalance`)
**Backtest document(s):** `research/data/analytics/backtest_a2mom_12m1_quintile_longonly_20260916.json`
(sha256 `e9fac14c0d7dcbad10bf9ae67cf188ad2359facff798a06f6cb2c01ead265ea5`)
**Assembled by:** Claude Code session (research support) — **not an approver**
**Date assembled:** 2026-09-21
**Proposed factory name:** `a2mom_12m1_quintile_longonly`

> **STATUS: NOT READY FOR APPROVAL — DRAFT.** Sections 1–6 are complete and pass.
> **Section 7 does not.** Of the five original blockers, **B1, B2, B3 and B4 are
> closed (2026-09-21)**; **B5 alone remains open**, and it is the one that needs
> live-feed sessions rather than a code change. Do not sign the Approval table
> until every one is closed. This draft exists so the approver can
> see exactly what is and is not established, not to invite a signature.

---

## 0. Divergences from TEMPLATE.md (read first)

The template predates three changes to the gate set and to data-quality routing.
Where this pack and the template disagree, the pack records what the ranker
actually did.

| Template says | Reality on 2026-09-21 | Consequence |
|---|---|---|
| "all **nine** gates PASS" | **Ten** gates. `position_granularity` was added as gate defect #12 (2026-09-16) | Section 1 has ten rows |
| `F = FROZEN_HYPOTHESIS_FAMILY_COUNT = 14` | **F = 16** (MFT-100 raised 14→15 for A14; MFT-101 15→16 for A15) | Required P(skill) is **0.99687**, not 0.99643 |
| Data quality "must read `RESEARCH_CLEAN` / `alpha_allowed: true`" on `research_historical_data_quality.json` | That signal reads **`PARTIAL` / `alpha_allowed: false`** | The candidate is admitted by the **candidate-scoped PIT route** approved by Deepak Chauhan, Founder, 2026-09-19 — a mechanism that postdates this template. See Section 1 and Blocker B2 |
| `era_stability` = "weaker era `t ≥ 2.0`" | Gate defect #14 (approved 2026-09-17) replaced this with a **two-sample difference test** | Section 1 row 10 states the rule actually applied |

---

## 1. Ten-of-ten gate pass

`alpha_candidate_ranker.py` returns **`recommendation: PAPER_TRADE`**, 10/10 gates,
`failed_gates: []`, `concerns: []`.

- **Ranker run:** `AGENT_TEST_MODE=true .venv/bin/python intelligence/agents/research/alpha_candidate_ranker.py --run-once`
  on **2026-09-21**. Output `{"ok": true, "status": "OK", "candidates": 1, "promotable": 1}`.
  Archived at `docs/mft_readiness/promotion_evidence_pack/evidence/ranked_candidates_a2mom_20260921.json`
  (sha256 `1c3a5b74c4252b8852b8ec7b4b7c7c640c0ce98f9dea3ac62ebd149073146f6d`).
- **Data-quality signal it ran against — DOES NOT MEET THE TEMPLATE'S REQUIREMENT:**
  `intelligence/agents/signals/research_historical_data_quality.json` reads
  `classification: PARTIAL`, `alpha_allowed: false`, `generated_at 2026-09-08T23:16:24+05:30`,
  `unit: minutes`, `interval: 1`. Reason: *"Lake is usable for exploratory research
  but fails clean backtest thresholds."*
  The candidate is instead admitted through
  `intelligence/agents/signals/research_candidate_pit_quality.json`
  (`generated_at 2026-09-19T13:24:39+05:30`, approval **Deepak Chauhan, Founder, 2026-09-19**),
  which scores this candidate **`RESEARCH_CLEAN`** on 15 of 15 scoped checks while
  explicitly retaining the global block (`global_platform_quality_remains_binding: true`).
  Scope: *"NSE bhavcopy point-in-time adjusted daily panel used by the frozen A2
  liquid-500 momentum candidates"*; scenario `next_close_4bps__cap025pct_extra100bps`.
- **Corpus state at the run:** 115 candidate documents on disk (14 superseded by
  newest-per-`alpha_name`), **16 families**, required P(skill)
  `1 − (1 − 0.95)/16 = 0.99687`. Only **1** of the 115 was eligible to be scored —
  the other 114 are held out by the global `PARTIAL` block and have no scoped report.

| # | Gate | Threshold in force | Result (ranker `detail`) | PASS? |
|---|---|---|---|---|
| 1 | `net_edge_bps` | `max(10 bps, 6.5%/yr × holding)` = **178.48 bps** (69.2-session hold) | **825.11 bps** | **PASS** |
| 2 | `deflated_sharpe` | P(skill) ≥ **0.99687** (0.95 corrected for 16 families) | **0.9995**, vs selection-bias benchmark **0.765**, observed Sharpe 1.290, 71 deflation observations | **PASS** |
| 3 | `purged_walk_forward` | `purged=true`, `embargo_bars ≥ 1`, `train_sharpe > 0`, test/train ≥ 0.70 | `purged=true`, `embargo_bars=5`, `n_splits=5`, train 0.884, test 1.290, **retention 1.459** | **PASS** |
| 4 | `sample_size` | ≥ 30 observations AND ≥ 3.0 OOS years | **71 rebalances over 5.63 years** (`observation_basis: rebalances`) | **PASS** |
| 5 | `signal_half_life` | holding ≤ 2× half-life; half-life only if IC `t ≥ 2.0` | holding **25,948.5 min** vs half-life **41,924.1 min** (111.8 sessions). IC at lag 0 = 0.03932, **t = 2.85** | **PASS** |
| 6 | `capacity` | per-leg capacity ≥ `gross/instruments_held`, trimmed-decile basis (≥30 legs) | **₹4,212,713** available vs **₹47,170** required — **89.3×** | **PASS** |
| 7 | `position_granularity` | per-leg stake ≥ 10× smallest expressible position (gate defect #12) | ₹47,170 buys **138.8** shares at ₹339.86 median close | **PASS** |
| 8 | `point_in_time` | survivorship-free universe AND corporate-action-adjusted prices | `point_in_time_data: True`; source `data.research.liquid_universe` (point-in-time) over the **NSE bhavcopy PIT-adjusted panel** (`pit_panel`) | **PASS** |
| 9 | `universe_benchmark` | positive excess over equal-weighted hold of own universe at `t ≥ 2.0` | **+1006.2 bps/yr** (book 2303.1 vs universe 1296.9), **t = +3.243**, 122 periods | **PASS** |
| 10 | `era_stability` | **gate defect #14 rule:** both eras positive, pooled `t ≥ 2.0`, and eras must **not differ** (Welch \|t\| < 2.0) | boundary 2021-09-30; early +77.0 bps/mo **t=2.117** (61 periods), late +67.3 bps/mo **t=2.594** (61); pooled t = +3.24 | **PASS** |

**Reproducibility — SATISFIED (B1 closed 2026-09-21).**

- **Commit:** `7086d9fa855ca13ef048d8c9aa7f0415329af83a` ("Initial commit: VOID
  SYSTEMS trading platform and research corpus"), the repository's first commit.
  It pins all 115 evidence documents, the ranker, the gate set and this pack.
- **Command:** `AGENT_TEST_MODE=true .venv/bin/python intelligence/agents/research/alpha_candidate_ranker.py --run-once`
- **Verified:** re-run against a clean tree at that commit
  (`git status --porcelain` empty) reproduces
  `{"ok": true, "status": "OK", "candidates": 1, "promotable": 1}`.
- `.gitignore` gained `research/data/lake/`: CLAUDE.md states the lake is never
  committed, the path moved in the tree reorg and the rule did not follow it,
  leaving 23 GB stageable. `.env` was already excluded; a credential scan over
  753 staged text files returned only fake test fixtures.

---

## 2. Out-of-sample confirmation

- **Confirmation type: disjoint universe.** `a2conf_a2mom_12m1_quintile_longonly`
  (`research/data/analytics/backtest_a2conf_a2mom_12m1_quintile_longonly_20260916.json`,
  sha256 `c4c5b8fc817f0755a9f658a40999bef4d281db657ac1c94ed286d20d5052fc80`), run on
  **1,480 names ranked beyond the top 500 at *every* rebalance** — never a member,
  so genuinely unsearched rather than merely absent on the last date. Overlap with
  the parent universe is a hard failure in code (`assert_disjoint`), and
  `declared_cell()` raises on any configuration A2 never declared.
  **Why this is the right test here:** A2 selects per name on a ranked formation
  return, so a universe swap genuinely re-draws the selection — unlike A8, where
  `earnings_confirmation_study.py` argues a swap re-draws little because nothing
  was chosen per name.
- **Lineage:** the confirmation document sets `study.confirms: a2mom_12m1_quintile_longonly`,
  so under gate defect #11 it is pooled against A2's own trial pool rather than a
  permissive family-of-one. **VERIFIED since the B3 fix (2026-09-21)** — the
  confirmation is now scored, and its `deflated_sharpe` block names the parent it was
  pooled with.
- **Result:** net edge **+760.10 bps**, Sharpe **1.430**, 71 observations, selection
  excess **+863.7 bps/yr at t = +2.552** over an equal-weighted hold of *its own*
  1,480-name universe. Era split: early +62.1 bps/mo (t = 1.633), late +58.3 (t = 2.064).
  Under the **corrected gate defect #14** rule (eras must not *differ*; Welch t on
  early−late ≈ 0.08) this **passes** `era_stability` — it failed only under the
  superseded "each era ≥ 2.0" power test.
- **Non-inversion: CONFIRMED.** Sign and direction hold. Parent +10.06%/yr → confirmation
  **+8.64%/yr**, both positive and both significant. This is *not* the A4/A4b shape
  (+55 → −58 bps); the effect replicates, ~20% smaller, on names the search never saw.
  A2h established the standard errors are near-identical across the two universes
  (36.4/38.0 early, 25.9/28.2 late), so the smaller t reflects a smaller **effect**
  outside the top 500, not a noisier **measurement**.
- **Scored independently: YES, since 2026-09-21 (B3 fix).** The confirmation is now
  scored by the ranker even though it remains *ineligible to be ranked* — it has no
  candidate-scoped executable replay. It reads **10/10** in its own right, so it
  contradicts nothing and correctly adds no gate to the parent (gate defect #13 is
  deliberately asymmetric: a clean confirmation banks no free PASS). Before the fix
  it was not scored at all, so the contradiction check could not have fired had it failed.

---

## 3. Capacity at the actual book size

- **Book size used: ₹5,000,000**, the operator's stated small book (`CLAUDE.md`
  Move 6 revised — an operator decision, not a module default). The module default
  is ₹50M and is **not** used: at ₹50M this candidate's predecessor failed capacity,
  and the small book is what makes it viable.
- **Per-leg stake:** `gross_notional / instruments_held` = 5,000,000 / **106** = **₹47,170**.
- **Per-leg capacity:** `capacity_inr` = ₹223,362 (strict minimum over every leg);
  **`capacity_trimmed_inr` = ₹4,212,713** on the trimmed-decile basis
  (`capacity_untradable_fraction` 0.10, `capacity_legs_measured` 561 — well above
  the 30-leg minimum for the trimmed rule), with `capacity_execution_days = 10`
  (the full cap, earned by a 69-session hold).
  **Margin over the per-leg stake: 89.3×.** The strict figure alone clears it 4.7×.
- **Whole-share-granularity floor:** `CLAUDE.md` puts it at ~₹2M, where a ~135-name
  book holds ~20 shares/name. This book is **₹5M over 106 legs = ₹47,170/leg =
  138.8 shares** at the ₹339.86 median close — **6.9× the 20-share floor**, and gate 7
  scores it explicitly. Clears with margin.
- **Edge and capacity at the same universe size — HOLDS, and this is the point of
  difference from A8.** A8 passed capacity at 500 names and collapsed to +2.96 bps
  at 100. Here the effect **survives outside** the capacity-supporting universe:
  the confirmation earns **+863.7 bps/yr (t = 2.55)** on 1,480 *lower*-liquidity names.
  The edge is not a liquidity artifact of the top 500, and the book that trades it
  sits in the most liquid band. Both conditions hold together.

---

## 4. Cost-model parity

- **Instrument class:** `EQUITY_DELIVERY` (`study.instrument_class: equity_delivery`).
  Correct for a monthly-rebalanced cash book held ~69 sessions.
- **Round-trip cost, three ways.** Brokerage is per-order and flat above the cap, so
  the figure depends on slicing. Reported at both the canonical reference and at the
  notional this strategy actually trades:

  | Notional per leg | `./build/test_india_transaction_costs` | `india_costs.py` mirror | agreement |
  |---|---|---|---|
  | ₹10,00,000 (canonical reference) | **22.6965 bps** | **22.6965 bps** | exact |
  | **₹47,170 (this strategy's per-leg stake)** | — (binary prints the ₹10L table only) | **32.2309 bps** | — |
  | ₹66,667 (flat-fee cap) | — | 29.3045 bps | — |

  - **The candidate's own backtest cost line uses the same function, not a copy.**
    `bar_backtester.py:544` calls `india_costs.one_side(notional, sell_side, instrument_class)`
    on **each actual per-leg fill**, so the small-notional brokerage penalty is charged
    at the real trade size rather than at a book-level average. Parity is structural
    here, not a numeric coincidence.
  - **Parity test: `tests/unit/test_india_costs.py` — 14 passed, 0 skipped**
    (`PYTHONPATH=research:intelligence AGENT_TEST_MODE=true .venv/bin/python -m pytest tests/unit/test_india_costs.py -q`).
    The C++ binary was **built for this pack** (`cmake --build build --target test_india_transaction_costs`);
    before that the cross-check silently **skipped** with *"C++ cost test binary not built"*.
    The MFT-056 reference `3.99652` bps equity-intraday is confirmed by the binary.
  - Agreement tolerance: **exact to 4 decimal places** on every shared rate.
- **Slippage assumption:** `study.slippage_bps = 2.0` per side. **This is an assumption,
  not a measurement** — the desk holds no quote data (`CLAUDE.md` A3/A11). Mitigating
  facts specific to this candidate: it is a **monthly** book, so slippage is paid
  ~12×/yr against an 825 bps round-trip edge, and it trades the **most liquid 500
  NSE names**, where `CLAUDE.md`'s tick-floor work measured a 0.40 bps median /
  1.06 bps mean half-spread with only 12% of names above 2.00 bps. **No sweep has
  been run for this candidate.** See Blocker B5.
- **Brokerage regime:** the per-leg notional **₹47,170 sits BELOW the ₹66,667 flat-fee
  cap**, so this book pays the percentage rate, not the flat ₹20 — 32.23 bps round
  trip instead of the canonical 22.70. **Slicing implication: child-order slicing is
  free below the cap** (brokerage is purely proportional there), so the execution
  scheduler may slice freely without a cost penalty. Above the cap it would not be.

---

## 5. Instrument scope

- **`universe_fingerprint`:** `03fd1c3ebf16`. Two results are comparable only when
  this matches; any re-run reporting a different fingerprint invalidates Section 1.
- **Segment:** `NSE_EQ` (cash equity, delivery). **No F&O, no MCX/NCD, no index.**
- **Universe construction:** point-in-time liquid universe from
  `data.research.liquid_universe`, **target size 500**, **monthly** rebalance,
  index-style hysteresis (enter at rank ≤ target, leave past target×1.20).
  `universe_members_ever = 1,291`; `instruments_held = 106` concurrently (the top
  quintile of the live membership). Sessions 2015-06-01 → 2026-09-04 (2,783).
- **Instrument count validated:** 106 held of 1,291 ever-member, drawn from the
  ~3,390-entity bhavcopy PIT panel.
- **Out-of-scope behaviour — NOT YET IMPLEMENTED.** No strategy code exists, so the
  MFT-109 skip-and-count mechanism has nothing to live in. When `on_book` is written
  it must **refuse and count** an instrument outside `NSE_EQ` / outside the current
  PIT membership, never size it to zero silently. See Blocker B4.
- **Explicit statement:** *"This candidate is validated only for NSE_EQ cash-equity
  delivery, long-only, on the point-in-time liquid-500 universe fingerprinted
  `03fd1c3ebf16`, at a ₹5,000,000 gross book. Any extension — a different segment,
  a short leg, a different universe target, or a materially different book size —
  requires a new pack."*
- **Why this scope escapes the constraints that killed four other families:**
  it is **long-only in cash equity**. No SLB borrow is needed (`study.short_leg_requires_slb: False`),
  so the 46-name SLB / 210-name SSF wall from A8e does not apply; and shares are
  divisible, so gate defect #12's ₹303k lot floor does not apply.

---

## 6. Sizing rule

- **Rule:** equal-weighted long-only top-quintile by 12-1 momentum
  (`formation_months: 12`, `skip_months: 1`, `construction: quintile`, `leg: longonly`),
  rebalanced monthly, with `drop_dust` removing untradable weights at source.
- **Gross book:** ₹5,000,000. **Per-leg stake:** ₹47,170 across 106 legs.
  **Rebalance cadence:** monthly (71 rebalances scored out-of-sample; holding
  period 25,948 min ≈ 69 sessions).
- **Mapping onto `RiskGate` caps** (current `config.yaml`):

  | Cap | Current value | Notional intent | Fit |
  |---|---|---|---|
  | `max_order_value` | **₹50,000** | one full leg at ₹47,170 | **ok (0.94×)** — a full un-sliced leg fits with 6% headroom; each of ~6 child slices is ~₹8,497 |
  | *(raised 2026-09-21)* | | | *see MFT-046 record below* |
  | `max_symbol_notional` (MFT-038) | **₹100,000** | per-name notional | **ok (0.47×)** — this is the cap that actually bounds per-name rupee risk |
  | `max_single_order_qty` | **25** | four child slices per name | ₹47,170 / ₹339.86 ≈ **139 shares/leg ⇒ ~6 slices**, not 4 |
  | `max_position_qty` | **500** *(raised from 100, MFT-046, 2026-09-21)* | per-name position cap | **ok** — 138.8 sh/leg. Per-name *rupee* risk unchanged, bounded by `max_symbol_notional` ₹100,000 |
  | `max_gross_exposure` | **₹5,000,000** *(raised from ₹2,000,000, MFT-046, 2026-09-21)* | total book | **ok** — gross equals capital; no leverage authorised |
  | `daily_loss_limit` | **₹15,000** | daily stop | 0.30% of gross; max drawdown in backtest ₹1,590,598 (31.8% of gross) |

  **RESOLVED 2026-09-21.** Both breaching caps were raised under a separate MFT-046
  approval — **Deepak Chauhan, Founder, 2026-09-21** — recorded at
  `docs/mft_readiness/evidence/mft-046-a2mom-risk-limits-2026-09-21.md`, signed and
  committed before the write, applied via `ConfigManager.write_risk_limits()` with a
  verified backup. **`daily_loss_limit` ₹15,000 was deliberately NOT raised**: at 0.30%
  of the book against a 31.8% backtested drawdown it may halt the strategy often in
  paper, and observing that is the point of paper. That approval covers the risk
  limits only — it does not approve this pack.
- **`CLAUDE.md`'s own warning applies directly:** a **quantity** cap cannot express a
  **notional** book — 100 shares is ₹63,000 in a ₹629 name and ₹10,000 in a ₹100 one,
  so `max_position_qty` binds hardest exactly where it matters least. This book spans
  106 names at a ₹339.86 median, so the cap's effective tightness varies ~6× across legs.
- **Known `RiskGate` limitations:** no per-name notional cap (MFT-038), no holding-time
  cap, no overnight guard. How this strategy stays within intent despite them:
  it is long-only (no short tail), monthly (turnover is bounded by construction, ~2,072
  round trips over 11 years across 106 legs), and equal-weighted (no concentration
  path). **None of that is enforced by the engine** — it is a property of the sizing
  rule, and an implementation bug would not be caught by `RiskGate`.
- **Mandatory stat-arb controls:** **not applicable.** This is not a stat-arb strategy;
  `stat_arb.activation_allowed` stays `false` and is untouched by this pack.

---

## 7. Required paper evidence before registration

| Link | Requirement | Artifact | Date | Status |
|---|---|---|---|---|
| Data quality (historical) | `RESEARCH_CLEAN` / `alpha_allowed: true` | `intelligence/agents/signals/research_historical_data_quality.json` | 2026-09-08 | **FAIL — `PARTIAL` / `false`.** Routed around per candidate by the 2026-09-19 scoped gate (`research_candidate_pit_quality.json`, `RESEARCH_CLEAN` for this candidate). Approver must accept the scoped route explicitly |
| Data quality (live capture) | `RESEARCH_CLEAN` for any live-feature path | `research/data/analytics/research/data_quality_*.json` | — | **NOT PRESENT.** No live-capture audit exists. This candidate uses no live features today, but paper trading will |
| Universe | approved universe + paper scope signal | `research/data/universe/approved_trading_universe_latest.json`; `intelligence/agents/signals/paper_strategy_scope.json` | 2026-09-19 | **PRESENT** — both regenerated 2026-09-19. Not yet re-run against this candidate's `universe_fingerprint 03fd1c3ebf16` |
| Paper validation | 5 full live-feed sessions, validated by `trading_firm --validate-upstox-paper-manifest` | `runtime/upstox_paper_validation_sessions.jsonl` | — | **FAIL — FILE DOES NOT EXIST. 0 of 5 sessions.** |
| Reconciliation | startup reconciliation + WAL + wall-clock audit (MFT-049/063/064/065) | — | — | **NOT EVIDENCED in this pack.** Not verified by this session |
| Sandbox order-ack | broker sandbox dry run (MFT-035) | — | — | **NOT EVIDENCED.** MFT-035 recorded as `Blocked` |
| Monitoring | dashboard + alerting confirmed against PID and `/internal/health`, not log freshness | — | — | **NOT EVIDENCED.** `CLAUDE.md` warns a `WARN` in `live_dashboard.py` reflects agent-log freshness only |
| Risk gates | all `RiskGate` checks active, none disabled for this strategy | `config.yaml` | 2026-09-21 | **ACTIVE and correctly sized** — the two breaching caps were raised under MFT-046 (Deepak Chauhan, Founder, 2026-09-21). No check is disabled. `daily_loss_limit` ₹15,000 (0.30%) deliberately retained and may halt the book often in paper |

**SEBI algo registration** — hard **live** prerequisite, independent of code
readiness and of this pack. Not a blocker on registration into the factory.
Noted, not satisfied.

**The registration act:** per MFT-022 the name is added to
`markets/strategies/base/strategy_factory.h`, `is_supported_strategy()`, and
`config.yaml: strategy_registry` **only after this pack is approved**. The factory is
fail-safe (unknown names → `ObserveOnlyStrategy`), so an unapproved name would not
trade — but it would show as live on dashboards and board reports, which is why
`strategy_lifecycle_manager.py`'s `DEFAULT_REGISTRY` is disabled. Registration
follows approval, never precedes it. Note also that the factory edit is a change
under `markets/` and additionally requires a **core-edit authorization record**
under `docs/mft_readiness/core_edit_authorizations/` in the same diff (MFT-092)
if it touches `apps/trading-core/` or `markets/connectivity/`.

---

## Outstanding blockers

Every one must be closed before the Approval table is signed.

| # | Blocker | Why it blocks | Closing action |
|---|---|---|---|
| ~~**B1**~~ | ~~The repository has no commits.~~ | — | **CLOSED 2026-09-21.** Initial commit `7086d9fa855ca13ef048d8c9aa7f0415329af83a`. `PAPER_TRADE` reproduced from a clean tree at that commit. `.gitignore` corrected to exclude the 23 GB lake; credential scan clean |
| ~~**B2**~~ | ~~Two governance artifacts contradict the ranker.~~ | — | **CLOSED 2026-09-21 — the contradiction dissolves on evidence; there was no factual disagreement.** (1) `REPORT.md` (13:06) predates the residual resolution it calls "the next evidence work"; `residual_protocol.json` (13:23) and `residual_audit.json` (13:24) then drove the `raw` book's residuals to **0**, and the governing signal (13:24:39) records `research_clean: 1, blocked: 1`. The body is stale prose, not a competing finding. (2) `residual_audit.promotion_allowed: false` is **not** a candidate verdict: the Founder's own 2026-09-19 approval in `CLAUDE.md` states the scoped gate *"may change a research recommendation, but it does not register a strategy, start paper trading, satisfy MFT-022, or authorize live activation"* — `PAPER_TRADE` is that recommendation, and nothing has been registered. Reconciliation recorded as a dated addendum to `candidate_pit_quality_20260919/REPORT.md` (original body and approval unaltered; the file is not hash-pinned, and the gate was re-run to confirm) |
| ~~**B3**~~ | ~~Gate defect #13 is structurally inert on this candidate.~~ | — | **CLOSED 2026-09-21.** `rank_candidates` skipped ineligible documents *before* scoring them, so `contradicting_confirmations` read an empty gate list for the confirmation and could never fire. Fixed by scoring every document and ranking only eligible ones — eligibility decides what may be RECOMMENDED, never what may be OBSERVED about a pair. Verified end to end: perturbing the confirmation's late era to negative moves this candidate **10/10 `PAPER_TRADE` → 10/11 `MORE_RESEARCH`**, and the document was restored with its sha256 re-checked. A blocked child still demotes (failing closed), and the gate detail now marks it `(itself data-quality blocked)` so an approver can see the contradiction came from an unvetted document. 90/90 ranker tests pass; corpus unchanged at 115 documents, 16 families, 1 promotable |
| ~~**B4**~~ | ~~`RiskGate` caps do not admit the book.~~ **TWO breaches, not three.** `max_gross_exposure` ₹2M < ₹5M book (2.50×); `max_position_qty` 100 < ~139 shares/leg (1.39×). *`max_order_value` was previously listed here in error — ₹47,170 is below the ₹50,000 cap with 6% headroom.* No out-of-scope refusal mechanism exists either | The strategy as sized cannot pass pre-trade risk | **CLOSED 2026-09-21.** MFT-046 record drafted unsigned (`8ac63859`), then **approved in writing by Deepak Chauhan, Founder** and committed signed (`c685a74c`) *before* the config write, as the policy requires. Applied via `ConfigManager.write_risk_limits()`: `max_gross_exposure` ₹2,000,000→₹5,000,000, `max_position_qty` 100→500. Verified — backup `config.yaml.20260921T092025Z.bak` holds the old values, exactly 2 keys and 2 lines changed, still JSON-parseable, book now admitted (₹5M ≤ ₹5M; 138.8 ≤ 500 sh). `daily_loss_limit` deliberately left at ₹15,000 |
| **B5** | **Section 7 is largely unsatisfied.** 0 of 5 paper sessions; no live-capture DQ; reconciliation, sandbox order-ack and monitoring unevidenced. Slippage is a 2.0 bps assumption with no sweep for this candidate | These are the pack's own hard preconditions | Run the five sessions via `ops/scripts/upstox_paper_validation.sh`; evidence the remaining rows; run a slippage sweep |

**Two further notes the approver should weigh, which are not blockers:**

- **Era stability passes only under the corrected gate #14 rule, approved 2026-09-17,
  four days ago.** Under the superseded rule the parent cleared by 0.12 and the
  confirmation failed. A2h measured that the old pass held at only **63% of split
  boundaries** for this cell. The corrected rule is better justified — the two eras
  are statistically indistinguishable (Welch t = 0.22) — but this candidate's
  promotability is young and rests on a rule change that this desk's own notes flagged
  as "a promotion arriving through a measurement change".
- **Test Sharpe exceeds train** (1.290 vs 0.884, retention 1.459). Nothing is fitted,
  so this is regime rather than overfitting, and it is partly defused because the
  benchmark is relative. It is unexplained, and it is the shape that flagged A2b's
  beta bug. Per-split test Sharpes are dispersed: 1.97, 0.41, 2.67, 0.58, 0.79.

---

## Approval

| Field | Value |
|---|---|
| **Approved by** | *(UNFILLED — real name and role, Head of Trading. Never a session or agent identity. This pack was assembled by a Claude Code session, which may not sign it.)* |
| **Date** | *(UNFILLED — YYYY-MM-DD, before the factory edit)* |
| **Scope of approval** | *(proposed: `a2mom_12m1_quintile_longonly`, the NSE_EQ cash-equity long-only scope in Section 5 at a ₹5M gross book, for **paper trading under its own name only** — not live activation)* |
| **Conditions / residual risk** | *(proposed, at minimum: re-run Section 1 if `FROZEN_HYPOTHESIS_FAMILY_COUNT` moves off 16 or if `universe_fingerprint` changes from `03fd1c3ebf16`; close B1–B5; obtain the separate MFT-046 risk-limit approval; revisit if gate defect #14 is itself revised)* |
| **PR** | *(UNFILLED — link to the factory-registration PR once opened)* |
