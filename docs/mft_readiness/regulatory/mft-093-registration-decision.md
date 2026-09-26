# MFT-093 — SEBI algo registration: proposed decision (draft)

**Status: PROPOSED. Not approved, and not reviewed by a qualified advisor.** Written 2026-09-26 by a Claude Code session. MFT-093 needs a dated decision with rationale, cost and timeline, **reviewed by a SEBI-qualified advisor**, and it depends on Upstox's written answers (MFT-094). Not legal advice.

## Proposed decision

**Do not register the algo, provided Upstox confirms in writing that no registration is required for a self-developed algo on the client's own account below 10 orders per second.** Tag every order as the broker requires, and meet the broker's static-IP requirement.

## Rationale

The full reasoning is in `docs/sebi_algo_registration.md` (2026-09-05). Here it is re-checked against how the desk now trades.

1. **Below the trigger by construction.** The framework (SEBI circular of 2025-02-04, fully in force from 2026-04-01) requires registration above 10 orders per second per exchange. `max_orders_per_second` and `burst_orders` are pinned at 10. Since MFT-152 a delivery book is also paced at 60 per minute (`portfolio_orders_per_minute`), about 1 per second.
2. **Registration would buy nothing usable.** It lifts the per-second cap from 10 to 50 but not the 500 per minute or the 2,000 per 30 minutes. A monthly rebalance is ~105 orders: about 5% of the 30-minute budget, taking ~2 minutes at the paced rate.
3. **Own account only.** The desk trades Deepak Chauhan's own account. Running it for anyone outside the family definition (self, spouse, dependent children and parents) would be a different regime and would reopen this decision.

## What would reopen it

- Upstox answers that registration or an algo ID is required (MFT-094, Q1 and Q2).
- A strategy needs more than 10 orders in a second.
- The algo is run for anyone else.

## Cost and timeline

**If not registering:**
- Cost: none, beyond the static-IP arrangement (MFT-094 Q3).
- Timeline: set by Upstox's answer and the static IP.

**If Upstox says registration is required:** the lead time and cost come from Upstox's answer; they are not estimated here. Live activation waits for it, while paper validation continues unaffected.

## Needed to close MFT-093

- [ ] Upstox's written answers (MFT-094), filed.
- [ ] A SEBI-qualified advisor's review of this decision, named and dated.
- [ ] The Head of Trading's approval below.

## Approved by

_Pending: Deepak Chauhan, Head of Trading, after the advisor's review._

**Advisor review:** _Pending: name, qualification, date._
