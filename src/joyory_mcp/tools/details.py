"""get_product_details: full details for up to 5 products, fetched concurrently."""

from __future__ import annotations

import asyncio
import logging

from joyory_mcp.cache import cache
from joyory_mcp.client import JoyoryClient
from joyory_mcp.errors import JoyoryNotFoundError, friendly_message

log = logging.getLogger(__name__)

MAX_IDS = 5


async def get_product_details(client: JoyoryClient, product_ids: list[str] | str) -> dict:
    """Always returns {"products": [...], "count": n}, one entry per unique ID."""
    if isinstance(product_ids, str):
        product_ids = [product_ids]

    # Dedupe while keeping order.
    unique = list(dict.fromkeys(str(pid).strip() for pid in product_ids or [] if pid))
    unique = [pid for pid in unique if pid]
    if not unique:
        return {"error": "Provide 1-5 product IDs from search_products results."}

    ids = unique[:MAX_IDS]
    products = await asyncio.gather(*(_fetch_one(client, pid) for pid in ids))

    out: dict = {"products": list(products), "count": len(products)}
    if len(unique) > MAX_IDS:
        out["warning"] = f"Only the first {MAX_IDS} of {len(unique)} IDs were fetched."
    return out


async def _fetch_one(client: JoyoryClient, product_id: str) -> dict:
    key = f"detail:{product_id}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    try:
        detail = await client.get_product(product_id)
    except JoyoryNotFoundError:
        return {"id": product_id, "error": f"Product '{product_id}' not found."}
    except Exception as exc:
        log.error("get_product_details failed for %s: %s", product_id, exc, exc_info=True)
        return {"id": product_id, "error": friendly_message(exc)}

    out = detail.model_dump(exclude_none=True)
    cache.set(key, out)
    return out
