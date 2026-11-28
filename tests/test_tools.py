"""Behaviour of the six MCP tools, with a fake Joyory client."""

from __future__ import annotations

from joyory_mcp import tools
from joyory_mcp.errors import JoyoryNotFoundError, JoyoryTimeoutError, JoyoryUnavailableError
from tests.conftest import make_detail, make_product, page

# ── search_products ──────────────────────────────────────────────────────────


async def test_search_returns_ranked_results(fake_client):
    fake_client.search.return_value = page(
        make_product("1", "Matte Lip Balm"), make_product("2", "Matte Lipstick Red")
    )
    out = await tools.search_products(fake_client, "matte lipstick")
    assert out["count"] == 2
    assert out["results"][0]["id"] == "2"  # exact name match ranks first
    assert out["results"][0]["match"] == "exact"


async def test_search_result_is_compact(fake_client):
    fake_client.search.return_value = page(make_product(image_url="https://x/img.jpg"))
    product = (await tools.search_products(fake_client, "test"))["results"][0]
    for field in ("description", "ingredients", "how_to_use", "image_url"):
        assert field not in product


async def test_search_include_images(fake_client):
    fake_client.search.return_value = page(make_product(image_url="https://x/img.jpg"))
    out = await tools.search_products(fake_client, "test", include_images=True)
    assert out["results"][0]["image_url"] == "https://x/img.jpg"


async def test_search_filters_client_side(fake_client):
    """Joyory ignores some filters, so the tool must apply them itself."""
    fake_client.search.return_value = page(
        make_product("1", "Cheap", price=200, brand="DOT & KEY"),
        make_product("2", "Pricey", price=2000, brand="DOT & KEY"),
        make_product("3", "Other brand", price=150, brand="Lakme"),
    )
    out = await tools.search_products(fake_client, "", max_price=500, brand="Dot & Key")
    assert [r["id"] for r in out["results"]] == ["1"]


async def test_search_category_matches_parent_slug(fake_client):
    fake_client.search.return_value = page(
        make_product("1", category_slug="skin-sun-care-sunscreen"),
        make_product("2", category_slug="makeup-lips"),
    )
    out = await tools.search_products(fake_client, "", category="skin-sun-care")
    assert [r["id"] for r in out["results"]] == ["1"]


async def test_search_sort_by_price(fake_client):
    fake_client.search.return_value = page(
        make_product("a", price=500), make_product("b", price=None), make_product("c", price=100)
    )
    out = await tools.search_products(fake_client, "x", sort="price_asc")
    assert [r["id"] for r in out["results"]] == ["c", "a", "b"]  # unknown price last


async def test_search_paging_reuses_one_fetch(fake_client):
    fake_client.search.return_value = page(*[make_product(str(i)) for i in range(25)])
    first = await tools.search_products(fake_client, "x", limit=10)
    second = await tools.search_products(fake_client, "x", limit=10, offset=10)
    assert first["has_more"] is True
    assert {r["id"] for r in first["results"]}.isdisjoint(r["id"] for r in second["results"])
    assert fake_client.search.call_count == 1


async def test_search_has_more_when_upstream_has_more(fake_client):
    fake_client.search.return_value = page(make_product("1"), more=True)
    out = await tools.search_products(fake_client, "x", limit=10)
    assert out["has_more"] is True


async def test_search_limit_is_clamped(fake_client):
    await tools.search_products(fake_client, "x", limit=999)
    assert fake_client.search.call_args.kwargs["limit"] <= 100


async def test_search_no_results_gives_hint(fake_client):
    out = await tools.search_products(fake_client, "xyz")
    assert out["count"] == 0
    assert "get_catalog_overview" in out["hint"]


async def test_search_errors_are_friendly(fake_client):
    fake_client.search.side_effect = JoyoryUnavailableError("secret internal detail")
    out = await tools.search_products(fake_client, "x")
    assert "unavailable" in out["error"].lower()
    assert "secret" not in out["error"]


async def test_search_unexpected_error_does_not_leak(fake_client):
    fake_client.search.side_effect = RuntimeError("boom at /internal/path")
    out = await tools.search_products(fake_client, "x")
    assert out["results"] == []
    assert "boom" not in out["error"]


# ── get_product_details ──────────────────────────────────────────────────────


async def test_details_shape_is_consistent(fake_client):
    one = await tools.get_product_details(fake_client, "p1")
    assert one["count"] == 1
    assert one["products"][0]["id"] == "p1"
    assert "variant_information" not in one["products"][0]  # no duplicated variants


async def test_details_dedupes_and_caps(fake_client):
    fake_client.get_product.side_effect = lambda pid: make_detail(pid)
    out = await tools.get_product_details(fake_client, ["a", "a", "b", "c", "d", "e", "f"])
    assert [p["id"] for p in out["products"]] == ["a", "b", "c", "d", "e"]
    assert "warning" in out


async def test_details_not_found_and_errors(fake_client):
    fake_client.get_product.side_effect = [JoyoryNotFoundError("bad"), JoyoryTimeoutError()]
    out = await tools.get_product_details(fake_client, ["bad", "slow"])
    assert "not found" in out["products"][0]["error"]
    assert "timed out" in out["products"][1]["error"]


async def test_details_requires_ids(fake_client):
    assert "error" in await tools.get_product_details(fake_client, [])
    assert "error" in await tools.get_product_details(fake_client, ["  "])


async def test_details_are_cached(fake_client):
    await tools.get_product_details(fake_client, ["p1"])
    await tools.get_product_details(fake_client, ["p1"])
    assert fake_client.get_product.call_count == 1


# ── get_catalog_overview ─────────────────────────────────────────────────────


async def test_catalog_flattens_tree_and_sorts_brands(fake_client):
    fake_client.get_category_tree.return_value = [
        {"name": "Skin", "slug": "skin", "subCategories": [{"name": "Sun", "slug": "skin-sun"}]}
    ]
    fake_client.get_brands.return_value = [
        {"name": "Small", "slug": "small", "count": 2},
        {"name": "Big", "slug": "big", "count": 40},
    ]
    out = await tools.get_catalog_overview(fake_client)
    assert [c["slug"] for c in out["categories"]] == ["skin", "skin-sun"]
    assert out["categories"][0]["subcategory_count"] == 1
    assert [b["slug"] for b in out["brands"]] == ["big", "small"]


async def test_catalog_partial_failure_is_reported_and_not_cached(fake_client):
    fake_client.get_category_tree.side_effect = JoyoryUnavailableError()
    fake_client.get_brands.return_value = [{"name": "Big", "slug": "big", "count": 1}]
    out = await tools.get_catalog_overview(fake_client)
    assert out["status"] == "ok" and out["partial_errors"]
    await tools.get_catalog_overview(fake_client)
    assert fake_client.get_brands.call_count == 2


async def test_catalog_total_failure(fake_client):
    fake_client.get_category_tree.side_effect = JoyoryUnavailableError()
    fake_client.get_brands.side_effect = JoyoryUnavailableError()
    assert (await tools.get_catalog_overview(fake_client))["status"] == "error"


# ── get_reviews ──────────────────────────────────────────────────────────────


async def test_reviews_ok(fake_client):
    fake_client.get_reviews.return_value = {
        "total": 1,
        "avgRating": 4.5,
        "reviews": [{"rating": 5, "comment": "Love it", "userName": "A", "verifiedPurchase": True}],
    }
    out = await tools.get_reviews(fake_client, "p1")
    assert out["status"] == "ok"
    assert out["avg_rating"] == 4.5
    assert out["reviews"][0]["body"] == "Love it"


async def test_reviews_none_or_404(fake_client):
    assert (await tools.get_reviews(fake_client, "p1"))["status"] == "no_reviews"
    fake_client.get_reviews.side_effect = JoyoryNotFoundError("p2")
    assert (await tools.get_reviews(fake_client, "p2"))["status"] == "no_reviews"


async def test_reviews_limit_clamped(fake_client):
    await tools.get_reviews(fake_client, "p1", limit=500)
    assert fake_client.get_reviews.call_args.args == ("p1", 20)


# ── get_offers ───────────────────────────────────────────────────────────────


async def test_offers_parse_code_and_skip_expired(fake_client):
    fake_client.get_active_promotions.return_value = [
        {
            "title": "BOGO",
            "description": "Buy 1 get 1. Use code glow",
            "type": "bogo",
            "promoMeta": {"brands": [{"name": "Aqualogica", "slug": "aqualogica"}]},
            "countdown": {"days": 3},
        },
        {"title": "Old", "countdown": {"days": -1}},
    ]
    out = await tools.get_offers(fake_client)
    assert out["count"] == 1
    assert out["offers"][0]["code"] == "GLOW"
    assert out["offers"][0]["brand_slug"] == "aqualogica"


async def test_offers_flags_contradicting_percentages(fake_client):
    fake_client.get_active_promotions.return_value = [
        {"title": "Sale", "description": "Flat 15% off", "discountPercent": 5}
    ]
    assert "warning" in (await tools.get_offers(fake_client))["offers"][0]


async def test_offers_failure_is_explicit(fake_client):
    fake_client.get_active_promotions.side_effect = JoyoryUnavailableError()
    out = await tools.get_offers(fake_client)
    assert out["status"] == "error"
    assert "not 'no offers'" in out["error"]


# ── get_similar_products ─────────────────────────────────────────────────────


async def test_similar_cheaper_and_excludes_source(fake_client):
    fake_client.get_product.return_value = make_detail(
        "src", "Vitamin C Face Serum", price=500, category_slug="skin-serum"
    )
    fake_client.search.return_value = page(
        make_product("src", "Vitamin C Face Serum", price=500),
        make_product("a", "Vitamin C Serum", price=300),
        make_product("b", "Vitamin C Serum Max", price=900),
    )
    out = await tools.get_similar_products(fake_client, "src", cheaper=True)
    assert [r["id"] for r in out["results"]] == ["a"]
    assert fake_client.search.call_args.kwargs["category"] == "skin-serum"


async def test_similar_not_found(fake_client):
    fake_client.get_product.side_effect = JoyoryNotFoundError("nope")
    assert "not found" in (await tools.get_similar_products(fake_client, "nope"))["error"]
