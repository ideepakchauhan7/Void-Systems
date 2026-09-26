# Decision brief — MFT-153 (pilot tier) and MFT-150 (FDR across families) (2026-09-26)

**Status: APPROVED 2026-09-26** by Deepak Chauhan, Head of Trading: both decisions, and two pilot details (see "Approved by"). Written by a Claude Code session at the Head of Trading's request ("go for all", 2026-09-26). The full proposals are in `docs/gate_proposal.md` (§ Pilot tier, § false-discovery rate). **Neither is implemented yet**; the work that follows is below.

## Why this is the decision that matters now

This week the engine gained the ability to hold a delivery book, pace it, freeze it, reconcile it and replay it (ADR 0002, MFT-143/156/158/159/067). The five MFT-102 paper sessions can start on 5 October.

**Even if all five are clean, nothing can be registered.** `a2mom_12m1_quintile_longonly` is `MORE_RESEARCH` 9/10: it fails only `deflated_sharpe`, P = 0.941 against 0.99722 (gate defect #15, log 81). MFT-022 registers only a promotable candidate, so without a change the desk has built an engine with nothing to run.

There are three ways forward:

| Route | What it takes | When a2mom could trade |
|---|---|---|
| Wait for the evidence | ~222 monthly observations at the observed Sharpe (it has 71) | about 12 more years |
| **MFT-150**: FDR instead of Bonferroni | a looser cross-family correction | **never, on its own** (see below) |
| **MFT-153**: pilot tier | deploy the tested cell at the tested size under stops, scaling only as the forward record raises P | after MFT-102, the evidence pack and the live gates |

## Decision 1 — MFT-150: Benjamini–Hochberg at q = 0.05 across families

**It changes nothing today.** From `docs/mft_readiness/evidence/mft-150-fdr-sensitivity-2026-09-26.txt`, under gate defect #15:
- the best family leader is A2b at p = 0.0076, against a BH threshold of 0.0028 at rank 1;
- a2mom's confirmation is at p = 0.037, against 0.011 at its rank;
- **nothing passes at q = 0.05, nor at q = 0.10.**

**Why decide it anyway, and now.** Bonferroni bounds the chance of even one false promotion across the programme; that is the right bound for a desk that will run exactly one strategy. BH bounds the *share* of promotions that are false, which is the right bound for a multi-strategy desk. The standing rule is that a measurement rule should never be changed while a candidate sits in the band it would decide. Today no candidate does, so this is the clean moment to choose.

**Recommendation: approve BH at q = 0.05 as the cross-family rule.** Within a family nothing changes: the deflated Sharpe still charges for every trial.

## Decision 2 — MFT-153: the pilot tier

**What it is.** A candidate that passes every gate except `deflated_sharpe` may run at its **tested** size under stops, if all of the following hold:
- deflated P ≥ 0.90;
- a bounded failure mode (long-only);
- a frozen forward holdout is running;
- the held-book path works (ADR 0002 and MFT-102).

It grows only as the forward record raises P: stage 2 needs P ≥ 0.98 **and** ≥ 24 forward months with positive excess; full size needs 0.997. It admits a2mom only. Turn-of-month and the A8 cells fail other gates.

**What the desk would actually be risking.** a2mom is a long-only book of ~105 liquid names. If its edge is zero, it becomes roughly an equal-weighted hold of its own universe **minus ~1.6%/yr of costs** plus tracking error. **The risk is market risk, not strategy risk.** Measured on 10 years of daily data (`mft-046-portfolio-limits-2026-09-26.md`):

| | Book (net) | Universe |
|---|---|---|
| CAGR | 22.2% | 13.3% |
| Worst drawdown | −49.7% (2018-01 → 2020-03) | −62% |

Chance each stop fires within 3 years, block bootstrap:

| Stop (all approved values) | If the edge is real | If the edge is zero |
|---|---|---|
| 25% drawdown: freeze and review, never auto-sell | **60%** | 69% |
| −12.5% trailing-12m excess (the edge test) | 8% | 42% |
| 7% single day: freeze and review | ~5 days in 10 years, all market crash days | same |

**Expect at least one capital review within three years whichever way the edge is.** The absolute stop is a governance checkpoint, not a strategy test. The relative stop is the one that separates a real edge from a zero one (ratio 5.1). It already runs in shadow on the forward holdout (MFT-157).

**Why not a smaller pilot.** Delivery brokerage is a flat ₹20 an order. At ₹10L the round trip is 72 bps and the cost drag ~3.5%/yr, nearly half the ~8.5%/yr edge. A shrunk book is a different strategy, which the evidence does not cover. **The protection is the stops, not the size.**

**What approval does not do.**
- It does not move money.
- The research gates are unchanged.
- It marks nothing `PAPER_TRADE`: the ranker would compute a separate `PILOT_ELIGIBLE` class beside its recommendation.

After approval, a2mom still needs every one of these before a rupee is at risk:
1. five clean MFT-102 replay sessions;
2. its evidence pack refreshed against `PILOT_ELIGIBLE`, with the stops written in, **approved by you by name** (MFT-022);
3. broker holdings reconciliation (MFT-155);
4. the regulatory items (MFT-093–096);
5. the live-readiness gates.

**Options:**
- **(A) Approve as proposed:** ₹5M tested size, the stops above, the stages. **Recommended.**
- (B) Approve with a smaller book. Not recommended: at ₹10–25L the cost drag is 2.0–3.5%/yr and the book is no longer the tested cell.
- (C) Defer, and let the forward record accumulate. It adds ~12 observations a year; P rises slowly, and the engine sits idle meanwhile.
- (D) Reject. The desk then deploys only candidates that reach 0.997, which no days-to-months strategy here can do in under ~10 years.

## If approved: the work that follows

| Decision | Work |
|---|---|
| MFT-150 | Change the ranker's cross-family rule to BH (q = 0.05); add a research-log entry; re-rank; the result today is unchanged |
| MFT-153 | Ranker: the `PILOT_ELIGIBLE` class, its eligibility and the stage computation; the relative-stop monitor promoted from shadow to a stop that recommends exit; MFT-022 accepts a pack against `PILOT_ELIGIBLE` |

Each gets a research-log entry before its code. The approval is yours by name; the session that proposed them does not approve them.

## Approved by

Approved by **Deepak Chauhan, Head of Trading, 2026-09-26**, in session chat. He asked to be questioned and to approve by his answers ("ask me question about it and i approve it"), and his answers are quoted exactly:

- **MFT-150:** "BH at q = 0.05 (Recommended)". Benjamini–Hochberg at q = 0.05 across families replaces Bonferroni.
- **MFT-153:** "A: as proposed (Recommended)". The pilot tier at the tested ₹5M, with the approved stops.
- **Relative stop (−12.5% trailing-12-month excess):** "Freeze + recommend exit (Recommended)". The book is frozen and an exit recommendation raised. The Head of Trading decides, and liquidation stays the explicit `POST /internal/portfolio/flatten`. There is no automatic liquidation.
- **Scaling between stages:** "Your sign-off each stage (Recommended)". The ranker marks a stage eligible, but the book grows only after the Head of Trading approves it by name and an MFT-046 record is filed.

These answers were recorded by the Claude Code session that wrote the brief; the approval is the Head of Trading's own.
