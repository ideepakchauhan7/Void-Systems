from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Sequence, TextIO

from .context import Context, REPO_ROOT
from .output import envelope, render
from .registry import CommandRegistry, CommandSpec
from .runs import RunStore, new_run_id
from .services import SystemService
from .research import ResearchService
from .lifecycle import LifecycleService
from .orchestration import AGENTS, PIPELINES, WORKFLOWS, OrchestrationService
from .operations import OperationsService, RunHistoryService


def add_globals(parser: argparse.ArgumentParser, suppress_defaults: bool = False) -> None:
    default = argparse.SUPPRESS if suppress_defaults else None
    parser.add_argument("--config", default=argparse.SUPPRESS if suppress_defaults else "config.yaml", help="JSON-compatible engine config path")
    parser.add_argument("--env", choices=("dev", "paper", "live"), default=default, help="Assert the expected mode; never changes engine mode")
    parser.add_argument("--dry-run", action="store_true", default=default if suppress_defaults else False, help="Preview research actions without invoking adapters")
    parser.add_argument("--output", choices=("json", "yaml", "table"), default=argparse.SUPPRESS if suppress_defaults else "table", help="Output format")
    parser.add_argument("--verbose", action="store_true", default=default if suppress_defaults else False, help="Include extended diagnostics when available")
    parser.add_argument("--quiet", action="store_true", default=default if suppress_defaults else False, help="Suppress nonessential progress")
    parser.add_argument("--no-color", action="store_true", default=default if suppress_defaults else False, help="Disable terminal color")
    parser.add_argument("--run-id", default=default, help="Unique audit run ID")


def build_registry(service: SystemService) -> CommandRegistry:
    registry = CommandRegistry()
    research = ResearchService(service)
    lifecycle = LifecycleService(service)
    orchestration = OrchestrationService(service, lifecycle)
    operations = OperationsService(service)
    run_history = RunHistoryService()
    registry.register(CommandSpec(("system", "status"), "Read current config, data gate and local engine health", lambda ctx, _: service.status(ctx)))
    registry.register(CommandSpec(
        ("system", "doctor"), "Check local dependencies and optional read-only connectivity",
        lambda ctx, args: service.doctor(ctx, online=args.online),
        configure=lambda parser: parser.add_argument("--online", action="store_true", help="Probe local services, NSE and broker profile with GET only"),
    ))
    registry.register(CommandSpec(("config", "show"), "Show redacted engine configuration", lambda ctx, _: service.config.show(ctx)))
    registry.register(CommandSpec(("config", "validate"), "Validate config syntax and safety fields", lambda ctx, _: service.config.validate(ctx)))
    def option(*flags, **kwargs):
        return lambda parser: parser.add_argument(*flags, **kwargs)

    def options(*items):
        return lambda parser: [item(parser) for item in items]

    def source_name(parser):
        parser.add_argument("name", help="Dataset requirement ID")

    for action in ("list", "show", "validate", "test"):
        registry.register(CommandSpec(("data", "sources", action),
            f"{action.title()} declarative data requirements",
            lambda ctx, args, action=action: research.sources(ctx, action, getattr(args, "name", None)),
            configure=source_name if action in {"show", "test"} else None))

    def ingest_args(parser):
        parser.add_argument("--source", required=True, help="Concrete adapter: upstox-intraday")
        parser.add_argument("--from", dest="start", required=True, help="Start date YYYY-MM-DD")
        parser.add_argument("--to", dest="end", required=True, help="End date YYYY-MM-DD")
        parser.add_argument("--symbols", required=True, help="Comma-separated explicit symbols")
        parser.add_argument("--unit", choices=("minutes", "hours", "days", "weeks", "months"), default="minutes")
        parser.add_argument("--interval", type=int, default=1)
        parser.add_argument("--limit-instruments", type=int, default=10)
        parser.add_argument("--limit-windows", type=int, default=12)

    for action in ("plan", "run", "status"):
        registry.register(CommandSpec(("data", "ingest", action), f"{action.title()} bounded research backfill",
            lambda ctx, args, action=action: research.ingest(ctx, action, args),
            effect="artifact" if action == "run" else "read", configure=ingest_args if action != "status" else None))

    registry.register(CommandSpec(("data", "quality", "show"), "Show governing data quality signals",
        lambda ctx, args: research.quality(ctx, "show", args)))
    registry.register(CommandSpec(("data", "quality", "check"), "Audit ticks or candles without promoting any quality signal",
        lambda ctx, args: research.quality(ctx, "check", args), effect="artifact",
        configure=options(option("--dataset", choices=("ticks", "candles"), default="ticks"),
                          option("--date", help="Tick session date YYYY-MM-DD"),
                          option("--tick-root", action="append", default=[], help="Tick recording root"),
                          option("--from", dest="start", help="Candle start date YYYY-MM-DD"),
                          option("--to", dest="end", help="Candle end date YYYY-MM-DD"),
                          option("--instrument-key", action="append", default=[], help="Candle instrument key; repeatable"),
                          option("--lake-root", default="research/data/lake/normalized/market_data"),
                          option("--unit", choices=("minutes", "hours", "days", "weeks", "months"), default="minutes"),
                          option("--interval", type=int, default=1))))

    for action in ("list", "show", "build"):
        registry.register(CommandSpec(("data", "features", action), f"{action.title()} local research features",
            lambda ctx, args, action=action: research.features(ctx, action, args),
            effect="artifact" if action == "build" else "read",
            configure=option("--path", help="Feature artifact JSON path") if action == "show" else
                      option("--asof", help="YYYY-MM-DD") if action == "build" else None))

    for action in ("list", "show", "validate", "build"):
        def universe_args(parser, action=action):
            if action in {"show", "validate"}:
                parser.add_argument("--name", required=True, choices=("research", "approved", "paper_scope"))
            elif action == "build":
                parser.add_argument("--instruments", default="research/data/reference_data/instruments.json")
                parser.add_argument("--max-tier-a", type=int, default=500)
                parser.add_argument("--max-tier-b", type=int, default=5000)
        registry.register(CommandSpec(("universe", action), f"{action.title()} research universe artifacts",
            lambda ctx, args, action=action: research.universe(ctx, action, args),
            effect="artifact" if action == "build" else "read", configure=universe_args))

    for action in ("list", "show", "validate", "register"):
        registry.register(CommandSpec(("strategy", action), f"{action.title()} strategy metadata and engine support",
            lambda ctx, args, action=action: research.strategies(ctx, action, args),
            configure=option("--name", required=True) if action != "list" else None))

    registry.register(CommandSpec(("research", "run"), "Rank a registered pool; optionally rerun the A2 PIT study",
        lambda ctx, args: research.research(ctx, "run", args), effect="artifact",
        configure=options(option("--strategy", required=True),
                          option("--execute-study", action="store_true", help="Run the A2 momentum PIT study before ranking"),
                          option("--end-date", help="Study panel end date YYYY-MM-DD"),
                          option("--pit-root", default="research/data/lake/reference/pit_panel", help="PIT panel root"),
                          option("--timeout-sec", type=int, default=3600))))
    registry.register(CommandSpec(("research", "compare"), "Compare saved research run manifests",
        lambda ctx, args: research.research(ctx, "compare", args),
        configure=option("runs", nargs="+", help="Research run IDs")))
    registry.register(CommandSpec(("research", "report"), "Show a saved research run report",
        lambda ctx, args: research.research(ctx, "report", args),
        configure=option("run", help="Research run ID")))

    def backtest_args(parser):
        parser.add_argument("--strategy", required=True, help="Constructible diagnostic strategy only")
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--replay", help="JSONL replay")
        source.add_argument("--csv", help="CSV replay")
        parser.add_argument("--timeout-sec", type=int, default=120)

    registry.register(CommandSpec(("backtest", "run"), "Run C++ replay as diagnostic evidence only",
        lambda ctx, args: research.backtest(ctx, "run", args), effect="artifact", configure=backtest_args))
    registry.register(CommandSpec(("backtest", "compare"), "Compare saved diagnostic backtests",
        lambda ctx, args: research.backtest(ctx, "compare", args),
        configure=option("runs", nargs="+", help="Backtest run IDs")))

    for domain in ("paper", "live"):
        registry.register(CommandSpec((domain, "status"), f"Read observed {domain} engine status",
            lambda ctx, args, domain=domain: lifecycle.status(ctx, domain)))
    for action in ("check", "limits", "breaches"):
        registry.register(CommandSpec(("risk", action), f"Read {action} risk state",
            lambda ctx, args, action=action: lifecycle.risk(ctx, action)))
    for action in ("list", "status"):
        registry.register(CommandSpec(("execution", "routes", action), f"Read configured execution routes ({action})",
            lambda ctx, args, action=action: lifecycle.routes(ctx, action)))
    registry.register(CommandSpec(("orders", "list"), "Read open orders without payloads or broker IDs",
        lambda ctx, args: lifecycle.orders(ctx, "list")))
    registry.register(CommandSpec(("orders", "status"), "Read one open order",
        lambda ctx, args: lifecycle.orders(ctx, "status", args.id),
        configure=option("--id", required=True, help="Client order ID")))
    for action in ("list", "exposure"):
        registry.register(CommandSpec(("positions", action), f"Read positions {action}",
            lambda ctx, args, action=action: lifecycle.positions(ctx, action)))
    for action in ("request", "review"):
        registry.register(CommandSpec(("promotions", action), f"{action.title()} promotion blockers without approval",
            lambda ctx, args, action=action: lifecycle.promotion(ctx, action, args.strategy),
            effect="artifact" if action == "request" else "read",
            configure=option("--strategy", required=True, help="Registered alpha name")))
    for domain, actions in (("paper", ("deploy", "stop", "redeploy")),
                            ("live", ("deploy", "stop", "flatten")),
                            ("orders", ("cancel",)),
                            ("promotions", ("approve", "reject"))):
        for action in actions:
            registry.register(CommandSpec((domain, action), "Control unavailable pending action-bound approval adapter",
                lambda ctx, args, domain=domain, action=action: lifecycle.control(f"{domain} {action}")))

    def workflow_args(action):
        def configure(parser):
            if action in {"show", "plan", "run"}:
                parser.add_argument("--name", required=True, choices=tuple(WORKFLOWS))
            if action == "run":
                parser.add_argument("--strategy", required=True, help="Registered strategy/candidate name")
            if action in {"status", "logs"}:
                parser.add_argument("--target-run-id", required=True, help="MFT run ID to inspect")
        return configure

    for action in ("list", "show", "plan", "run", "status", "logs"):
        registry.register(CommandSpec(("workflow", action), f"{action.title()} or inspect a bounded workflow",
            lambda ctx, args, action=action: orchestration.workflows(ctx, action, args),
            effect="artifact" if action == "run" else "read", configure=workflow_args(action)))

    def agent_args(action):
        def configure(parser):
            if action in {"show", "run", "status", "logs"}:
                parser.add_argument("--agent", required=True, choices=tuple(AGENTS))
            if action == "run":
                parser.add_argument("--test", action="store_true", help="Required; forces AGENT_TEST_MODE")
                parser.add_argument("--allow-shared-artifacts", action="store_true",
                    help="Acknowledge that the test adapter may write its listed agent-owned artifacts")
                parser.add_argument("--timeout-sec", type=int, default=60)
            if action == "logs":
                parser.add_argument("--tail", type=int, default=50)
            if action == "debate":
                parser.add_argument("--topic", required=True, help="Review topic; do not include credentials or secrets")
                parser.add_argument("--agents", default="quant-researcher,risk-manager,devils-advocate",
                    help="Comma-separated registered debate roles")
                parser.add_argument("--timeout-sec", type=int, default=120)
        return configure

    for action in ("list", "show", "run", "status", "logs", "debate"):
        registry.register(CommandSpec(("agent", action), f"{action.title()} or inspect advisory agents",
            lambda ctx, args, action=action: orchestration.agents(ctx, action, args),
            effect="artifact" if action in {"run", "debate"} else "read", configure=agent_args(action)))
    registry.register(CommandSpec(("agents", "registry", "validate"), "Validate the curated agent test registry",
        lambda ctx, args: orchestration.agents(ctx, "registry_validate", args)))

    def pipeline_args(action):
        def configure(parser):
            if action in {"show", "run"}:
                parser.add_argument("--name", required=True, choices=tuple(PIPELINES))
            if action == "run":
                parser.add_argument("--max-per-bucket", type=int, default=25,
                    help="Candidate pipeline row limit per basket (1–100)")
                parser.add_argument("--stage", choices=("universe", "instrument_snapshot", "option_static_chains",
                                                          "historical_ohlc", "alternative_research"),
                    help="Bounded research_data stage; network stages use explicit request bounds")
                parser.add_argument("--instrument-key", action="append", default=[],
                    help="Explicit instrument key for historical_ohlc; repeat at most 5 times")
                parser.add_argument("--days", type=int, default=7, help="Historical lookback days (1–7)")
                parser.add_argument("--interval", choices=("day", "1minute", "30minute"), default="day")
                parser.add_argument("--index-symbol", choices=("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"), default="NIFTY")
                parser.add_argument("--equity-symbol", choices=("RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "SBIN", "AXISBANK", "LT"), default="RELIANCE")
                parser.add_argument("--include-news", action="store_true", help="Fetch the collector's three allowlisted RSS feeds")
                parser.add_argument("--include-fii-dii", action="store_true", help="Fetch NSE FII/DII snapshot")
            if action in {"status", "logs"}:
                parser.add_argument("--target-run-id", required=True, help="MFT run ID to inspect")
        return configure

    for action in ("list", "show", "run", "status", "logs"):
        registry.register(CommandSpec(("pipeline", action), f"{action.title()} or inspect allowlisted pipelines",
            lambda ctx, args, action=action: orchestration.pipelines(ctx, action, args),
            effect="artifact" if action == "run" else "read", configure=pipeline_args(action)))

    def run_args(action):
        def configure(parser):
            if action == "list":
                parser.add_argument("--limit", type=int, default=20)
            else:
                parser.add_argument("target_run_id", help="MFT audit run ID")
                if action == "logs":
                    parser.add_argument("--tail", type=int, default=50)
        return configure

    for action in ("list", "show", "artifacts", "logs"):
        registry.register(CommandSpec(("runs", action), f"{action.title()} MFT audit run history",
            lambda ctx, args, action=action: run_history.handle(ctx, action, args),
            configure=run_args(action)))

    registry.register(CommandSpec(("dashboard", "status"), "Show allowlisted read-only dashboard destinations",
        lambda ctx, args: operations.dashboard(ctx, "status", args.view),
        configure=option("--view", choices=tuple(operations.DASHBOARD_VIEWS))))
    registry.register(CommandSpec(("dashboard", "open"), "Open an existing read-only terminal dashboard view",
        lambda ctx, args: operations.dashboard(ctx, "open", args.view),
        configure=option("--view", choices=tuple(operations.DASHBOARD_VIEWS), default="paper")))

    registry.register(CommandSpec(("ops", "services", "list"), "List read-only local service probes",
        lambda ctx, _: operations.services(ctx, "list")))
    registry.register(CommandSpec(("ops", "services", "status"), "Probe allowlisted local services through GET only",
        lambda ctx, args: operations.services(ctx, "status", args.service),
        configure=option("--service", choices=tuple(operations.SERVICES))))
    registry.register(CommandSpec(("ops", "metrics"), "Summarize local engine metric names without values or labels",
        lambda ctx, _: operations.metrics(ctx)))
    registry.register(CommandSpec(("ops", "alerts"), "Read current local alerts or configured thresholds",
        lambda ctx, _: operations.alerts(ctx)))
    registry.register(CommandSpec(("ops", "logs"), "Read bounded, redacted logs from known roots",
        lambda ctx, args: operations.logs(ctx, args.service, args.tail),
        configure=options(option("--service", choices=("agents", "engine"), required=True),
                          option("--tail", type=int, default=50))))
    registry.register(CommandSpec(("ops", "jobs", "list"), "List allowlisted process and MFT jobs",
        lambda ctx, _: operations.jobs(ctx, "list")))
    registry.register(CommandSpec(("ops", "jobs", "status"), "Inspect one allowlisted process or MFT job",
        lambda ctx, args: operations.jobs(ctx, "status", args.job),
        configure=option("--job", required=True, help="Allowlisted job ID or mft:RUN_ID")))
    return registry


def build_parser(service: SystemService | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="mft", description="VOID SYSTEMS operator and research CLI")
    add_globals(parser)
    build_registry(service or SystemService()).add_to_parser(parser, add_globals)
    return parser


def exit_code(status: str) -> int:
    return {"PASS": 0, "WARN": 0, "BLOCKED": 3, "UNAVAILABLE": 4, "FAILED": 1}.get(status, 1)


def main(
    argv: Sequence[str] | None = None,
    *,
    service: SystemService | None = None,
    root: Path = REPO_ROOT,
    run_root: Path | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    args = build_parser(service).parse_args(argv)
    output = stdout or sys.stdout
    errors = stderr or sys.stderr
    run_id = args.run_id or new_run_id()
    ctx = Context.from_args(args, run_id, root, run_root)
    try:
        store = RunStore(run_root or ctx.root / "runtime/mft/runs", run_id, ctx.root, ctx.config_path)
    except (ValueError, FileExistsError, OSError) as exc:
        print(f"mft: cannot create run: {type(exc).__name__}", file=errors)
        return 2
    spec: CommandSpec = args.command_spec
    config_result = (service or SystemService()).config.validate(ctx)
    configured_mode = config_result.get("data", {}).get("configured_mode")
    try:
        selected_env = config_result.get("checks", {}).get("selected_env", {})
        if ctx.env and (not configured_mode or selected_env.get("status") != "PASS"):
            result = {"status": "BLOCKED", "checks": {"selected_env": {
                "status": "BLOCKED", "detail": "selected environment differs from or cannot be verified against config"
            }}}
        else:
            result = spec.handler(ctx, args)
            result.pop("_config", None)
    except Exception as exc:
        # Raw exception text can contain a URL or credential. Keep the audit and
        # normal output limited to the exception class.
        result = {"status": "FAILED", "checks": {"command": {"status": "FAILED", "detail": type(exc).__name__}}}
    except KeyboardInterrupt:
        result = {"status": "FAILED", "checks": {"command": {"status": "FAILED", "detail": "interrupted"}}}
    mode = result.get("data", {}).get("configured_mode") if isinstance(result.get("data"), dict) else None
    payload = envelope(spec.path, mode or configured_mode or ctx.env, run_id, result)
    payload["artifacts"].append(str(store.path / "manifest.json"))
    try:
        store.finish(spec.path, payload)
    except OSError:
        print("mft: run manifest write failed", file=errors)
        return 1
    try:
        print(render(payload, ctx.output), file=output, flush=True)
    except BrokenPipeError:
        if output is sys.stdout:
            sink = os.open(os.devnull, os.O_WRONLY)
            os.dup2(sink, sys.stdout.fileno())
            os.close(sink)
        return 0
    return exit_code(str(payload["status"]))


if __name__ == "__main__":
    raise SystemExit(main())
