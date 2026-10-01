# Promotion evidence pack — a2mom_12m1_quintile_longonly

## 2026-10-01 — The MFT-153 pilot route has ENDED (MFT-202, log 135)

The pre-declared re-score read P 0.8723, and stressed P at the executing broker's (Upstox) rates **0.8194**: below 0.90 at 2026-09-04 and below 0.87 at 10 of 10 end dates. The kill criterion fixed in the MFT-199–204 approval fired. **This pack cannot be approved for the pilot tier.** a2mom remains MORE_RESEARCH 11/12; any future route is forward evidence under MFT-181. Record: `docs/mft_readiness/evidence/mft-202-2026-10-01.md`. Everything below is history.

## Current readiness — 2026-09-30 (supersedes all historical verdicts below)

**DRAFT — NOT READY FOR SIGNATURE.** This pack is prepared for the **MFT-153 pilot
route at INR5M**, not full promotion. The approval table below remains unsigned.
No strategy registration, session start, capital allocation or configuration
change is authorized by this update.

The current document is
`research/data/analytics/backtest_a2mom_12m1_quintile_longonly_20260930.json`, SHA-256
`32116925ab9eb0e71a1e8a23b9c4d289be1f98c4d59ee46c87125e26bdc07a90`.
It is pinned to **2026-09-04**, priced at the approved Flattrade rates including DP.
Current ranking: **MORE_RESEARCH, 11/12**, only `deflated_sharpe` fails;
P = **0.9334** versus 0.95. At the 10 bps/side stress the pilot probability is
**0.9108**, above 0.90 with little margin. The ranker reads **PILOT_ELIGIBLE**.
The MFT-181 screen passes, but forward assessment is **ACCUMULATING**, with
**zero completed return periods**, and no forward promotion eligibility.

Current evidence is preserved in `evidence/ranked_candidates_a2mom_20260930.json`
and `evidence/a2mom_readiness_20260930.json`; the latter records the document,
ranking and quality-signal hashes and the exact blockers. The superseded
September-21 ranking and the historical sections below are not approval evidence.

### Governing order

**MFT-141's approved basket-replay exception resolves the old circular dependency:**
the five qualifying `basket_replay` sessions occur **before this pack is signed**.
The diagnostic is already implemented under MFT-143. It registers no alpha.
After the sessions and other prerequisites pass, the Head of Trading may sign
this pack against the pilot route. Registration and deployment follow that
signature; live activation remains separately gated.

| Requirement | Current evidence | Status / owner / closing action |
|---|---|---|
| Research data quality | MFT-179 exact scoped PIT approval, a2mom 16/16 RESEARCH_CLEAN | Passed for this document only; global platform remains PARTIAL. Research preserves the hash binding |
| Backtest and pilot gates | 11/12; P 0.9334, stressed P 0.9108; screen passes | Conditional pilot eligibility only. Head of Trading reviews end-date sensitivity and the small stress margin |
| Frozen strategy source | All four legacy source hashes verified; panel through Sep 30, 8 post-cutoff sessions | Passed on refresh; do not edit pinned signal/PIT sources without an approved amendment |
| First campaign basket | No decision rows yet | Blocked. Research must capture the actual first target; never substitute an in-sample basket or reconstruct a capture time |
| Ack threshold / broker evidence | `paper_validation_broker_ack_us` absent, effective default **0** | Blocked. Head of Trading sets the measured threshold under MFT-140 and resolves the evidence path after the Flattrade decision / MFT-190. Old Upstox evidence proves only its own path |
| Five qualifying sessions | `runtime/upstox_paper_validation_sessions.jsonl` absent | **0/5 evidenced.** Trading Ops runs the approved MFT-142 sequence through `basket_replay`; smoke sessions do not count |
| Basket sizing, scope and cost | MFT-142: 95% of INR5M; MFT-158: delivery share caps 50,000; frozen weights, scope fingerprint 03fd1c3ebf16 | Verify on the actual captured basket and current fills. Do not reuse historical sizing/fee estimates as session passes |
| Held-basket reconciliation | No held-basket campaign exists | Blocked. Ops/Risk prove shares, products, average costs, restored fees, cash and P&L at every session, including restart and liquidation; MFT-051/MFT-155 |
| Feed, drills and monitoring | Historical infrastructure evidence exists | Basket-session proof still required: capture DQ, broker ack, reconnect/token drills, lock/kill behaviour, alert delivery, named duty and backup; MFT-012/043/066/067/076/077 |
| Forward-promotion protocol | MFT-182 engine and tests implemented; legacy protocol remains advisory | Amendment draft at `evidence/a2mom_mft181_protocol_draft_20260930.json`. Research must validate the immutable input producer/calendar, cash headroom and structural-event handling, then obtain named approval before qualifying captures |
| Final pack signature | Blank | Head of Trading only, after the preceding requirements; MFT-022/MFT-153/MFT-046 |

### The five sessions, as approved in MFT-142

1. Enter the frozen basket through RiskGate and OMS, with delivery product and pacing.
2. Restart and hold; prove the journal restores the complete position and fee state.
3. Run the explicitly authorized portfolio-lock drill; prove delivery is frozen without accidental sales.
4. Re-emit the target or a genuine rebalance delta; prove idempotence.
5. Explicitly liquidate in paper; reconcile the flat book and all costs.

Each session must satisfy the complete MFT-142 pass criteria, duration, sandbox
ack threshold, feed quality, risk and monitoring checks. Controls and order
actions require their exact operator authorization; this pack starts nothing.

### Residual risks the approver must see

- The same study ended Sep 16 reads P 0.7950 (log 121); do not retune the cutoff to qualify it.
- Historical `risk` reports **7 book-lock events** and a worst session of
  **−11.31%**. The forward book must obey its 25% drawdown, 7% day-loss and
  −12.5% relative stops. The historical model is not proof of returns after those freezes.
- The legacy observer now records actual capture timestamps. The stop monitor
  enters only at a later close, rejects missing held prices, and counts completed
  return periods rather than accumulated target rows. Late catch-up targets are
  not historical forward trades. The current forward performance remains zero.
- The new shared ledger supports fixed-capital fractional target weights,
  next-close delta accounting and one order per name. Whole-share paper fills,
  corporate-action handling and real execution tracking require their own
  reconciliation. An unresolved held structural event blocks forward evidence.

### Current approval

| Field | Value |
|---|---|
| Route / capital | MFT-153 pilot, INR5,000,000; no scaling authorized |
| Head of Trading | **Unsigned** |
| Date / evidence hashes | **Pending completion and review of this current pack** |
| Sessions | **0/5 evidenced** |

---

## Historical pack (September 21 onward; retained as an audit trail)

All readiness, gate-pass and approval claims below are historical and are
superseded by the current section above. They must not be used to sign this pack.

**Candidate:** `a2mom_12m1_quintile_longonly` (`study.study` family: `A2 cross-sectional momentum, monthly rebalance`)
**Backtest document(s):** `research/data/analytics/backtest_a2mom_12m1_quintile_longonly_20260916.json`
(sha256 `e9fac14c0d7dcbad10bf9ae67cf188ad2359facff798a06f6cb2c01ead265ea5`)
**Assembled by:** Claude Code session (research support) — **not an approver**
**Date assembled:** 2026-09-21
**Proposed factory name:** `a2mom_12m1_quintile_longonly`

---

## 2026-09-30 — Pilot-route re-assembly (MFT-196). CURRENT: everything below this section is history.

**Status: NOT READY FOR APPROVAL.** The candidate is `PILOT_ELIGIBLE` (README § pilot route). The pack's own precondition, the five basket-replay paper sessions (B5, MFT-102), has **0 of 5** counting sessions. This section brings every figure current and states the risks; it does not invite a signature.

**Assembled by:** Claude Code session (MFT-196), **not an approver**. The Approval table at the end stays blank for the Head of Trading.

### P1. The ranker run this pack rests on

- **Document:** `research/data/analytics/backtest_a2mom_12m1_quintile_longonly_20260930.json`, sha256 `32116925ab9eb0e71a1e8a23b9c4d289be1f98c4d59ee46c87125e26bdc07a90`. Flattrade rates + DP (MFT-189), `--end-date 2026-09-04`, re-run with the MFT-170 blocks (existing numbers bit-identical to the MFT-179 run).
- **Run:** `.venv/bin/python intelligence/agents/research/alpha_candidate_ranker.py --run-once --test` (test mode only suppresses Telegram), 2026-09-30, published at commit `63b0235ef`. Output `{"ok": true, "status": "OK", "candidates": 1, "promotable": 0}`. Archived at `evidence/ranked_candidates_a2mom_20260930.json`, sha256 `833affd5caad809db51cd22db172fe77beb19c92c11e44936626da5883d9e91c`.
- **Data quality:** own route, `candidate_scoped_pit` under protocol `candidate_pit_quality_20260930`, approved by the Head of Trading 2026-09-30 (MFT-179): `RESEARCH_CLEAN`. The platform-wide signal is still `PARTIAL`.
- **Rules in force:** MFT-185 (per-strategy pool, required P 0.95, no cross-strategy correction) and MFT-170 (gates 12–13). The A2 pool has 17 trials; selection benchmark 0.1445 per observation.

| # | Gate | Result (ranker detail) | |
|---|---|---|---|
| 1 | `net_edge_bps` | 843.30 bps vs > 178.83 (69.3-session hold) | PASS |
| 2 | `deflated_sharpe` | **P = 0.9334** vs ≥ 0.95, 17 trials, per-observation net selection excess | **FAIL** |
| 3 | `purged_walk_forward` | test/train 1.454 | PASS |
| 4 | `sample_size` | 71 observations over 5.6 OOS years | PASS |
| 5 | `signal_half_life` | hold 25,999 min vs half-life 42,092 min | PASS |
| 6 | `capacity` | ₹4,212,713 per leg vs ₹47,170 (106 legs; strict ₹223,362) | PASS |
| 7 | `position_granularity` | 139.2 shares per leg at the ₹339 median close | PASS |
| 8 | `point_in_time` | attested (`pit_panel`) | PASS |
| 9 | `universe_benchmark` | +1,031.8 bps/yr, t = +3.30 | PASS |
| 10 | `era_stability` | early t +2.14, late t +2.67, pooled +3.30, Welch +0.21 | PASS |
| 12 | `drawdown` | worst trailing-252-session selection excess −7.98% vs > −12.5% | PASS |
| 13 | `cost_stress` | at 10 bps/side: edge 829.95 > 178.83; P 0.9108; no flip | PASS |

`MORE_RESEARCH` 11/12. **Pilot: `PILOT_ELIGIBLE`**: every gate but `deflated_sharpe` passes; P ≥ 0.90 read **at the cost stress** (0.9108); `study.leg = longonly`; frozen forward holdout declared, status fresh and hash-verified. Confirmation `a2conf_a2mom_12m1_quintile_longonly` (sha256 `d58ca90e…`, P 0.8857) fails only `deflated_sharpe`, so gate 11 raises no contradiction.

### P2. Pilot terms (README § pilot route; MFT-153 option A)

- **Book:** fixed at the tested **₹5,000,000**, 106 legs, ~₹47,170 per leg, delivery product under `config.execution_profiles` (portfolio mode, MFT-152 steps 1–5 landed).
- **Stops written in:**
  - **25% drawdown freeze** (`portfolio_max_drawdown_pct`, from a persisted peak) and **7% day-loss freeze** (`portfolio_max_day_loss_pct`): the engine locks the book (`PORTFOLIO_RISK_LIMIT`), never auto-sells, until `POST /internal/portfolio/acknowledge`. In `config.yaml` since `0ecbe06a` (MFT-046, approved 2026-09-26).
  - **−12.5% relative stop** (worst trailing-12-month excess): **freezes the book and recommends exit**; liquidation only by explicit `POST /internal/portfolio/flatten`. Today it exists as the advisory shadow monitor (`momentum_forward_holdout_20260918/relative_stop.json`, MFT-157, status `NO_FORWARD_DECISION_YET`). **Engine enforcement is not built** (MFT-153 "not yet implemented").
- **Scaling:** only after the ranker marks `stage_eligible` (stage 2: P ≥ 0.98, ≥ 24 forward months, positive forward excess) **and** the Head of Trading signs off by name with an MFT-046 record.
- **Demotion:** `FROZEN_RECOMMEND_EXIT` or `NOT_ELIGIBLE` withdraws the basis of any approval.

### P3. Risks the approver should weigh, stated plainly

1. **The margin is thin.** Pilot floor 0.90, read at the stress: **0.9108, a margin of 0.011**. At base cost the margin is 0.033.
2. **The result moves with the end date.** The same study ended 2026-09-16 instead of 2026-09-04 reads **P 0.7950** (MFT-179 comment, 2026-09-30). At n ≈ 70, 0.93 and 0.80 are within one reading's noise (log 120: a true IR of 1.1 passes 0.95 about 34% of the time).
3. **Forward evidence is nil so far.** Holdout frozen 2026-09-17: 8 post-cutoff sessions, **0 complete forward decisions** (`status.json`, 2026-09-30 20:47). The first decision comes at the end of October.
4. **The whole book will freeze repeatedly.** The strategy is judged on its excess, but the engine's limits act on the whole book. Over the test period the book would have hit the 25% / 7% freezes **7 times** (`risk.book_lock_events`), worst single session **−11.3%**, book drawdown **31.8%** (₹1,583,487). Each freeze stops trading until acknowledged. MFT-046 accepted this as a capital-review trigger, not a strategy test.
5. **Paper costs differ from live.** Research is costed at Flattrade (nil brokerage + DP); the paper engine still charges Upstox brokerage until the Flattrade gateway (MFT-190, `Blocked`) exists.
6. **Slippage is assumed.** 2 bps a side, stressed to 10 without a verdict flip (gate 13) and swept to 20 in MFT-132.

### P4. The `universe_fingerprint` condition (§5 below) and why it now reads differently

§5 says a different `universe_fingerprint` invalidates Section 1. The fingerprint has read `03fd1c3ebf16` (2026-09-16), `bca65c975448` (MFT-179) and `55e8b81c50cf` (now) while every result reproduced bit for bit (MFT-170 re-run, log 122). Cause, measured 2026-09-30: the fingerprint hashes the loaded price panel's **column names**, and the nightly refresh adds names listed after the pin. **26 of 3,409 columns carry no price at all up to 2026-09-04**; over priced names only the fingerprint is `046c92e05cf2`. **Proposed condition in place of §5's:** re-run Section 1 if a pinned re-run does not reproduce `sharpe_ratio`, `net_edge_bps` and the deflation series; the column-name fingerprint is recorded but not decisive. The fingerprint fix itself sits in `momentum_study.py`, a frozen holdout source, so it waits for the next approved amendment.

### P5. Section 7 re-audited against Linear, 2026-09-30

| Link | State | Issue(s) |
|---|---|---|
| Data quality (historical) | **Closed for this candidate:** own route `RESEARCH_CLEAN` (MFT-179, approved 2026-09-30) | — |
| Data quality (live capture) | Gate run on a smoke session (MFT-012 Done); closes for a2mom only on a replay session's capture | MFT-143 sessions |
| Universe / paper scope | Per-candidate NSE_EQ scope present (MFT-137) | closed |
| **Paper validation** | **0 of 5 counting sessions.** `runtime/upstox_paper_validation_sessions.jsonl` does not exist; two pre-campaign records only. Replay path, basket and order approved and built (MFT-141/142/143 Done). The broker-ack threshold is still unset | **MFT-102**, MFT-140, MFT-133 (In Progress) |
| Drills | Token expiry done (MFT-067); reconnect default fails closed (MFT-144); reconnect drill, live kill drill and idle kill servicing open | MFT-066, MFT-135 (In Progress), MFT-043 (Todo) |
| Reconciliation | Daily report exists, `paper_local_only` (MFT-051 Done); `previous_day_pnl_reconciled` still hand-set; broker holdings reconciliation is live-only | MFT-052 (In Progress), MFT-155 (Todo) |
| Sandbox order-ack | Evidenced; review not recorded | MFT-035 (Todo, Blocked) |
| Monitoring | Health served, dashboard reads the engine; alerting and SLOs undefined | MFT-076, MFT-077, MFT-083 (In Progress) |
| Per-session evidence | Clock sync and build hash not yet in the pack | MFT-072, MFT-114 (In Progress) |
| Risk gates | Portfolio limits in config (₹5M, 25%, 7%); delivery share caps (MFT-158) | closed |
| Relative stop in the engine | Advisory shadow monitor only | MFT-153 build (not filed as its own issue) |
| Live only (not needed for paper) | SEBI algo registration, broker engagement, compliance, Flattrade gateway | MFT-093..096, MFT-190 |

**What must happen before this pack can be approved:** the five replay sessions (MFT-102) with the broker-ack threshold set (MFT-140) and the drills in each (MFT-066, MFT-043). Everything else in the table is either closed or needed only before live.

---

### History (2026-09-21 → 2026-09-27), kept as assembled

> **2026-09-27: P = 0.941 AND `PILOT_ELIGIBLE` ARE SUPERSEDED.** Gate defects #16/#17
> (MFT-165, approved by Head of Trading) score `deflated_sharpe` on one series: the
> book's net out-of-sample selection excess per rebalance period, with its own moments.
> The superseding document is `backtest_a2mom_12m1_quintile_longonly_20260927.json`
> (same cells and window, pinned to 2026-09-04). It reads P = **0.8805**, still
> `MORE_RESEARCH` 9/10, and the pilot status is **`NOT_ELIGIBLE`** (floor 0.90). Do not
> approve this pack, or a pilot, against the figures below. Research log 101;
> `docs/mft_readiness/evidence/mft-165-2026-09-27.md`.

> **2026-09-26: THE CANDIDATE NO LONGER PASSES SECTION 1.** Gate defect #15 (MFT-148),
> approved by Head of Trading, scores `deflated_sharpe` per observation. The ranker
> now reads this document **MORE_RESEARCH 9/10**: P = **0.941** against 0.99722
> required at 18 families, and every other gate still passes. Section 1's
> "Ten-of-ten" table below records the rule it was assembled under and is kept as
> history, not as a current claim. This pack cannot be approved on the present
> evidence. Research log 77; `docs/gate_proposal.md` § gate defect #15.
>
> **Also 2026-09-26: the engine cannot hold this book.** §6's "no holding-time cap, no
> overnight guard" is stale. MFT-039/040 added both, and together with
> `auto_eod_flatten` (15:20), the 0.30% `daily_loss_limit` (kill switch + flatten) and
> the global intraday product `"I"`, a registered a2mom would be flattened on day one.
> Fix proposed in `docs/adr/0002-portfolio-mode-for-held-books.md` (MFT-152). A
> pilot-deployment route is proposed in `docs/gate_proposal.md` § pilot tier (MFT-153).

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
  1.06 bps mean half-spread with only 12% of names above 2.00 bps.
  **Swept 2026-09-25 (MFT-132)** at 2/5/10/20 bps per side, cell unchanged, fingerprint
  `03fd1c3ebf16` matched. The Section 1 excess (+1006.2 bps/yr) is **gross of all costs**
  (`benchmarks.held_period_returns` charges none). Charging each month's rebalance its
  statutory + slippage cost gives a net excess of **+850.6 bps/yr, t = 2.76 at 2 bps** and
  **+736.5 bps/yr, t = 2.40 at 20 bps**. Net t falls to 2.0 at **~40 bps/side** and the net
  excess reaches zero at ~141 bps/side. `net_edge_bps` goes from 825.11 to 795.06 against
  the 178.48 hurdle. Archive: `evidence/slippage_sweep_a2mom_20260925.json` (sha256
  `0aff636c268b1e2aef7e5d748f3bad8e64e57a28ccde2ad9ac957e45296acb02`); record
  `docs/mft_readiness/evidence/mft-132-2026-09-25.md`. **Slippage is still assumed, not
  measured**, but the result does not depend on it until it is ~20× the assumption.
- **Brokerage regime:** the per-leg notional **₹47,170 sits BELOW the ₹66,667 flat-fee
  cap**, so this book pays the percentage rate, not the flat ₹20 — 32.23 bps round
  trip instead of the canonical 22.70. **Slicing implication: child-order slicing is
  free below the cap** (brokerage is purely proportional there), so the execution
  scheduler may slice freely without a cost penalty. Above the cap it would not be.

---

## 5. Instrument scope

- **`universe_fingerprint`:** `03fd1c3ebf16`. Two results are comparable only when
  this matches; any re-run reporting a different fingerprint invalidates Section 1.
- **Segment:** `NSE_EQ` (cash delivery). **No F&O, no MCX/NCD, no index.** The `EQ` series includes
  ETF and MF units (INF ISINs), and `liquid_universe.py` does not filter them out, so the
  universe is not equity-only. See §5a (corrected 2026-10-01, MFT-210).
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

### 5a. Disclosures added 2026-10-01 (MFT-210, from the MFT-198 research debate)

- **Metals ETFs are held, and count as one position.** a2mom's book holds ETF/MF units when they rank
  in the top quintile: 0% of the book in 2016–18 and 2021–22, 0.2–0.3% in 2023–24, 3.5% in 2025 and
  **14.8% in 2026**, mostly gold and silver ETFs (GOLDBEES, SILVERBEES and their duplicates). The 2021–24
  out-of-sample result is not a metals bet; the current book and the forward holdout partly are.
  **Decision (Head of Trading, session chat, 2026-10-01): keep them in the universe, with no new cell.
  For concentration, all gold and silver ETF legs count as one position.** Excluding them changes the
  excess by about 1 bp a period (post hoc, `research_debate_20261001/data_agent/probe7.py`).
- **The deflated P is a band, not a point.** Two measured study defects push in opposite directions:
  the 12-1 warmup gap (biases P down) and the `EQ`-only panel, where names moved to `BE` book 0%
  (biases P up). With both fixed, a2mom reads **P ≈ 0.934, stressed ≈ 0.911** at 2026-09-04, and
  **0.90–0.94 / 0.87–0.92 stressed** across end dates, at Flattrade rates. The published 0.9334 / 0.9108
  is unchanged until the MFT-202 package is approved and run once. Its kill criterion is stated in
  advance: stressed P below 0.90 at the executing broker's rates ends the pilot route.
- **Score the pilot at the executing broker's rates.** The pilot executes through Upstox until the
  Flattrade gateway (MFT-190) ships. Upstox rates cost about 0.018 of P against Flattrade's, which puts
  the stressed P at about 0.89–0.90, on the floor.
- **The −12.5% relative stop is a risk brake, not a test of the edge.** Block bootstrap on full-history
  volatility: 4–8% false fires over 30 months at IR 1.1, and only 11–12% detection of a zero-edge book
  within 12 months (`research_debate_20261001/exec_agent/stop_boot.py`).
- **Operational:** a held name moved to `BE` has no price in the panel. The relative-stop monitor then
  writes `BLOCKED_UNPRICED` and exits non-zero (MFT-209); it does not report "within limit". The engine
  and the replay do not handle `BE`/ASM names yet (MFT-206).

Record: `docs/mft_readiness/evidence/mft-198-2026-10-01.md`. **This pack remains NOT READY FOR APPROVAL.**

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

> **Re-audited 2026-09-25 (MFT-131).** The rows below are the 2026-09-21 reading with later annotations. The current per-row state, with dated evidence paths, is **§7c** at the end of this file. Where the two disagree, §7c is current.

| Link | Requirement | Artifact | Date | Status |
|---|---|---|---|---|
| Data quality (historical) | `RESEARCH_CLEAN` / `alpha_allowed: true` | `intelligence/agents/signals/research_historical_data_quality.json` | 2026-09-08 | **FAIL — `PARTIAL` / `false`.** Routed around per candidate by the 2026-09-19 scoped gate (`research_candidate_pit_quality.json`, `RESEARCH_CLEAN` for this candidate). Approver must accept the scoped route explicitly |
| Data quality (live capture) | `RESEARCH_CLEAN` for any live-feed path | `research/data/analytics/research/data_quality_*.json` | — | **NOT RUN.** The gate exists (`research/data/research/data_quality_gate.py`) but has never been run on a session; no `data_quality_YYYYMMDD` artifact exists. Backlog **MFT-012**, not started, depends on MFT-101 |
| Universe | approved universe + paper scope signal | `research/data/universe/approved_trading_universe_latest.json`; `intelligence/agents/signals/paper_strategy_scope.json` | 2026-09-19 | **PRESENT BUT NOT FOR THIS CANDIDATE (corrected 2026-09-21).** Files are fresh, but `paper_strategy_scope.json` holds **23 `NSE_FO` keys and 0 `NSE_EQ`**, with policy `OPS_ONLY`, `data_quality_activation_allowed: False` and DQ date `20260520` (four months stale). This candidate is `NSE_EQ` cash delivery over a PIT liquid-500 universe (fingerprint `03fd1c3ebf16`, 1,291 members ever). The earlier "PRESENT" overstated it. The artifact does not describe this strategy's instruments. **Per-candidate scope PRESENT (2026-09-25, MFT-137):** `intelligence/agents/signals/paper_strategy_scope_a2mom_12m1_quintile_longonly.json`, built by `intelligence/agents/research/candidate_paper_scope.py` from the PIT panel through `liquid_universe.select_universe`: whole liquid-500 membership at the 2026-08-31 rebalance, **564 names → 564 `NSE_EQ|<ISIN>` keys, 0 unresolved, 0 F&O**, universe fingerprint **`03fd1c3ebf16` (matches the candidate)**, DQ basis the candidate-scoped PIT assessment (`RESEARCH_CLEAN`, 2026-09-19, re-verified against the evidence sha256). Instrument master as of 2026-09-08. The F&O diagnostic scope is unchanged. Built ahead of MFT-134 by Head of Trading override; a scope is not a registration, and no strategy code consumes it yet |
| Paper validation | 5 full live-feed sessions, validated by `trading_firm --validate-upstox-paper-manifest` | `runtime/upstox_paper_validation_sessions.jsonl` | — | **FAIL — 0 of 5 sessions.** Governed by backlog **MFT-101** (first honest session: orders > 0 AND fills > 0, isolated MFT-103 config) then **MFT-102** (five sessions, non-zero orders, every field *measured rather than defaulted*). See the 2026-09-21 audit below: `upstox_paper_validation.sh` against `config.yaml` would record `orders: 0` and does not satisfy MFT-102. **Campaign shape decided 2026-09-25 (MFT-134, Deepak Chauhan, Head of Trading): each of the five sessions replays an a2mom rebalance basket through RiskGate → OMS; only replay sessions count** (`docs/mft_readiness/evidence/mft-134-2026-09-25.md`) |
| Reconciliation | startup reconciliation + WAL + wall-clock audit (MFT-049/063/064/065) | `docs/mft_readiness/evidence/mft-049-2026-09-10.md`, `mft-063-2026-09-11.md`, `mft-064-2026-09-11.md`, `mft-065-2026-09-13.md` | 2026-09-10 → 09-13 | **EVIDENCED for startup/restart (partly).** All four items `Done` in `BACKLOG.csv`; MFT-065's SIGKILL drill reports **PASS** (OMS and PnL reconstructed from the journal, reconciliation gate passed). **Not evidenced: daily post-session reconciliation** — `reconcile.sh` has never run on a real session (**MFT-051**, no report exists), and `previous_day_pnl_reconciled` is still a hand-set config boolean (**MFT-052**). Whether MFT-035's "reviewed" precondition was met is not recorded |
| Sandbox order-ack | broker sandbox dry run (MFT-035) | `ops/scripts/upstox_sandbox_order_latency_probe.sh` (exists, 13 KB) | — | **NOT RUN — MFT-035 `Blocked`.** Its dependencies (MFT-025/049/063/064) are all `Done`, so the block appears to rest on the "complete **and reviewed**" clause in its notes rather than on missing work; that review is not evidenced anywhere. The status may be stale, but only a reviewer can say so. `UPSTOX_SANDBOX_ACCESS_TOKEN` is configured (key present in `.env`; value not read) |
| Monitoring | dashboard + alerting confirmed against PID and `/internal/health`, not log freshness | `infrastructure/ops/monitoring/healthcheck.sh` (exists) | — | **NOT EVIDENCED, and unverifiable without a running engine.** `/internal/health` is served by the engine and no session has run. Separately, `full_stack_paper_status.sh` references a dead path (see audit) |
| Risk gates | all `RiskGate` checks active, none disabled for this strategy | `config.yaml` | 2026-09-21 | **ACTIVE and correctly sized** — the two breaching caps were raised under MFT-046 (Deepak Chauhan, Founder, 2026-09-21). No check is disabled. `daily_loss_limit` ₹15,000 (0.30%) deliberately retained and may halt the book often in paper |

### 7a. Section 7 audit, 2026-09-21 (read-only; nothing was run against the broker)

Method: read `BACKLOG.csv` and the evidence records, checked that referenced scripts and artifacts exist and that their paths resolve, and ran nothing that touches the broker or the engine.

**Result: of eight rows, one is fully satisfied (risk gates), one is satisfied for restart-recovery only (reconciliation), and six are not evidenced or fail.** More importantly, the audit found that the route this pack pointed at for B5 is not the route the backlog defines.

**1. The backlog defines B5's closure differently from what was recommended earlier.**
- **MFT-101** (M1 acceptance) must come first: *one full-length session with orders > 0 and fills > 0*, on the **isolated MFT-103 config** from `paper_smoke_session.sh`, with `config.yaml` `observe_only` left true and unchanged, and a full evidence pack (manifest, metrics, system.log, non-empty trades.log, DQ artifact, reconciliation report, NTP offset, build hash). All eight of its dependencies are `Done`.
- **MFT-102** (M2 acceptance) is the five-session campaign: *non-zero orders in each session, and every manifest field measured rather than defaulted.* It depends on MFT-043 (kill-switch drill), 051 (daily reconciliation report), 065, **066 (WebSocket reconnect drill)** and **067 (token-expiry and refresh drill)**.
- **Consequence.** The two manifest attestations `token_refresh_test_passed` and `pnl_reconciled` are meant to be *outputs of drills MFT-067 and MFT-051/052*, not environment variables set by hand. Running `upstox_paper_validation.sh` against `config.yaml` (`observe_only: true`, no strategy) records `orders: 0`, and setting those variables true would be attestation without measurement. The C++ validator would accept it; MFT-102's definition of done would not. **That approach should not be used to close B5.**

**2. The designated first step could not run — REPAIRED 2026-09-21 (`e4ec80b6`): `paper_smoke_session.sh` now exits 0 and generates the isolated config, `config.yaml` unchanged by hash.** `paper_smoke_session.sh` references `void-systems/infrastructure/ops/scripts/prepare_paper_smoke_config.py` and `void-systems/intelligence/agents/signals/paper_smoke_session.json`. Neither path exists: the repository root already *is* `void-systems`, and the files live at `infrastructure/…` and `intelligence/…`. With `set -euo pipefail` it fails at once. Same defect class as the `.gitignore` lake path, from the same tree reorganisation.

**3. That defect was wider than one script — infrastructure/ repaired in `e4ec80b6`; the rest remains open (see below).** Scanning nine session scripts for `void-systems/`-prefixed paths found **19 dead references across 5 of them**, including all three that `CLAUDE.md` names as the sanctioned way to run a session: `full_stack_paper_session.sh` (10 of 10 dead), `full_stack_paper_eod.sh` (5 of 5), `full_stack_paper_status.sh` (1 of 1), plus `morning_start.sh` (1) and `paper_smoke_session.sh` (2). Clean: `upstox_paper_validation.sh`, `reconcile.sh`, `upstox_sandbox_order_latency_probe.sh`, `pre_live_check.sh`. Separately, `reconcile.sh` defaults its output to `data/analytics/reconciliation`, which resolves under the repo root rather than `research/data/analytics/` and would create a stray directory.

**4. Other findings.**
- The paper scope does not describe this strategy (see the Universe row). *Addressed 2026-09-25 (MFT-137) by a separate per-candidate scope; the diagnostic scope is unchanged.*
- Backlog IDs **MFT-100 and MFT-101 collide** with `CLAUDE.md`, which uses the same numbers for the A14 and A15 hypothesis-family approvals (each flagged there as "number session-assigned, reconcile with the backlog tracker"). In `BACKLOG.csv` MFT-100 is the live-activation authorization package and MFT-101 is the first honest paper session. Anyone citing "MFT-101" is ambiguous until reconciled.
- `MFT-035`'s notes and `MFT-101`'s notes each contain a stale statement (MFT-084 is `Done`, not outstanding).
- No strategy code for this candidate exists in the factory, so even a correct MFT-101 session exercises the `paper_smoke` diagnostic, not momentum. That is expected under MFT-022 and is recorded so it is not mistaken for strategy validation.

**Corrected path to closing B5:** repair the dead paths → run `paper_smoke_session.sh` and the launch command it prints (MFT-101) → run the drills MFT-066 / 067 / 043 during sessions → produce the daily reconciliation report (MFT-051/052) → run the live tick DQ gate (MFT-012) → then the five-session campaign (MFT-102) with measured fields. MFT-035 needs a reviewer to lift or confirm its block.

**SEBI algo registration** — hard **live** prerequisite, independent of code
readiness and of this pack. Not a blocker on registration into the factory.
Noted, not satisfied.

**The registration act:** per MFT-022 the name is added to
`markets/strategies/base/strategy_factory.h`, `is_supported_strategy()`, and
`config.yaml: strategy_registry` **only after this pack is approved**. The factory is
fail-safe (unknown names → `ObserveOnlyStrategy`), so an unapproved name would not
trade — but it would show as live on dashboards and board reports, which is why
`strategy_lifecycle_manager.py`'s `DEFAULT_REGISTRY` was disabled *(that agent was deleted with the layer1–10 agent layer on 2026-09-23, `b3501b64`; the dashboards now read the engine directly)*. Registration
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
| **B5** | **Section 7 is largely unsatisfied.** 0 of 5 paper sessions; live-capture DQ never run; sandbox order-ack `Blocked`; daily reconciliation and monitoring unevidenced; ~~paper scope is 23 F&O keys and does not describe this candidate~~ (per-candidate NSE_EQ scope built 2026-09-25, MFT-137; see the Universe row); ~~slippage is an unswept 2.0 bps assumption~~ (swept 2026-09-25, MFT-132: net excess +736.5 bps/yr at t = 2.40 at 20 bps/side; t = 2.0 at ~40 bps; see Section 4) | These are the pack's own hard preconditions | **Re-scoped 2026-09-21 by the Section 7 audit (§7a).** Closure runs through backlog MFT-101 then MFT-102 with measured fields, not through `upstox_paper_validation.sh` plus attestation variables. First repair the dead `void-systems/` paths in the session scripts. Cannot be closed by a code change alone: it needs live-feed trading days. **Re-audited 2026-09-25 (MFT-131, §7c):** sandbox order-ack is now evidenced (awaiting review); 0 of 5 counting sessions; 16 items remain open, each mapped to an MFT issue in §7c. **It cannot close in the order the records now state:** MFT-134 counts only replay sessions, which follow pack approval, while this row requires them before approval (MFT-141). **Resolved 2026-09-26 (MFT-141, approved by the Head of Trading):** the five sessions run first, as a paper-only `basket_replay` diagnostic under a recorded MFT-022 exception (`docs/mft_readiness/evidence/mft-141-2026-09-26.md`). They remain a precondition of this approval. The basket, pass criteria and session shape are in `mft-142-2026-09-26.md`. Approval still also needs a promotable candidate or an approved pilot tier (MFT-153). **2026-09-26 (MFT-067, approved):** the per-session token field is now measured (`token_valid_through_session`), and the once-per-campaign expiry drill passed (`intelligence/agents/reports/token_drill/20260926_221033.json`) |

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


### 7b. Path repair, 2026-09-21 (`e4ec80b6`)

Three defects, one cause (the tree was flattened; the tooling still assumed the old parent-relative layout): **(a)** 189 dead `void-systems/`-prefixed references in 45 files; **(b)** `common.sh` and 14 other scripts computed the repo root one level too shallow, so 21 scripts resolved `REPO_ROOT` to `infrastructure/` and could not find `config.yaml` or `.venv`; **(c)** the `.pth` meant to make `agents`/`data`/`ops` importable was never installed and no script set `PYTHONPATH`, so every shell-launched script would have failed on `import agents`.

Verified: `paper_smoke_session.sh` exits 0; unit suite 12 failed / 974 passed both before and after with an empty diff between the failure lists.

**Not repaired, and why each is a decision rather than a fix:**
- **`check_core_edit_authorization.py` (MFT-092).** A first blanket rewrite altered its protected prefixes and broke 6 of its tests; reverted. **Separately, in the flat layout this control matches nothing: an edit to `apps/trading-core/engine/main.cpp` passes it with no authorization record** (checked by calling `evaluate()` on both path forms). It was already inert before this session. This is a governance finding for the control's owner, not a path repair.
- **~110 prefixed references in `intelligence/agents`, `tests/unit` and `config.yaml`.** These change where agents read and write runtime data (a tracked `void-systems/intelligence/agents/` duplicate tree already exists from agents writing to the prefixed path), so they need their own care and migration.
- `docker-compose.yaml` (untestable here), `openclaw_bridge.py` and `stat_arb_paper_supervisor.py` (their sub-paths also assume the old layout), and `reconcile.sh`'s `data/analytics/reconciliation` output default.
- **Not run:** `full_stack_paper_session.sh`, `_status.sh`, `_eod.sh` and `morning_start.sh` now have no dead prefixed references but were only statically checked, not executed.

### 7c. Section 7 re-audit, 2026-09-25 (MFT-131; read-only, nothing run against the engine or broker)

Method: I read every evidence record, core-edit record, runtime artifact and Linear issue dated after the 2026-09-21 audit. Each row below cites the artifact the reading rests on. Linear status was read on 2026-09-25. Record: `docs/mft_readiness/evidence/mft-131-2026-09-25.md`.

| Link | 2026-09-21 | 2026-09-25 | Evidence (dated) | Closed by |
|---|---|---|---|---|
| Data quality (historical) | FAIL, `PARTIAL`; scoped route | **Unchanged.** `research_historical_data_quality.json` still reads `PARTIAL` / `alpha_allowed: false`, generated 2026-09-08. The candidate is admitted only through the scoped `RESEARCH_CLEAN`, generated 2026-09-19 | `intelligence/agents/signals/research_historical_data_quality.json`; `research_candidate_pit_quality.json` | Approver accepts the scoped route explicitly (no MFT issue; a sign-off condition) |
| Data quality (live capture) | NOT RUN | **Still NOT RUN on the governing path.** No `research/data/analytics/research/data_quality_YYYYMMDD.json` exists. MFT-101 audited each part in place: `OPS_ONLY`, `alpha_allowed false`, as expected for a one-instrument F&O diagnostic. MFT-102 session 1 left no DQ artifact | `docs/mft_readiness/evidence/mft-101-2026-09-24/data_quality_*.json` (2026-09-24) | **MFT-012** (Todo) |
| Universe | not for this candidate | **PRESENT for this candidate** (MFT-137): 564 `NSE_EQ` keys, fingerprint `03fd1c3ebf16`. Nothing consumes it yet | `intelligence/agents/signals/paper_strategy_scope_a2mom_12m1_quintile_longonly.json` (2026-09-25) | closed; consumed by **MFT-143** |
| Paper validation | 0 of 5 | **0 of 5 counting sessions.** MFT-101 is Done (2026-09-24: 3 orders / 3 fills over two parts; counted for MFT-101 only). MFT-102 session 1 (2026-09-25, 22,503 s, commit `a682481f` clean) was recorded but **does not count twice over**: MFT-140 requires a broker ack and it had none (sandbox lot-size reject), and MFT-134 counts only a2mom **replay** sessions, while it ran `paper_smoke`. Its record now sits in `runtime/upstox_paper_validation_sessions.pre-mft140.jsonl`. **`runtime/upstox_paper_validation_sessions.jsonl` does not exist**, which contradicts MFT-102's comment that the record "stays in the manifest as history". `paper_validation_broker_ack_us` is 0 (unset), so every session fails until a value is approved | `docs/mft_readiness/evidence/mft-101-2026-09-24.md`; `mft-140-2026-09-25.md`; `mft-134-2026-09-25.md`; `runtime/paper_smoke_session/20260925_085231/` | **MFT-141** (approval/session order), **MFT-142** (basket and pass criteria), **MFT-143** (replay path), **MFT-133** (NSE_EQ so the shadow can ack, In Progress), **MFT-140** (ack threshold, In Progress), then **MFT-102** |
| Manifest fields measured, not defaulted (§7a item 1) | attestation variables | **Mixed.** Measured: `risk_tests_passed` (risk matrix), `kill_switch_us` (`prod_core_tests`, 10 samples, max 3,233 µs; a unit-level API path, not a live drill), `pnl_reconciled` (`paper_pnl_reconcile.py`, session 1: journal and trades.log both −3,120 paise), `engine_commit`/`engine_tree_clean`. **Defaulted:** `reconnect_test_passed` is `true` unless the operator sets it false. Session 1 had **no reconnect** and still recorded `true`. *(MFT-144, 2026-09-25: now fails closed; `false` unless metrics show a reconnect with no malformed messages, and the env override is ignored. Session 1's record is unchanged.)* **Unmeasured again:** `token_refresh_test_passed`. Session 1's `true` came from the MFT-128 unit test, and MFT-130 removed that feature and test on 2026-09-25, so the field is back to a `false` default | `runtime/kill_switch_report.json` (2026-09-25); `runtime/token_refresh_report.json` (2026-09-24, feature since removed); `runtime/paper_smoke_session/20260925_085231/pnl_reconciliation.json`; `docs/mft_readiness/core_edit_authorizations/mft-130.md` | **MFT-144** (reconnect default), **MFT-066** (reconnect drill), **MFT-067** (token drill), **MFT-043** (live kill drill), **MFT-135** (idle kill wait ≤ 25 ms, In Progress) |
| Reconciliation | startup only | **Startup/restart evidenced (unchanged). Daily broker reconciliation still NOT evidenced.** MFT-101 ran `reconcile.sh` per part and got `paper_local_only`, with the broker deliberately not queried. `pnl_reconciled` above is internal session consistency, not broker reconciliation. `config.yaml: previous_day_pnl_reconciled` is still a hand-set `false` | `docs/mft_readiness/evidence/mft-101-2026-09-24/reconcile_*` (2026-09-24) | **MFT-051**, **MFT-052** |
| Sandbox order-ack | NOT RUN, Blocked | **EVIDENCED, review pending.** Paced probe 5/5 PASS, place ack p50 46.1 ms; burst limit 18 then 429. The 25-order probe had 25/25 placed and cancelled: place p50 43.8 / p95 49.9 / max 120.1 ms, with the first call on a connection taking 120–129 ms. Every paper order is shadowed to the sandbox (MFT-129). MFT-035 is still `Todo` + `Blocked` on its "complete **and reviewed**" clause | `docs/mft_readiness/evidence/mft-035-2026-09-24.md` (+ `mft-035-2026-09-24/`); `mft-059-2026-09-25.md`; `research/data/analytics/session_tests/20260925/upstox_order_latency_probe.json` | **MFT-035** (reviewer lifts the block), **MFT-140** (threshold) |
| Monitoring | NOT EVIDENCED | **Partly.** `/internal/health` is now served by Boost.Beast (MFT-127) and carries the sandbox-shadow block (MFT-129). The dashboard reads the engine (MFT-080, MFT-126), and `full_stack_paper_status.sh`'s dead path is repaired (`a654b128`). **No `/internal/health` snapshot from a live session is archived. Alert routing and SLOs are undefined** | core-edit records `mft-126.md`, `mft-127.md`, `mft-129.md` | **MFT-077** (alerting), **MFT-076** (SLOs), **MFT-083** (archive the daily checklist, including health) |
| Risk gates | ACTIVE, sized | **Unchanged and re-verified.** `max_gross_exposure` ₹5,000,000, `max_position_qty` 500, `max_order_value` ₹50,000, `max_symbol_notional` ₹100,000, `max_single_order_qty` 25, `daily_loss_limit` ₹15,000, `observe_only` true. No risk field has changed since `70eec3e3` | `config.yaml` read 2026-09-25; `git log -- config.yaml` | closed. The replay session's own caps are **MFT-142** |
| Clock sync (§7a evidence pack) | — | NTP offset was read **after** the MFT-101 session (+3.46 ms), not during it | `docs/mft_readiness/evidence/mft-101-2026-09-24/ntp_timesync_status.txt` | **MFT-072** |
| Build hash in the evidence pack (§7a) | — | The manifest records `engine_commit` and `engine_tree_clean` (`ff164a46`). The per-session pack does not yet carry `build_provenance.py`'s binary hash | `runtime/upstox_paper_validation_sessions.pre-mft140.jsonl` | **MFT-114** |

*Addendum 2026-09-27 (MFT-012), Data quality (live capture) row:* the live tick gate has now written `research/data/analytics/research/data_quality_20260925.json` for MFT-102 session 1 (22,499 s). It reads `OPS_ONLY` on breadth alone (1 instrument against 500). Every feed-health measure passes the clean thresholds: coverage 0.99997, 0 disconnects, max gap 9.4 s, 0 stale, 0 parse errors. That is a NIFTY-futures smoke session, not this candidate's 564-name basket, so this row closes for a2mom only on a basket-replay session's capture (MFT-143). Record: `docs/mft_readiness/evidence/mft-012-2026-09-27.md`.

*Addendum 2026-09-27 (MFT-051), Reconciliation row:* the canonical daily report now exists for MFT-102 session 1 (`intelligence/agents/reports/reconciliation_20260925.json`): `paper_local_only`, net −₹31.20, equal to the engine's realized P&L. It is written after every session by `upstox_paper_validation.sh`, costs delivery fills at the delivery class, and never queries the broker for a past date. **Broker reconciliation is still not evidenced**: in paper there is no broker record to compare against. Record: `docs/mft_readiness/evidence/mft-051-2026-09-27.md`.

**Other §7a items, re-read.**
- Dead `void-systems/` paths: the session scripts, Docker Compose and `openclaw_bridge.py` were repaired (`a654b128`, `66b9cfdb`, `c0920170`). 55 prefixed references remain in `intelligence/`, `infrastructure/`, `tests/` and `config.yaml`. They are not in the session path and were not audited one by one here.
- The **MFT-100 / MFT-101 ID collision still stands.** `CLAUDE.md`'s Approvals list uses them for the A14/A15 family approvals, while Linear uses them for the live-activation package and the first paper session.
- MFT-092 was repaired on 2026-09-21 (`docs/mft_readiness/evidence/mft-092-control-repair-2026-09-21.md`). MFT-129, 130 and 135 were committed straight to master with retroactive or "PR pending" records, which the PR-only check cannot catch.
- **Slippage:** swept 2026-09-25 (MFT-132, Section 4).

**Remaining B5 items (16), each with the issue that closes it:** MFT-012 · MFT-133 · MFT-140 · MFT-141 · MFT-142 · MFT-143 · MFT-102 · MFT-144 · MFT-066 · MFT-067 · MFT-043 · MFT-135 · MFT-051 · MFT-052 · MFT-035 (review) · MFT-077 / MFT-076 / MFT-083 (monitoring). MFT-072 and MFT-114 complete the per-session evidence pack. **MFT-141 comes first:** until the Head of Trading decides the order, B5 cannot close as written.

The status line and the Approval table are unchanged. Approval belongs to the Head of Trading.
