from __future__ import annotations

import json
import os
import shutil
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class ConfigManager:
    def __init__(self, config_path: str | Path = "config.yaml") -> None:
        self.config_path = Path(config_path)
        self.lock_path = self.config_path.with_suffix(self.config_path.suffix + ".lock")

    @contextmanager
    def _lock(self) -> Iterator[None]:
        try:
            from filelock import FileLock
            with FileLock(str(self.lock_path), timeout=5):
                yield
        except ImportError:
            yield

    def read(self) -> dict[str, Any]:
        if not self.config_path.exists():
            return {}
        text = self.config_path.read_text(encoding="utf-8")
        try:
            try:
                import yaml
                data = yaml.safe_load(text)
            except ImportError:
                data = json.loads(text)
            return data if isinstance(data, dict) else {}
        except Exception:
            try:
                return json.loads(text)
            except Exception:
                return {}

    def get(self, key: str, default: Any = None) -> Any:
        """Return a top-level configuration value without mutating config."""
        return self.read().get(key, default)

    def write_param(self, section: str, key: str, value: Any) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        with self._lock():
            cfg = self.read()
            self.backup_before_write()
            if section and section not in (".", "root"):
                target = cfg.setdefault(section, {})
                if not isinstance(target, dict):
                    cfg[section] = {}
                    target = cfg[section]
                target[key] = value
            else:
                cfg[key] = value
            self._write(cfg)
        return True

    def write_strategy_params(self, strategy: str, params: dict[str, Any]) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        with self._lock():
            cfg = self.read()
            self.backup_before_write()
            strategies = cfg.setdefault("strategy_params", {})
            if not isinstance(strategies, dict):
                cfg["strategy_params"] = {}
                strategies = cfg["strategy_params"]
            current = strategies.setdefault(strategy, {})
            if not isinstance(current, dict):
                strategies[strategy] = {}
                current = strategies[strategy]
            current.update(params)
            self._write(cfg)
        return True

    def write_risk_limits(self, limits: dict[str, Any]) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        with self._lock():
            cfg = self.read()
            self.backup_before_write()
            cfg.update(limits)
            self._write(cfg)
        return True

    def backup_before_write(self) -> Path | None:
        if not self.config_path.exists():
            return None
        backup_dir = Path("runtime/config_backups")
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / f"{self.config_path.name}.{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.bak"
        shutil.copy2(self.config_path, backup)
        return backup

    def _write(self, cfg: dict[str, Any]) -> None:
        self.config_path.write_text(json.dumps(cfg, indent=2, sort_keys=False) + "\n", encoding="utf-8")
