# SEBI algo registration: what it requires, and what it would buy this desk

*Written 2026-09-05, for the operator to decide on. Phase 5 of the mid-frequency plan.*

**Short answer: this desk almost certainly does not need to register, and registering
would buy it essentially nothing.** The reasoning is below, along with the one part of
the earlier plan that was wrong.

---

## The correction first

The plan I wrote said registration "lifts the order cap from 10/sec to 50/sec — which at
mid frequency directly limits how many names a book can hold."

**The first half is right and the second half is wrong.** Upstox publishes both
categories, and the numbers that matter are the ones the summary leaves out:

| | per second | per minute | **per 30 minutes** |
|---|---|---|---|
| Regular algos (no registration) | 10 | 500 | **2,000** |
| SEBI-registered algos | **50** | 500 | **2,000** |

**Registration lifts the burst rate and nothing else.** The per-minute and
per-30-minute caps are identical for both categories. Sustained throughput is
2,000 orders per 30 minutes either way — about **1.1 orders per second averaged** —
and that is the cap that decides how many names a book can hold, not the per-second one.

A 135-name book placing one order per name needs 135 orders. At 10/sec that is
**13.5 seconds**, and it consumes 6.75% of the 30-minute budget. Registration would
make it 2.7 seconds and consume exactly the same 6.75%. The desk is nowhere near
either constraint.

`CLAUDE.md`'s table row — "10/sec (50/sec if SEBI-registered)" — is accurate. What was
missing everywhere is that the sustained caps do not move.

---

## Do we have to register?

**Probably not, on the current framework.** SEBI's circular of 2025-02-04, as
implemented by the exchanges, sets the trigger at **10 orders per second per exchange**:

- Below 10 OPS, a self-developed algo **does not require registration**. Its orders are
  still **tagged as algo orders** so an audit trail exists, but no registration applies.
- Above 10 OPS, the algo must be registered with the exchange **through the broker**.

This desk is capped at 10/sec by `max_orders_per_second` and `burst_orders`, both pinned
to match the broker cap, so on the current configuration it sits below the trigger by
construction. Nothing in Phases 1–4 changes that, and **paper trading does not engage
any of this**.

Two provisions worth knowing:

- **Family use is allowed on one registration.** A registered algo may be used for self,
  spouse, dependent children and dependent parents — but for no other investors. The
  moment it is run for anyone outside that list, it is a service to third parties and a
  different regime applies.
- **Open APIs are prohibited.** Brokers must issue a unique vendor-client API key and
  whitelist a static IP. That is a broker-side obligation, but it has an operational
  consequence for us: **a live deployment needs a fixed IP**, which a laptop on a
  domestic connection does not have.

---

## Timeline

The February 2025 circular was extended by SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2025/132:

| date | milestone |
|---|---|
| 2025-10-31 | Registration applications due, with at least one strategy |
| 2025-11-30 | Registration process complete |
| 2026-01-03 | Mandatory mock sessions |
| 2026-01-05 | Brokers missing milestones cannot onboard new API algo clients |
| **2026-04-01** | **All brokers must have the framework fully implemented** |

The full-implementation date has passed. This is a live regime, not a forthcoming one,
so whatever Upstox requires of an API client today is already the final shape.

---

## Recommendation

**Do not pursue registration now.** It costs process and buys burst capacity the desk
cannot use, and the sustained cap it does not lift is the one that would ever bind.

Revisit only if one of these becomes true:

1. A strategy genuinely needs to place more than 10 orders in a single second — which
   for this desk would mean a book of several hundred names rebalancing on one signal
   within a second, and nothing in the research pipeline is shaped like that.
2. The algo is to be run for anyone outside the family definition above.
3. Upstox states a requirement I have not found. **This is the one to check**, and it is
   a question for them rather than for me: *"For a self-developed algo placing under 10
   orders per second on my own account, does Upstox require any registration, empanelment
   or static-IP whitelisting before enabling live API order placement?"*

That last point is why this document is a recommendation and not a clearance. The
regulatory position above is drawn from SEBI's circulars and Upstox's published rate-limit
documentation; **the broker's own onboarding requirements are the operative constraint for
going live, and only they can state those.** Nothing here is legal advice.

## Sources

- [SEBI: Extension of timeline for the 2025-02-04 algo trading circular](https://www.sebi.gov.in/legal/circulars/sep-2025/extension-of-timeline-for-implementation-of-sebi-circular-dated-february-04-2025-on-safer-participation-of-retail-investors-in-algorithmic-trading-_96979.html)
- [SEBI circular SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2025/0000013, 2025-02-04](https://www.cse-india.com/upload/upload/Feb_042025.pdf)
- [Upstox Developer API: Rate Limits](https://upstox.com/developer/api-documentation/rate-limiting/)
- [NSE implementation standards for retail algo participation](https://www.finseclaw.com/article/nse-releases-implementation-standards-for-retail-participation-in-algorithmic-trading)
