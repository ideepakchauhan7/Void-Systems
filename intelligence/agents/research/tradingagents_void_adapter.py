"""Offline, advisory-only adapter for the pinned TradingAgents workflow.

The caller supplies one immutable VOID snapshot. All upstream market-tool
routes used by the selected market analyst are replaced in-process, and the
upstream instrument lookup is suppressed. Nothing in this module can submit
orders or mutate VOID configuration.
"""

from __future__ import annotations

import hashlib
import importlib
import ipaddress
import json
import math
import os
import re
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator
from urllib.parse import urlparse


REPO_ROOT = Path(__file__).resolve().parents[3]
UPSTREAM_ROOT = REPO_ROOT / "third_party" / "TradingAgents"
DEFAULT_REPORT_DIR = REPO_ROOT / "intelligence" / "agents" / "reports" / "upstream_reviews"
PROMPT_VERSION = "void-adapter-v1:tradingagents-8b22d43"
_ROUTER_LOCK = threading.RLock()


class SnapshotError(ValueError):
    """Snapshot is incomplete, stale, or not eligible for an advisory run."""


def _parse_time(value: str) -> datetime:
    if not isinstance(value, str):
        raise SnapshotError("timestamps must be strings")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SnapshotError("timestamps must be ISO-8601") from exc
    if parsed.tzinfo is None:
        raise SnapshotError("timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def load_snapshot(path: str | Path, *, ticker: str, trade_date: str) -> tuple[dict, str]:
    source = Path(path)
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        snapshot = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SnapshotError("snapshot is not valid UTF-8 JSON") from exc
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 1:
        raise SnapshotError("snapshot schema_version must be 1")
    if snapshot.get("instrument") != ticker or snapshot.get("decision_time", "")[:10] != trade_date:
        raise SnapshotError("snapshot instrument or decision date does not match the request")
    if snapshot.get("instrument_type") != "equity":
        raise SnapshotError("TradingAgents adapter currently accepts equity snapshots only")
    if snapshot.get("horizon") not in {"5m", "15m", "60m", "1d", "multi_day"}:
        raise SnapshotError("snapshot horizon is missing or unsupported")
    if snapshot.get("quality_state") != "RESEARCH_CLEAN":
        raise SnapshotError("snapshot quality_state is not RESEARCH_CLEAN")
    if not isinstance(snapshot.get("feature_snapshot_id"), str) or not snapshot["feature_snapshot_id"].strip():
        raise SnapshotError("snapshot is missing its feature_snapshot_id evidence")
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", snapshot["feature_snapshot_id"]):
        raise SnapshotError("feature_snapshot_id contains unsupported characters")
    quality = snapshot.get("quality_evidence")
    if not isinstance(quality, dict) or quality.get("state") != "RESEARCH_CLEAN" or not quality.get("gate_id"):
        raise SnapshotError("snapshot is missing scoped RESEARCH_CLEAN gate evidence")
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", str(quality["gate_id"])):
        raise SnapshotError("quality gate id contains unsupported characters")
    source_hashes = snapshot.get("source_hashes")
    if not isinstance(source_hashes, dict) or not source_hashes:
        raise SnapshotError("snapshot is missing source hashes")
    if any(not isinstance(v, str) or len(v) != 64 or any(c not in "0123456789abcdef" for c in v.lower())
           for v in source_hashes.values()):
        raise SnapshotError("every source hash must be a SHA-256 hex digest")
    now = datetime.now(timezone.utc)
    decision_time = _parse_time(snapshot.get("decision_time", ""))
    expires_at = _parse_time(snapshot.get("expires_at", ""))
    if decision_time > now or expires_at < now or expires_at < decision_time:
        raise SnapshotError("snapshot is future-dated or expired")
    bars = snapshot.get("bars")
    if not isinstance(bars, list) or not bars:
        raise SnapshotError("snapshot has no bars")
    for bar in bars:
        if not isinstance(bar, dict) or not {"timestamp", "open", "high", "low", "close", "volume"} <= bar.keys():
            raise SnapshotError("each bar must contain timestamp and OHLCV fields")
        if _parse_time(str(bar["timestamp"])) > decision_time:
            raise SnapshotError("bar timestamp is later than decision_time")
    features = snapshot.get("features", {})
    if not isinstance(features, dict):
        raise SnapshotError("features must be an object")
    if any(not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value)
           for value in features.values()):
        raise SnapshotError("features must contain finite numeric values only")
    for bar in bars:
        for key in ("open", "high", "low", "close", "volume"):
            value = bar[key]
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
                raise SnapshotError("OHLCV fields must be finite numeric values")
    return snapshot, digest


def _format_bars(snapshot: dict, start_date: str, end_date: str) -> str:
    rows = [row for row in snapshot["bars"] if start_date <= str(row["timestamp"])[:10] <= end_date]
    if not rows:
        return "NO_DATA_AVAILABLE: no archived bars in the requested window."
    columns = ("timestamp", "open", "high", "low", "close", "volume")
    return "\n".join([",".join(columns), *(",".join(str(row[k]) for k in columns) for row in rows)])


@contextmanager
def _offline_vendor_context(snapshot: dict, portfolio_context: str | None = None) -> Iterator[None]:
    """Temporarily replace only the vendor functions used by market tools."""
    if str(UPSTREAM_ROOT) not in sys.path:
        sys.path.insert(0, str(UPSTREAM_ROOT))
    try:
        router = importlib.import_module("tradingagents.dataflows.router")
        tools = importlib.import_module("tradingagents.agents.tools")
        graph_module = importlib.import_module("tradingagents.graph.trading_graph")
    except ImportError as exc:
        raise RuntimeError("TradingAgents dependencies are not installed in VOID's .venv") from exc
    for module in (router, tools, graph_module):
        if not Path(module.__file__).resolve().is_relative_to(UPSTREAM_ROOT.resolve()):
            raise RuntimeError("a different TradingAgents installation is already loaded; refusing unpinned code")

    def stock_data(symbol: str, start_date: str, end_date: str, *args, **kwargs) -> str:
        if symbol != snapshot["instrument"]:
            return "NO_DATA_AVAILABLE: snapshot instrument mismatch."
        return _format_bars(snapshot, start_date, end_date)

    def indicators(symbol: str, indicator: str, curr_date: str, look_back_days: int = 30, *args, **kwargs) -> str:
        if symbol != snapshot["instrument"]:
            return "NO_DATA_AVAILABLE: snapshot instrument mismatch."
        value = snapshot.get("features", {}).get(indicator.lower())
        if value is None:
            return f"NO_DATA_AVAILABLE: feature {indicator!r} is absent from this snapshot."
        return json.dumps({"instrument": symbol, "feature": indicator.lower(), "value": value,
                           "decision_time": snapshot["decision_time"], "evidence_id": snapshot.get("feature_snapshot_id")},
                          sort_keys=True)

    def verified(symbol: str, as_of_date: str, look_back_days: int = 30) -> str:
        if symbol != snapshot["instrument"] or str(snapshot["decision_time"])[:10] != as_of_date:
            return "NO_DATA_AVAILABLE: requested instrument/date does not match archived snapshot."
        return json.dumps({"instrument": symbol, "decision_time": snapshot["decision_time"],
                           "latest_bar": snapshot["bars"][-1], "features": snapshot.get("features", {}),
                           "evidence_id": snapshot.get("feature_snapshot_id")}, sort_keys=True)

    changes = []
    with _ROUTER_LOCK:
        for method, replacement in (("get_stock_data", stock_data), ("get_indicators", indicators)):
            implementations = router.VENDOR_METHODS[method]
            previous = implementations.get("yfinance")
            implementations["yfinance"] = replacement
            changes.append((implementations, "yfinance", previous))
        previous_verified = tools.build_verified_market_snapshot
        tools.build_verified_market_snapshot = verified
        previous_resolver = graph_module.TradingAgentsGraph.resolve_instrument_context
        previous_settle = graph_module.TradingAgentsGraph.settle_pending
        previous_record = graph_module.TradingAgentsGraph.record_decision
        previous_create_state = graph_module.TradingAgentsGraph.create_run_state

        def context(self, ticker, asset_type="stock", trade_date=None):
            return (f"Offline VOID snapshot for {ticker}; asset type {asset_type}; "
                    f"decision date {trade_date}. Use only attached archived evidence.")

        def no_settlement(self, ticker):
            return None

        def no_record(self, company_name, trade_date, final_state):
            return None

        def create_state(self, company_name, trade_date, asset_type="stock", portfolio=None):
            return self.propagator.create_initial_state(
                company_name, trade_date, asset_type=asset_type, past_context="",
                instrument_context=context(self, company_name, asset_type, trade_date),
                portfolio_context=portfolio_context or "",
            )

        graph_module.TradingAgentsGraph.resolve_instrument_context = context
        graph_module.TradingAgentsGraph.settle_pending = no_settlement
        graph_module.TradingAgentsGraph.record_decision = no_record
        graph_module.TradingAgentsGraph.create_run_state = create_state
        try:
            yield
        finally:
            for implementations, key, previous in changes:
                if previous is None:
                    implementations.pop(key, None)
                else:
                    implementations[key] = previous
            tools.build_verified_market_snapshot = previous_verified
            graph_module.TradingAgentsGraph.resolve_instrument_context = previous_resolver
            graph_module.TradingAgentsGraph.settle_pending = previous_settle
            graph_module.TradingAgentsGraph.record_decision = previous_record
            graph_module.TradingAgentsGraph.create_run_state = previous_create_state


def run_market_review(
    snapshot_path: str | Path,
    *,
    ticker: str,
    trade_date: str,
    quick_model: str,
    deep_model: str,
    endpoint: str = "http://127.0.0.1:11434/v1",
    portfolio_context: str | None = None,
    report_dir: str | Path = DEFAULT_REPORT_DIR,
    case_id: str | None = None,
    bull_bear_review: bool = True,
    model_versions: dict[str, str] | None = None,
    model_cost_usd: float | None = None,
) -> Path:
    """Run upstream market analysis and save an advisory JSON artifact.

    LLM calls are sent only to a loopback Ollama-compatible endpoint. The
    caller must explicitly invoke this function; there is no background work.
    """
    try:
        if date.fromisoformat(trade_date).isoformat() != trade_date:
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError("trade_date must be canonical YYYY-MM-DD") from exc
    parsed_endpoint = urlparse(endpoint)
    try:
        host = parsed_endpoint.hostname or ""
        local_host = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        local_host = False
    if parsed_endpoint.scheme != "http" or parsed_endpoint.username or not local_host or not parsed_endpoint.port:
        raise ValueError("advisory model endpoint must be loopback-local")
    if portfolio_context is not None and (not isinstance(portfolio_context, str) or len(portfolio_context) > 4_000):
        raise ValueError("portfolio_context must be a read-only string no longer than 4,000 characters")
    if case_id is not None and (not isinstance(case_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", case_id)):
        raise ValueError("case_id must contain 1-128 letters, digits, underscore, dot, colon, or hyphen")
    if model_cost_usd is not None and (not isinstance(model_cost_usd, (int, float)) or
                                       isinstance(model_cost_usd, bool) or not math.isfinite(model_cost_usd) or
                                       model_cost_usd < 0):
        raise ValueError("model_cost_usd must be a finite non-negative amount or None")
    if model_versions is not None and (
        not isinstance(model_versions, dict) or
        any(not isinstance(model_versions.get(key), str) or not model_versions[key].strip()
            for key in ("quick", "deep"))
    ):
        raise ValueError("model_versions must identify non-empty quick and deep model versions")
    run_id = uuid.uuid4().hex
    case_id = case_id or f"{ticker}:{trade_date}"
    condition = "bull_bear_review" if bull_bear_review else "market_only"
    try:
        snapshot, snapshot_hash = load_snapshot(snapshot_path, ticker=ticker, trade_date=trade_date)
    except (SnapshotError, OSError) as exc:
        raw = Path(snapshot_path).read_bytes() if Path(snapshot_path).is_file() else b""
        snapshot_hash = hashlib.sha256(raw).hexdigest() if raw else None
        artifact = {
            "schema_version": 1, "status": "ADVISORY_REVIEW", "rating": "REVIEW",
            "abstained": True, "reason": str(exc), "instrument": ticker,
            "trade_date": trade_date, "snapshot_sha256": snapshot_hash,
            "evidence_ids": [], "authority": "review_only_no_orders_or_risk_approval",
            "source_commit": "8b22d43d01d9ddda5d686d093d5385884622f3de",
            "models": {"provider": "ollama", "quick": quick_model, "deep": deep_model,
                       "versions": model_versions or {"quick": quick_model, "deep": deep_model}},
            "prompt_version": PROMPT_VERSION,
            "experiment": {"run_id": run_id, "case_id": case_id, "condition": condition,
                            "outcome_state": "input_rejected", "failure_type": "input_rejected",
                            "latency_ms": None, "cost": None, "evidence_mode": "not_run"},
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        return _write_review_artifact(artifact, report_dir, ticker, trade_date, snapshot_hash, run_id)
    if not UPSTREAM_ROOT.is_dir():
        raise RuntimeError(f"pinned TradingAgents source missing: {UPSTREAM_ROOT}")

    started = time.perf_counter()
    with _offline_vendor_context(snapshot, portfolio_context):
        try:
            from tradingagents.default_config import build_default_config
            from tradingagents.graph.trading_graph import TradingAgentsGraph
            from tradingagents.agents.rating import is_review
        except ImportError as exc:
            raise RuntimeError("TradingAgents dependencies are not installed in VOID's .venv") from exc

        config = build_default_config()
        run_dir = REPO_ROOT / "runtime" / "upstream_research"
        config.update({
            "llm_provider": "ollama", "backend_url": endpoint,
            "quick_think_llm": quick_model, "deep_think_llm": deep_model,
            "max_debate_rounds": 1 if bull_bear_review else 0, "max_risk_discuss_rounds": 1,
            "max_tool_rounds": 4, "max_recur_limit": 20,
            "checkpoint_enabled": False,
            "data_cache_dir": str(run_dir / "cache"),
            "results_dir": str(run_dir / "results"),
            "memory_log_path": str(run_dir / "memory.md"),
            "tool_vendors": {"get_stock_data": "yfinance", "get_indicators": "yfinance"},
        })
        graph = TradingAgentsGraph(selected_analysts=("market",), debug=False, config=config)
        try:
            final_state, signal = graph.propagate(ticker, trade_date, asset_type="stock")
        except TimeoutError:
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            artifact = _failed_run_artifact(
                run_id=run_id, case_id=case_id, condition=condition, failure_type="timeout",
                latency_ms=elapsed_ms, model_cost_usd=model_cost_usd, ticker=ticker,
                trade_date=trade_date, snapshot=snapshot, snapshot_hash=snapshot_hash,
                quick_model=quick_model, deep_model=deep_model, model_versions=model_versions,
            )
            return _write_review_artifact(artifact, report_dir, ticker, trade_date, snapshot_hash, run_id)
        except Exception:
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            artifact = _failed_run_artifact(
                run_id=run_id, case_id=case_id, condition=condition, failure_type="error",
                latency_ms=elapsed_ms, model_cost_usd=model_cost_usd, ticker=ticker,
                trade_date=trade_date, snapshot=snapshot, snapshot_hash=snapshot_hash,
                quick_model=quick_model, deep_model=deep_model, model_versions=model_versions,
            )
            return _write_review_artifact(artifact, report_dir, ticker, trade_date, snapshot_hash, run_id)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        if not isinstance(final_state, dict) or not isinstance(final_state.get("final_rating") or signal, str):
            artifact = _failed_run_artifact(
                run_id=run_id, case_id=case_id, condition=condition, failure_type="schema_failure",
                latency_ms=elapsed_ms, model_cost_usd=model_cost_usd, ticker=ticker,
                trade_date=trade_date, snapshot=snapshot, snapshot_hash=snapshot_hash,
                quick_model=quick_model, deep_model=deep_model,
            )
            return _write_review_artifact(artifact, report_dir, ticker, trade_date, snapshot_hash, run_id)
        final_rating = final_state.get("final_rating") or signal
        allowed_ratings = {"Buy", "Overweight", "Hold", "Underweight", "Sell"}
        rating = "REVIEW" if is_review(final_rating) or final_rating not in allowed_ratings else final_rating
        evidence_id = snapshot["feature_snapshot_id"]
        artifact = {
            "schema_version": 1,
            "status": "ADVISORY_REVIEW",
            "rating": rating,
            "abstained": rating == "REVIEW",
            "instrument": ticker,
            "trade_date": trade_date,
            "horizon": snapshot.get("horizon"),
            "snapshot_sha256": snapshot_hash,
            "evidence_ids": [evidence_id] if evidence_id else [],
            "feature_snapshot_id": evidence_id,
            "quality_evidence": snapshot["quality_evidence"],
            "source_hashes": snapshot["source_hashes"],
            "market_report": final_state.get("market_report", ""),
            "investment_plan": final_state.get("investment_plan", ""),
            "advisory_trade_proposal": final_state.get("trader_investment_plan", ""),
            "final_trade_decision": final_state.get("final_trade_decision", ""),
            "source_commit": "8b22d43d01d9ddda5d686d093d5385884622f3de",
            "models": {"provider": "ollama", "quick": quick_model, "deep": deep_model,
                       "versions": model_versions or {"quick": quick_model, "deep": deep_model}},
            "prompt_version": PROMPT_VERSION,
            "experiment": {"run_id": run_id, "case_id": case_id, "condition": condition,
                            "outcome_state": "abstained" if rating == "REVIEW" else "completed",
                            "failure_type": None, "latency_ms": elapsed_ms,
                            "cost": ({"amount": float(model_cost_usd), "currency": "USD",
                                      "basis": "caller_supplied_model_cost"}
                                     if model_cost_usd is not None else None),
                            "latency_scope": "graph_construct_and_propagate_wall_time",
                            "evidence_mode": "live_model"},
            "created_at": datetime.now(timezone.utc).isoformat(),
            "authority": "review_only_no_orders_or_risk_approval",
        }

    return _write_review_artifact(artifact, report_dir, ticker, trade_date, snapshot_hash, run_id)


def _failed_run_artifact(*, run_id, case_id, condition, failure_type, latency_ms,
                         model_cost_usd, ticker, trade_date, snapshot, snapshot_hash,
                         quick_model, deep_model, model_versions=None) -> dict:
    return {
        "schema_version": 1, "status": "ADVISORY_REVIEW", "rating": "REVIEW",
        "abstained": True, "failure_type": failure_type, "instrument": ticker,
        "trade_date": trade_date, "horizon": snapshot.get("horizon"),
        "snapshot_sha256": snapshot_hash, "evidence_ids": [snapshot["feature_snapshot_id"]],
        "feature_snapshot_id": snapshot["feature_snapshot_id"],
        "quality_evidence": snapshot["quality_evidence"], "source_hashes": snapshot["source_hashes"],
        "models": {"provider": "ollama", "quick": quick_model, "deep": deep_model,
                   "versions": model_versions or {"quick": quick_model, "deep": deep_model}},
        "prompt_version": PROMPT_VERSION,
        "source_commit": "8b22d43d01d9ddda5d686d093d5385884622f3de",
        "experiment": {"run_id": run_id, "case_id": case_id, "condition": condition,
                        "outcome_state": "failed", "failure_type": failure_type,
                        "latency_ms": latency_ms,
                        "cost": ({"amount": float(model_cost_usd), "currency": "USD",
                                  "basis": "caller_supplied_model_cost"}
                                 if model_cost_usd is not None else None),
                        "latency_scope": "graph_construct_and_propagate_wall_time",
                        "evidence_mode": "live_model"},
        "authority": "review_only_no_orders_or_risk_approval",
    }


def _write_review_artifact(artifact: dict, report_dir: str | Path, ticker: str,
                           trade_date: str, snapshot_hash: str | None, run_id: str) -> Path:
    out_dir = Path(report_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = snapshot_hash[:12] if snapshot_hash else "missing"
    target = out_dir / f"tradingagents_{ticker.replace('/', '_')}_{trade_date}_{suffix}_{run_id}.json"
    temp = target.with_suffix(".json.tmp")
    temp.write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, target)
    return target
