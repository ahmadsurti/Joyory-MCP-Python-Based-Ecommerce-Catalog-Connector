"""MCP server: registers the six tools plus /health and a landing page.

Run locally with `python server.py` (Streamable HTTP on http://127.0.0.1:8000/mcp).
On Vercel, api/index.py imports `mcp` from here and serves it statelessly.
"""

from __future__ import annotations

import logging

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from joyory_mcp import config, tools
from joyory_mcp.client import get_client
from joyory_mcp.tools.search import SortOption

log = logging.getLogger(__name__)

VERSION = "2.1"

# Behavioural guidance sent to the AI client when it connects.
INSTRUCTIONS = """
You are connected to the Joyory Product MCP server.
Joyory (https://joyory.com) sells skincare, makeup, haircare, and wellness products. Prices in INR.

RULES (read before calling any tool):
1. On session start, call get_catalog_overview AND get_offers in parallel, in the same turn.
2. search_products is KEYWORD search, not semantic. Use words likely to appear in product names.
3. rating=null means no reviews yet, not a bad product.
4. match="partial"|"weak" means a lower-confidence result.
5. Call get_reviews before recommending a product.
6. Call get_offers before finalising a purchase: active BOGOs can halve the cost.
7. There is NO shareable cart URL (Joyory's cart is client-side and needs login).
   Give the user product page URLs from search results instead.
8. Never say "Joyory doesn't have X" without checking get_catalog_overview first.

WHEN TO USE include_images=true in search_products:
- Browsing or discovering ("show me lipsticks"), gift shopping, visual comparison,
  shade picking, or first-time exploration of a category.
Keep include_images=false for ingredient, price-only, stock, or known-product questions.
When in doubt on a shopping-intent query, use include_images=true.

DO NOT fabricate data, call get_product_details on every result, or assume stock status.
"""

mcp = MCPServer(
    name="joyory-product-mcp",
    title="Joyory Product MCP",
    description="Read-only MCP server for the Joyory beauty & wellness catalog.",
    instructions=INSTRUCTIONS,
)

# DNS-rebinding protection is off because this is a public, read-only server
# reached through arbitrary hostnames (localhost, *.vercel.app, custom domains).
TRANSPORT_SECURITY = TransportSecuritySettings(
    enable_dns_rebinding_protection=False, allowed_hosts=[]
)


# ── Tools ────────────────────────────────────────────────────────────────────


@mcp.tool(
    description=(
        "Search Joyory's live product catalog. KEYWORD search, not semantic. "
        "Returns relevance-ranked results with category, size, price_per_100ml, tags and match quality. "
        "Filters: brand and category (slugs from get_catalog_overview), min_price/max_price (INR), "
        "in_stock_only, sort (relevance|price_asc|price_desc|rating). Page with offset. "
        "include_images=true when the user is browsing or comparing visually; false for data queries. "
        "Example: search_products(query='vitamin c serum', category='skin-serums-and-essences-serum', "
        "max_price=500, include_images=true)"
    )
)
async def search_products(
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
    """
    Args:
        query:          What to search for (e.g. 'matte lipstick', 'vitamin C serum')
        limit:          Results per page (1-100, default 10)
        offset:         Skip N results for paging (default 0)
        min_price:      Minimum price in INR
        max_price:      Maximum price in INR
        brand:          Brand slug from get_catalog_overview
        category:       Category slug from get_catalog_overview
        in_stock_only:  Exclude out-of-stock products
        sort:           relevance | price_asc | price_desc | rating
        include_images: Include image_url in results (default false)
    """
    return await tools.search_products(
        get_client(), query, limit=limit, offset=offset, min_price=min_price,
        max_price=max_price, brand=brand, category=category, in_stock_only=in_stock_only,
        sort=sort, include_images=include_images,
    )  # fmt: skip


@mcp.tool(
    description=(
        "Get full details for 1-5 Joyory products in one call: ingredients, how_to_use, "
        "attributes (skin_types, SPF, fragrance_free, key_ingredients, inci_complete) and "
        "variants with shade/size/hex/stock/price. Always returns {products: [...], count}. "
        "Use to compare products or inspect ingredients; do NOT call on every search result."
    )
)
async def get_product_details(product_ids: list[str]) -> dict:
    """Args: product_ids: 1-5 product IDs from search_products results."""
    return await tools.get_product_details(get_client(), product_ids)


@mcp.tool(
    description=(
        "Get the full Joyory catalog: every category (with slugs) and every brand with product counts. "
        "CALL THIS FIRST to get valid category and brand slugs for search_products. Cached 10 minutes."
    )
)
async def get_catalog_overview() -> dict:
    return await tools.get_catalog_overview(get_client())


@mcp.tool(
    description=(
        "Fetch customer reviews for a Joyory product: the strongest quality signal, so call this "
        "before recommending. No reviews means a new product, not a bad one."
    )
)
async def get_reviews(product_id: str, limit: int = 10) -> dict:
    """
    Args:
        product_id: Product id from search_products
        limit:      Reviews to return (1-20, default 10)
    """
    return await tools.get_reviews(get_client(), product_id, limit=limit)


@mcp.tool(
    description=(
        "Find products similar to a given product (same category, ranked by relevance). "
        "cheaper=true keeps only products priced below the source; "
        "in_stock_only=true drops out-of-stock alternatives."
    )
)
async def get_similar_products(
    product_id: str, cheaper: bool = False, in_stock_only: bool = False, limit: int = 5
) -> dict:
    """
    Args:
        product_id:    ID of the product to find alternatives for
        cheaper:       Only return products cheaper than the source
        in_stock_only: Only return in-stock products
        limit:         Max results (1-10, default 5)
    """
    return await tools.get_similar_products(
        get_client(), product_id, cheaper=cheaper, in_stock_only=in_stock_only, limit=limit
    )


@mcp.tool(
    description=(
        "Get active Joyory promotions: BOGO deals, % discounts and price-capped collections, with "
        "coupon codes, brand_slug (usable as the 'brand' filter in search_products) and expiry. "
        "Call before any purchase recommendation. Cached 10 minutes."
    )
)
async def get_offers() -> dict:
    return await tools.get_offers(get_client())


# ── HTTP routes (monitoring + a friendly page for humans) ───────────────────

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS, HEAD",
    "Access-Control-Allow-Headers": "*",
}

HEALTH = {
    "status": "healthy",
    "service": "Joyory Product Catalog MCP",
    "version": VERSION,
    "mcp_endpoint": "/mcp",
    "transport": "Streamable HTTP",
}

LANDING_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Joyory MCP Server</title>
  <style>
    :root { color-scheme: dark; }
    body { font-family: system-ui, sans-serif; max-width: 640px; margin: 40px auto; padding: 24px;
           background: #090d16; color: #f1f5f9; line-height: 1.6; }
    .card { background: #131b2e; border: 1px solid #1e293b; border-radius: 16px; padding: 28px; }
    .badge { display: inline-block; padding: 6px 14px; border-radius: 999px; font-size: 13px;
             font-weight: 600; color: #10b981; background: rgba(16,185,129,.15); margin-bottom: 20px; }
    h1 { margin: 0 0 12px; color: #f43f5e; font-size: 26px; }
    p { margin: 0 0 16px; color: #94a3b8; }
    code { background: #1e293b; padding: 2px 8px; border-radius: 6px; color: #f43f5e; }
    a { color: #38bdf8; }
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">● Operational</div>
    <h1>Joyory Product MCP</h1>
    <p>Read-only MCP server for the live <a href="https://joyory.com">Joyory</a>
       beauty &amp; wellness catalog.</p>
    <p>MCP endpoint: <code>/mcp</code> &nbsp; Health: <code>/health</code></p>
  </div>
</body>
</html>"""


@mcp.custom_route("/health", methods=["GET", "HEAD", "OPTIONS"])
async def health(request: Request) -> Response:
    if request.method == "OPTIONS":
        return Response(status_code=204, headers=CORS_HEADERS)
    return JSONResponse(HEALTH, headers=CORS_HEADERS)


@mcp.custom_route("/", methods=["GET", "HEAD"])
async def root(request: Request) -> HTMLResponse | JSONResponse:
    if "text/html" in request.headers.get("accept", ""):
        return HTMLResponse(LANDING_PAGE)
    return JSONResponse(HEALTH, headers=CORS_HEADERS)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )
    log.info("Joyory MCP on http://%s:%s/mcp", config.MCP_HOST, config.MCP_PORT)
    mcp.run(
        transport="streamable-http",
        host=config.MCP_HOST,
        port=config.MCP_PORT,
        streamable_http_path="/mcp",
        transport_security=TRANSPORT_SECURITY,
    )


if __name__ == "__main__":
    main()
