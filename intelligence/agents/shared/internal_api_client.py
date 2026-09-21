from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from typing import Any


class InternalAPIClient:
    def __init__(self, base_url: str | None = None, timeout: float = 2.0) -> None:
        self.base_url = (base_url or os.getenv("INTERNAL_API_URL") or "http://127.0.0.1:18081").rstrip("/")
        self.timeout = float(os.getenv("INTERNAL_API_TIMEOUT", timeout))
        # MFT-085: the engine's InternalAPIServer now refuses every POST
        # (killswitch/pause/resume/config-reload/order-cancel) unless this
        # exact header is present -- read once here, same convention as
        # base_url/timeout above, never logged. Sent on every request, not
        # only POST ones: GET diagnostics don't require it, but including
        # it is harmless and avoids per-method branching. Empty when unset,
        # matching the server's own fail-closed default (an unconfigured
        # secret is not "no check required").
        self._secret = os.getenv("INTERNAL_API_SECRET", "")
        self._client: Any | None = None
        try:
            import httpx
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout, connect=min(0.5, self.timeout)),
                limits=httpx.Limits(max_connections=10, max_keepalive_connections=10, keepalive_expiry=30.0),
                headers={"X-Internal-Api-Secret": self._secret} if self._secret else None,
            )
        except Exception:
            self._client = None

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def get_positions(self) -> dict[str, Any]:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return {}
        return await self._get_json("/internal/positions", default={})

    async def get_pnl(self) -> dict[str, Any]:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return {}
        return await self._get_json("/internal/pnl", default={})

    async def get_risk_metrics(self) -> dict[str, Any]:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return {}
        return await self._get_json("/internal/risk_metrics", default={})

    async def get_orders(self) -> list[dict[str, Any]]:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return []
        data = await self._get_json("/internal/orders", default=[])
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            orders = data.get("orders", [])
            return orders if isinstance(orders, list) else []
        return []

    async def get_health(self) -> dict[str, Any]:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return {}
        data = await self._get_json("/internal/health", default=None)
        if isinstance(data, dict):
            return data
        health = await self._get_json("/healthz", default={})
        return health if isinstance(health, dict) else {}

    async def get_latency(self) -> dict[str, Any]:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return {}
        data = await self._get_json("/internal/latency", default={})
        return data if isinstance(data, dict) else {}

    async def trigger_killswitch(self, reason: str) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        return await self._post_json("/internal/killswitch", {"reason": reason})

    async def pause_trading(self, reason: str) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        return await self._post_json("/internal/pause", {"reason": reason})

    async def resume_trading(self) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        return await self._post_json("/internal/resume", {})

    async def reload_config(self) -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        return await self._post_json("/internal/config/reload", {})

    async def cancel_order(self, order_id: str | int, reason: str = "agent_cancel") -> bool:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return True
        return await self._post_json(f"/internal/orders/{order_id}/cancel", {"reason": reason})

    async def dry_run_order_check(self, payload: dict[str, Any]) -> dict[str, Any]:
        if os.getenv("AGENT_TEST_MODE") == "true":
            return {"ok": True, "test_mode": True}
        result = await self._get_json("/internal/order/dry-run", default={})
        if result:
            return result
        ok = await self._post_json("/internal/order/dry-run", payload)
        return {"ok": ok}

    async def _get_json(self, path: str, default: Any) -> Any:
        try:
            try:
                if self._client is None:
                    raise ImportError
                response = await self._client.get(path)
                if response.status_code >= 400:
                    return default
                try:
                    return response.json()
                except Exception:
                    return {"status": response.text.strip()}
            except ImportError:
                return await asyncio.to_thread(self._urllib_json, "GET", path, None, default)
        except Exception:
            return self._handle_error(default)

    async def _post_json(self, path: str, payload: dict[str, Any]) -> bool:
        try:
            try:
                if self._client is None:
                    raise ImportError
                response = await self._client.post(path, json=payload)
                return 200 <= response.status_code < 300
            except ImportError:
                result = await asyncio.to_thread(self._urllib_json, "POST", path, payload, {})
                return bool(result.get("ok")) if isinstance(result, dict) else False
        except Exception:
            return bool(self._handle_error(False))

    def _urllib_json(self, method: str, path: str, payload: dict[str, Any] | None, default: Any) -> Any:
        data = None
        headers = {"Accept": "application/json"}
        if self._secret:
            headers["X-Internal-Api-Secret"] = self._secret
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                text = response.read().decode("utf-8", errors="replace")
                if not text:
                    return {"ok": True}
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return {"status": text.strip()}
        except (urllib.error.URLError, TimeoutError):
            return default

    def _handle_error(self, default: Any) -> Any:
        return default
