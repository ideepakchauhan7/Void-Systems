# Multi-Symbol Paper Test - 2026-05-13

## Scope
- Mode: paper
- Market data: live Upstox WebSocket
- Execution: internal paper gateway only
- Strategy: conservative market making
- Live execution: disabled

## Instruments
- `NSE_EQ|INE002A01018` - Reliance
- `NSE_EQ|INE467B01029` - TCS
- `NSE_EQ|INE009A01021` - Infosys
- `NSE_EQ|INE040A01034` - HDFC Bank
- `NSE_EQ|INE154A01025` - ITC

## Start
```bash
ops/scripts/multisymbol_paper_session.sh
```

## Monitor
```bash
ops/scripts/multisymbol_paper_status.sh
tail -f logs/risk.log
tail -f logs/trades.log
tail -f logs/latency.log
```

## Acceptance
- Health endpoint stays up for the full session.
- All five instruments appear in `/internal/health`.
- No book gaps, stale-feed events, malformed spikes, or crossed-book failures.
- No runaway fills.
- No position exceeds `max_position_qty=10`.
- No unexpected `risk_locked=true`.
- Latency p99 remains inside configured paper thresholds.
- EOD shutdown, reconciliation, and backup complete.

## Stop / EOD
```bash
ops/scripts/eod_shutdown.sh
```
