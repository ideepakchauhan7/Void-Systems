# MFT-094 — questions for the Upstox API / algo desk (draft, not sent)

**Status: DRAFT. Not sent.** Written 2026-09-26 by a Claude Code session. Only the Head of Trading sends it, from the account holder's own address. MFT-094 is done only when Upstox's **written** answers are filed here.

The 2026-09-14 draft that MFT-094 cites (`agents/reports/mft094_upstox_outreach_draft_20260914.md`) was never committed, so this replaces it. It is also updated for what changed this week: the desk would now hold a **delivery (CNC) book**, not trade intraday.

---

**Subject:** API algo trading, self-developed, own account: registration, tagging, rate limits, sandbox and holdings

Hello,

I trade my own account (UCC: _[fill in]_) through the Upstox API with a self-developed program. Before enabling live order placement I'd like written confirmation on the points below.

**How the program trades**
- At most **10 orders per second** (enforced in code). In practice about 1 order per second, paced at 60 per minute.
- One rebalance a month: about **105 delivery (CNC) orders**, one per stock, in NSE cash equity.
- The book is held for months. There are no intraday or F&O orders in this strategy.
- It is used only for my own account.

**1. Registration.** For a self-developed algo on my own account, placing fewer than 10 orders per second, does Upstox require any registration, empanelment, algo ID, or approval before live API order placement is enabled? If yes, what is the process and the lead time?

**2. Order tagging.**
- Must each API order carry an algo identifier or a specific tag format?
- Today we send a free-text `tag` of up to 40 characters. Is that sufficient, or is an exchange-assigned algo ID required in a particular field?

**3. Static IP.**
- Does live API order placement require a whitelisted static IP?
- If so, how is it registered, how many IPs are allowed, and how long does a change take?

**4. Rate limits, per endpoint.** Your documentation lists 10/second, 500/minute and 2,000/30 minutes for order placement. Please confirm:
- (a) whether these are per account or per API key;
- (b) the limits for order status and order-book polling, positions, holdings, and the market-data WebSocket (connections per token, instruments per connection and per mode);
- (c) what a breach returns, and whether repeated breaches lead to suspension.

**5. Sandbox parity.** In the sandbox:
- (a) Are delivery (`product = "D"`) orders accepted and processed like production?
- (b) Are the sandbox rate limits and error codes the same as production?
- (c) Is a sandbox acknowledgement time representative of production?

**6. Holdings after purchase.** For a delivery buy, from `GET /v2/portfolio/long-term-holdings`:
- (a) On T+0 and T+1, does the stock appear under positions, holdings, or both?
- (b) Does `quantity` include `t1_quantity`, or are they separate?
- (c) What do the two endpoints show on the settlement day?

This is to reconcile our own records against your holdings correctly at each start of day.

**7. Access tokens.** We observe that an access token expires at 03:30 IST the next day. Please confirm this. Also: is there any supported way to obtain a new token without an interactive login each day for an own-account algo, and can a token be revoked mid-session by a login elsewhere?

**8. Selling delivery holdings through the API.**
- (a) Without DDPI, does every API sell of a CNC holding need a CDSL TPIN/OTP (eDIS) authorization, and for how long does one authorization stay valid?
- (b) With DDPI active on my account, are API sells of holdings accepted with no further authorization?
- (c) How is DDPI activated on an Upstox account, and how long does it take?

Thank you. Written answers would be ideal, as we keep them with our compliance records.

_[Name, UCC, registered email/phone]_

---

## Why each question matters

| Q | What it decides |
|---|---|
| 1 | MFT-093: whether registration is a live prerequisite |
| 2 | MFT-033 (the order-tagging scheme) and the live payload |
| 3 | Where live can run: a laptop on a domestic connection has no static IP |
| 4 | The pacing and polling budget (MFT-098); `max_orders_per_second` stays pinned at 10 |
| 5 | Whether MFT-140's sandbox ack gate measures anything real for delivery orders. Today the shadow sends `"I"` to the sandbox |
| 6 | MFT-155, reconciling the delivery book against broker holdings at live start |
| 7 | MFT-067: the per-session token check assumes the 03:30 expiry |
| 8 | Whether a monthly rebalance can sell at all without a human entering a TPIN. Added 2026-09-29; nothing in the repo covered DDPI/eDIS before |
