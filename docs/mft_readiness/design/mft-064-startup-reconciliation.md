# MFT-064 Startup Reconciliation

Before a live capital check can pass, the startup validator obtains two
read-only broker snapshots:

- positions from `/v2/portfolio/short-term-positions`;
- open and pending orders from `/v2/order/retrieve-all`.

The gateway exposes checked fetch methods. HTTP errors and malformed JSON are
failures, not empty account snapshots.

The validator replays `order_fill_journal_path` using the MFT-063 schema. It
uses every `fill` event exactly once to project net position quantity by
symbol, and the latest order event to project each order. Terminal orders are
excluded from the open-order projection. Production orders are matched to the
broker through the persisted sequence suffix in the broker tag; test and
legacy records may match through `client_order_id`.

Startup fails closed when any of these differ:

- journal and broker position symbols or net quantities;
- open-order count;
- open-order identity, symbol, side, requested quantity, or filled quantity;
- journal schema, JSON validity, broker snapshot shape, or broker order
  identity.

An absent or empty journal is acceptable only when both broker snapshots are
empty. It is never treated as proof of a clean restart when the broker reports
positions or open orders. The existing policy flag for starting with open
positions remains an additional gate after the reconciliation match.
