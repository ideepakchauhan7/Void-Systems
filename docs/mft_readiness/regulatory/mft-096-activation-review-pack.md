# MFT-096 — activation package for legal and compliance review (index, draft)

**Status: DRAFT index.** Written 2026-09-26 by a Claude Code session. MFT-096 needs a **signed** review of the whole activation sequence, covering registration, controls, records and supervision, and it depends on MFT-093, MFT-094 and MFT-095. This page is the reviewer's map: what exists, where, and what is still open. It is not a review, and not legal advice.

## What would be activated

- **Strategy:** `a2mom_12m1_quintile_longonly`, long-only NSE cash equity, ~105 names.
- **Book:** ₹5M of delivery (CNC) positions on the principal's own account, rebalanced monthly and held across days.
- **Route:** only through the pilot tier, if approved (MFT-153). The strategy is `MORE_RESEARCH` under the standing research gates.
- **Sequence:**
  1. research gates;
  2. evidence pack;
  3. five paper sessions;
  4. pre-live checks;
  5. live at the tested size, under stops.

## 1. Registration

| Item | Status | Where |
|---|---|---|
| Is registration required? | Proposed: no, below 10 orders per second, own account. Awaits Upstox and an advisor | `regulatory/mft-093-registration-decision.md`, `docs/sebi_algo_registration.md` |
| Broker requirements (tagging, static IP, limits) | Questions drafted, **not sent** | `regulatory/mft-094-upstox-questions.md` |

## 2. Controls

| Control | Where it is enforced | Evidence |
|---|---|---|
| Every order passes the risk gate: size, notional, gross exposure, price sanity, circuit, open orders, throttle, product | `markets/risk/pretrade/risk_gate.h` (cannot be bypassed: `IExecutionGateway` owns the call) | the risk matrix in `prod_core_tests`, recorded per paper session |
| Order rate ≤ 10/second, delivery paced at 60/minute | config, plus the engine's `DeliveryIntentPacer` | `docs/sebi_algo_registration.md`; MFT-152 step 5 |
| Kill switch: cancels all orders, flattens intraday, freezes the delivery book; liquidation only by an explicit, logged operator action | `trading_system.h`; runbook § Manual Kill Switch | MFT-152 step 5, MFT-156 |
| Portfolio stops: 25% drawdown and 7% day loss freeze the book; −12.5% relative stop | config (MFT-046 records); the MFT-157 monitor | `evidence/mft-046-portfolio-limits-2026-09-26.md` |
| Risk-limit changes need a named approval and a dated record | policy | `docs/mft_readiness/risk_limit_change_control_policy.md` |
| Core code changes need a named authorization | CI check, plus records | `docs/mft_readiness/core_edit_authorizations/` |
| Live start refuses on unreconciled positions, missing credentials or an unsynchronised clock | `StartupValidator` | MFT-064; MFT-155 open |

## 3. Records

Summarised in `regulatory/mft-095-audit-trail-advisor-brief.md`:
- dual-clock audit trail;
- write-ahead journal;
- control actions logged with their caller.

**Open:** a retention policy (MFT-055), per-session clock-offset evidence (MFT-072), and the advisor's confirmation (MFT-095).

## 4. Supervision and approvals

| Decision | Who | Record |
|---|---|---|
| Research-gate and promotion-criterion changes | Head of Trading, named, dated | `CLAUDE.md` § Approvals, `docs/research_log.md` |
| Strategy registration | Head of Trading approves the evidence pack by name | `promotion_evidence_pack/a2mom_12m1_quintile_longonly.md` (not approved) |
| Live activation | Head of Trading | MFT-100 (Blocked) |
| AI-assisted engineering | Every change by an AI session is committed with its authorization. An AI session never approves its own change | the MFT-092 records |

## Open before a review can sign

- **Decisions:**
  - MFT-093 (registration);
  - MFT-094 (Upstox's answers);
  - MFT-095 (the advisor's confirmation);
  - MFT-153 (the pilot tier; the brief is `evidence/mft-150-153-decision-brief-2026-09-26.md`).
- **Evidence:**
  - MFT-102: five clean paper sessions;
  - MFT-155: holdings reconciliation;
  - MFT-055 and MFT-072: retention and clock evidence.
- **Operational:** a static IP for live, depending on the broker's answer (MFT-094 Q3).

## Review

**Reviewer:** _Pending: name, qualification, date, signature._
