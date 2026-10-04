# CLI boundaries decision review — 2026-10-03

Status: **Phase 1 proposal for operator review**. This record captures the requested multi-role design debate. Explorer, quant research and risk reviewers inspected the current repository independently; the architect consolidated their critiques. No code or control action was executed.

## Initial proposals

| Role | Proposal and evidence |
| --- | --- |
| Architect | Use a Python `mft` layer with an explicit typed `argparse` command table, fixed adapters to existing functions/scripts/APIs, one run manifest/output contract, read-only first release, and workflow plans that stop at evidence gates. The venv lacks Click and the repo forbids unapproved new dependencies. |
| Explorer | Expose actual C++ binaries, Python research programs, local GET API, terminal dashboard and known scripts through bounded adapters. Document that the layer10 orchestrator is absent and the full-stack paper script does not start agents. |
| Quant researcher | Treat per-cell strategy manifests, governing DQ signals and factory support as separate gates. Record exact hashes/provenance and never count an observe-only backtest as alpha evidence. |
| Risk reviewer | Classify every adapter by side effect, including sandbox shadow and ostensibly paper scripts. Leave live/order/control POST commands unimplemented in the first release. |

## Critiques

- Explorer: a hand-maintained parser and command map will drift; command metadata should generate help and be checked against documentation. `paper deploy` would falsely imply per-strategy deployment while the current launcher requires obsolete `market_making`. `dashboard open` must not start services.
- Quant researcher: a run ID alone is insufficient. Pin git, config, input artifacts, feature and universe definitions, cost/slippage and governing DQ. The candidate scorecard lacks a factory support check; its template strategies are not executable. A real research-to-paper path must end blocked, while fixture diagnostics may complete.
- Risk reviewer: a generic script passthrough or `--force-real-run` bridge would bypass action review. The engine's order dry-run endpoint returns static acceptance. `202 queued` cannot be reported as completed. Secret-bearing approval tokens in argv are unsafe.

## Architect rebuttal and consolidation

The typed command table should stay small: one explicit handler per command, with shared metadata only where it drives parser help, effect policy and documentation checks. This retains the repo's stdlib style without a speculative plugin loader. Adapters are allowlisted by exact callable and arguments. A research run manifest is atomic and immutable after completion; blocked/failed stages are retained. `research_to_paper` returns `BLOCKED_REVIEW`/`NOT_DEPLOYED` until governing DQ, strategy factory, approvals and paper validation pass. Paper start and all live/control actions remain separate operator commands for later review. The CLI never treats `/internal/order/dry-run` as an approval or risk oracle.

## Chosen approach, alternatives, and open points

**Chosen:** a small Python CLI over real system entry points, read-only and fixture research first; fixed run/evidence contract; explicit effect policy; separate paper and live action paths. Implement in the order in [architecture.md](../architecture.md).

**Rejected for now:** a new Rust CLI (no Rust platform code to reuse), Click/Typer installation (new dependency not approved and not needed for the first slice), a dynamic integration plugin framework (current source registry is descriptive only), shell passthrough, and automatic paper-to-live deployment (current evidence and factory support are insufficient).

**Risks:** source/docs drift, stale wrappers, incompatible per-agent `--run-once` semantics, telemetry freshness, multi-file DQ scope confusion, and accidental observe-only backtest scoring. Tests must pin these boundaries before a mutating adapter is added.

**Required human approvals later:** config risk-limit loosening and core strategy registration follow current named, dated approval records; paper service start/stop requires exact operator action; any live/order/flatten/kill integration requires a separately reviewed action-bound approval mechanism and current evidence. This Phase 1 proposal does not request or grant those approvals.
