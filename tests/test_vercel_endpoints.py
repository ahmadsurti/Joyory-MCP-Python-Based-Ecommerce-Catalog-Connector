"""The Vercel ASGI entry point, exercised in-process (no network)."""

import httpx
import pytest

from api.index import app


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="https://joyory-mcp.vercel.app"
    ) as c:
        yield c
    await app.close()


@pytest.mark.asyncio
async def test_health_check_endpoint(client):
    resp = await client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["mcp_endpoint"] == "/mcp"


@pytest.mark.asyncio
async def test_root_html_endpoint(client):
    resp = await client.get("/", headers={"Accept": "text/html"})
    assert resp.status_code == 200
    assert "<title>Joyory MCP Server</title>" in resp.text


@pytest.mark.asyncio
async def test_root_head_request_for_monitoring(client):
    # UptimeRobot frequently uses HEAD requests
    resp = await client.head("/")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_mcp_initialize_and_tools_list(client):
    # Initialize
    init_resp = await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "test-client", "version": "1.0"},
            },
        },
    )
    assert init_resp.status_code == 200
    assert "result" in init_resp.text

    # List tools
    tools_resp = await client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {},
        },
    )
    assert tools_resp.status_code == 200
    assert "search_products" in tools_resp.text
    assert "get_catalog_overview" in tools_resp.text


@pytest.mark.asyncio
async def test_mcp_get_probe_and_options(client):
    # GET /mcp probe for Claude.ai
    resp = await client.get("/mcp")
    assert resp.status_code == 200
    data = resp.json()
    assert data["auth"] == "none"
    assert resp.headers.get("access-control-allow-origin") == "*"

    # OPTIONS /mcp for CORS preflight
    options_resp = await client.options("/mcp")
    assert options_resp.status_code == 204
    assert options_resp.headers.get("access-control-allow-origin") == "*"


@pytest.mark.asyncio
async def test_api_prefix_normalization(client):
    # Tests that /api/health and /api/mcp resolve through path normalization
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"

    probe = await client.get("/api/mcp")
    assert probe.status_code == 200
    assert probe.json()["auth"] == "none"


@pytest.mark.asyncio
async def test_debug_endpoint_removed(client):
    """The old /debug route echoed request headers (cookies, auth) publicly."""
    resp = await client.get("/health?debug=1", headers={"Authorization": "Bearer secret"})
    assert "secret" not in resp.text
    resp = await client.get("/debug", headers={"Authorization": "Bearer secret"})
    assert "secret" not in resp.text


def test_resolve_route_recovers_vercel_rewrite():
    from api.index import resolve_route

    scope = {"path": "/api/index.py", "method": "POST", "query_string": b"route=mcp&x=1"}
    assert resolve_route(scope) == ("/mcp", b"x=1")
    no_marker = {"path": "/api/index.py", "method": "POST", "query_string": b""}
    assert resolve_route(no_marker)[0] == "/mcp"
