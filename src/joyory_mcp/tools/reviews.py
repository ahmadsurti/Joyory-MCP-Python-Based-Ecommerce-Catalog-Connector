"""get_reviews: customer reviews for one product."""

from __future__ import annotations

import logging

from joyory_mcp.cache import cache
from joyory_mcp.client import JoyoryClient
from joyory_mcp.errors import JoyoryNotFoundError, friendly_message

log = logging.getLogger(__name__)

MAX_REVIEWS = 20


async def get_reviews(client: JoyoryClient, product_id: str, limit: int = 10) -> dict:
    product_id = str(product_id or "").strip()
    if not product_id:
        return {"status": "error", "error": "product_id is required."}
    limit = max(1, min(limit, MAX_REVIEWS))

    key = f"reviews:{product_id}:{limit}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        data = await client.get_reviews(product_id, limit)
    except JoyoryNotFoundError:
        data = {}
    except Exception as exc:
        log.error("get_reviews failed for %s: %s", product_id, exc, exc_info=True)
        return {"status": "error", "product_id": product_id, "error": friendly_message(exc)}

    reviews = [_review(r) for r in (data.get("reviews") or [])[:limit] if isinstance(r, dict)]
    if not reviews:
        out = {
            "status": "no_reviews",
            "product_id": product_id,
            "avg_rating": None,
            "total": 0,
            "reviews": [],
            "message": "No reviews yet. The product may be new; this is not a bad rating.",
        }
    else:
        avg = data.get("avgRating") or data.get("averageRating")
        out = {
            "status": "ok",
            "product_id": product_id,
            "avg_rating": float(avg) if avg else None,
            "total": data.get("total") or len(reviews),
            "reviews": reviews,
        }
    cache.set(key, out)
    return out


def _review(r: dict) -> dict:
    return {
        "rating": r.get("rating") or r.get("stars"),
        "title": r.get("title") or r.get("heading"),
        "body": r.get("body") or r.get("comment") or r.get("review") or r.get("text"),
        "author": r.get("userName") or r.get("user") or r.get("author") or "Anonymous",
        "date": r.get("createdAt") or r.get("date"),
        "verified": r.get("verifiedPurchase") or r.get("verified"),
    }
