#!/usr/bin/env python3
"""Reproducible, credential-free local evidence. Invoke with .venv/bin/python.

Every subprocess gets an allowlisted environment and a private working tree.
No package installs, model downloads, operational scripts or live controls.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv/bin/python"


def write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + "\n")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_no_literal_secrets(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key.lower() in {"access_token", "api_key", "password", "secret", "smtp_password"} and child:
                raise RuntimeError("literal secret detected in config; snapshot refused")
            check_no_literal_secrets(child)
    elif isinstance(value, list):
        for child in value:
            check_no_literal_secrets(child)


def env_for(work, test=False):
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(work / "home"),
           "LANG": "C.UTF-8", "TZ": "UTC", "PYTHONHASHSEED": "0",
           "PYTHONPATH": os.pathsep.join(str(work / p) for p in ("intelligence", "research", "infrastructure")),
           "VOID_SYSTEMS_MODE": "paper", "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
           "OLLAMA_TIMEOUT_SECONDS": "3", "NO_PROXY": "*"}
    if test:
        env["AGENT_TEST_MODE"] = "true"
    (work / "home").mkdir(exist_ok=True)
    return env


def command(out, name, argv, cwd=ROOT, env=None, timeout=1800):
    start = time.monotonic_ns()
    record = {"argv": [str(x) for x in argv], "cwd": str(cwd), "timeout_seconds": timeout}
    try:
        with (out / f"{name}.log").open("w") as log:
            result = subprocess.run([str(x) for x in argv], cwd=cwd, env=env,
                                    stdout=log, stderr=subprocess.STDOUT, timeout=timeout)
        record["exit_code"] = result.returncode
    except subprocess.TimeoutExpired:
        record.update(exit_code=124, failure="timeout")
    except OSError as exc:
        record.update(exit_code=127, failure=type(exc).__name__)
    record["elapsed_ns"] = time.monotonic_ns() - start
    write(out / f"{name}.command.json", record)
    print(f"{name}: exit={record['exit_code']} ({record['elapsed_ns'] / 1e9:.2f}s)", flush=True)
    return record


def snapshot(out):
    # Validate before copying configuration, so refusal never leaves a secret copy.
    check_no_literal_secrets(json.loads((ROOT / "config.yaml").read_text()))
    work = ROOT / "runtime/benchmark_workspaces" / out.name
    if work.exists():
        raise RuntimeError(f"workspace already exists: {work}")
    work.mkdir(parents=True)
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    paths += [str(p.relative_to(ROOT)) for p in (ROOT / "benchmarks").glob("*") if p.is_file()]
    paths += [str(p.relative_to(ROOT)) for p in (ROOT / "tests/unit").glob("test_*.py")]
    copied, excluded = {}, []
    for name in sorted(set(paths)):
        src = ROOT / name
        if not name or not src.is_file() or src.is_symlink():
            continue
        safe_static = ("/memory/store/procedural/" in name or
                       ("/agents/reports/" in name and src.name.startswith("protocol") and src.suffix == ".json"))
        if (src.name.startswith(".env") or src.suffix in {".db", ".sqlite", ".pem", ".key", ".p12"}
            or (not safe_static and any(part in name for part in ("/memory/store/", "/logs/", "/agents/reports/",
                                             "/agents/proposals/", "/agents/signals/")))):
            excluded.append(name)
            continue
        dst = work / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied[name] = digest(dst)
    # No ambient configuration/credentials are made available to unit tests.
    # config.yaml is JSON compatible; abort rather than copy any literal secrets.
    shutil.copy2(ROOT / "benchmarks/agent_scenarios.jsonl", work / "benchmarks/agent_scenarios.jsonl")
    (work / "build").mkdir()
    (work / ".venv").symlink_to(ROOT / ".venv", target_is_directory=True)
    for name in ["prod_core_tests", "test_fair_value_calc", "test_regime_filter", "test_slippage_model",
                 "test_india_transaction_costs", "backtest_runner"]:
        binary = ROOT / "build" / name
        if binary.exists():
            shutil.copy2(binary, work / "build" / name)
    write(out / "snapshot.json", {"workspace": str(work), "source_sha256": copied, "excluded": excluded})
    return work


def metadata(out):
    def capture(argv):
        return subprocess.check_output(argv, cwd=ROOT, text=True).strip()
    status = capture(["git", "status", "--porcelain", "--untracked-files=no"])
    data = {"utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "commit": capture(["git", "rev-parse", "HEAD"]), "dirty": bool(status),
            "tracked_changes": status.splitlines(), "platform": platform.platform(),
            "python": sys.version, "compiler": capture(["c++", "--version"]),
            "cpu": capture(["lscpu"]), "affinity": sorted(os.sched_getaffinity(0)),
            "kernel": platform.release(), "memory": Path("/proc/meminfo").read_text(),
            "environment_policy": "allowlisted; no inherited credentials; no .env copied",
            "sample_sizes": {"perf_stage_per_run": 100000, "latency_stage_per_run": 1000000,
                             "same_thread_queue_per_run": 10000000, "cross_core_queue_per_run": 2000000,
                             "replay_ticks_per_run": 1000000, "runs": 5, "ai_scenarios": 60,
                             "kill_switch_trials": 100, "soak_seconds": 1800}}
    if shutil.which("nvidia-smi"):
        gpu = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=10)
        data["gpu_inventory"] = gpu.stdout.strip() if gpu.returncode == 0 else "unavailable"
    write(out / "metadata.json", data)
    shutil.copy2(ROOT / "build/CMakeCache.txt", out / "CMakeCache.txt")
    shutil.copy2(ROOT / "build/compile_commands.json", out / "compile_commands.json")
    for name in ["perf_bench", "latency_regression", "benchmark_paper_replay", "benchmark_risk_oms"]:
        data.setdefault("binary_sha256", {})[name] = digest(ROOT / "build" / name)
    write(out / "metadata.json", data)


def micro(out):
    work = out / "micro-work"
    work.mkdir(exist_ok=True)
    env = env_for(work)
    failed = False
    for name in ("perf_bench", "latency_regression"):
        result = command(out, name, [ROOT / "build" / name], cwd=work, env=env, timeout=600)
        failed |= result["exit_code"] != 0
        rows = []
        for line in (out / f"{name}.log").read_text().splitlines():
            if line.startswith('{"'):
                rows.append(json.loads(line))
        write(out / f"{name}.json", rows)
    return int(failed)


def replay(out):
    records = []
    work = out / "replay-work"
    work.mkdir(exist_ok=True)
    for i in range(1, 6):
        dest = out / f"replay-{i}"
        result = command(out, f"replay-{i}", [ROOT / "build/benchmark_paper_replay", dest, "1000000", "0"],
                         cwd=ROOT, env=env_for(work), timeout=600)
        if (dest / "normalized.json").exists():
            result["normalized_sha256"] = digest(dest / "normalized.json")
        records.append(result)
    valid = all(r["exit_code"] == 0 and "normalized_sha256" in r for r in records)
    identical = valid and len({r["normalized_sha256"] for r in records}) == 1
    write(out / "replay_summary.json", {"passed": identical, "runs": records})
    return 0 if identical else 1


def ci(out, work, selected_group=None):
    env = env_for(work, test=True)
    if selected_group:
        records = [record for record in json.loads((out / "ci_summary.json").read_text())["commands"]
                   if not any(f"ci-python-{selected_group}.xml" in arg for arg in record["argv"])]
    else:
        records = [command(out, "ci-group-coverage", [PYTHON, "infrastructure/ops/scripts/ci_test_groups.py", "--demo"], work, env)]
        records.append(command(out, "ci-config", [PYTHON, "-c", "import json; json.load(open('config.yaml'))"], work, env))
    # Exact matrix in .github/workflows/build-and-test.yml. The AGENTS.md
    # optional Kalman/OU binaries are not CMake targets in this checkout.
    for name in ([] if selected_group else ["prod_core_tests", "test_fair_value_calc", "test_regime_filter", "test_slippage_model",
                 "test_india_transaction_costs"]):
        records.append(command(out, "ci-cpp-" + name, [work / "build" / name], work, env, timeout=600))
    spec = importlib.util.spec_from_file_location("groups", work / "infrastructure/ops/scripts/ci_test_groups.py")
    groups = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(groups)
    for group in ([selected_group] if selected_group else groups.GROUPS):
        files = groups.files_in(group, work / "tests/unit")
        records.append(command(out, "ci-python-" + group, [PYTHON, "-m", "pytest", "-q", "-rs", "--tb=short",
                "--junitxml=" + str(out / ("ci-python-" + group + ".xml")), *files], work, env, timeout=1800))
    write(out / "ci_summary.json", {"passed": all(r["exit_code"] == 0 for r in records), "commands": records})
    return 0 if all(r["exit_code"] == 0 for r in records) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["metadata", "snapshot", "micro", "replay", "risk", "ci", "soak", "ai"])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--model", help="AI evaluation only: explicit local model override; recorded in results")
    parser.add_argument("--group", choices=["research", "agents", "ops"], help="CI only: rerun one failed/changed Python component")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434", help="AI evaluation only: loopback Ollama URL")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if args.action == "metadata": metadata(out)
    elif args.action == "snapshot": snapshot(out)
    elif args.action in {"micro", "replay"}: return globals()[args.action](out)
    elif args.action == "risk":
        work = out / "risk-work"
        work.mkdir(exist_ok=True)
        return command(out, "risk_oms", [ROOT / "build/benchmark_risk_oms", out / "risk_oms.json"],
                       work, env_for(work), timeout=60)["exit_code"]
    elif args.action in {"ci", "ai"}:
        work = Path(json.loads((out / "snapshot.json").read_text())["workspace"])
        if args.action == "ci": return ci(out, work, args.group)
        else:
            from urllib.parse import urlparse
            url = urlparse(args.ollama_url)
            if url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1"} or url.username or url.password:
                raise RuntimeError("only credential-free loopback model endpoints allowed")
            env = env_for(work)
            env["OLLAMA_BASE_URL"] = args.ollama_url
            env["OLLAMA_TIMEOUT_SECONDS"] = "90"
            argv = [PYTHON, work / "benchmarks/evaluate_agents.py", out]
            if args.model:
                argv.append(args.model)
            return command(out, "ai-agent", argv, work, env, timeout=1800)["exit_code"]
    elif args.action == "soak":
        work = out / "soak-work"
        work.mkdir(exist_ok=True)
        return command(out, "soak", [ROOT / "build/benchmark_paper_replay", out / "soak", "1800000", "1800"],
                work, env_for(work), timeout=1900)["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
