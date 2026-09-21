# MFT-036 — Design spike: child-order slicing and passive posting

**Status:** Design only. No implementation. No strategy exists to consume this yet
(MFT-022 governance: no name may be added to `strategy_factory.h` without an
approved promotable-candidate evidence pack, and the research corpus stands at
0 promotable).
**Owner role:** Quant Researcher
**Date:** 2026-09-10
**Depends on:** MFT-027 (`reevaluate_open_orders`, `Done` 2026-09-10) — the change
that makes a resting order fillable in paper at all, and therefore the change
that makes any of this measurable.
**Hard prerequisite for the VALIDATION phase (not the design):** MFT-044
(`min_fill_rate` / `FillRateAnomaly` interaction with passive strategies).
**Scale prerequisite for slicing (not passive):** MFT-028 (broker I/O off the
message thread).

---

## 1. What this covers, and what it deliberately does not

Two distinct execution techniques the desk's own research recommendations
(`CLAUDE.md`, "Where effort actually pays at this frequency") name as worth the
work at mid-frequency:

- **Child-order slicing** — splitting one parent order into a timed sequence of
  smaller child orders to reduce market impact and to keep participation below a
  chosen fraction of traded volume.
- **Passive posting** — resting a limit order at or inside the touch and waiting
  for the market to come to it, rather than crossing the spread, to save (or
  earn) the spread and avoid impact entirely on the filled portion.

They interact — a slicer's child orders can themselves be posted passively — but
they are separable and are designed separately below.

**Non-goals, explicitly:**

- No implementation in this task. This document is the "written design with a
  measurable paper validation plan" the DoD asks for.
- No new strategy, and no change to `strategies/base/strategy_factory.h` or
  `config.yaml: strategy_registry` (MFT-022).
- No change to `core/` or `connectivity/`. Section 4 shows both mechanisms are
  buildable as a `quant_components` primitive plus ordinary orders, with the
  only core-adjacent needs already carved out as MFT-044 and MFT-028.
- No `config.yaml` change, no risk-limit change, no gate-threshold change.
- Not a general smart-order-router. Single broker (Upstox retail API), single
  venue (NSE), no routing decision to make.

---

## 2. Why this is worth designing — the economics, from `CLAUDE.md`

### 2.1 The binding constraint is the order-rate budget, not latency

`CLAUDE.md` is emphatic: the broker round trip is ~45 ms and nanosecond tuning is
invisible here. What binds is the **shared** order-rate budget:

| Limit | Value | Source |
|---|---|---|
| Burst | 10/sec (50/sec if SEBI-registered) | `docs/sebi_algo_registration.md` |
| Sustained | **500/min and 2,000/30min — for both registration states** | same |
| Effective sustained throughput | **~1.1 orders/sec, shared across every instrument the book holds** | `CLAUDE.md` cost table |

A slicer multiplies order count. A 135-leg book (the ₹5M book size Move 6 revised
settled on: ~135 concurrent legs at ~₹37k each) rebalancing with a 4-way slice is
540 orders for one rebalance — already over the 500/min ceiling in a single
burst. **The child scheduler must draw children from a single global token
budget, never a per-parent one.** This is the first hard design constraint
(Section 4.2).

### 2.2 Slicing is free below the flat-brokerage cap and a real cost above it

From `CLAUDE.md`'s 2026-09-06 brokerage correction and its "general lesson":

> below the ₹20 cap brokerage is purely proportional, so child-order slicing is
> free — but above it, slicing multiplies a flat fee and is not.

Equity intraday brokerage is `min(₹20, 0.10%)`. The flat ₹20 binds above
**₹20,000 per order**. The desk's own per-leg stake is ~₹37,000 — *above* the
cap. So a leg traded as one order pays a flat ₹20; the same leg sliced 3× pays
`3 × (0.10% × ₹12,333) ≈ ₹37`. `CLAUDE.md` notes brokerage + GST is ~67% of the
whole cost stack at this book size, so an ~85% increase in the brokerage
component is not a rounding error.

**Consequence for the design:** naive time-slicing has a per-leg cost penalty at
this desk's book size. Slicing is only justified when the expected impact saving
exceeds the incremental flat-fee cost of the extra children. The scheduler needs
an impact model to make that trade (Section 4.3), and the default posture should
be *few* children, not many.

Delivery and options brokerage are flat ₹20 with no percentage alternative, so
slicing those is never free — it always multiplies ₹20. Currency/commodity
brokerage is unverified (`kUnverifiedBrokeragePct`) and those classes are unused;
out of scope here.

### 2.3 Passive posting saves a small but non-trivial fraction of the hurdle

From the A8 tick-floor work (`CLAUDE.md`, 2026-09-04): one NSE tick is ₹0.05; a
half-tick per side across a liquid universe is **0.40 bps median, 1.06 mean**,
with only 12% of names above the 2.00 bps `DEFAULT_SLIPPAGE_BPS` assumes.

So posting passive instead of crossing saves roughly **0.4–1 bps per side,
0.8–2 bps per round trip** on liquid names — 8–20% of the >10 bps minimum viable
edge. Material, not decisive. The larger prize is impact avoidance on the filled
portion of a larger parent, which the spread number alone does not capture.

**The measurement caveat that governs the whole validation plan:** `CLAUDE.md`
records repeatedly that this desk has no quote data and cannot backfill it, and
that spread estimators on OHLC bars disagree 2–3× at exactly the moments that
matter. Paper mode's strict `paper_limit_fill_requires_price_through` semantics
(Section 3) mean a paper passive fill only ever happens on genuine price-through,
never at the touch — so **paper will systematically under-report passive fill
rates.** Every passive result in Section 5 is a lower bound, and the plan says so
in each place it matters.

---

## 3. What already exists in the tree (and what does not)

Read before designing; line references verified 2026-09-10.

| Piece | Where | What it gives us | What it does NOT do |
|---|---|---|---|
| `IExecutionGateway::submit / cancel / amend / poll_report` | `connectivity/gateway/execution_gateway.h` | The order primitives a slicer/poster needs. `amend(id, qty, price)` reprices in place. | — |
| **`reevaluate_open_orders(const L2OrderBook&)`** | same, MFT-027 | **The enabling change.** `PaperExecutionGateway` re-runs `maybe_fill()` for every open order on each new book, so a resting order fills when the market moves through it. Wired into `process_message()`. | Live gateway inherits it as a no-op (a real broker matches its own resting orders). |
| `crosses_limit()` + `paper_limit_fill_requires_price_through` (default `true`) | same | Strict "never credited at the touch" fill semantics — a buy limit fills only when `limit_price > best_ask` strictly. Conservative and correct. | Means paper passive fills are a lower bound on the real rate. |
| `OrderThrottleLimiter` (token bucket, `per_second` / `burst`) | same | Where the global order-rate budget is enforced today. Gateway-wide, not per-symbol. | No notion of a reserved sub-budget for a slicer vs. the rest of the book. |
| `min_fill_rate` / `FillRateAnomaly` | `risk/pretrade/risk_gate.h:94-98` | After 20 submits, rejects if `fills/submits < 0.05`. | **Will reject a passive strategy in paper**, because a passive strategy in paper can rarely fill. This is MFT-044's problem to solve; the validation plan depends on it. |
| `SlippageModel` | `strategies/stat_arb/execution/SlippageModel.{hpp,cpp}` | Impact model `lambda · participation^0.6` + a spread term + a latency-timing term; `record_fill()` adapts `lambda` online. Delegates cost to the canonical `india_transaction_costs.h`. | Estimates the cost of *one* order; has no concept of a schedule. It is the objective a slicer optimises, not the slicer. |
| `VWAPEngine` | `strategies/stat_arb/intraday_mr/VWAPEngine.{hpp,cpp}` | Session/rolling VWAP, deviation in σ, `volume_ratio`, and `set_expected_volume_profile(pct_by_minute)`. | Diagnostic/benchmark only. Not a scheduler; emits no orders. |
| `upstox_slice_orders` → `options.slice` | `infrastructure/config/config.h:108`, `core/engine/trading_system.h:81`, `UpstoxOrderGateway.cpp:409` | Passes `slice: true` to Upstox so the *broker* splits an order that exceeds the exchange freeze quantity. | **Single-shot freeze-limit compliance, not temporal child scheduling.** A reader must not mistake this for slicing already existing. It is one order that the exchange happens to fragment; there is no schedule, no participation cap, no impact model. |
| `quote_cooldown_ms` | `config.h:52`, tested via `paper_smoke` | Rate-limits requotes/amends. Directly relevant to passive requote logic. | — |
| `paper_smoke_strategy.h` | `strategies/diagnostics/` | The established pattern: a diagnostic strategy, constructible only in paper, capped intents, one symbol, used to exercise the order path with no alpha. | The model for the validation harness (Section 5), not a slicer. |
| `OrderIntent.parent_order_id`, `.tag`, `OrderClass` | `core/oms/order_manager.h:23` | Fields already present to associate children with a parent and to tag a schedule. `arm_bracket_children` already submits child `OrderRecord`s via `oms_.submit()`. | — |

**Net:** the primitives exist. There is no scheduler, no participation controller,
no arrival-price benchmark, and no passive requote controller anywhere in the
tree. MFT-027 removed the one blocker that made the whole class unmeasurable.

---

## 4. Design

### 4.1 Where it lives

A new primitive in **`quant_components`** (the CMake static lib that already
holds `SlippageModel`, `VWAPEngine`, `PositionSizer`, `RegimeFilter`,
`FairValueCalculator`, `OrderFlowAnalyzer` — `CLAUDE.md`: "the cost, sizing,
regime, fair-value, and flow primitives that surviving strategies are built
from"). Proposed path: `strategies/execution/child_order_scheduler.{hpp,cpp}` and
`strategies/execution/passive_quote_controller.{hpp,cpp}`, added to the
`quant_components` source list in `CMakeLists.txt`.

**This keeps the whole feature out of `core/` and `connectivity/`.** A strategy
owns a scheduler instance, calls it on each `on_book`, and emits the child
`OrderIntent`s it returns through the ordinary
`strategy → OrderIntent → IExecutionGateway → RiskGate → OMS` path. Passive
requoting uses the existing `amend` / `cancel`. No gateway interface change is
required for slicing (children are just orders) and none for passive posting
(MFT-027 already added the only hook needed).

The two core-adjacent needs are already separate, already-scoped backlog items:

- **MFT-044** — make `FillRateAnomaly` not fire on a legitimately-passive book.
  Blocks the passive validation arms.
- **MFT-028** — move `post_json` off `process_message`. Slicing multiplies order
  count; a 45 ms round trip inline per child stalls the feed for every
  instrument. Slicing is safe to *design and unit-test* now, but not safe to run
  at book scale until MFT-028 lands.

### 4.2 Child-order scheduler

**Interface (sketch, not final):**

```
struct ParentOrder {
    std::string symbol;
    Side side;
    Quantity total_qty;
    PriceTicks limit_price;        // worst acceptable price; 0 = no cap
    int64_t start_ns, deadline_ns; // execution horizon
    double max_participation;      // e.g. 0.10 = never exceed 10% of window volume
    SchedulePolicy policy;         // Twap | VwapProfile | Pov
};

class ChildOrderScheduler {
public:
    // Called on each book update. Returns 0..N child intents to emit now,
    // given elapsed time, filled-so-far, observed volume, and the remaining
    // global order-rate budget.
    std::vector<OrderIntent> on_book(const L2OrderBook&, const ScheduleState&,
                                     TokenBudget& shared_budget);
    void on_fill(const Fill&);      // update filled_qty, realised participation
    ScheduleReport finalize(int64_t now_ns);  // for the deadline cleanup + metrics
};
```

**Policies:**

- **TWAP** (baseline): target `filled_qty(t) = total_qty · (t − start)/(deadline − start)`.
  Emit a child whenever realised is behind schedule and the budget allows.
  Simplest; the control arm for everything else.
- **VWAP-profile**: target cumulative fill tracks `set_expected_volume_profile`'s
  pct-by-minute curve instead of a straight line. Uses `VWAPEngine` for the
  profile and for the live `volume_ratio` to lean in/out.
- **POV / participation-capped**: size each child so cumulative
  `filled_qty / observed_market_volume ≤ max_participation`. This is the policy
  that actually controls impact; TWAP and VWAP-profile are schedules, POV is a
  constraint. They compose — run VWAP-profile *subject to* the POV cap.

**Budget interaction (the hard constraint from Section 2.1):** the scheduler is
handed a reference to a **shared** `TokenBudget` seeded from the same
`max_orders_per_second` / `500-per-min` / `2000-per-30min` envelope the
`OrderThrottleLimiter` enforces. It may consume at most its *reserved fraction*
(a config knob, e.g. 30% of the global budget) so a slicing parent cannot starve
the rest of the book. If the budget is exhausted, the scheduler falls behind
schedule deliberately rather than queuing — and `finalize()` reports the shortfall.

**Cost-aware child sizing (the constraint from Section 2.2):** before emitting a
child, compare the marginal impact saving of splitting the remaining quantity one
more time (from `SlippageModel::estimate_price_slippage` at the two participation
levels) against the incremental brokerage of one more order
(`india_transaction_costs::one_side` at the child notional vs. the parent
notional). Do not split when the split loses money. At this desk's ~₹37k leg
size this will usually cap a leg at 1–2 children unless impact is genuinely large.

**Deadline handling:** at `deadline_ns`, any unfilled remainder is sent as a
single marketable order (or an aggressive limit `k` ticks through) so the parent
always completes. `finalize()` records the size and the cost of that cleanup — a
large cleanup means the schedule or the horizon was wrong.

### 4.3 Passive quote controller

**Interface (sketch):**

```
class PassiveQuoteController {
public:
    // Post/replace a resting limit for `target_qty` of `side`, priced at the
    // touch or `inside_ticks` inside it. Returns the intent to submit, or an
    // amend(id, qty, price), or nothing (within cooldown).
    std::optional<QuoteAction> on_book(const L2OrderBook&, const QuoteState&);
    void on_fill(const Fill&);
    // Timeout: if unfilled after `patience_ns`, cross the remainder.
    std::optional<OrderIntent> on_deadline(int64_t now_ns, const L2OrderBook&);
};
```

**Behaviour:**

- Post at `best_bid` (buy) / `best_ask` (sell), or `inside_ticks` inside, for
  `target_qty`.
- **Follow the touch**: when the touch moves, `amend` the resting order to the
  new touch, subject to `quote_cooldown_ms` (reuse the existing knob; the
  `paper_smoke` requote tests already cover the amend path). Do not chase past
  the parent's `limit_price`.
- **Adverse-selection guard**: if the mid has moved `≥ g` ticks against the
  resting side since the quote was posted (the market is running away, or coming
  to pick us off), stop requoting and either wait or cross — configurable.
- **Timeout → cross**: after `patience_ns` unfilled, send the remainder
  marketable. This bounds the opportunity cost of a passive order that never
  fills.
- **Paper reality**: with `paper_limit_fill_requires_price_through = true`, a
  paper fill happens only on genuine price-through. The controller's logic is
  identical live and paper; only the *fill rate observed* differs, and paper's
  is a floor.

### 4.4 Interaction between the two

A slicer child may be emitted as `OrderType::Limit` at the touch and handed to
the `PassiveQuoteController` for its lifetime, with a short per-child timeout that
crosses if unfilled — so the schedule still makes progress. This is the
configuration a real execution-scheduling strategy would most likely want:
passive by default, aggressive only to stay on schedule or at the deadline.

---

## 5. Measurable paper validation plan

The DoD's core requirement. Every number below is defined so it can be computed
from `logs/` + agent-plane analytics without placing a live order.

### 5.1 Metrics (per parent order, then aggregated)

| # | Metric | Definition | Why |
|---|---|---|---|
| M1 | **Implementation shortfall (IS)** | `(avg_fill_price − arrival_mid) · side_sign / arrival_mid · 1e4` bps, where `arrival_mid` is the mid at `start_ns` | The headline. Lower is better. This is what slicing is *for*. |
| M2 | Realised participation | `parent_filled_qty / market_volume[start, end]` | Did POV hold its cap? |
| M3 | Fill ratio at deadline | `parent_filled_qty / total_qty` before the cleanup order | Schedule feasibility given the budget. |
| M4 | Cleanup cost | size of the deadline order × its slippage vs. mid | A big cleanup = wrong horizon/schedule. |
| M5 | **Spread capture** (passive) | `(touch_at_fill − fill_price) · side_sign` in ticks and bps | How much spread a passive fill saved vs. crossing. |
| M6 | **Adverse selection** (passive) | `(mid[t_fill + Δ] − fill_price) · side_sign` for Δ ∈ {5s, 30s, 60s} | Negative = we were picked off. The toxicity check. |
| M7 | Order-budget consumption | children per parent; peak orders/min; % of reserved budget used | The Section 2.1 constraint, measured. |
| M8 | Incremental brokerage | `Σ child_brokerage − single_order_brokerage` | The Section 2.2 penalty, measured. Net benefit = (IS improvement in ₹) − M8. |

### 5.2 Harness

**Phase A — deterministic synthetic replay (a `prod_core_tests` addition, built
only when the scheduler is implemented — not this task).**
A diagnostic strategy in the `paper_smoke` mould (`execution_smoke`, paper-only,
one symbol, hard-capped) drives one parent order through three scripted books:
(a) steady trend against the order, (b) mean-reverting, (c) a mid-session gap.
Assertions: M1 within a policy-specific band, M3 = 1.0 before cleanup under an
unconstrained budget, M7 children ≤ a fixed bound, no double-fill, budget never
exceeded. Positive control: the same book with slicing disabled must show *worse*
M1 in case (a), or the test proves nothing.

**Phase B — real feed, paper mode, 5 full sessions** (mirrors the existing
`ops/scripts/upstox_paper_validation.sh` five-session shape). On ~5–10 liquid
names, run four arms over the same sessions:

| Arm | Config |
|---|---|
| A | single-shot marketable (control) |
| B | TWAP slice, POV cap 10% |
| C | VWAP-profile slice, POV cap 10% |
| D | passive-at-touch with 30 s per-child timeout, inside the B/C schedule |

Report M1–M8 per arm per name. Because the arms run on the same sessions and
names, arm differences are the effect.

### 5.3 Pass / fail thresholds (proposed — for Head of Trading to set)

- **Slicing is worth using** if, on the liquid test universe, arm B or C reduces
  M1 versus arm A by an amount whose rupee value exceeds M8 (the incremental
  brokerage) by a margin of ≥ **2 bps of parent notional**, with M2 ≤ the
  configured cap on ≥ 90% of parents and M7 within the reserved budget on 100%.
- **Passive posting is worth using** if arm D shows M5 ≥ **0.4 bps per side**
  (the measured half-spread floor) with M6 ≥ **−0.5 bps** at Δ = 30 s (not
  systematically picked off), *and* the fill ratio M3 is high enough that the
  timeout-cross rate keeps arm D's total cost below arm A's.
- If neither clears its bar on the liquid universe, the technique is shelved with
  the evidence, exactly as `CLAUDE.md` shelves alpha candidates — a cheaper
  execution path is not a reason to build one if it does not pay here.

### 5.4 Known limits of the paper measurement (state these in the evidence)

1. **Passive fill rates are a lower bound.** Strict price-through means paper
   never fills a passive order at the touch. M3 and M5 for arm D are pessimistic;
   the true rate needs recorded quote data the desk does not have. This is the
   same wall `CLAUDE.md` hits for A3/A3b/A11.
2. **No real queue position.** Paper fills the whole resting size on
   price-through; a real book would fill by time priority behind existing
   volume. Paper over-states passive fills *conditional on* a price-through
   happening, and under-states them otherwise — the two errors do not cancel and
   their net sign is unknown.
3. **`min_fill_rate` must be handled first.** Arms A–C are fine; arm D trips
   `FillRateAnomaly` after 20 submits unless MFT-044 has landed, or the
   diagnostic runs under a documented paper-only `min_fill_rate: 0` test config
   (a test fixture, never a production `config.yaml` change).
4. **Slicing at book scale needs MFT-028.** Phase A (synthetic, single parent)
   is safe now; Phase B on 5–10 names with 4-way slicing is ~40 orders per
   rebalance inline through a 45 ms `post_json` and will stall the feed. Run
   Phase B only after MFT-028.
5. **`paper_market_slippage_bps` does not model a limit fill.** `CLAUDE.md`
   2026-09-05: it applies only on the market-order branch. Arm D fills at
   `intent.price`; do not read arm D's fills as slippage-modelled.

---

## 6. Sequencing

1. **MFT-036 (this doc)** — design + validation plan. Done when this file lands.
2. **MFT-044** — `min_fill_rate` / `FillRateAnomaly` fix. Unblocks the passive
   validation arms. Independent of the scheduler code.
3. **MFT-028** — broker I/O off the message thread. Unblocks Phase B at scale.
4. **Implementation** — `child_order_scheduler` + `passive_quote_controller` in
   `quant_components`, Phase A synthetic tests. Gated behind a real strategy
   needing them (MFT-022): this is not built speculatively.
5. **Phase B** — 5-session paper campaign, metrics M1–M8, decision against the
   Section 5.3 thresholds.

**On the MASTER_PLAN vs BACKLOG dependency wording:** MASTER_PLAN §9 sketches
`MFT-027 ★ → MFT-044 → MFT-036` as a suggested track order; `BACKLOG.csv` lists
MFT-036's dependency as **MFT-027 only**, and `SESSION_PROMPT.md` makes
`BACKLOG.csv` the source of truth for dependencies. There is no contradiction:
the *design* needs only MFT-027 (done), and the design itself names MFT-044 as
the prerequisite for the *validation phase*. Recorded here and in the backlog
note rather than silently reconciled.

---

## 7. Open questions for Head of Trading

1. **Reserved budget fraction** — what share of the global 500/min order budget
   may a single slicing parent consume before it must fall behind schedule?
   (Proposed default 30%.)
2. **Section 5.3 thresholds** — are the proposed pass bars (≥ 2 bps net IS
   improvement for slicing; ≥ 0.4 bps spread capture with ≥ −0.5 bps adverse
   selection for passive) the right ones, or stricter?
3. **Default posture** — should a future execution-scheduling strategy be
   passive-by-default (arm D shape) or schedule-by-default (arm B/C), given that
   passive's true fill rate is unmeasurable in paper?
4. **Horizon source** — does the parent order's execution horizon come from the
   strategy's signal half-life, a fixed wall-clock cap, or a fraction of the
   session? (Affects M3/M4 heavily.)

---

## 8. Definition of done — mapping

> "A written design with a measurable paper validation plan. No implementation
> until a strategy exists."

- **Written design:** Sections 3–4 (mechanisms, where the code lives, the two
  component interfaces, policies, the two hard constraints and how the design
  respects them).
- **Measurable paper validation plan:** Section 5 (eight defined metrics, a
  two-phase harness reusing the `paper_smoke` and five-session patterns,
  proposed numeric pass/fail thresholds, and an explicit list of what paper
  cannot measure).
- **No implementation:** Section 1 non-goals; Section 6 step 4 gates
  implementation behind MFT-022 and a real consuming strategy. Nothing in
  `core/`, `connectivity/`, `strategies/base/strategy_factory.h`, or
  `config.yaml` is touched by this task.
