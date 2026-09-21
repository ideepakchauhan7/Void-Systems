from __future__ import annotations

import asyncio
import json
import os
import time
from collections import defaultdict
from typing import Any, AsyncIterator

import httpx

try:
    import msgpack  # type: ignore
except Exception:  # pragma: no cover - optional acceleration
    msgpack = None


class FastInternalAPIClient:
    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or os.getenv("INTERNAL_API_URL") or "http://127.0.0.1:8080").rstrip("/")
        self.timeout = httpx.Timeout(2.0, connect=0.5)
        self.limits = httpx.Limits(max_connections=10, max_keepalive_connections=10, keepalive_expiry=30.0)
        # MFT-085: found while implementing that item -- this client hits
        # the same killswitch/pause/resume/config-reload routes as
        # InternalAPIClient (void-systems/intelligence/agents/shared/internal_api_client.py) and
        # would have silently started failing the moment the server
        # required a secret on POST, since nothing here sent one. Same
        # convention as that file: read once, never logged, empty (no
        # header at all) when unset.
        secret = os.getenv("INTERNAL_API_SECRET", "")
        headers = {"Accept": "application/json, application/msgpack"}
        if secret:
            headers["X-Internal-Api-Secret"] = secret
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            limits=self.limits,
            headers=headers,
        )
        self._inflight: dict[str, asyncio.Future[Any]] = {}
        self._cache: dict[str, tuple[int, Any]] = {}
        self._lock = asyncio.Lock()
        self._endpoint_hits: dict[str, int] = defaultdict(int)

    async def close(self) -> None:
        await self.client.aclose()

    async def warmup(self) -> None:
        await asyncio.gather(
            self.get_health(),
            self.get_positions(),
            self.get_pnl(),
            self.get_risk_metrics(),
            return_exceptions=True,
        )

    async def get_positions(self) -> dict[str, Any]:
        return await self.get_json("/internal/positions", default={})

    async def get_pnl(self) -> dict[str, Any]:
        return await self.get_json("/internal/pnl", default={})

    async def get_risk_metrics(self) -> dict[str, Any]:
        return await self.get_json("/internal/risk_metrics", default={})

    async def get_orders(self) -> list[dict[str, Any]]:
        data = await self.get_json("/internal/orders", default=[])
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            orders = data.get("orders", [])
            return orders if isinstance(orders, list) else []
        return []

    async def get_health(self) -> dict[str, Any]:
        data = await self.get_json("/internal/health", default={})
        return data if isinstance(data, dict) else {}

    async def trigger_killswitch(self, reason: str) -> bool:
        return await self.post_json("/internal/killswitch", {"reason": reason})

    async def pause_trading(self, reason: str) -> bool:
        return await self.post_json("/internal/pause", {"reason": reason})

    async def resume_trading(self) -> bool:
        return await self.post_json("/internal/resume", {})

    async def reload_config(self) -> bool:
        return await self.post_json("/internal/config/reload", {})

    async def get_json(self, path: str, default: Any = None, dedupe_ms: int = 100) -> Any:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return default
        key = f"GET:{path}"
        return await self._dedupe(key, dedupe_ms, lambda: self._request_json("GET", path, None, default))

    async def post_json(self, path: str, payload: dict[str, Any], dedupe_ms: int = 0) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        key = f"POST:{path}:{json.dumps(payload, sort_keys=True, separators=(',', ':'))}"
        result = await self._dedupe(key, dedupe_ms, lambda: self._request_json("POST", path, payload, {"ok": False}))
        if isinstance(result, dict):
            return bool(result.get("ok", True))
        return bool(result)

    async def _dedupe(self, key: str, dedupe_ms: int, factory: Any) -> Any:
        now = time.monotonic_ns()
        if dedupe_ms > 0:
            cached = self._cache.get(key)
            if cached and now - cached[0] <= dedupe_ms * 1_000_000:
                return cached[1]
        async with self._lock:
            future = self._inflight.get(key)
            if future is None:
                future = asyncio.create_task(factory())
                self._inflight[key] = future
        try:
            result = await future
            if dedupe_ms > 0:
                self._cache[key] = (time.monotonic_ns(), result)
            return result
        finally:
            async with self._lock:
                if self._inflight.get(key) is future:
                    self._inflight.pop(key, None)

    async def _request_json(self, method: str, path: str, payload: dict[str, Any] | None, default: Any) -> Any:
        try:
            if payload is None:
                response = await self.client.request(method, path)
            else:
                body, headers = self._encode_payload(payload)
                response = await self.client.request(method, path, content=body, headers=headers)
            self._endpoint_hits[path] += 1
            if response.status_code >= 400:
                return default
            return self._decode_response(response, default)
        except Exception:
            return default

    def _encode_payload(self, payload: dict[str, Any]) -> tuple[bytes, dict[str, str]]:
        if msgpack is not None:
            return msgpack.packb(payload, use_bin_type=True), {"Content-Type": "application/msgpack"}
        return json.dumps(payload, separators=(",", ":")).encode("utf-8"), {"Content-Type": "application/json"}

    def _decode_response(self, response: httpx.Response, default: Any) -> Any:
        content_type = response.headers.get("content-type", "")
        try:
            if "application/msgpack" in content_type and msgpack is not None:
                return msgpack.unpackb(response.content, raw=False)
            if not response.content:
                return {"ok": True}
            return response.json()
        except Exception:
            text = response.text.strip()
            return {"status": text} if text else default

    async def stream_events(self) -> AsyncIterator[dict[str, Any]]:
        async with self.client.stream("GET", "/internal/events", headers={"Accept": "text/event-stream"}) as response:
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw:
                    continue
                try:
                    yield json.loads(raw)
                except json.JSONDecodeError:
                    yield {"type": "MALFORMED_EVENT", "raw": raw}

    def stats(self) -> dict[str, Any]:
        return {"endpoint_hits": dict(self._endpoint_hits), "cache_entries": len(self._cache)}
