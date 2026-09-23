# Instrument Universe Governance Playbook

- Status: `PROPOSED`
- Category: `research_risk`
- Risk: `MEDIUM`
- Confidence: `0.82`
- Source agents: instrument_universe_agent, hermes, openclaw

## Problem Pattern

Broad universe collection creates noisy alpha candidates unless liquid tradeable instruments are separated from signal-only and research-only instruments.

## Proposed Skill

Before paper or live activation, generate the approved trading universe from instrument master, liquidity features, F&O ban status, and data-quality gates. Keep direct trading limited to index futures, ATM option windows, and liquid large-cap stock futures.

## Safe Usage

Review-only. It may generate config artifacts, but must not place orders or auto-enable live execution.

## Test Plan

Run instrument_universe_agent --test, then --run-once. Verify generated config and OpenClaw review artifacts.

## Evidence

- `research/data/universe/approved_trading_universe_20260919.json`
- `research/data/universe/approved_trading_universe_latest.json`
- `config/instrument_universe.generated.json`
- `intelligence/agents/signals/approved_trading_universe.json`
- `intelligence/agents/reports/instrument_universe_20260919.json`
- `intelligence/agents/proposals/instrument_universe_changes_20260919.json`
