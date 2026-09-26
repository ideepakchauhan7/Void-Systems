# MFT-095 — brief for a compliance advisor: audit-trail timestamps and retention (draft)

**Status: DRAFT. Not legal or compliance advice.** Written 2026-09-26 by a Claude Code session. It states what the system records and asks the questions only a qualified advisor can answer. MFT-095 is done only when the advisor's **written** confirmation is filed here.

The 2026-09-14 brief that MFT-095 cites (`agents/reports/mft095_compliance_advisor_brief_20260914.md`) was never committed, so this replaces it.

## What the system records today (facts, with where to check them)

| Record | Content | Clock | Where |
|---|---|---|---|
| Order audit trail | Every order event (submit, ack, amend, cancel request, cancelled, rejected, partial fill, fill), with order id, status, quantity, price and reject reason | Two clocks per event: `ts_wall_ns` (system clock, Unix-epoch nanoseconds) and `ts_ns` (monotonic, for latency only) | `runtime/audit_trail.jsonl`, append-only (MFT-049, MFT-050) |
| Write-ahead order and fill journal | Every order state change, every fill, and each fill's product and fee (MFT-159), written **before** the event is acted on | `ts_wall_ns` and `ts_ns` | `runtime/order_fill_journal.jsonl` (MFT-063). Replayed at every start |
| Operational logs | Risk decisions (accept or reject with reason), kill-switch and control actions with the caller's address, feed errors | `ts_wall_ns` and `ts_ns` | `logs/{system,trades,risk,errors}.log` |
| Operator control actions | Kill switch, pause/resume, portfolio flatten and acknowledge, config reload, each with source and reason | as above | the risk and system logs (MFT-086) |

**Clock discipline.** Live start refuses unless the host reports NTP synchronisation (`startup_require_ntp_sync`, which reads systemd-timesyncd's flag). The offset itself is **not** recorded per session: MFT-072 is open, and the only reading, +3.46 ms, was taken after a session, not during it.

**Durability.**
- **The journal is `fsync`ed on every append** (`WriteAheadJournal::append`), so it survives a power loss.
- **The audit trail is flushed only to the OS page cache per event**, not `fsync`ed, so a power loss can lose its last few events. The journal still holds the same order history.

**Retention.** **There is no retention policy** (MFT-055 is open). Files grow until someone deletes them. At each engine start, a log file over 16 MB is rotated into a compressed archive. `runtime/` and `logs/` are not in version control. The disaster-recovery runbook lists them as "restore first"; the backup itself is covered by MFT-070.

## Questions for the advisor

1. **Timestamp source and precision.** For an individual's self-developed algo trading an own account through a broker's API, what does SEBI or the exchange require of the client's own records?
   - Is a system clock kept by NTP, recorded in nanoseconds but accurate to a few milliseconds, sufficient?
   - Is a stated maximum offset required, and must it be evidenced per session?
2. **Which records.** Is the client required to keep order-level records at all, given that the broker keeps the order and trade records?
   - If yes, is the set above sufficient (every order event with reason, and control actions with the person who took them)?
   - Must the strategy's decision inputs be kept: the target basket and the prices it was sized on?
3. **Retention period and form.** How long must these be kept, in what form, and with what integrity protection? Is an append-only file enough, or is write-once storage or hashing expected?
4. **Durability.** Is losing the last few audit events on a power loss acceptable when the write-ahead journal survives? Or must the audit trail itself be synced per event?

## What we would change on the answers

- A retention period sets MFT-055's policy and the archive job.
- A precision or offset requirement makes MFT-072 per-session evidence mandatory, and may require a per-event `fsync`.
- An algo-ID requirement feeds MFT-033.
