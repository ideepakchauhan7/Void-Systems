# ADR 0004: A capital and risk budget per strategy in the engine

**Status:** PROPOSED 2026-09-30. Design only, and **not built** (Head of Trading, in session chat: "ADR now, build later"). Build is MFT-187 `[CORE-AUTH]`, blocked until a second strategy is registered under MFT-022. The build needs its own MFT-092 record under `docs/mft_readiness/core_edit_authorizations/`, naming the approver and the files, before any edit. This ADR does not authorise one.
**Deciders:** Deepak Chauhan (Head of Trading)
**Context records:** ADR 0002 (portfolio mode), ADR 0003 (strategy pipelines, stage 10), MFT-185.

## Context

ADR 0003 makes every cell its own pipeline up to stage 9. Stage 10 (live) is still shared, because the engine hosts **one** strategy:
- `strategy_` is built once from `cfg_.active_strategy` (`trading_system.h:118`);
- `execution_profiles` maps that one name to `intraday` or `portfolio` (`:404`);
- the portfolio limits (`portfolio_capital_inr`, `portfolio_max_drawdown_pct`, `portfolio_max_day_loss_pct`) are one set for the whole delivery book (`:1911`, `:1956`);
- the intraday `daily_loss_limit` is one number.

Nothing needs more today: zero strategies are registered and none is promotable. When a second strategy is registered, one strategy's drawdown must not be able to lock, freeze or flatten another's book, and each must be sized against its own approved capital.

## Options

**A. One engine process per strategy.** Each process has its own config, journal, port and limits.
- The broker sees one account. Its positions are the sum over engines, so MFT-064 (live start only when the journal matches broker positions exactly) and holdings reconciliation (MFT-155) break unless something outside the engines splits the account back into strategies.
- The broker order budget (10/s, 500/min, 2,000/30 min; 40/min on Flattrade) is shared. Separate processes need a coordinator to share it, or they collide into rejections.
- Two engines trading one name net at the broker, and `ProductMismatch` cannot see across processes.
- Small C++ change, but a new cross-process coordinator, and more to run and monitor.

**B. One engine, many strategies, a budget per strategy in RiskGate.** Recommended.
- `OrderIntent` carries a strategy id. Positions, P&L, fees and the journal are keyed by (strategy, symbol).
- **RiskGate checks the strategy's own budget first**: capital, drawdown from its own persisted peak, day loss, order-rate share. **Then it checks the existing account-level limits unchanged.** A strategy breach locks that strategy only. An account breach behaves exactly as today: kill, flatten intraday, freeze delivery.
- One process still owns the one broker session, the one rate budget, the one reconciliation and the one kill switch, so MFT-064 and MFT-155 keep their meaning.
- A cross-strategy position in one name is netted at the account level and attributed per strategy. Opposite intents in the same name from two strategies are refused (`ProductMismatch` generalised) until there is a reason to net them internally.
- The larger C++ change, entirely in the order path: `trading_system.h`, `risk_gate.h`, OMS, P&L, journal schema.

## Decision

**B is recommended, to be confirmed when MFT-187 starts.** A splits the account in the one place the broker cannot: positions, reconciliation and the rate budget.

## Constraints on the build (whichever option)

- **No limit is loosened.** A per-strategy budget sits **inside** the account limits approved under MFT-046 (₹5M, 25%, 7%). The per-strategy values are new fields that need their own MFT-046 record, and a strategy budget above the account limit is refused at config load.
- **Risk cannot be bypassed:** `strategy → OrderIntent → IExecutionGateway → RiskGate → OMS` stays the only path.
- The journal schema change needs a replay-compatibility note, as MFT-159 had.
- `prod_core_tests` needs isolation tests: strategy X's drawdown lock must leave strategy Y trading, and an account breach must still stop both.

## Consequences

- Until MFT-187 is built, the engine can host one registered strategy. That covers everything the evidence supports today.
- Each cell manifest carries `engine_budget: null` until then.
