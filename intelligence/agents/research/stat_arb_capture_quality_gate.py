from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.append(str(Path(__file__).resolve().parents[4]))

from agents.shared.firm_management import log_agent
from agents.shared.utils import read_json, write_json
from data.research.data_quality_gate import audit_session_data, compact_date


IST = ZoneInfo("Asia/Kolkata")
AGENT = "stat_arb_capture_quality_gate"
REPO_ROOT = Path(__file__).resolve().parents[4]


def default_session_date() -> str:
    return datetime.now(IST).strftime("%Y%m%d")


def root_for_date(date_key: str) -> Path:
    key = compact_date(date_key)
    return Path("void-systems/research/data/market_data/full_universe_live_ticks") / key / "stat_arb_clean"


def load_profile(date_key: str) -> dict:
    key = compact_date(date_key)
    profile = read_json(REPO_ROOT / f"void-systems/research/data/universe/stat_arb_clean_capture_profile_{key}.json", {})
    if isinstance(profile, dict) and profile:
        return profile
    latest = read_json(REPO_ROOT / "void-systems/research/data/universe/stat_arb_clean_capture_profile_latest.json", {})
    return latest if isinstance(latest, dict) else {}


def write_markdown(payload: dict, path: Path) -> None:
    metrics = payload.get("metrics", {})
    lines = [
        "# Stat-Arb Capture Quality Gate",
        "",
        f"Generated: {payload.get('generated_at')}",
        f"Date: {payload.get('date')}",
        f"Classification: **{payload.get('classification')}**",
        f"Stat-arb research allowed: **{payload.get('stat_arb_research_allowed')}**",
        "",
        "## Metrics",
        "",
        "```json",
        json.dumps(
            {
                key: metrics.get(key)
                for key in (
                    "tick_files",
                    "lines_read",
                    "unique_instruments",
                    "coverage_ratio",
                    "disconnect_events",
                    "max_global_gap_seconds",
                    "parse_error_rate",
                    "stale_rate",
                )
            },
            indent=2,
            sort_keys=True,
        ),
        "```",
        "",
        "## Use",
        "",
        "- `STAT_ARB_CAPTURE_CLEAN`: use for stat-arb validation, pairs refresh, and stat-arb backtests only.",
        "- `PARTIAL` or worse: use for recorder diagnostics and liquidity preview only.",
        "- This gate does not unlock broad alpha promotion or live strategy activation.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(date_key: str, expected_session_seconds: int, expected_min_instruments: int, max_lines: int = 0) -> dict:
    key = compact_date(date_key)
    profile = load_profile(key)
    profile_count = int(profile.get("instrument_count") or 0)
    if profile_count:
        expected_min_instruments = min(expected_min_instruments, max(30, int(profile_count * 0.85)))
    root = root_for_date(key)
    payload = audit_session_data(
        key,
        roots=(root,),
        expected_session_seconds=expected_session_seconds,
        expected_min_instruments=expected_min_instruments,
        max_lines=max_lines,
    )
    broad_class = payload.get("classification")
    stat_clean = broad_class == "RESEARCH_CLEAN"
    payload["classification"] = "STAT_ARB_CAPTURE_CLEAN" if stat_clean else broad_class
    payload["alpha_allowed"] = False
    payload["stat_arb_research_allowed"] = stat_clean
    payload["scope"] = "stat_arb_clean"
    payload["root"] = str(root)
    payload["profile"] = {
        "path": f"void-systems/research/data/universe/stat_arb_clean_capture_profile_{key}.json",
        "instrument_count": profile_count,
    }
    payload["notes"] = list(payload.get("notes", [])) + [
        "This is a narrow stat-arb validation gate. It does not permit broad alpha promotion.",
        "Strategy activation remains separately blocked by stat_arb_validation_report.",
    ]
    out_dir = REPO_ROOT / "void-systems/research/data/analytics/research"
    report_path = out_dir / f"stat_arb_capture_quality_{key}.json"
    latest_path = out_dir / "stat_arb_capture_quality_latest.json"
    signal_path = REPO_ROOT / "void-systems/intelligence/agents/signals/stat_arb_capture_quality.json"
    write_json(report_path, payload)
    write_json(latest_path, payload)
    write_json(signal_path, payload)
    md_path = REPO_ROOT / "void-systems/intelligence/agents/reports" / f"stat_arb_capture_quality_{key}.md"
    md_path.parent.mkdir(parents=True, exist_ok=True)
    write_markdown(payload, md_path)
    log_agent(
        AGENT,
        "INFO",
        "stat_arb_capture_quality_complete",
        date=key,
        classification=payload["classification"],
        stat_arb_research_allowed=payload["stat_arb_research_allowed"],
        report=str(report_path),
    )
    return {
        "status": "OK",
        "date": key,
        "classification": payload["classification"],
        "stat_arb_research_allowed": payload["stat_arb_research_allowed"],
        "report": str(report_path),
        "latest": str(latest_path),
        "signal": str(signal_path),
        "markdown": str(md_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit narrow stat-arb capture quality without broad alpha promotion.")
    parser.add_argument("--date", default=default_session_date())
    parser.add_argument("--expected-session-seconds", type=int, default=22_500)
    parser.add_argument("--expected-min-instruments", type=int, default=50)
    parser.add_argument("--max-lines", type=int, default=0)
    parser.add_argument("--test", action="store_true")
    args = parser.parse_args(argv)
    payload = run(args.date, max(1, args.expected_session_seconds), max(1, args.expected_min_instruments), max(0, args.max_lines))
    print(json.dumps(payload, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
