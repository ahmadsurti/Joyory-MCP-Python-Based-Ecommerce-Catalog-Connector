"""Vercel serverless entry point.

Vercel's Python runtime needs two workarounds, both handled by `VercelASGI` below:

1. Path recovery. Every public URL is rewritten to /api/index.py (see vercel.json), so the
   ASGI scope loses the original path. Each rewrite appends ?route=<path>, which we read back.
   If the marker is missing, GET/HEAD fall back to "/" and anything else to "/mcp".
2. Lifespan. Vercel never sends ASGI lifespan events, but the MCP session manager needs its
   task group started before handling requests. We start it ourselves on the first /mcp call.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from joyory_mcp.server import CORS_HEADERS, TRANSPORT_SECURITY, VERSION, mcp  # noqa: E402

# stateless_http=True: each request gets its own transport; nothing is kept between calls.
_mcp_app = mcp.streamable_http_app(
    streamable_http_path="/mcp", stateless_http=True, transport_security=TRANSPORT_SECURITY
)

_ENTRY_PATHS = {"/api", "/api/", "/api/index", "/api/index.py"}
_CORS = [[k.lower().encode(), v.encode()] for k, v in CORS_HEADERS.items()]
_PROBE_BODY = json.dumps(
    {
        "server": "Joyory Product Catalog MCP",
        "version": VERSION,
        "transport": "streamable-http",
        "auth": "none",
        "endpoint": "/mcp",
    }
).encode()


def resolve_route(scope: dict) -> tuple[str, bytes]:
    """Return (original_path, query_string_without_route_marker)."""
    path = scope.get("path") or "/"
    raw_qs = scope.get("query_string") or b""

    if path not in _ENTRY_PATHS:  # not rewritten (e.g. local uvicorn): just drop an /api prefix
        return (path[4:] if path.startswith("/api/") else path), raw_qs

    route = None
    rest = []
    for key, value in parse_qsl(raw_qs.decode("latin1"), keep_blank_values=True):
        if key == "route" and route is None:
            route = value
        else:
            rest.append((key, value))
    clean_qs = urlencode(rest).encode("latin1")

    if route is None:
        method = scope.get("method", "GET").upper()
        return ("/" if method in ("GET", "HEAD") else "/mcp"), clean_qs
    route = route.strip("/")
    return ("/" if route in ("index", "index.py") else "/" + route), clean_qs


class VercelASGI:
    def __init__(self, app) -> None:
        self.app = app
        self._lifespan_task: asyncio.Task | None = None
        self._shutdown: asyncio.Event | None = None
        self._lock: asyncio.Lock | None = None  # created lazily inside the running loop

    @staticmethod
    def _session_manager():
        return getattr(mcp._lowlevel_server, "_session_manager", None)

    def _running(self) -> bool:
        mgr = self._session_manager()
        return mgr is not None and getattr(mgr, "_task_group", None) is not None

    async def _ensure_lifespan(self) -> None:
        if self._running():
            return
        self._lock = self._lock or asyncio.Lock()
        async with self._lock:
            if self._running():
                return

            # If the runtime recycled the event loop, the old manager is dead but still
            # flagged as started and would refuse to run again. Re-arm it.
            mgr = self._session_manager()
            if mgr is not None and getattr(mgr, "_has_started", False):
                mgr._has_started = False

            shutdown = self._shutdown = asyncio.Event()
            started = asyncio.Event()
            failure: list[str] = []
            sent_startup = False

            async def receive():
                nonlocal sent_startup
                if not sent_startup:
                    sent_startup = True
                    return {"type": "lifespan.startup"}
                await shutdown.wait()
                return {"type": "lifespan.shutdown"}

            async def send(message: dict):
                if message["type"] == "lifespan.startup.failed":
                    failure.append(message.get("message", "lifespan startup failed"))
                if message["type"] in ("lifespan.startup.complete", "lifespan.startup.failed"):
                    started.set()

            task = asyncio.create_task(
                self.app({"type": "lifespan", "asgi": {"version": "3.0"}}, receive, send)
            )
            task.add_done_callback(lambda _: started.set())  # never wait on a dead task
            self._lifespan_task = task

            try:
                await asyncio.wait_for(started.wait(), timeout=10)
            except TimeoutError:
                task.cancel()
                raise RuntimeError("MCP lifespan did not start within 10s") from None
            if failure:
                raise RuntimeError(f"MCP lifespan startup failed: {failure[0]}")
            if task.done():
                exc = None if task.cancelled() else task.exception()
                raise RuntimeError(f"MCP lifespan task exited during startup: {exc!r}")

    async def close(self) -> None:
        """Shut down the lifespan task (used by tests)."""
        if self._shutdown is not None:
            self._shutdown.set()
        if self._lifespan_task is not None and not self._lifespan_task.done():
            with contextlib.suppress(Exception):
                await self._lifespan_task
        self._lifespan_task = self._shutdown = None
        mgr = self._session_manager()
        if mgr is not None:
            mgr._task_group = None

    @staticmethod
    async def _respond(send, status: int, body: bytes = b"", headers=(), head_only=False) -> None:
        all_headers = [[b"content-length", str(len(body)).encode()], *headers]
        await send({"type": "http.response.start", "status": status, "headers": all_headers})
        await send({"type": "http.response.body", "body": b"" if head_only else body})

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET").upper()
        path, clean_qs = resolve_route(scope)

        if method == "OPTIONS":  # CORS preflight for any route
            await self._respond(send, 204, headers=_CORS)
            return

        if path == "/mcp" and method in ("GET", "HEAD"):  # connector probe from Claude.ai
            headers = [[b"content-type", b"application/json"], *_CORS]
            await self._respond(send, 200, _PROBE_BODY, headers, head_only=method == "HEAD")
            return

        scope = {**scope, "path": path, "raw_path": path.encode(), "query_string": clean_qs}
        if path == "/mcp" or path.startswith("/mcp/"):
            await self._ensure_lifespan()
        await self.app(scope, receive, send)


app = VercelASGI(_mcp_app)
"""The ASGI app Vercel invokes for every request."""
