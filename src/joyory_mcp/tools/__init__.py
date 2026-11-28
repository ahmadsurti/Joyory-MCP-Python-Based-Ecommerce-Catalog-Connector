"""Tool implementations. Each takes a JoyoryClient first and returns a JSON-ready dict."""

from joyory_mcp.tools.catalog import get_catalog_overview
from joyory_mcp.tools.details import get_product_details
from joyory_mcp.tools.offers import get_offers
from joyory_mcp.tools.reviews import get_reviews
from joyory_mcp.tools.search import search_products
from joyory_mcp.tools.similar import get_similar_products

__all__ = [
    "get_catalog_overview",
    "get_offers",
    "get_product_details",
    "get_reviews",
    "get_similar_products",
    "search_products",
]
