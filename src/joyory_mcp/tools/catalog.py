"""get_catalog_overview: the full category tree and brand list."""

from __future__ import annotations

import asyncio
import logging

from joyory_mcp.cache import cache
from joyory_mcp.client import JoyoryClient
from joyory_mcp.errors import friendly_message

log = logging.getLogger(__name__)

_CACHE_KEY = "catalog:overview"


async def get_catalog_overview(client: JoyoryClient) -> dict:
    cached = cache.get(_CACHE_KEY)
    if cached is not None:
        return cached

    tree, brands = await asyncio.gather(
        client.get_category_tree(), client.get_brands(), return_exceptions=True
    )
    errors = []
    if isinstance(tree, Exception):
        log.error("category tree fetch failed: %s", tree)
        errors.append(f"categories: {friendly_message(tree)}")
        tree = []
    if isinstance(brands, Exception):
        log.error("brands fetch failed: %s", brands)
        errors.append(f"brands: {friendly_message(brands)}")
        brands = []

    categories = flatten_categories(tree)
    brand_list = sorted(
        (
            {
                "name": b["name"],
                "slug": b.get("slug", ""),
                "product_count": b.get("count") or 0,
                "description": (b.get("description") or "")[:120] or None,
            }
            for b in brands
            if isinstance(b, dict) and b.get("name")
        ),
        key=lambda b: -b["product_count"],
    )

    if not categories and not brand_list:
        return {"status": "error", "error": "Could not fetch catalog data.", "details": errors}

    out: dict = {
        "status": "ok",
        "total_brands": len(brand_list),
        "categories": categories,
        "brands": brand_list,
        "note": (
            "Use category 'slug' values as the 'category' filter and brand 'slug' values "
            "as the 'brand' filter in search_products."
        ),
    }
    if errors:
        out["partial_errors"] = errors
    else:
        cache.set(_CACHE_KEY, out)  # never cache a half-empty catalog
    return out


def flatten_categories(nodes: list) -> list[dict]:
    """Depth-first flatten of the category tree. (The API gives no product counts.)"""
    out = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        children = node.get("subCategories") or node.get("children") or []
        out.append(
            {
                "name": node.get("name", ""),
                "slug": node.get("slug", ""),
                "subcategory_count": len(children),
            }
        )
        out.extend(flatten_categories(children))
    return out
