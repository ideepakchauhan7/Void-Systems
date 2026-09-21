from __future__ import annotations

import asyncio
import subprocess
import time
from typing import Any

from agents.shared.models.model_config import AGENT_MODEL_CONFIG
from agents.shared.models.ollama_client import OllamaClient
from agents.shared.telegram_bot import TelegramBot


class ModelHealthChecker:
    def __init__(self) -> None:
        self.ollama = OllamaClient()
        self.telegram = TelegramBot()

    async def check_all(self) -> dict[str, dict[str, Any]]:
        report = {}
        for model in self._required_ollama_models():
            started = time.perf_counter()
            loaded = self.ollama.is_model_available(model)
            response = ""
            if loaded and model != "nomic-embed-text":
                response = await self.ollama.generate(model, "Reply: OK", max_tokens=8)
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            status = "OK" if loaded and (response.strip() or model == "nomic-embed-text") else "DOWN"
            report[model] = {"loaded": loaded, "response_ms": round(elapsed_ms, 2), "status": status}
        return report

    async def pre_market_warmup(self) -> dict[str, dict[str, Any]]:
        self.ollama.refresh_models()
        warmup = await self.ollama.warmup_models()
        report = await self.check_all()
        for model, ok in warmup.items():
            report.setdefault(model, {})["warmup_ok"] = ok
        failed = [model for model, data in report.items() if data.get("status") != "OK" and model != "deepseek-r1:32b"]
        if failed:
            await self.telegram.send("Model warmup warnings: " + ", ".join(failed), "WARNING")
        return report

    def get_gpu_memory(self) -> dict[str, float]:
        try:
            proc = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,memory.free,memory.total", "--format=csv,noheader,nounits"],
                text=True,
                capture_output=True,
                timeout=3,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return {"used_gb": 0.0, "free_gb": 0.0, "total_gb": 0.0}
            first = proc.stdout.strip().splitlines()[0]
            used_mb, free_mb, total_mb = [float(x.strip()) for x in first.split(",")[:3]]
            return {
                "used_gb": round(used_mb / 1024.0, 3),
                "free_gb": round(free_mb / 1024.0, 3),
                "total_gb": round(total_mb / 1024.0, 3),
            }
        except Exception:
            return {"used_gb": 0.0, "free_gb": 0.0, "total_gb": 0.0}

    @staticmethod
    def _required_ollama_models() -> list[str]:
        models = {
            cfg.get("model")
            for cfg in AGENT_MODEL_CONFIG.values()
            if cfg.get("provider") == "ollama" and cfg.get("model")
        }
        models.add("nomic-embed-text")
        return sorted(str(model) for model in models)
