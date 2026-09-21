# MFT-063 Order and Fill Write-Ahead Journal

The production session opens `runtime/order_fill_journal.jsonl` (configurable
as `order_fill_journal_path`) before order flow starts. OMS and P&L share one
append-only writer. Each append writes the complete JSONL record and calls
`fsync`; the corresponding in-memory transition is committed only after the
append succeeds. A failed append therefore fails closed for that transition.

This is a process-crash/restart durability contract. It does not claim that
all storage devices preserve data after a hard power loss.

## Record format

Every line is a JSON object with:

- `schema`: `mft-063-v1`
- `event`: `submit`, `ack`, `reject`, `amend`, `cancel_request`, `cancelled`,
  `expired`, `fill`, or `pnl_fill`
- `ts_ns`: steady-clock event timestamp
- `ts_wall_ns`: Unix-epoch event timestamp
- order identity/state fields: `client_order_id`, `persisted_sequence`,
  `symbol`, `side`, `order_type`, `status`, `qty`, `filled_qty`, `leaves_qty`,
  `price`, `avg_fill_price`, `exchange_order_id`, `tag`, and `reject_reason`

OMS `fill` records also include `fill_qty`, `fill_price`, and `fill_ts_ns`.
P&L `pnl_fill` records include the fill identity and accounting inputs:
`client_order_id`, `symbol`, `side`, `qty`, `price`, `fill_ts_ns`, and
`leaves_qty`.

Records are ordered by the shared writer lock. The OMS record is written
before the OMS fill state changes; the P&L record is written before positions,
fees, rollups, and drawdown state change. Recovery/reconciliation consumers
can use the append order and the event identity to detect a partially applied
tail; restart replay is a follow-on recovery item.
