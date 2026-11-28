"""Tests for the TTL cache."""

import time

from joyory_mcp.cache import TTLCache


def test_basic_set_get():
    cache = TTLCache(ttl_seconds=60)
    cache.set("key1", {"data": "value"})
    result = cache.get("key1")
    assert result == {"data": "value"}


def test_cache_miss():
    cache = TTLCache(ttl_seconds=60)
    assert cache.get("nonexistent") is None


def test_cache_expiration():
    cache = TTLCache(ttl_seconds=1)
    cache.set("key", "value")
    assert cache.get("key") == "value"
    time.sleep(1.1)
    assert cache.get("key") is None


def test_cache_overwrite():
    cache = TTLCache(ttl_seconds=60)
    cache.set("key", "first")
    cache.set("key", "second")
    assert cache.get("key") == "second"


def test_cache_clear():
    cache = TTLCache(ttl_seconds=60)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.clear()
    assert cache.get("a") is None
    assert cache.get("b") is None


def test_cache_stores_none_value_correctly():
    """None should be cacheable."""
    cache = TTLCache(ttl_seconds=60)
    # We store a dict with None values
    cache.set("key", {"price": None, "name": "Product"})
    result = cache.get("key")
    assert result is not None
    assert result["name"] == "Product"


def test_cache_evicts_least_recently_used():
    cache = TTLCache(ttl_seconds=60, max_entries=2)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.get("a")  # "a" is now most recently used
    cache.set("c", 3)
    assert cache.get("b") is None
    assert cache.get("a") == 1
    assert cache.get("c") == 3
