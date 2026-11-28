"""get_offers: active promotions (BOGOs, discounts, price-capped collections)."""

from __future__ import annotations

import logging
import re

from joyory_mcp.cache import cache
from joyory_mcp.client import JoyoryClient
from joyory_mcp.errors import friendly_message

log = logging.getLogger(__name__)

_CACHE_KEY = "offers"
_CODE = re.compile(r"\bcode\s+([A-Z0-9]{3,12})\b", re.IGNORECASE)  # "Use code GLOW"
_PERCENT = re.compile(r"(\d+)\s*%")


async def get_offers(client: JoyoryClient) -> dict:
    cached = cache.get(_CACHE_KEY)
    if cached is not None:
        return cached

    try:
        raw = await client.get_active_promotions()
    except Exception as exc:
        log.error("get_offers failed: %s", exc, exc_info=True)
        # Be explicit: a failed fetch must never look like "no offers".
        return {
            "status": "error",
            "offers": [],
            "count": 0,
            "error": f"{friendly_message(exc)} This is a fetch failure, not 'no offers'.",
        }

    offers = [o for o in (parse_offer(p) for p in raw if isinstance(p, dict)) if o]
    out: dict = {
        "status": "ok",
        "count": len(offers),
        "offers": offers,
        "tip": (
            "For brand-scoped offers, pass brand_slug as the 'brand' filter in search_products "
            "to find eligible products. BOGO deals can halve the effective cost."
        ),
    }
    if not offers:
        out["message"] = "No active promotions right now."
    cache.set(_CACHE_KEY, out)
    return out


def parse_offer(o: dict) -> dict | None:
    """Flatten one raw promotion. Returns None for offers that have already expired."""
    meta = o.get("promoMeta") or {}
    brand = (meta.get("brands") or [{}])[0]
    countdown_days = (o.get("countdown") or {}).get("days")
    if isinstance(countdown_days, (int, float)) and countdown_days < 0:
        return None  # expired, but Joyory hasn't cleaned it up yet

    description = o.get("description") or ""
    code_match = _CODE.search(description)
    discount_percent = o.get("discountPercent")

    offer = {
        "title": o.get("title"),
        "description": description,
        "type": o.get("type"),
        "label": o.get("discountLabel") or "",
        "discount_percent": discount_percent,
        "discount_amount": o.get("discountAmount"),
        "code": code_match.group(1).upper() if code_match else None,
        "scope": o.get("scope"),
        "brand_name": brand.get("name"),
        "brand_slug": brand.get("slug"),
        "max_price": (meta.get("promotionConfig") or {}).get("maxProductPrice"),
        "expires_at": meta.get("endDate"),
        "countdown_days": countdown_days,
        "tags": o.get("tags") or [],
    }

    # Joyory sometimes shows one percentage in the label and another in the description.
    desc_percent = _PERCENT.search(description)
    if (
        desc_percent
        and discount_percent is not None
        and int(desc_percent.group(1)) != int(discount_percent)
    ):
        offer["warning"] = (
            f"discount_percent={discount_percent} but the description says "
            f"{desc_percent.group(1)}%. Verify the actual discount at checkout."
        )
    return offer
