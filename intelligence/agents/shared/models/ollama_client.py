from __future__ import annotations

import asyncio
import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any


class OllamaClient:
    def __init__(self, base_url: str | None = None, timeout: float = 30.0) -> None:
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/")
        self.timeout = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", timeout))
        self.available_models: set[str] = set()
        self.model_status: dict[str, dict[str, Any]] = {}
        self.model_aliases: dict[str, str] = {}
        if os.getenv("AGENT_TEST_MODE") != "true":
            self.refresh_models()

    def refresh_models(self) -> set[str]:
        data = self._get_json("/api/tags", timeout=2.0)
        models = data.get("models", []) if isinstance(data, dict) else []
        self.available_models = set()
        self.model_aliases = {}
        for model in models:
            if not isinstance(model, dict) or not model.get("name"):
                continue
            name = str(model.get("name"))
            self.available_models.add(name)
            self.model_aliases[name] = name
            if name.endswith(":latest"):
                self.available_models.add(name[:-7])
                self.model_aliases[name[:-7]] = name
        self.model_status = {
            str(m.get("name")): {
                "loaded": True,
                "size_gb": round(float(m.get("size", 0) or 0) / 1024 ** 3, 3),
            }
            for m in models if isinstance(m, dict) and m.get("name")
        }
        return self.available_models

    async def generate(
        self,
        model: str,
        prompt: str,
        system: str = "",
        max_tokens: int = 512,
        temperature: float = 0.1,
    ) -> str:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return ""
        if not self.is_model_available(model):
            return ""
        body = {
            "model": model,
            "prompt": f"{system}\n\n{prompt}" if system else prompt,
            "stream": False,
            "options": {"num_predict": int(max_tokens), "temperature": float(temperature), "top_p": 0.9},
        }
        data = await self._post_json("/api/generate", body, timeout=self.timeout)
        return str(data.get("response", "")) if isinstance(data, dict) else ""

    async def generate_json(self, model: str, prompt: str, system: str = "") -> dict[str, Any]:
        strict = (system + "\nOutput valid JSON only. No other text.").strip()
        text = await self.generate(model, prompt, strict)
        parsed = self._parse_json(text)
        if parsed:
            return parsed
        retry = await self.generate(model, "Return only valid JSON for this task:\n" + prompt, strict, max_tokens=512)
        return self._parse_json(retry)

    async def embed(self, text: str) -> list[float]:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return []
        body = {"model": "nomic-embed-text", "prompt": text[:8000]}
        data = await self._post_json("/api/embeddings", body, timeout=10.0)
        embedding = data.get("embedding", []) if isinstance(data, dict) else []
        return [float(x) for x in embedding] if isinstance(embedding, list) else []

    async def batch_generate(self, model: str, prompts: list[str], system: str = "") -> list[str]:
        sem = asyncio.Semaphore(3)

        async def run(prompt: str) -> str:
            async with sem:
                return await self.generate(model, prompt, system)

        return await asyncio.gather(*(run(prompt) for prompt in prompts))

    def is_model_available(self, model_name: str | None) -> bool:
        if not model_name:
            return False
        if model_name in self.available_models:
            return True
        self.refresh_models()
        return model_name in self.available_models

    def get_model_status(self) -> dict[str, dict[str, Any]]:
        self.refresh_models()
        return dict(self.model_status)

    async def warmup_models(self) -> dict[str, bool]:
        results = {}
        for model in sorted(self.available_models):
            if model == "nomic-embed-text":
                continue
            started = time.perf_counter()
            response = await self.generate(model, "Reply: OK", max_tokens=8)
            results[model] = bool(response.strip()) and (time.perf_counter() - started) < self.timeout
        return results

    async def _post_json(self, path: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
        try:
            import httpx

            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(self.base_url + path, json=body)
                if response.status_code >= 400:
                    return {}
                return response.json()
        except Exception:
            return await asyncio.to_thread(self._post_json_sync, path, body, timeout)

    def _post_json_sync(self, path: str, body: dict[str, Any], timeout: float) -> dict[str, Any]:
        payload = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            return {}

    def _get_json(self, path: str, timeout: float) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(self.base_url + path, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            return {}

    @staticmethod
    def _parse_json(text: str) -> dict[str, Any]:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.I).strip()
            cleaned = re.sub(r"```$", "", cleaned).strip()
        try:
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        except Exception:
            match = re.search(r"\{.*\}", cleaned, flags=re.S)
            if match:
                try:
                    parsed = json.loads(match.group(0))
                    return parsed if isinstance(parsed, dict) else {"result": parsed}
                except Exception:
                    return {}
        return {}
