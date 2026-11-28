"""get_similar_products: alternatives in the same category, optionally cheaper."""

from __future__ import annotations

import logging

from joyory_mcp.cache import cache
from joyory_mcp.client import JoyoryClient
from joyory_mcp.errors import JoyoryNotFoundError, friendly_message
from joyory_mcp.normalize import score_relevance

log = logging.getLogger(__name__)

MAX_SIMILAR = 10
_FILLER_WORDS = frozenset({"for", "and", "with", "the", "a", "an", "of", "or", "&", "-"})


async def get_similar_products(
    client: JoyoryClient,
    product_id: str,
    cheaper: bool = False,
    in_stock_only: bool = False,
    limit: int = 5,
) -> dict:
    product_id = str(product_id or "").strip()
    if not product_id:
        return {"error": "product_id is required."}
    limit = max(1, min(limit, MAX_SIMILAR))

    key = f"similar:{product_id}:{cheaper}:{in_stock_only}:{limit}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        source = await client.get_product(product_id)
    except JoyoryNotFoundError:
        return {"error": f"Product '{product_id}' not found.", "product_id": product_id}
    except Exception as exc:
        log.error("get_similar_products failed for %s: %s", product_id, exc, exc_info=True)
        return {"error": friendly_message(exc), "product_id": product_id}

    # Search on the first few meaningful words of the name, within the same category.
    words = [w for w in source.name.split() if w.lower() not in _FILLER_WORDS]
    query = " ".join(words[:3]) or source.name
    try:
        page = await client.search(query, limit=20, category=source.category_slug)
        candidates = page.products
    except Exception as exc:
        log.warning("similar-products search failed for %s: %s", product_id, exc)
        candidates = []

    results = [p for p in candidates if p.id != product_id]
    if cheaper and source.price is not None:
        results = [p for p in results if p.price is not None and p.price < source.price]
    if in_stock_only:
        results = [p for p in results if p.in_stock is True]
    results.sort(key=lambda p: score_relevance(p, source.name)[0], reverse=True)
    results = results[:limit]

    out: dict = {
        "source_product_id": product_id,
        "source_name": source.name,
        "source_price": source.price,
        "results": [p.model_dump(exclude_none=True) for p in results],
        "count": len(results),
    }
    if cheaper and source.price is None:
        out["warning"] = "The source product has no price, so 'cheaper' could not be applied."
    if not results:
        out["message"] = "No similar products found. Try search_products with the same category."
    cache.set(key, out)
    return out
