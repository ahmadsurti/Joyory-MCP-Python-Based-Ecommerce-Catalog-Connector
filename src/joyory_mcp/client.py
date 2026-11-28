"""HTTP client for Joyory's backend JSON API.

This is the only module that talks to Joyory. It owns the endpoints, retries,
error mapping, and the shared connection pool. Tools call it and never touch httpx.

Endpoints were reverse-engineered from the storefront's own network traffic
(see scripts/discover_joyory.py and artifacts/discovery/joyory_source.json).
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

from joyory_mcp import config
from joyory_mcp.errors import (
    JoyoryAPIChangedError,
    JoyoryNotFoundError,
    JoyoryTimeoutError,
    JoyoryUnavailableError,
)
from joyory_mcp.models import ProductDetail, ProductSummary
from joyory_mcp.normalize import (
    extract_products_from_response,
    normalize_product,
    normalize_product_detail,
    to_slug,
)

log = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": config.STOREFRONT_URL + "/",
    "Origin": config.STOREFRONT_URL,
}

# IDs are interpolated into URL paths, so only allow safe characters (blocks "../" tricks).
_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")

_RETRIES = 2
_MAX_SEARCH_PAGES = 5


@dataclass
class SearchPage:
    products: list[ProductSummary]
    more_available: bool
    """True when Joyory has more matches than were fetched."""


class JoyoryClient:
    def __init__(self, http: httpx.AsyncClient | None = None) -> None:
        self._http = http or httpx.AsyncClient(
            base_url=config.API_BASE_URL,
            headers=_HEADERS,
            timeout=httpx.Timeout(config.TIMEOUT_SECONDS, connect=10.0),
            follow_redirects=True,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    # ── Low-level ────────────────────────────────────────────────────────────

    async def _get_json(self, path: str, params: dict | None = None, *, resource: str = "") -> Any:
        """GET a JSON endpoint. Retries timeouts, network errors and 5xx with backoff."""
        delay = 0.5
        for attempt in range(_RETRIES + 1):
            try:
                resp = await self._http.get(path, params=params)
            except httpx.TimeoutException as exc:
                error: Exception = JoyoryTimeoutError(str(exc))
            except httpx.TransportError as exc:
                error = JoyoryUnavailableError(str(exc))
            else:
                if resp.status_code == 404:
                    raise JoyoryNotFoundError(resource or path)
                if resp.status_code >= 500:
                    error = JoyoryUnavailableError(f"HTTP {resp.status_code} from {path}")
                elif resp.status_code >= 400:
                    raise JoyoryAPIChangedError(f"HTTP {resp.status_code} from {path}")
                else:
                    try:
                        return resp.json()
                    except ValueError as exc:
                        raise JoyoryAPIChangedError(f"Non-JSON response from {path}") from exc

            if attempt == _RETRIES:
                raise error
            log.warning("Joyory request failed (%s), retrying in %.1fs", error, delay)
            await asyncio.sleep(delay)
            delay *= 2
        raise AssertionError("unreachable")

    # ── Products ─────────────────────────────────────────────────────────────

    async def search(
        self,
        query: str,
        *,
        limit: int,
        min_price: float | None = None,
        max_price: float | None = None,
        brand: str | None = None,
        category: str | None = None,
    ) -> SearchPage:
        """Fetch up to `limit` products, following Joyory's cursor across pages.

        Joyory ignores some of these filters server-side, so callers must still
        filter the results (see tools/search.py).
        """
        limit = min(limit, config.MAX_RESULTS)
        params: dict[str, Any] = {"limit": limit}
        if query.strip():
            params["search"] = query.strip()
        if min_price is not None:
            params["minPrice"] = int(min_price)
        if max_price is not None:
            params["maxPrice"] = int(max_price)
        if brand:
            params["brandIds"] = to_slug(brand)
        if category:
            params["categoryIds"] = category

        found: dict[str, ProductSummary] = {}
        cursor = None
        for _ in range(_MAX_SEARCH_PAGES):
            if cursor:
                params["cursor"] = cursor
            data = await self._get_json("/api/user/products/all", params)
            new = 0
            for raw in extract_products_from_response(data):
                product = normalize_product(raw)
                if product.id not in found:
                    found[product.id] = product
                    new += 1
            cursor = _next_cursor(data)
            # Stop when Joyory has no more pages, we have enough, or a page added nothing new.
            if not cursor or new == 0 or len(found) >= limit:
                break

        return SearchPage(products=list(found.values())[:limit], more_available=bool(cursor))

    async def get_product(self, product_id: str) -> ProductDetail:
        if not _SAFE_ID.fullmatch(product_id):
            raise JoyoryNotFoundError(product_id)
        data = await self._get_json(f"/api/user/products/{product_id}", resource=product_id)
        if isinstance(data, dict):
            for key in ("product", "data", "result", "item"):
                inner = data.get(key)
                if isinstance(inner, dict) and len(inner) > 3:
                    data = inner
                    break
        if not isinstance(data, dict):
            raise JoyoryNotFoundError(product_id)
        return normalize_product_detail(data)

    # ── Catalog, reviews, offers (raw JSON; tools shape it) ──────────────────

    async def get_category_tree(self) -> list:
        return _as_list(await self._get_json("/api/user/categories/tree"))

    async def get_brands(self) -> list:
        return _as_list(await self._get_json("/api/user/brands"))

    async def get_reviews(self, product_id: str, limit: int) -> dict:
        if not _SAFE_ID.fullmatch(product_id):
            raise JoyoryNotFoundError(product_id)
        data = await self._get_json(
            f"/api/reviews/product/{product_id}",
            {"limit": limit, "page": 1},
            resource=product_id,
        )
        return data if isinstance(data, dict) else {}

    async def get_active_promotions(self) -> list:
        data = await self._get_json("/api/user/promotions/active", {"section": "offers"})
        if isinstance(data, dict):
            data = data.get("data") or data.get("promotions") or []
        return _as_list(data)


def _next_cursor(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None
    pagination = data.get("pagination")
    if not isinstance(pagination, dict) or pagination.get("hasMore") is False:
        return None
    cursor = pagination.get("nextCursor")
    return str(cursor) if cursor else None


def _as_list(data: Any) -> list:
    return data if isinstance(data, list) else []


# ── Shared instance ──────────────────────────────────────────────────────────
# httpx clients are bound to the event loop they were first used on. Serverless
# runtimes can swap loops between invocations, so we keep one client per loop.

_client: JoyoryClient | None = None
_client_loop: asyncio.AbstractEventLoop | None = None


def get_client() -> JoyoryClient:
    global _client, _client_loop
    loop = asyncio.get_running_loop()
    if _client is None or _client_loop is not loop:
        _client, _client_loop = JoyoryClient(), loop
    return _client
