"""Isolated Jenkins research stages; no collectors, notifications or activation."""
from __future__ import annotations

import argparse
from contextlib import chdir
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "intelligence"), str(ROOT / "research")]

from agents.shared.utils import read_json, write_json
from data.research.candidate_pit_quality_gate import DEFAULT_PROTOCOL, run as quality_run

STAGES = {
    "prepare": "Freeze evidence and protocols",
    "tests": "Research regression checks",
    "quality": "Candidate data-quality checks",
    "replay": "Optional momentum diagnostic",
    "rank": "Statistical gates and lineage",
    "integrity": "Verify input integrity",
}
TESTS = [
    "test_jenkins_research.py", "test_alpha_statistics.py",
    "test_alpha_candidate_ranker.py", "test_candidate_pit_quality_gate.py",
    "test_bar_backtester.py", "test_momentum_signal.py", "test_momentum_net_validation.py",
]
REPLAY_PROTOCOL = Path("intelligence/agents/reports/momentum_validation_20260917/protocol.json")


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def evidence_path(value: str) -> Path:
    path = Path(value)
    allowed = ("research/data/analytics/", "intelligence/agents/reports/",
               "intelligence/agents/signals/")
    if path.is_absolute() or ".." in path.parts or path.suffix != ".json" or not str(path).startswith(allowed):
        raise ValueError("Evidence references must be relative JSON paths in research output folders")
    return path


def freeze_inputs(source: Path, target: Path) -> dict[str, str]:
    """Copy the complete corpus and the exact approved protocol's dependencies."""
    from agents.research.alpha_candidate_ranker import DATA_QUALITY_PATHS

    corpus = sorted((source / "research/data/analytics").glob("backtest_*.json"))
    # The ranker reads at most 200 files. Never silently truncate trials.
    if not 0 < len(corpus) <= 200:
        raise ValueError("Need 1..200 candidate documents; review ranker corpus coverage otherwise")
    protocol = read_json(source / DEFAULT_PROTOCOL)
    if not isinstance(protocol, dict) or not protocol.get("candidates"):
        raise ValueError("Missing approved candidate-quality protocol or candidate list")
    paths = {p.relative_to(source) for p in corpus}
    paths.update(p for p in DATA_QUALITY_PATHS if (source / p).is_file())
    paths.update((DEFAULT_PROTOCOL, REPLAY_PROTOCOL))
    paths.update(evidence_path(v) for k, v in protocol.items() if k.endswith("_path"))
    paths.update(evidence_path(row["evidence_path"]) for row in protocol["candidates"])
    if protocol.get("residual_resolution_path"):
        residual = read_json(source / evidence_path(protocol["residual_resolution_path"]), {})
        for key in ("protocol_path", "execution_results_path", "successor_protocol_path"):
            if key in residual:
                paths.add(evidence_path(residual[key]))
    hashes = {}
    for relative in sorted(paths):
        original = source / relative
        if not original.resolve().is_relative_to(source.resolve()) or not original.is_file():
            raise ValueError(f"Missing or external evidence: {relative}")
        json.loads(original.read_text())
        before = digest(original)
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, destination)
        if digest(destination) != before or digest(original) != before:
            raise ValueError(f"Evidence changed while copying: {relative}")
        hashes[str(relative)] = before
    for relative, expected in hashes.items():
        if digest(source / relative) != expected:
            raise ValueError(f"Evidence changed during snapshot: {relative}")
    return hashes


def verify_inputs(run: Path) -> dict:
    manifest = read_json(run / "manifest.json")
    if not isinstance(manifest, dict) or not manifest.get("input_sha256"):
        raise ValueError("Missing input manifest")
    for relative, expected in manifest["input_sha256"].items():
        if digest(run / "inputs" / evidence_path(relative)) != expected:
            raise ValueError(f"Frozen input changed: {relative}")
    for relative, expected in manifest["source_sha256"].items():
        if digest(ROOT / relative) != expected:
            raise ValueError(f"Research source changed: {relative}")
    for name, expected in manifest["packages"].items():
        if importlib.metadata.version(name) != expected:
            raise ValueError(f"Python package changed: {name}")
    return manifest


def prepare(run: Path) -> None:
    run.mkdir(parents=True, exist_ok=False)
    if Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        raise ValueError("Use this checkout's .venv/bin/python")
    inputs = freeze_inputs(ROOT, run / "inputs")
    sources = [Path(__file__), ROOT / "Jenkinsfile.research"]
    for folder in ("research/data/research", "intelligence/agents/research", "intelligence/agents/shared"):
        sources.extend((ROOT / folder).rglob("*.py"))
    write_json(run / "manifest.json", {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "tracked_changes_present": bool(subprocess.check_output(["git", "diff", "HEAD", "--name-only"], cwd=ROOT)),
        "scope": "Frozen candidate evidence review; optional diagnostic replay is separate",
        "deployment": read_json(ROOT / "DEPLOYMENT.json", None),
        "input_sha256": inputs,
        "source_sha256": {str(p.relative_to(ROOT)): digest(p) for p in sources},
        "packages": {n: importlib.metadata.version(n) for n in ("numpy", "pandas", "pyarrow", "pytest")},
        "promotion_allowed": False, "activation_allowed": False,
    })


def tests(run: Path) -> None:
    subprocess.run([str(ROOT / ".venv/bin/python"), "-m", "pytest", "-q", "-rs",
                    "--junitxml", str(run / "tests.xml"),
                    *[f"tests/unit/{name}" for name in TESTS]], cwd=ROOT, check=True)


def quality(run: Path) -> None:
    with chdir(run / "inputs"):
        result = quality_run(DEFAULT_PROTOCOL, run / "quality.json")
    if result["summary"]["assessed"] == 0:
        raise ValueError("No candidates assessed")


def replay(run: Path) -> None:
    # Existing diagnostic writes only to --out-dir and imposes its own 3 GiB cap.
    # ponytail: hash the full input tree; use immutable snapshot IDs if IO dominates.
    roots = [ROOT / p for p in (
        "research/data/lake/reference/pit_panel", "research/data/lake/normalized/market_data",
        "research/data/lake/reference/bhavcopy", "research/data/lake/reference/corporate_actions")]
    if any(not folder.is_dir() for folder in roots):
        raise ValueError("Diagnostic input directories unavailable")
    def hashes() -> dict:
        return {str(p.relative_to(ROOT)): digest(p)
                for folder in roots for p in sorted(folder.rglob("*")) if p.is_file()}
    before = hashes()
    write_json(run / "replay_inputs.json", before)
    out = run / "diagnostic"
    out.mkdir()
    shutil.copyfile(run / "inputs" / REPLAY_PROTOCOL, out / "protocol.json")
    subprocess.run([str(ROOT / ".venv/bin/python"), "-m", "data.research.momentum_net_validation",
                    "--out-dir", str(out)], cwd=ROOT, check=True)
    if hashes() != before:
        raise ValueError("Diagnostic data changed during replay")
    result = read_json(out / "validation.json", {})
    protocol = read_json(out / "protocol.json", {})
    expected = {row["name"] for row in protocol.get("scenarios", [])}
    if result.get("promotion_allowed") is not False or not expected or set(result.get("scenarios", {})) != expected:
        raise ValueError("Incomplete diagnostic report")


def rank(run: Path) -> None:
    from agents.research.alpha_candidate_ranker import rank_candidates

    result = read_json(run / "quality.json")
    if not isinstance(result, dict) or not result.get("candidates"):
        raise ValueError("Candidate-quality stage must finish before ranking")
    write_json(run / "inputs/intelligence/agents/signals/research_candidate_pit_quality.json", result)
    with chdir(run / "inputs"):
        rank_candidates(report_path=run / "ranked.json", emit_log=False)


def report(run: Path, build_result: str) -> str:
    state = read_json(run / "stages.json", {})
    manifest = read_json(run / "manifest.json", {})
    quality_report = read_json(run / "quality.json", {})
    ranked = read_json(run / "ranked.json", {})
    rows = ranked if isinstance(ranked, list) else []
    failed = any(row.get("status") == "FAILED" for row in state.values())
    mandatory = ("prepare", "tests", "quality", "rank", "integrity")
    complete = all(state.get(key, {}).get("status") == "PASSED" for key in mandatory)
    if failed or build_result in {"FAILURE", "ABORTED"}:
        outcome = "EXECUTION_FAILED"
    elif not complete:
        outcome = "INCOMPLETE"
    elif not rows:
        outcome = "BLOCKED_DATA_QUALITY"
    elif any(row["recommendation"] == "PAPER_TRADE" for row in rows):
        outcome = "REVIEW_REQUIRED"
    else:
        outcome = "NO_QUALIFIED_CANDIDATE"
    summary = {"outcome": outcome, "jenkins_result": build_result,
               "ranked_candidates": len(rows),
               "research_recommendations": sum(r["recommendation"] == "PAPER_TRADE" for r in rows),
               "promotion_allowed": False, "activation_allowed": False,
               "stages": state, "quality": quality_report, "manifest": manifest, "ranked": rows}
    write_json(run / "summary.json", summary)
    (run / "outcome.txt").write_text(outcome + "\n")
    lines = [f"# Research run: {outcome}", "", "Research review only. Promotion and activation remain disabled.", "",
             "| Stage | Status | Seconds |", "|---|---|---|"]
    for key, label in STAGES.items():
        row = state.get(key, {})
        lines.append(f"| {label} | {row.get('status', 'NOT_RUN')} | {row.get('seconds', '—')} |")
    lines.extend(["", "All original trial documents are preserved in inputs/; ranking uses the existing ranker.",
                  "The optional replay is diagnostic and does not replace candidate evidence or refresh its approval."])
    (run / "REPORT.md").write_text("\n".join(lines) + "\n")
    return outcome



def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=[*STAGES, "report"])
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--build-result", default="LOCAL")
    args = parser.parse_args()
    run = args.run_dir.resolve()
    root = (ROOT / "runtime/jenkins").resolve()
    if not run.is_relative_to(root) or run == root:
        parser.error("run-dir must be a child of runtime/jenkins")
    os.environ["AGENT_TEST_MODE"] = "true"
    os.environ["PYTHONPATH"] = os.pathsep.join((str(ROOT / "research"), str(ROOT / "intelligence")))
    if args.stage == "report":
        run.mkdir(parents=True, exist_ok=True)
        print(report(run, args.build_result))
        return 0
    if args.stage == "prepare" and run.exists():
        parser.error("Refusing to reuse a run directory")
    started = time.monotonic()
    result = {"status": "RUNNING"}
    try:
        if args.stage != "prepare":
            verify_inputs(run)
            state = read_json(run / "stages.json", {})
            dependencies = {"tests": ["prepare"], "quality": ["tests"], "replay": ["quality"],
                            "rank": ["quality"], "integrity": ["rank"]}
            if any(state.get(key, {}).get("status") != "PASSED" for key in dependencies[args.stage]):
                raise ValueError("Prerequisite stage missing or failed")
            if any(row.get("status") == "FAILED" for row in state.values()):
                raise ValueError("A previous stage failed; start a new build")
        {"prepare": prepare, "tests": tests, "quality": quality,
         "replay": replay, "rank": rank, "integrity": verify_inputs}[args.stage](run)
        result["status"] = "PASSED"
        return 0
    except Exception as exc:
        result.update(status="FAILED", error=type(exc).__name__)
        print(f"{args.stage} failed ({type(exc).__name__}); inspect the stage inputs and logs", file=sys.stderr)
        return 1
    finally:
        result["seconds"] = round(time.monotonic() - started, 3)
        state = read_json(run / "stages.json", {})
        state[args.stage] = result
        write_json(run / "stages.json", state)


if __name__ == "__main__":
    raise SystemExit(main())
