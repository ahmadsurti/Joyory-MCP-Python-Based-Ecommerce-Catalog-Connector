"""JoyoryClient against a mocked HTTP transport (no real network)."""

from __future__ import annotations

import httpx
import pytest

from joyory_mcp import client as client_module
from joyory_mcp.client import JoyoryClient
from joyory_mcp.errors import (
    JoyoryAPIChangedError,
    JoyoryNotFoundError,
    JoyoryUnavailableError,
)


@pytest.fixture(autouse=True)
def _no_retry_sleep(monkeypatch):
    async def instant(_seconds):
        return None

    monkeypatch.setattr(client_module.asyncio, "sleep", instant)


def make_client(handler) -> JoyoryClient:
    http = httpx.AsyncClient(base_url="https://api.test", transport=httpx.MockTransport(handler))
    return JoyoryClient(http)


def raw_product(i: int) -> dict:
    return {"_id": f"id{i}", "name": f"Product {i}", "price": 100 + i, "brand": {"name": "B"}}


async def test_search_follows_cursor_until_limit():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(dict(request.url.params))
        if "cursor" not in request.url.params:
            body = {
                "products": [raw_product(1), raw_product(2)],
                "pagination": {"nextCursor": "c2"},
            }
        else:
            body = {"products": [raw_product(3)], "pagination": {"hasMore": False}}
        return httpx.Response(200, json=body)

    result = await make_client(handler).search("serum", limit=10)
    assert [p.id for p in result.products] == ["id1", "id2", "id3"]
    assert result.more_available is False
    assert calls[0]["search"] == "serum"
    assert calls[1]["cursor"] == "c2"


async def test_search_stops_on_repeated_page():
    """A cursor that returns the same products again must not loop forever."""

    def handler(request):
        body = {"products": [raw_product(1)], "pagination": {"nextCursor": "same"}}
        return httpx.Response(200, json=body)

    result = await make_client(handler).search("x", limit=10)
    assert [p.id for p in result.products] == ["id1"]


async def test_search_sends_brand_as_slug():
    seen = {}

    def handler(request):
        seen.update(request.url.params)
        return httpx.Response(200, json={"products": []})

    await make_client(handler).search("", limit=5, brand="DOT & KEY", max_price=499.9)
    assert seen["brandIds"] == "dot-key"
    assert seen["maxPrice"] == "499"
    assert "search" not in seen


async def test_get_product_unwraps_envelope():
    def handler(request):
        assert request.url.path == "/api/user/products/abc123"
        return httpx.Response(200, json={"product": {**raw_product(1), "description": "d"}})

    detail = await make_client(handler).get_product("abc123")
    assert detail.name == "Product 1"


@pytest.mark.parametrize("bad_id", ["../brands", "a/b", "", "x" * 100])
async def test_get_product_rejects_unsafe_ids(bad_id):
    def handler(request):
        raise AssertionError("must not make a request")

    with pytest.raises(JoyoryNotFoundError):
        await make_client(handler).get_product(bad_id)


async def test_404_maps_to_not_found():
    with pytest.raises(JoyoryNotFoundError):
        await make_client(lambda r: httpx.Response(404)).get_product("missing")


async def test_4xx_maps_to_api_changed_without_retry():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(403)

    with pytest.raises(JoyoryAPIChangedError):
        await make_client(handler).get_brands()
    assert len(calls) == 1


async def test_5xx_is_retried_then_succeeds():
    responses = iter([httpx.Response(503), httpx.Response(200, json=[{"name": "B"}])])
    brands = await make_client(lambda r: next(responses)).get_brands()
    assert brands == [{"name": "B"}]


async def test_network_error_after_retries():
    def handler(request):
        raise httpx.ConnectError("down")

    with pytest.raises(JoyoryUnavailableError):
        await make_client(handler).get_category_tree()


async def test_promotions_accepts_list_or_envelope():
    assert await make_client(
        lambda r: httpx.Response(200, json=[{"t": 1}])
    ).get_active_promotions() == [{"t": 1}]
    wrapped = make_client(lambda r: httpx.Response(200, json={"data": [{"t": 2}]}))
    assert await wrapped.get_active_promotions() == [{"t": 2}]
