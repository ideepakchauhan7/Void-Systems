from __future__ import annotations

import multiprocessing as mp
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


DEDICATED_PROCESSES = {
    "kill_switch_agent",
    "dead_mans_switch_agent",
    "risk_agent",
    "feed_health_agent",
}

PYPY_AGENTS = {
    "signal_generation_agent",
    "statistical_arb_agent",
    "correlation_management_agent",
}

CYTHON_MODULES = [
    "void-systems/intelligence/agents/shared/fast_api_client.py",
    "void-systems/intelligence/agents/shared/log_parser.py",
]


@dataclass
class ManagedProcess:
    name: str
    process: mp.Process

    def stop(self, timeout: float = 5.0) -> None:
        if not self.process.is_alive():
            return
        self.process.terminate()
        self.process.join(timeout)
        if self.process.is_alive():
            self.process.kill()


class ProcessOptimizer:
    def __init__(self) -> None:
        self.processes: dict[str, ManagedProcess] = {}

    def start_dedicated(self, name: str, target: Callable[[], None]) -> ManagedProcess:
        process = mp.Process(name=name, target=self._safe_entry, args=(target,), daemon=False)
        process.start()
        managed = ManagedProcess(name=name, process=process)
        self.processes[name] = managed
        return managed

    def stop_all(self) -> None:
        for managed in list(self.processes.values()):
            managed.stop()
        self.processes.clear()

    @staticmethod
    def should_dedicate(agent_name: str) -> bool:
        return agent_name in DEDICATED_PROCESSES

    @staticmethod
    def preferred_interpreter(agent_name: str) -> str:
        if agent_name in PYPY_AGENTS:
            return os.getenv("PYPY_BIN", "pypy3")
        # MFT-116: this module has no current caller, but per the
        # single-interpreter policy any legitimate one already runs under
        # .venv/bin/python -- so sys.executable (the interpreter actually
        # executing this code) is the correct fallback, not the bare
        # system-default interpreter name this used to default to, which
        # could resolve to a differently-versioned system install.
        # PYTHON_BIN remains the explicit override, matching the same
        # env-var convention void-systems/infrastructure/ops/scripts/*.sh's common.sh uses.
        return os.getenv("PYTHON_BIN", sys.executable)

    @staticmethod
    def launch_agent_script(agent_name: str, script: str, mode: str = "paper") -> subprocess.Popen[str]:
        interpreter = ProcessOptimizer.preferred_interpreter(agent_name)
        return subprocess.Popen([interpreter, script, "--mode", mode], text=True)

    @staticmethod
    def cython_build_command() -> list[str]:
        modules = [m for m in CYTHON_MODULES if Path(m).exists()]
        # MFT-116: same reasoning as preferred_interpreter() above -- this
        # runs from inside already-imported (hence already-venv) code, so
        # sys.executable is the interpreter guaranteed to be the venv one.
        return [sys.executable, "-m", "cythonize", "-i", *modules]

    @staticmethod
    def _safe_entry(target: Callable[[], None]) -> None:
        try:
            target()
        except Exception:
            os._exit(1)
