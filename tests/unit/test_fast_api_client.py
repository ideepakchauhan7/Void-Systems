"""MFT-085: FastInternalAPIClient hits the same killswitch/pause/resume/
config-reload routes as InternalAPIClient (void-systems/intelligence/agents/shared/
internal_api_client.py) and needed the same fix -- found while
implementing that item, not named in its evidence_paths (see
void-systems/docs/mft_readiness/core_edit_authorizations/mft-085.md for why fixing it
is part of the same authorized change rather than a separate item).

These tests originally monkeypatched httpx.AsyncClient because constructing
a real FastInternalAPIClient raised ImportError unconditionally when h2 was
missing. MFT-118 removed http2=True, allowing both mock kwargs assertions
and real construction to succeed cleanly.
"""

from __future__ import annotations

from typing import Any


class _CapturingAsyncClient:
    """Records the kwargs FastInternalAPIClient.__init__ constructs
    httpx.AsyncClient with, in place of the real thing."""

    last_kwargs: dict[str, Any] = {}

    def __init__(self, **kwargs: Any) -> None:
        type(self).last_kwargs = kwargs
        self.headers = kwargs.get("headers") or {}

    async def aclose(self) -> None:
        pass


def test_secret_header_is_passed_to_asyncclient_when_configured(monkeypatch) -> None:
    monkeypatch.setenv("INTERNAL_API_SECRET", "test-secret-value")
    monkeypatch.setattr("httpx.AsyncClient", _CapturingAsyncClient)
    from agents.shared.fast_api_client import FastInternalAPIClient

    client = FastInternalAPIClient(base_url="http://127.0.0.1:1")
    assert client.client.headers.get("X-Internal-Api-Secret") == "test-secret-value"


def test_no_secret_header_at_all_when_unconfigured(monkeypatch) -> None:
    monkeypatch.delenv("INTERNAL_API_SECRET", raising=False)
    monkeypatch.setattr("httpx.AsyncClient", _CapturingAsyncClient)
    from agents.shared.fast_api_client import FastInternalAPIClient

    client = FastInternalAPIClient(base_url="http://127.0.0.1:1")
    assert "X-Internal-Api-Secret" not in client.client.headers


def test_the_accept_header_survived_the_change_unchanged(monkeypatch) -> None:
    """Regression pin: adding the secret header must not have clobbered
    the pre-existing Accept header this client already relied on for
    msgpack negotiation."""
    monkeypatch.setenv("INTERNAL_API_SECRET", "test-secret-value")
    monkeypatch.setattr("httpx.AsyncClient", _CapturingAsyncClient)
    from agents.shared.fast_api_client import FastInternalAPIClient

    client = FastInternalAPIClient(base_url="http://127.0.0.1:1")
    assert client.client.headers.get("Accept") == "application/json, application/msgpack"


def test_fast_internal_api_client_real_construction_succeeds(monkeypatch) -> None:
    """MFT-118: pin that FastInternalAPIClient constructs cleanly with a real
    httpx.AsyncClient (no monkeypatching) in this environment, without raising
    ImportError due to missing optional h2 package."""
    import asyncio
    import httpx
    from agents.shared.fast_api_client import FastInternalAPIClient

    monkeypatch.setenv("INTERNAL_API_SECRET", "test-secret-value")
    client = FastInternalAPIClient(base_url="http://127.0.0.1:18081")
    assert isinstance(client.client, httpx.AsyncClient)
    assert client.client.headers.get("X-Internal-Api-Secret") == "test-secret-value"
    assert client.client.headers.get("Accept") == "application/json, application/msgpack"
    asyncio.run(client.close())
