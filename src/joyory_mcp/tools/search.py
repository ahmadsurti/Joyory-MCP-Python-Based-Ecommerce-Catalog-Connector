"""search_products: keyword search with filters, relevance ranking and paging."""

from __future__ import annotations

import logging
from typing import Literal

from joyory_mcp import config
from joyory_mcp.cache import cache
from joyory_mcp.client import JoyoryClient
from joyory_mcp.errors import friendly_message
from joyory_mcp.models import ProductSummary, SearchResponse
from joyory_mcp.normalize import score_relevance, to_slug

log = logging.getLogger(__name__)

SortOption = Literal["relevance", "price_asc", "price_desc", "rating"]

# Fetch at least this many products so filtering and ranking have material to work with.
_MIN_FETCH = 30


async def search_products(
    client: JoyoryClient,
    query: str,
    limit: int = 10,
    offset: int = 0,
    min_price: float | None = None,
    max_price: float | None = None,
    brand: str | None = None,
    category: str | None = None,
    in_stock_only: bool = False,
    sort: SortOption = "relevance",
    include_images: bool = False,
) -> dict:
    limit = max(1, min(limit, config.MAX_RESULTS))
    offset = max(0, offset)
    brand = to_slug(brand) if brand else None
    category = category.strip().lower() if category else None

    try:
        ranked, more_upstream = await _ranked_results(
            client,
            query,
            offset + limit,
            min_price,
            max_price,
            brand,
            category,
            in_stock_only,
            sort,
        )
    except Exception as exc:
        log.error("search_products failed: %s", exc, exc_info=True)
        return {**_empty(query), "error": friendly_message(exc)}

    page = ranked[offset : offset + limit]
    has_more = offset + limit < len(ranked) or more_upstream
    response = SearchResponse(
        query=query,
        total_matches=len(ranked),
        has_more=has_more,
        count=len(page),
        offset=offset,
        results=page,
        hint=_hint(query, ranked, page, offset, limit, has_more, brand, category, sort),
    )
    out = response.model_dump(exclude_none=True)
    if not include_images:
        for item in out["results"]:
            item.pop("image_url", None)
    return out


async def _ranked_results(
    client: JoyoryClient,
    query: str,
    needed: int,
    min_price: float | None,
    max_price: float | None,
    brand: str | None,
    category: str | None,
    in_stock_only: bool,
    sort: SortOption,
) -> tuple[list[ProductSummary], bool]:
    """Fetch, filter and rank. Cached per query+filters, so paging reuses one fetch."""
    key = f"search:{query.lower().strip()}:{min_price}:{max_price}:{brand}:{category}:{in_stock_only}:{sort}"
    cached = cache.get(key)
    if cached is not None:
        ranked, more_upstream, fetched = cached
        if fetched >= needed or not more_upstream:
            return ranked, more_upstream

    fetch = min(config.MAX_RESULTS, max(needed + 10, _MIN_FETCH))
    result = await client.search(
        query, limit=fetch, min_price=min_price, max_price=max_price, brand=brand, category=category
    )
    products = [
        p
        for p in result.products
        if _matches(p, min_price, max_price, brand, category, in_stock_only)
    ]
    ranked = _rank(products, query, sort)
    cache.set(key, (ranked, result.more_available, fetch))
    return ranked, result.more_available


def _matches(
    p: ProductSummary,
    min_price: float | None,
    max_price: float | None,
    brand: str | None,
    category: str | None,
    in_stock_only: bool,
) -> bool:
    """Client-side filters. Joyory's API ignores several of these parameters."""
    if min_price is not None and p.price is not None and p.price < min_price:
        return False
    if max_price is not None and p.price is not None and p.price > max_price:
        return False
    if brand and not (p.brand and to_slug(p.brand) == brand):
        return False
    if in_stock_only and p.in_stock is not True:
        return False
    if category:
        # Category slugs are hierarchical ("skin" > "skin-sun-care" > "skin-sun-care-sunscreen"),
        # and tags hold every slug the product belongs to.
        in_category = (
            category in p.tags
            or (p.category_slug or "").startswith(category)
            or category in (p.category or "").lower()
        )
        if not in_category:
            return False
    return True


def _rank(products: list[ProductSummary], query: str, sort: SortOption) -> list[ProductSummary]:
    scores = {}
    for p in products:
        score, label = score_relevance(p, query)
        p.match = label
        scores[p.id] = score

    if sort == "price_asc":
        return sorted(products, key=lambda p: (p.price is None, p.price or 0))
    if sort == "price_desc":
        return sorted(products, key=lambda p: (p.price is None, -(p.price or 0)))
    if sort == "rating":
        return sorted(products, key=lambda p: (p.rating is None, -(p.rating or 0)))
    return sorted(products, key=lambda p: scores[p.id], reverse=True)


def _hint(
    query: str,
    ranked: list[ProductSummary],
    page: list[ProductSummary],
    offset: int,
    limit: int,
    has_more: bool,
    brand: str | None,
    category: str | None,
    sort: SortOption,
) -> str | None:
    """Plain-language guidance for the AI client about what to do next."""
    hints = []
    if not page:
        filters = "".join(
            [f" (brand: {brand})" if brand else "", f" (category: {category})" if category else ""]
        )
        hints.append(
            f"No matches for '{query}'{filters}. "
            "Call get_catalog_overview to see valid category and brand slugs."
        )
    elif has_more:
        hints.append(
            f"Showing {offset + 1}-{offset + len(page)}. Pass offset={offset + limit} to see more."
        )

    if sort == "rating" and ranked and all(p.rating is None for p in ranked):
        hints.append(
            "sort='rating' is uninformative here: none of these products have reviews yet."
        )

    weak = sum(1 for p in page if p.match == "weak")
    if query.strip() and len(page) > 2 and weak > len(page) // 2:
        hints.append(
            f"{weak}/{len(page)} results are weak matches. "
            "Try a shorter or more specific query, or add a category filter."
        )
    return " | ".join(hints) or None


def _empty(query: str) -> dict:
    return {"query": query, "results": [], "total_matches": 0, "has_more": False, "count": 0}
