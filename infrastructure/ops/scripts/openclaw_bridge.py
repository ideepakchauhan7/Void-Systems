#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "intelligence"))

from agents.shared.hermes.review_report import HermesReviewReport
from agents.shared.hermes.skill_registry import HermesSkillRegistry

DEFAULT_API_URL = "http://127.0.0.1:18081"
REVIEW_ROOT = REPO_ROOT / "intelligence" / "openclaw" / "reviews"
DANGEROUS_WORDS = {
    "buy",
    "sell",
    "order",
    "place",
    "cancel",
    "modify",
    "pause",
    "resume",
    "kill",
    "killswitch",
    "reload",
    "config",
    "flatten",
    "live",
}

SECRET_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"(?i)(access[_-]?token[\"'\s:=]+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(refresh[_-]?token[\"'\s:=]+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(api[_-]?key[\"'\s:=]+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(api[_-]?secret[\"'\s:=]+)[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"(?i)(password[\"'\s:=]+)[^\s,\"']{6,}"),
]


def redact_text(text: str) -> str:
    redacted = str(text)
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub(lambda match: match.group(1) + "[REDACTED]", redacted)
    return redacted


def redact_obj(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered in {"authorization", "token", "access_token", "refresh_token", "api_key", "api_secret", "secret", "password"}:
                out[key] = "[REDACTED]"
            else:
                out[key] = redact_obj(item)
        return out
    if isinstance(value, list):
        return [redact_obj(item) for item in value[:200]]
    if isinstance(value, str):
        return redact_text(value)
    return value


def api_base() -> str:
    return (
        os.getenv("OPENCLAW_VOID_SYSTEMS_API_URL")
        or os.getenv("VOID_SYSTEMS_INTERNAL_API_URL")
        or os.getenv("INTERNAL_API_URL")
        or DEFAULT_API_URL
    ).rstrip("/")


def fetch_json(path: str, timeout: float = 2.0) -> Any:
    url = api_base() + path
    request = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", errors="replace")
            return json.loads(text) if text else {}
    except urllib.error.HTTPError as exc:
        return {"error": f"http_{exc.code}", "path": path}
    except Exception as exc:
        return {"error": type(exc).__name__, "path": path, "message": str(exc)[:160]}


def response(kind: str, payload: dict[str, Any], ok: bool = True) -> dict[str, Any]:
    return redact_obj({
        "ok": ok,
        "kind": kind,
        "ts_ns": time.time_ns(),
        "safety": {
            "mode": "openclaw_operator_read_only",
            "mutations_allowed": False,
            "live_order_access": False,
            "kill_switch_access": False,
            "config_write_access": False,
        },
        **payload,
    })


def command_status(_: argparse.Namespace) -> dict[str, Any]:
    endpoints = {
        "health": "/internal/health",
        "pnl": "/internal/pnl",
        "risk": "/internal/risk_metrics",
        "positions": "/internal/positions",
        "latency": "/internal/latency",
    }
    data = {name: fetch_json(path) for name, path in endpoints.items()}
    return response("status", {"api_base": api_base(), "data": data})


def command_latency(_: argparse.Namespace) -> dict[str, Any]:
    latest_probe = latest_file(REPO_ROOT / "research" / "data" / "analytics" / "session_tests", "upstox_order_latency_probe.json")
    payload: dict[str, Any] = {"api_base": api_base(), "internal_latency": fetch_json("/internal/latency")}
    if latest_probe:
        payload["latest_sandbox_order_probe"] = read_json(latest_probe, {})
        payload["latest_sandbox_order_probe_path"] = str(latest_probe)
    return response("latency", payload)


def command_hermes(_: argparse.Namespace) -> dict[str, Any]:
    db_path = REPO_ROOT / "intelligence" / "agents" / "agents.db"
    latest = sqlite_kv(db_path, "hermes_latest_summary")
    latest_report = sqlite_kv(db_path, "hermes_latest_review_report")
    skills = list_skill_files(REPO_ROOT / "intelligence" / "agents" / "proposals" / "hermes_skills", limit=20)
    return response("hermes", {"latest_summary": latest or {}, "latest_report": latest_report or {}, "proposed_skills": skills})


def command_hermes_report(args: argparse.Namespace) -> dict[str, Any]:
    report = HermesReviewReport(REPO_ROOT).generate(persist_review_memory=not args.no_persist)
    paths = report.get("paths", {})
    compact = {
        "paths": paths,
        "skill_count": len(report.get("proposed_skills", [])),
        "review_count": len(report.get("openclaw_reviews", [])),
        "review_decisions": report.get("review_decisions", {}),
        "top_agents": report.get("recurring_patterns", {}).get("top_agents", {}),
        "themes": report.get("recurring_patterns", {}).get("themes", {}),
        "remembered_reviews": report.get("remembered_reviews", []),
    }
    return response("hermes_report", compact)


def command_reports(args: argparse.Namespace) -> dict[str, Any]:
    reports = list_recent_files(REPO_ROOT / "intelligence" / "agents" / "reports", limit=args.limit)
    proposals = list_recent_files(REPO_ROOT / "intelligence" / "agents" / "proposals", limit=args.limit)
    eod = list_recent_files(REPO_ROOT / "research" / "data" / "analytics" / "eod", limit=args.limit)
    return response("reports", {"reports": reports, "proposals": proposals, "eod_reviews": eod})


def command_logs(args: argparse.Namespace) -> dict[str, Any]:
    log_dir = REPO_ROOT / "intelligence" / "agents" / "logs"
    files = sorted(log_dir.glob("*.jsonl"), key=lambda path: path.stat().st_mtime if path.exists() else 0, reverse=True)
    entries: list[dict[str, Any]] = []
    for path in files[: max(1, args.files)]:
        for line in tail_lines(path, args.lines):
            try:
                row = json.loads(redact_text(line))
                if isinstance(row, dict):
                    row["_source"] = str(path)
                    entries.append(redact_obj(row))
            except Exception:
                entries.append({"_source": str(path), "malformed": True, "line": redact_text(line[:500])})
    return response("logs", {"entries": entries[-max(1, args.lines * args.files):]})


def command_refuse(args: argparse.Namespace) -> dict[str, Any]:
    requested = " ".join(args.request or [])
    return response(
        "refusal",
        {
            "requested": requested,
            "reason": "OpenClaw integration is read-only. It cannot place/cancel/modify orders, pause/resume trading, trigger kill switch, reload config, or write secrets.",
        },
        ok=False,
    )


def command_review(args: argparse.Namespace) -> dict[str, Any]:
    title = redact_text(str(args.title or "OpenClaw Review Note")).strip()[:160]
    body = redact_text(str(args.body or "")).strip()
    if not body:
        return response("review", {"reason": "review body is required"}, ok=False)
    source = redact_text(str(args.source or "openclaw")).strip()[:120]
    decision = str(args.decision or "OBSERVATION").upper()
    if decision not in {"OBSERVATION", "ACCEPTED", "REJECTED", "FOLLOW_UP"}:
        decision = "OBSERVATION"
    tags = [redact_text(tag.strip())[:80] for tag in args.tags if tag.strip()][:20]
    created_ns = time.time_ns()
    day = time.strftime("%Y%m%d")
    slug = safe_slug(title)
    review_dir = REVIEW_ROOT / day
    review_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{time.strftime('%H%M%S')}-{slug}"
    md_path = review_dir / f"{stem}.md"
    json_path = review_dir / f"{stem}.json"
    metadata = {
        "id": f"{day}-{stem}",
        "title": title,
        "source": source,
        "decision": decision,
        "tags": tags,
        "created_ns": created_ns,
        "markdown_path": str(md_path),
        "json_path": str(json_path),
        "safety": {
            "review_only": True,
            "trading_mutation": False,
            "config_mutation": False,
            "kill_switch_access": False,
        },
    }
    md_path.write_text(render_review_markdown(metadata, body), encoding="utf-8")
    json_path.write_text(json.dumps({"metadata": metadata, "body": body}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return response("review", {"created": metadata})


def command_reviews(args: argparse.Namespace) -> dict[str, Any]:
    return response("reviews", {"reviews": list_recent_files(REVIEW_ROOT, limit=max(1, int(args.limit)))})


def command_skill_status(args: argparse.Namespace) -> dict[str, Any]:
    requested_id = redact_text(str(args.id or "")).strip()
    if not requested_id:
        return response("skill_status", {"reason": "skill id is required"}, ok=False)
    status = str(args.status or "").upper().strip()
    if status not in {"REVIEWED", "REJECTED", "ARCHIVED"}:
        return response("skill_status", {"skill_id": requested_id, "reason": "status must be REVIEWED, REJECTED, or ARCHIVED"}, ok=False)
    reason = redact_text(str(args.reason or "")).strip()
    if not reason:
        return response("skill_status", {"skill_id": requested_id, "reason": "reason is required"}, ok=False)

    registry = HermesSkillRegistry(REPO_ROOT / "intelligence" / "agents" / "proposals" / "hermes_skills")
    safe_id = HermesSkillRegistry._safe_id(requested_id)
    skill_path = registry.root / safe_id / "skill.json"
    if not skill_path.exists():
        return response("skill_status", {"skill_id": safe_id, "reason": "Hermes skill proposal not found"}, ok=False)

    before = read_json(skill_path, {})
    old_status = str(before.get("status") or "UNKNOWN")
    updated = registry.update_status(safe_id, status)
    if not updated:
        return response("skill_status", {"skill_id": safe_id, "reason": "Hermes skill status update failed"}, ok=False)
    after = read_json(skill_path, {})

    decision = {"REVIEWED": "ACCEPTED", "REJECTED": "REJECTED", "ARCHIVED": "FOLLOW_UP"}[status]
    title = f"Hermes skill {safe_id} marked {status}"
    body = (
        f"Hermes skill `{safe_id}` changed from `{old_status}` to `{status}`.\n\n"
        f"Title: {after.get('title') or before.get('title') or safe_id}\n"
        f"Reason: {reason}\n\n"
        "This is an OpenClaw review-only status update. It does not import, execute, enable, or mutate trading logic."
    )
    tags = ["hermes", "skill-status", status.lower()]
    tags.extend(redact_text(tag.strip())[:80] for tag in getattr(args, "tags", []) if tag.strip())
    review_result = command_review(argparse.Namespace(
        title=title,
        body=body,
        source=redact_text(str(args.source or "openclaw"))[:120],
        decision=decision,
        tags=tags[:20],
    ))
    return response("skill_status", {
        "skill_id": safe_id,
        "old_status": old_status,
        "new_status": status,
        "skill_path": str(skill_path),
        "review_note": review_result.get("created"),
        "review_created": bool(review_result.get("ok")),
        "review_only": True,
        "runtime_import": False,
        "trading_mutation": False,
    })


def list_recent_files(path: Path, limit: int) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    allowed = {".json", ".md", ".pdf", ".csv", ".txt"}
    files = [p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in allowed]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    out = []
    for file_path in files[: max(1, limit)]:
        out.append({
            "path": str(file_path),
            "size": file_path.stat().st_size,
            "modified_ns": int(file_path.stat().st_mtime_ns),
            "preview": preview_file(file_path),
        })
    return out


def list_skill_files(path: Path, limit: int) -> list[dict[str, Any]]:
    rows = []
    for file_path in sorted(path.glob("*/skill.json"), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)[:limit]:
        data = read_json(file_path, {})
        rows.append({
            "id": data.get("id"),
            "title": data.get("title"),
            "status": data.get("status"),
            "risk_level": data.get("risk_level"),
            "path": str(file_path),
        })
    return rows


def sqlite_kv(path: Path, key: str) -> Any:
    if not path.exists():
        return None
    try:
        with sqlite3.connect(path) as conn:
            row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        if not row:
            return None
        return json.loads(row[0])
    except Exception as exc:
        return {"error": str(exc)[:160]}


def latest_file(root: Path, name: str) -> Path | None:
    if not root.exists():
        return None
    files = [p for p in root.rglob(name) if p.is_file()]
    if not files:
        return None
    return max(files, key=lambda p: p.stat().st_mtime)


def read_json(path: Path, default: Any) -> Any:
    try:
        return redact_obj(json.loads(path.read_text(encoding="utf-8", errors="ignore")))
    except Exception:
        return default


def preview_file(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        return "[pdf]"
    try:
        return redact_text(path.read_text(encoding="utf-8", errors="ignore")[:1200])
    except Exception:
        return ""


def tail_lines(path: Path, n: int) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").splitlines()[-max(1, n):]
    except Exception:
        return []


def safe_slug(value: str) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value.strip().lower()).strip("-")
    return clean[:80] or f"review-{time.strftime('%H%M%S')}"


def render_review_markdown(metadata: dict[str, Any], body: str) -> str:
    tags = ", ".join(metadata.get("tags", [])) or "none"
    return (
        f"# {metadata['title']}\n\n"
        f"- ID: `{metadata['id']}`\n"
        f"- Source: `{metadata['source']}`\n"
        f"- Decision: `{metadata['decision']}`\n"
        f"- Tags: {tags}\n"
        "- Safety: review-only, no trading mutation, no config mutation, no kill-switch access\n\n"
        "## Note\n\n"
        f"{body}\n"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only OpenClaw bridge for VOID SYSTEMS.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Read internal health, PnL, risk, positions, and latency.").set_defaults(func=command_status)
    sub.add_parser("latency", help="Read internal latency and latest sandbox order-ack probe artifact.").set_defaults(func=command_latency)
    sub.add_parser("hermes", help="Read latest Hermes summary and proposed skills.").set_defaults(func=command_hermes)
    hermes_report = sub.add_parser("hermes-report", help="Generate Hermes/OpenClaw review dashboard report.")
    hermes_report.add_argument("--no-persist", action="store_true", help="Do not write OpenClaw review outcomes into Hermes long-term memory.")
    hermes_report.set_defaults(func=command_hermes_report)
    reports = sub.add_parser("reports", help="List recent reports and proposals.")
    reports.add_argument("--limit", type=int, default=8)
    reports.set_defaults(func=command_reports)
    logs = sub.add_parser("logs", help="Read redacted recent agent logs.")
    logs.add_argument("--files", type=int, default=6)
    logs.add_argument("--lines", type=int, default=10)
    logs.set_defaults(func=command_logs)
    refuse = sub.add_parser("refuse", help="Return a standard safety refusal for mutating requests.")
    refuse.add_argument("request", nargs="*")
    refuse.set_defaults(func=command_refuse)
    review = sub.add_parser("review", help="Create a redacted OpenClaw review note under intelligence/openclaw/reviews.")
    review.add_argument("--title", required=True)
    review.add_argument("--body", required=True)
    review.add_argument("--source", default="openclaw")
    review.add_argument("--decision", choices=["OBSERVATION", "ACCEPTED", "REJECTED", "FOLLOW_UP"], default="OBSERVATION")
    review.add_argument("--tags", nargs="*", default=[])
    review.set_defaults(func=command_review)
    reviews = sub.add_parser("reviews", help="List recent OpenClaw review notes.")
    reviews.add_argument("--limit", type=int, default=10)
    reviews.set_defaults(func=command_reviews)
    skill_status = sub.add_parser("skill-status", help="Mark a Hermes skill proposal as reviewed, rejected, or archived and write an OpenClaw review note.")
    skill_status.add_argument("--id", required=True, help="Hermes skill id.")
    skill_status.add_argument("--status", choices=["REVIEWED", "REJECTED", "ARCHIVED"], required=True)
    skill_status.add_argument("--reason", required=True, help="Operator review reason. Secrets are redacted before writing.")
    skill_status.add_argument("--source", default="openclaw")
    skill_status.add_argument("--tags", nargs="*", default=[])
    skill_status.set_defaults(func=command_skill_status)
    return parser


def main() -> int:
    if any(word in DANGEROUS_WORDS for word in sys.argv[1:2]) and sys.argv[1] != "refuse":
        print(json.dumps(command_refuse(argparse.Namespace(request=sys.argv[1:])), indent=2, ensure_ascii=False))
        return 2
    parser = build_parser()
    args = parser.parse_args()
    result = args.func(args)
    print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
