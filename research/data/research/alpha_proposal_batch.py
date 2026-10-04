"""Validate and freeze bounded alpha-expression proposals without executing them."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path


_BINARY = (ast.Add, ast.Sub, ast.Mult, ast.Div)
_FUNCTIONS = {"abs", "log", "rank", "rolling_mean", "rolling_std", "zscore"}
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_REQUIRED = {"proposal_id", "expression", "rationale", "data_dependencies", "horizon",
             "expected_decay", "cost_class", "falsifying_test"}


def validate_expression(expression: str, *, allowed_columns: set[str]) -> str:
    """Accept a deliberately small arithmetic AST; never evaluate proposal text."""
    if not isinstance(expression, str) or not expression.strip() or len(expression) > 512:
        raise ValueError("expression must be a non-empty string of at most 512 characters")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("expression is not valid allowlisted syntax") from exc

    def visit(node):
        if isinstance(node, ast.Expression):
            visit(node.body)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, _BINARY):
            visit(node.left)
            visit(node.right)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            visit(node.operand)
        elif isinstance(node, ast.Name):
            if node.id not in allowed_columns and node.id not in _FUNCTIONS:
                raise ValueError(f"unknown expression name: {node.id}")
        elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            if not abs(node.value) < float("inf"):
                raise ValueError("numeric constants must be finite")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCTIONS:
            if node.keywords:
                raise ValueError("keyword arguments are not allowed")
            for arg in node.args:
                visit(arg)
        else:
            raise ValueError(f"unsupported expression syntax: {type(node).__name__}")

    visit(tree)
    return ast.unparse(tree)


def freeze_proposal_batch(*, family: str, batch_id: str, approved_families: set[str],
                          allowed_columns: set[str], proposals: list[dict],
                          source_hash: str, model_hash: str, prompt_hash: str,
                          output_path: str | Path) -> dict:
    """Validate at most ten proposals and persist one immutable, content-hashed batch."""
    if family not in approved_families:
        raise ValueError("family is not approved")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", batch_id):
        raise ValueError("batch_id contains unsupported characters")
    for label, value in (("source_hash", source_hash), ("model_hash", model_hash),
                         ("prompt_hash", prompt_hash)):
        if not re.fullmatch(r"[0-9a-f]{64}", value or ""):
            raise ValueError(f"{label} must be a SHA-256 hex digest")
    if not isinstance(proposals, list) or len(proposals) > 10:
        raise ValueError("a frozen family batch may contain at most ten proposals")

    frozen = []
    seen_ids, seen_expressions = set(), set()
    for proposal in proposals:
        if not isinstance(proposal, dict) or not _REQUIRED <= proposal.keys():
            raise ValueError("proposal is missing required evidence fields")
        row = dict(proposal)
        row["expression"] = validate_expression(row["expression"], allowed_columns=allowed_columns)
        if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", str(row["proposal_id"])):
            raise ValueError("proposal_id contains unsupported characters")
        if row["proposal_id"] in seen_ids or row["expression"] in seen_expressions:
            raise ValueError("proposal ids and expressions must be unique within a batch")
        if (not isinstance(row["rationale"], str) or not row["rationale"].strip()
                or not isinstance(row["falsifying_test"], str) or not row["falsifying_test"].strip()
                or not isinstance(row["data_dependencies"], list) or not row["data_dependencies"]
                or not isinstance(row["horizon"], str) or not row["horizon"].strip()
                or not isinstance(row["cost_class"], str) or not row["cost_class"].strip()
                or not isinstance(row["expected_decay"], str) or not row["expected_decay"].strip()):
            raise ValueError("proposal evidence fields must be explicit and non-empty")
        seen_ids.add(row["proposal_id"])
        seen_expressions.add(row["expression"])
        frozen.append(row)

    payload = {"schema_version": 1, "batch_id": batch_id, "family": family,
               "source_hash": source_hash, "model_hash": model_hash, "prompt_hash": prompt_hash,
               "proposal_count": len(frozen), "proposals": frozen}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    payload["batch_hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        # A hard-link publish is atomic and refuses to overwrite an existing batch.
        os.link(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
    return payload
