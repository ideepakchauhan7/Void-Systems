"""Run frozen, allowlisted factor proposals through VOID's costed bar backtester.

Expressions are interpreted from their validated AST; proposal text is never
compiled or evaluated as Python. The runner is advisory research only and stops
before any backtest when the supplied platform DQ report is not RESEARCH_CLEAN.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Callable
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from data.research.alpha_proposal_assessment import assess_frozen_batch
from data.research.alpha_proposal_batch import validate_expression
from data.research.bar_backtester import (
    DEFAULT_SLIPPAGE_BPS,
    InstrumentClass,
    build_evidence_document,
    run_purged_walk_forward,
)
from data.research.intraday_panel import align_closes_outer


INTERPRETER_VERSION = "alpha-expression-ast-v1"
IST = ZoneInfo("Asia/Kolkata")
_FUNCTIONS = {"abs", "log", "rank", "rolling_mean", "rolling_std", "zscore"}


def _canonical_hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(float(value)) else None
    if isinstance(value, np.integer):
        return int(value)
    return value


def _eval_node(node: ast.AST, columns: dict[str, pd.DataFrame]) -> pd.DataFrame | float:
    """Interpret only the AST subset accepted by ``validate_expression``."""
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, columns)
    if isinstance(node, ast.Constant):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in columns:
            raise ValueError(f"unknown feature column: {node.id}")
        return columns[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval_node(node.operand, columns)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp):
        left, right = _eval_node(node.left, columns), _eval_node(node.right, columns)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right.replace(0.0, np.nan) if isinstance(right, pd.DataFrame) else left / right
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        name = node.func.id
        args = node.args
        if name in {"abs", "log", "rank", "zscore"} and len(args) != 1:
            raise ValueError(f"{name} requires exactly one argument")
        if name in {"rolling_mean", "rolling_std"} and len(args) != 2:
            raise ValueError(f"{name} requires an expression and an integer window")
        value = _eval_node(args[0], columns)
        if not isinstance(value, pd.DataFrame):
            raise ValueError(f"{name} requires a feature expression")
        if name == "abs":
            return value.abs()
        if name == "log":
            return np.log(value.where(value > 0.0))
        if name == "rank":
            return value.rank(axis=1, pct=True, method="average")
        if name == "zscore":
            mean = value.mean(axis=1)
            std = value.std(axis=1, ddof=0).replace(0.0, np.nan)
            return value.sub(mean, axis=0).div(std, axis=0)
        window_node = args[1]
        if not isinstance(window_node, ast.Constant) or not isinstance(window_node.value, int):
            raise ValueError("rolling window must be an integer constant")
        window = int(window_node.value)
        if window < 1 or window > 10000:
            raise ValueError("rolling window is outside the supported range 1..10000")
        rolling = value.rolling(window=window, min_periods=window)
        return rolling.mean() if name == "rolling_mean" else rolling.std(ddof=0)
    raise ValueError(f"unsupported expression node: {type(node).__name__}")


def evaluate_expression(expression: str, features: dict[str, pd.DataFrame],
                        *, allowed_columns: set[str]) -> pd.DataFrame:
    """Return a deterministic per-time/per-instrument factor panel."""
    normalized = validate_expression(expression, allowed_columns=allowed_columns)
    if not features:
        raise ValueError("feature panels are required")
    first = next(iter(features.values()))
    if not isinstance(first, pd.DataFrame) or first.empty:
        raise ValueError("feature panels must be non-empty dataframes")
    index, names = first.index, first.columns
    for name, frame in features.items():
        if name not in allowed_columns or not isinstance(frame, pd.DataFrame):
            raise ValueError("feature panels must use the declared allowlisted columns")
        if not frame.index.equals(index) or not frame.columns.equals(names):
            raise ValueError("feature panels must have identical ordered indexes and columns")
        if frame.index.has_duplicates or not frame.index.is_monotonic_increasing:
            raise ValueError("feature panel index must be unique and time ordered")
    tree = ast.parse(normalized, mode="eval")
    result = _eval_node(tree, features)
    if not isinstance(result, pd.DataFrame):
        raise ValueError("expression must resolve to a feature panel")
    result = result.replace([np.inf, -np.inf], np.nan)
    return result.reindex(index=index, columns=names)


def _target_positions(signal: pd.DataFrame, capital: float) -> pd.DataFrame:
    """Convert each cross-section to bounded, dollar-neutral target notionals."""
    centered = signal.sub(signal.mean(axis=1), axis=0)
    denominator = centered.abs().sum(axis=1).replace(0.0, np.nan)
    weights = centered.div(denominator, axis=0).fillna(0.0)
    positions = weights * float(capital)
    if not np.isfinite(positions.to_numpy()).all():
        raise ValueError("factor produced non-finite target notionals")
    return positions


def _panel_hash(frames: dict[str, pd.DataFrame]) -> str:
    digest = hashlib.sha256()
    for instrument in sorted(frames):
        frame = frames[instrument].sort_index()
        digest.update(instrument.encode("utf-8"))
        digest.update(b"\0")
        digest.update(frame.to_csv(float_format="%.17g", date_format="%Y-%m-%dT%H:%M:%S%z").encode("utf-8"))
    return digest.hexdigest()


def _publish_json_once(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation ensures one frozen run can never overwrite another.
    with path.open("x", encoding="utf-8") as handle:
        json.dump(_json_safe(payload), handle, sort_keys=True, indent=2, default=str, allow_nan=False)
        handle.write("\n")


def run_frozen_proposal_batch(
    *, batch_path: str | Path,
    data_quality_path: str | Path,
    instrument_frames: dict[str, pd.DataFrame],
    allowed_columns: set[str],
    output_path: str | Path,
    analytics_root: str | Path = "research/data/analytics",
    capital: float = 1_000_000.0,
    instrument_class: InstrumentClass = InstrumentClass.EQUITY_INTRADAY,
    slippage_bps: float = DEFAULT_SLIPPAGE_BPS,
    n_splits: int = 3,
    holding_bars: int = 1,
    embargo_bars: int = 1,
    ranker: Callable[..., list[dict]] | None = None,
) -> dict:
    """Run each frozen proposal, rank exact evidence, then record assessment.

    ``ranker`` is injectable for deterministic tests; production defaults to the
    existing VOID candidate ranker. A non-clean DQ report is assessed as blocked
    without parsing/evaluating expressions or invoking the backtester/ranker.
    """
    batch_file = Path(batch_path)
    batch = json.loads(batch_file.read_text(encoding="utf-8"))
    supplied_hash = batch.get("batch_hash") if isinstance(batch, dict) else None
    batch_payload = {key: value for key, value in batch.items() if key != "batch_hash"} if isinstance(batch, dict) else {}
    if (not isinstance(batch, dict) or batch.get("schema_version") != 1
            or not isinstance(batch.get("proposals"), list)
            or len(batch["proposals"]) > 10
            or batch.get("proposal_count") != len(batch["proposals"])
            or supplied_hash != _canonical_hash(batch_payload)):
        raise ValueError("proposal batch is malformed or its frozen hash does not match")
    quality_path = Path(data_quality_path)
    quality = json.loads(quality_path.read_text(encoding="utf-8"))
    root = Path(analytics_root)
    artifacts: dict[str, dict] = {}
    if (quality.get("classification") != "RESEARCH_CLEAN"
            or quality.get("alpha_allowed") is not True):
        return assess_frozen_batch(batch_path=batch_file, data_quality_path=quality_path,
                                    output_path=output_path, analytics_root=root)
    if capital <= 0 or not math.isfinite(capital):
        raise ValueError("capital must be finite and positive")
    if ranker is None:
        from intelligence.agents.research.alpha_candidate_ranker import rank_candidates
        ranker = rank_candidates

    close_frames = {}
    feature_panels: dict[str, pd.DataFrame] = {}
    for instrument, source in sorted(instrument_frames.items()):
        if (not isinstance(source, pd.DataFrame) or source.empty
                or not {"open", "high", "low", "close", "volume"} <= set(source.columns)
                or source.index.has_duplicates or not source.index.is_monotonic_increasing):
            raise ValueError(f"invalid OHLCV input for {instrument}; require ordered OHLCV bars")
        close_frames[instrument] = source[["close"]]
    closes = align_closes_outer(close_frames, min_instruments=2)
    for column in allowed_columns:
        if column == "close":
            feature_panels[column] = closes
        else:
            parts = {instrument: frame[[column]].rename(columns={column: "close"})
                     for instrument, frame in instrument_frames.items() if column in frame}
            if len(parts) != len(instrument_frames):
                raise ValueError(f"input is missing allowlisted feature {column}")
            feature_panels[column] = align_closes_outer(parts, min_instruments=2).reindex_like(closes)

    panel_digest = _panel_hash(instrument_frames)
    for proposal in batch["proposals"]:
        expression = proposal["expression"]
        factor = evaluate_expression(expression, feature_panels, allowed_columns=allowed_columns)

        def signal_fn(frame: pd.DataFrame, _train: pd.DataFrame | None) -> pd.DataFrame:
            # Factor is stateless; all rolling inputs are in the supplied frame,
            # so warmup can only use bars available before its scored window.
            local_features = {key: value.reindex(index=frame.index, columns=frame.columns)
                              for key, value in feature_panels.items()}
            local_factor = evaluate_expression(expression, local_features,
                                               allowed_columns=allowed_columns)
            return _target_positions(local_factor, capital)

        outcome = run_purged_walk_forward(
            closes, signal_fn, capital=capital, n_splits=n_splits,
            holding_bars=holding_bars, embargo_bars=embargo_bars,
            warmup_bars=max(holding_bars, embargo_bars, 1),
            instrument_class=instrument_class, slippage_bps=slippage_bps,
        )
        evidence = build_evidence_document(
            alpha_name=proposal["proposal_id"], outcome=outcome,
            frames={instrument: frame for instrument, frame in instrument_frames.items()},
            capital=capital, signal_series=factor.stack(),
            point_in_time_data=False, observation_basis="rebalances",
            instruments_held=len(instrument_frames),
        )
        expression_hash = hashlib.sha256(expression.encode("utf-8")).hexdigest()
        evidence["study"] = {"strategy": batch["family"], "hypothesis_family": batch["family"],
                             "gross_notional": capital}
        evidence["costed_backtest"] = {
            "test_total_costs_inr": outcome.test_total_costs,
            "test_fill_notional_inr": outcome.test_fill_notional,
            "slippage_bps_per_side": slippage_bps,
            "instrument_class": instrument_class.value,
            "net_test_pnl_inr": float(outcome.test_net_pnl.sum()),
        }
        evidence["proposal_provenance"] = {
            "batch_id": batch["batch_id"], "batch_hash": batch["batch_hash"],
            "proposal_id": proposal["proposal_id"], "expression_sha256": expression_hash,
            "input_panel_sha256": panel_digest, "interpreter_version": INTERPRETER_VERSION,
            "slippage_bps": slippage_bps, "capital_inr": capital,
            "n_splits": n_splits, "holding_bars": holding_bars,
            "embargo_bars": embargo_bars,
        }
        date_key = datetime.now(IST).strftime("%Y%m%d")
        evidence_path = root / f"backtest_{proposal['proposal_id']}_{date_key}_{batch['batch_id']}.json"
        _publish_json_once(evidence_path, evidence)
        ranker_path = root / f"ranked_{proposal['proposal_id']}_{batch['batch_id']}.json"
        ranker(report_path=ranker_path, emit_log=False, cell=proposal["proposal_id"])
        if ranker_path.is_file():
            ranked = json.loads(ranker_path.read_text(encoding="utf-8"))
            # Older VOID ranker reports predate source hashes. Preserve the
            # report's verdict while attesting to the exact bytes assessed.
            if isinstance(ranked, list):
                for row in ranked:
                    if isinstance(row, dict) and row.get("source") == str(evidence_path):
                        row["source_sha256"] = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
                ranker_path.write_text(json.dumps(ranked, indent=2, sort_keys=True) + "\n",
                                       encoding="utf-8")
        artifacts[proposal["proposal_id"]] = {
            "evidence_path": str(evidence_path), "ranker_report_path": str(ranker_path),
        }
    return assess_frozen_batch(batch_path=batch_file, data_quality_path=quality_path,
                               artifacts=artifacts, output_path=output_path,
                               analytics_root=root)
