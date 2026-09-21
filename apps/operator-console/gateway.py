#!/usr/bin/env python3
"""Read-only, loopback operator-console gateway.

The gateway polls the existing C++ diagnostics API once per interval and
serves a cached, versioned snapshot to every browser. It deliberately exposes
no command forwarding and never writes to the trading engine.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import mimetypes
import os
import threading
import time
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from agents.shared.internal_api_client import InternalAPIClient
from agents.shared.operator_console_schemas import normalize_operator_snapshot


APP_ROOT = Path(__file__).resolve().parent
DEFAULT_STATIC_ROOT = APP_ROOT / "dist"
DEFAULT_FIXTURE = APP_ROOT / "fixtures" / "snapshot.json"
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def is_loopback_http_url(value: str) -> bool:
    parsed = urlsplit(value)
    return parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS and parsed.username is None and parsed.password is None


class SnapshotCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snapshot = normalize_operator_snapshot(
            health={}, positions={}, pnl={}, risk={}, orders=[], latency={}
        )
        self._updated_monotonic = 0.0
        self._last_error: str | None = "waiting for first backend poll"

    def replace(self, snapshot: dict[str, Any], error: str | None = None) -> None:
        with self._lock:
            self._snapshot = snapshot
            self._updated_monotonic = time.monotonic()
            self._last_error = error

    def record_error(self, error: str) -> None:
        with self._lock:
            self._last_error = error

    def read(self) -> tuple[dict[str, Any], float, str | None]:
        with self._lock:
            age_ms = max(0.0, (time.monotonic() - self._updated_monotonic) * 1000.0)
            return copy.deepcopy(self._snapshot), age_ms, self._last_error


class BackendPoller:
    def __init__(
        self,
        cache: SnapshotCache,
        backend_url: str,
        interval_ms: int,
        fixture_path: Path | None = None,
    ) -> None:
        self.cache = cache
        self.backend_url = backend_url
        self.interval_seconds = max(0.25, min(interval_ms / 1000.0, 10.0))
        self.fixture_path = fixture_path
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="operator-console-poller", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join(timeout=3.0)

    def _run(self) -> None:
        asyncio.run(self._poll_loop())

    async def _poll_loop(self) -> None:
        if self.fixture_path is not None:
            await self._poll_fixture_loop()
            return

        client = InternalAPIClient(base_url=self.backend_url)
        try:
            while not self.stop_event.is_set():
                started = time.monotonic()
                try:
                    health, positions, pnl, risk, orders, latency = await asyncio.gather(
                        client.get_health(),
                        client.get_positions(),
                        client.get_pnl(),
                        client.get_risk_metrics(),
                        client.get_orders(),
                        client.get_latency(),
                    )
                    snapshot = normalize_operator_snapshot(
                        health=health,
                        positions=positions,
                        pnl=pnl,
                        risk=risk,
                        orders=orders,
                        latency=latency,
                    )
                    error = None if health else "trading core unavailable"
                    self.cache.replace(snapshot, error)
                except Exception as exc:  # boundary: keep the last safe snapshot
                    self.cache.record_error(type(exc).__name__)
                delay = max(0.0, self.interval_seconds - (time.monotonic() - started))
                await asyncio.sleep(delay)
        finally:
            await client.close()

    async def _poll_fixture_loop(self) -> None:
        assert self.fixture_path is not None
        while not self.stop_event.is_set():
            try:
                snapshot = json.loads(self.fixture_path.read_text(encoding="utf-8"))
                now = datetime.now(timezone.utc).isoformat()
                snapshot["received_at"] = now
                snapshot["as_of"] = now
                snapshot["stale"] = False
                self.cache.replace(snapshot)
            except (OSError, json.JSONDecodeError, TypeError) as exc:
                self.cache.record_error(f"mock fixture: {type(exc).__name__}")
            await asyncio.sleep(self.interval_seconds)


class OperatorConsoleHandler(BaseHTTPRequestHandler):
    server_version = "VoidOperatorConsole/1"

    @property
    def app(self) -> "OperatorConsoleServer":
        return self.server  # type: ignore[return-value]

    def do_GET(self) -> None:  # noqa: N802 - stdlib callback name
        path = unquote(urlsplit(self.path).path)
        if path == "/api/v1/snapshot":
            snapshot, age_ms, error = self.app.cache.read()
            snapshot["gateway"] = {
                "cache_age_ms": round(age_ms, 1),
                "backend_url": self.app.backend_label,
                "error": error,
                "read_only": True,
            }
            self._json(HTTPStatus.OK, snapshot)
            return
        if path == "/api/v1/health":
            snapshot, age_ms, error = self.app.cache.read()
            session = snapshot.get("data", {}).get("session", {})
            healthy = error is None and session.get("engine_state") != "UNAVAILABLE"
            self._json(
                HTTPStatus.OK if healthy else HTTPStatus.SERVICE_UNAVAILABLE,
                {
                    "ok": healthy,
                    "read_only": True,
                    "cache_age_ms": round(age_ms, 1),
                    "backend_state": session.get("engine_state", "UNAVAILABLE"),
                    "error": error,
                },
            )
            return
        if path.startswith("/api/"):
            self._json(HTTPStatus.NOT_FOUND, {"error": "unknown read-only endpoint"})
            return
        self._static(path)

    def do_POST(self) -> None:  # noqa: N802 - stdlib callback name
        self._json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "operator console is read-only"})

    def do_PUT(self) -> None:  # noqa: N802 - stdlib callback name
        self.do_POST()

    def do_DELETE(self) -> None:  # noqa: N802 - stdlib callback name
        self.do_POST()

    def _json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")
        self.send_response(status)
        self._security_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _static(self, request_path: str) -> None:
        relative = request_path.lstrip("/") or "index.html"
        candidate = (self.app.static_root / relative).resolve()
        if self.app.static_root not in candidate.parents and candidate != self.app.static_root:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        if not candidate.is_file():
            candidate = self.app.static_root / "index.html"
        if not candidate.is_file():
            self._json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"error": "frontend not built", "hint": "run npm run build in apps/operator-console"},
            )
            return
        body = candidate.read_bytes()
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self._security_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-cache" if candidate.name == "index.html" else "public, max-age=31536000, immutable")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
        )

    def log_message(self, format_string: str, *args: object) -> None:
        if self.app.quiet:
            return
        super().log_message(format_string, *args)


class OperatorConsoleServer(HTTPServer):
    def __init__(
        self,
        address: tuple[str, int],
        cache: SnapshotCache,
        static_root: Path,
        backend_label: str,
        quiet: bool,
    ) -> None:
        self.cache = cache
        self.static_root = static_root.resolve()
        self.backend_label = backend_label
        self.quiet = quiet
        super().__init__(address, OperatorConsoleHandler)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Serve the read-only VOID SYSTEMS operator console")
    parser.add_argument("--host", default=os.getenv("OPERATOR_CONSOLE_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("OPERATOR_CONSOLE_PORT", "18082")))
    parser.add_argument("--backend-url", default=os.getenv("INTERNAL_API_URL", "http://127.0.0.1:18081"))
    parser.add_argument("--poll-ms", type=int, default=int(os.getenv("OPERATOR_CONSOLE_POLL_MS", "1000")))
    parser.add_argument("--static-dir", type=Path, default=DEFAULT_STATIC_ROOT)
    parser.add_argument("--mock", action="store_true", help="serve the bundled deterministic fixture")
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.host not in LOOPBACK_HOSTS:
        raise SystemExit("refusing non-loopback bind; the Phase 1 console is local-only")
    if not args.mock and not is_loopback_http_url(args.backend_url):
        raise SystemExit("refusing non-loopback, credentialed, or non-HTTP backend URL")
    if not 250 <= args.poll_ms <= 10_000:
        raise SystemExit("--poll-ms must be between 250 and 10000")

    cache = SnapshotCache()
    fixture = DEFAULT_FIXTURE if args.mock else None
    poller = BackendPoller(cache, args.backend_url, args.poll_ms, fixture)
    server = OperatorConsoleServer(
        (args.host, args.port),
        cache,
        args.static_dir,
        "mock" if args.mock else "loopback-trading-core",
        args.quiet,
    )
    poller.start()
    print(f"operator console: http://{args.host}:{args.port} ({'mock' if args.mock else 'read-only'})")
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        poller.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
