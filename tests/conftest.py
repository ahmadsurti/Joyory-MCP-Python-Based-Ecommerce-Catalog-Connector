"""Shared test fixtures. No test here touches the real network."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from joyory_mcp.cache import cache
from joyory_mcp.client import JoyoryClient, SearchPage
from joyory_mcp.models import ProductDetail, ProductSummary


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def make_product(id="p1", name="Test Product", price=299.0, brand="Brand", **kw) -> ProductSummary:
    return ProductSummary(id=id, name=name, price=price, brand=brand, in_stock=True, **kw)


def make_detail(id="p1", name="Test Product", price=299.0, **kw) -> ProductDetail:
    return ProductDetail(
        id=id, name=name, price=price, brand="Brand", description="A test product.",
        ingredients=["Water", "Aloe"], in_stock=True, **kw,
    )  # fmt: skip


@pytest.fixture
def fake_client():
    """A JoyoryClient stand-in whose methods are AsyncMocks. Configure per test."""
    client = MagicMock(spec=JoyoryClient)
    client.search = AsyncMock(return_value=SearchPage(products=[], more_available=False))
    client.get_product = AsyncMock(return_value=make_detail())
    client.get_category_tree = AsyncMock(return_value=[])
    client.get_brands = AsyncMock(return_value=[])
    client.get_reviews = AsyncMock(return_value={})
    client.get_active_promotions = AsyncMock(return_value=[])
    return client


def page(*products: ProductSummary, more: bool = False) -> SearchPage:
    return SearchPage(products=list(products), more_available=more)
