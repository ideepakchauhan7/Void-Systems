# VOID SYSTEMS MFT Prop Firm Timeline

Generated: 2026-06-09  
Scope: Indian equity and F&O mid-frequency proprietary trading via Upstox  
Mode: Paper-first, safety-gated, no live activation without current evidence

## Executive Summary

VOID SYSTEMS is not ready for live capital yet, but it has enough infrastructure to continue serious paper validation. The realistic path is:

- 1-2 weeks to stabilize clean data capture and single-strategy paper sessions.
- 4-8 weeks to produce a credible paper profitability record for the first tradable strategies.
- 8-12 weeks to qualify for a very small live pilot, if all gates pass.
- 3-6 months to know whether the system has durable positive expectancy after costs.
- 6-12 months to approach a small institutional prop-firm operating standard.

Profitability cannot be guaranteed. The objective is to prove positive expectancy after brokerage, STT, exchange charges, GST, slippage, rejects, throttling, and drawdowns.

## Current Status As Of 2026-06-09

Completed or working:

- C++ paper engine runs and completes paper sessions.
- Live terminal dashboard and EOD reporting exist.
- Stat-arb all-strategy paper session completed on 2026-06-08.
- Per-strategy replay split was run after EOD.
- Basis arb, pairs, and ETF plumbing passed replay without hard blockers.
- Paper EOD, Hermes review, OpenClaw review, and runtime metrics are generated.

Current blockers:

- Data quality for research is still rejected when the dedicated clean-recorder folder has no usable ticks.
- Intraday mean reversion is blocked because replay snapshots do not contain enough trade-print and cumulative-flow evidence.
- All-strategy paper run hit order throttling and position-limit soft warnings.
- ETF arb still needs better leg attribution before treating it as a clean strategy.
- Stat-arb activation must remain blocked until unit tests, latency, backtests, clean data, and five clean paper sessions pass.

## Strategy Priority

Trade/paper first:

- Basis arbitrage: highest priority because it is structurally explainable and replay produced fills.
- Pairs stat-arb: second priority because it produced clean replay fills, but pair parameters need real research validation.

Observe or validate only:

- ETF arbitrage: keep in paper/watch mode until ETF-vs-future leg attribution is clean.
- Intraday mean reversion: keep blocked until recorder captures trade-flow evidence, not only book snapshots.
- Cross-instrument overlay: advisory only, used as a filter and context signal.
- Regime filter: mandatory gate, never bypassed.

## Timeline

### Phase 1: Clean Data And Session Hygiene

Target dates: 2026-06-09 to 2026-06-14  
Goal: Make every paper session produce usable EOD and research artifacts.

Tasks:

- Run the dedicated stat-arb clean recorder during market hours.
- Capture the 62-instrument stat-arb clean universe.
- Fix EOD artifact checks so stat-arb runtime logs are recognized.
- Ensure no stale dashboard state after the engine exits.
- Keep intraday MR disabled from trading, but record data needed for it.
- Run readiness checks before every session.

Exit gates:

- Clean recorder produces tick files under the expected clean-recorder path.
- Data quality gate is not REJECTED.
- EOD and reconciliation complete without path-related false failures.
- No engine crash, no kill switch, no feed-stale event.

### Phase 2: Single-Strategy Paper Sessions

Target dates: 2026-06-15 to 2026-06-28  
Goal: Validate strategy behavior separately instead of running all modules together.

Run order:

1. Basis arb only.
2. Pairs only.
3. ETF arb watch/plumbing.
4. Intraday MR observe-only.

Tasks:

- Run basis and pairs in separate paper sessions.
- Record orders, fills, cancels, rejects, soft warnings, latency, PnL, and slippage.
- Keep daily loss limits and position limits strict.
- Remove order-throttle events before returning to combined strategy tests.
- Add strategy tags to order and risk evidence for attribution.

Exit gates:

- At least 5 clean single-strategy sessions across basis and pairs.
- Fill rate above 95 percent in paper.
- Zero hard risk rejects.
- Zero order-throttle events.
- Position-limit warnings explained and reduced.
- EOD reports correctly attribute orders to the strategy.

### Phase 3: Research Validation And Backtesting

Target dates: 2026-06-29 to 2026-07-19  
Goal: Prove that signals have positive expectancy before capital is risked.

Tasks:

- Build feature datasets from clean ticks.
- Run pair cointegration refresh and pair health scoring.
- Run walk-forward backtests for basis and pairs.
- Calibrate transaction costs, slippage, and impact.
- Compare paper fills to theoretical entry/exit prices.
- Update stat-arb validation reports.

Exit gates:

- Clean data quality is RESEARCH_CLEAN or strategy-specific clean.
- Basis arb out-of-sample Sharpe above 2.0 after costs.
- Pairs out-of-sample Sharpe above 1.2 after costs.
- Walk-forward OOS Sharpe at least 70 percent of in-sample Sharpe.
- Max strategy drawdown below 10 percent in backtest.
- No alpha promotion from PARTIAL or OPS_ONLY data.

### Phase 4: Paper Profitability Validation

Target dates: 2026-07-20 to 2026-08-16  
Goal: Determine whether the system is actually profitable in paper after realistic costs.

Tasks:

- Run 10-20 full paper sessions.
- Use only strategies that passed previous phases.
- Track net PnL after all costs.
- Track slippage vs model.
- Track drawdown, daily loss usage, and exposure.
- Track performance by regime.
- Keep MR disabled unless trade-flow data becomes valid.

Exit gates:

- Minimum 10 clean sessions, preferably 20.
- Net paper PnL positive after costs.
- Profit factor above 1.25.
- Max drawdown controlled and within DLL plan.
- No unresolved reconciliation failures.
- No unexplained PnL discrepancies.
- Monitoring and alerting work every day.

### Phase 5: Tiny Live Pilot Readiness

Target dates: 2026-08-17 to 2026-09-13  
Goal: Prepare for a tiny human-approved live pilot, not scale.

Tasks:

- Run broker sandbox/order-ack checks.
- Validate all compliance, tax, and reconciliation reports.
- Create a live-pilot runbook.
- Create capital allocation limits.
- Keep live execution disabled until explicit human approval.
- Start with the smallest possible capital and smallest possible size only if all gates pass.

Exit gates:

- Five latest paper sessions clean.
- Latest data quality clean.
- Latest reconciliation clean.
- Sandbox order-ack clean.
- Kill switch and DLL tested.
- Strategy activation approval recorded.
- Human founder approves exact capital, instruments, and strategy list.

### Phase 6: Profitability And Scaling Review

Target dates: 2026-09-14 to 2026-12-31  
Goal: Decide whether VOID SYSTEMS has durable edge.

Tasks:

- Compare live pilot fills vs paper fills.
- Track net PnL after all real costs.
- Retire strategies that decay.
- Rebalance capital only after evidence.
- Expand instruments only when liquidity and slippage allow it.
- Maintain weekly board review and monthly risk limit review.

Exit gates:

- 60-90 trading days of clean evidence.
- Positive net PnL after costs.
- Drawdown within approved tolerance.
- No major operational incident.
- Slippage model accurate enough for sizing.
- Strategy edge survives regime changes.

## Profitability Roadmap

Near-term profit candidate:

- Basis arb plus pairs stat-arb.
- Narrow liquid universe only.
- Paper first, then tiny live pilot only after gates.

Medium-term profit candidate:

- ETF arb after attribution is clean.
- Cross-instrument overlays to filter poor regimes.
- Automated pair refresh with human approval.

Blocked until better data:

- Intraday MR, because it needs trade prints, aggressive order flow, volume delta, and absorption evidence.
- Broad universe alpha, because current data quality gates have rejected incomplete or wrong-path datasets.

## Key Metrics To Track

Trading metrics:

- Net PnL after all costs.
- Profit factor.
- Win rate.
- Average win/loss.
- Max drawdown.
- Daily loss limit usage.
- Gross and net exposure.

Execution metrics:

- Fill rate.
- Cancel rate.
- Reject rate.
- Order throttle count.
- Slippage vs expected.
- Feed-to-signal latency.
- End-to-end paper latency.

Research metrics:

- Clean data coverage.
- Parse error rate.
- Stale tick rate.
- Pair cointegration p-value.
- Pair half-life.
- Walk-forward Sharpe.
- Out-of-sample vs in-sample degradation.

Operational metrics:

- EOD completion.
- Reconciliation status.
- Broker/API health.
- Agent health.
- Monitoring availability.
- Backup/archive success.

## Go-Live Gate

Do not go live until all are true:

- Clean data gate passes.
- Unit and latency tests pass on current build.
- Backtests pass after realistic costs.
- At least five recent paper sessions are clean.
- Reconciliation is clean.
- Monitoring and alerts are live.
- Kill switch and DLL are tested.
- Strategy activation remains explicitly approved by the founder.
- `enable_live_execution` remains false until the final approval moment.

## Realistic Completion Estimate

Fastest safe path to a tiny live pilot: 8-12 weeks.

More realistic path to evidence-backed profitability: 3-6 months.

Path to a robust small prop-firm operating model: 6-12 months.

Profit is not a build artifact. The build can make the system measurable, controlled, and capable of discovering edge. The market decides whether the edge is real.

