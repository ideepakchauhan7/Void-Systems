"""MFT-085: InternalAPIClient must send the shared-secret header
(X-Internal-Api-Secret) the engine's InternalAPIServer now requires on
every POST -- without it, killswitch/pause/resume/config-reload/
order-cancel would all silently start failing with 401 the moment the
server-side check (void-systems/apps/trading-core/engine/InternalAPIServer.h) landed.

Uses a real local stdlib HTTP server rather than mocking httpx/urllib --
this is a genuine wire-level check of what the client actually sends,
not an assertion about how it was *asked* to send something. No mocking
library needed (respx is not a pinned dependency), matching this
session's own rule against adding a third-party dependency for a task
this size."""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from agents.shared.internal_api_client import InternalAPIClient


class _CapturingHandler(BaseHTTPRequestHandler):
    captured: list[dict[str, Any]] = []

    def _capture(self, method: str) -> None:
        length = int(self.headers.get("Content-Length", 0) or 0)
        body = self.rfile.read(length) if length else b""
        type(self).captured.append(
            {
                "method": method,
                "path": self.path,
                "secret_header": self.headers.get("X-Internal-Api-Secret"),
                "body": body,
            }
        )
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true}\n')

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        self._capture("GET")

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        self._capture("POST")

    def log_message(self, *args: object) -> None:  # silence stdlib's default stderr logging
        pass


def _run_capture_server() -> tuple[HTTPServer, int]:
    _CapturingHandler.captured = []
    server = HTTPServer(("127.0.0.1", 0), _CapturingHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


def test_post_sends_the_secret_header_via_httpx(monkeypatch) -> None:
    # AGENT_TEST_MODE short-circuits every one of InternalAPIClient's
    # methods before any network call -- exactly the safe default this
    # suite normally runs under (AGENT_TEST_MODE=true .venv/bin/python -m
    # pytest ...), and exactly what would make every test below pass
    # without ever exercising the header logic it exists to pin. Must be
    # explicitly unset here, matching void-systems/tests/unit/test_agent_base_force_
    # real_run.py's own precedent for the same hazard.
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.setenv("INTERNAL_API_SECRET", "test-secret-value")
    server, port = _run_capture_server()
    try:
        client = InternalAPIClient(base_url=f"http://127.0.0.1:{port}")
        # MFT-118: http2=True was removed so httpx.AsyncClient constructs
        # successfully without requiring the optional `h2` package.
        # Assert client._client is not None to ensure the intended httpx
        # transport is exercised rather than degrading to urllib.
        assert client._client is not None
        ok = asyncio.run(client.trigger_killswitch("unit test"))
        assert ok is True
        assert len(_CapturingHandler.captured) == 1
        req = _CapturingHandler.captured[0]
        assert req["method"] == "POST"
        assert req["path"] == "/internal/killswitch"
        assert req["secret_header"] == "test-secret-value"
        asyncio.run(client.close())
    finally:
        server.shutdown()


def test_post_sends_the_secret_header_via_urllib_fallback(monkeypatch) -> None:
    """Forces the urllib fallback path (the same one taken when httpx is
    not importable) by clearing the client's own httpx handle after
    construction -- proves the SECOND request-construction code path
    carries the header too, not just the primary one."""
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.setenv("INTERNAL_API_SECRET", "test-secret-value")
    server, port = _run_capture_server()
    try:
        client = InternalAPIClient(base_url=f"http://127.0.0.1:{port}")
        client._client = None  # force the urllib.request fallback branch
        ok = asyncio.run(client.trigger_killswitch("unit test"))
        assert ok is True
        assert len(_CapturingHandler.captured) == 1
        req = _CapturingHandler.captured[0]
        assert req["method"] == "POST"
        assert req["secret_header"] == "test-secret-value"
    finally:
        server.shutdown()


def test_no_secret_configured_sends_no_header_at_all(monkeypatch) -> None:
    """An unset INTERNAL_API_SECRET must not send an empty-string header --
    the server treats "no header" and "wrong header" identically (both
    fail closed), so sending an empty string would only be misleading."""
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.delenv("INTERNAL_API_SECRET", raising=False)
    server, port = _run_capture_server()
    try:
        client = InternalAPIClient(base_url=f"http://127.0.0.1:{port}")
        asyncio.run(client.trigger_killswitch("unit test"))
        assert len(_CapturingHandler.captured) == 1
        assert _CapturingHandler.captured[0]["secret_header"] is None
        asyncio.run(client.close())
    finally:
        server.shutdown()


def test_get_requests_also_carry_the_header_when_configured(monkeypatch) -> None:
    """Not required by the server (GET diagnostics stay open), but sending
    it is harmless and this pins the client's actual behavior -- a single
    default header on the client rather than per-method branching."""
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.setenv("INTERNAL_API_SECRET", "test-secret-value")
    server, port = _run_capture_server()
    try:
        client = InternalAPIClient(base_url=f"http://127.0.0.1:{port}")
        asyncio.run(client.get_health())
        assert len(_CapturingHandler.captured) == 1
        req = _CapturingHandler.captured[0]
        assert req["method"] == "GET"
        assert req["secret_header"] == "test-secret-value"
        asyncio.run(client.close())
    finally:
        server.shutdown()


def test_secret_is_never_included_in_the_json_request_body(monkeypatch) -> None:
    """The DoD's "never logged" concern extends to never appearing
    somewhere it could get logged downstream, like an agent's own
    request-body log line -- pin that the secret travels only as a
    header, never folded into the JSON payload."""
    monkeypatch.delenv("AGENT_TEST_MODE", raising=False)
    monkeypatch.setenv("INTERNAL_API_SECRET", "must-not-appear-in-body")
    server, port = _run_capture_server()
    try:
        client = InternalAPIClient(base_url=f"http://127.0.0.1:{port}")
        asyncio.run(client.pause_trading("unit test reason"))
        assert len(_CapturingHandler.captured) == 1
        body = _CapturingHandler.captured[0]["body"]
        parsed = json.loads(body) if body else {}
        assert "must-not-appear-in-body" not in json.dumps(parsed)
        assert b"must-not-appear-in-body" not in body
        asyncio.run(client.close())
    finally:
        server.shutdown()


def test_internal_api_client_default_port_is_18081(monkeypatch) -> None:
    """MFT-081: pin that InternalAPIClient defaults to canonical port 18081
    when no base_url or INTERNAL_API_URL environment variable is supplied."""
    monkeypatch.delenv("INTERNAL_API_URL", raising=False)
    client = InternalAPIClient()
    assert client.base_url == "http://127.0.0.1:18081"
