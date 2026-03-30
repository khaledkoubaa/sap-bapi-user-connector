"""Unit tests for the MySQL/memory cache layer."""

import time

import pytest

from src.cache.mysql_cache import MySQLCache


@pytest.fixture
def cache() -> MySQLCache:
    return MySQLCache(use_memory=True, default_ttl=5)


class TestCacheBasics:
    def test_set_and_get(self, cache: MySQLCache) -> None:
        cache.set("key1", {"name": "Alice", "age": 30})
        result = cache.get("key1")
        assert result == {"name": "Alice", "age": 30}

    def test_get_missing_key(self, cache: MySQLCache) -> None:
        result = cache.get("nonexistent")
        assert result is None

    def test_overwrite_key(self, cache: MySQLCache) -> None:
        cache.set("key1", "first")
        cache.set("key1", "second")
        assert cache.get("key1") == "second"

    def test_delete_key(self, cache: MySQLCache) -> None:
        cache.set("key1", "value")
        cache.delete("key1")
        assert cache.get("key1") is None

    def test_cache_size(self, cache: MySQLCache) -> None:
        cache.set("a", 1)
        cache.set("b", 2)
        cache.set("c", 3)
        assert cache.size() == 3


class TestCacheTTL:
    def test_expired_entry_returns_none(self) -> None:
        cache = MySQLCache(use_memory=True, default_ttl=1)
        cache.set("short", "value", ttl=1)
        time.sleep(1.1)
        assert cache.get("short") is None

    def test_custom_ttl(self) -> None:
        cache = MySQLCache(use_memory=True, default_ttl=1)
        cache.set("long", "value", ttl=10)
        time.sleep(1.1)
        assert cache.get("long") == "value"

    def test_cleanup_expired(self) -> None:
        cache = MySQLCache(use_memory=True, default_ttl=1)
        cache.set("exp1", "a", ttl=1)
        cache.set("exp2", "b", ttl=1)
        cache.set("keep", "c", ttl=60)
        time.sleep(1.1)
        removed = cache.cleanup_expired()
        assert removed == 2
        assert cache.get("keep") == "c"


class TestCacheEntityInvalidation:
    def test_invalidate_by_entity_type(self, cache: MySQLCache) -> None:
        cache.set("user:1", {"name": "A"}, entity_type="user")
        cache.set("user:2", {"name": "B"}, entity_type="user")
        cache.set("role:1", {"name": "Admin"}, entity_type="role")

        removed = cache.invalidate_entity("user")
        assert removed == 2
        assert cache.get("user:1") is None
        assert cache.get("user:2") is None
        assert cache.get("role:1") is not None

    def test_invalidate_nonexistent_type(self, cache: MySQLCache) -> None:
        cache.set("key1", "val")
        removed = cache.invalidate_entity("nothing")
        assert removed == 0


class TestCacheComplexValues:
    def test_nested_dict(self, cache: MySQLCache) -> None:
        data = {
            "user": "JDOE001",
            "roles": [
                {"name": "Z_FINANCE", "active": True},
                {"name": "Z_VIEW", "active": False},
            ],
            "metadata": {"source": "SAP", "version": 1},
        }
        cache.set("complex", data)
        result = cache.get("complex")
        assert result == data

    def test_list_value(self, cache: MySQLCache) -> None:
        cache.set("users", ["A", "B", "C"])
        assert cache.get("users") == ["A", "B", "C"]

    def test_string_value(self, cache: MySQLCache) -> None:
        cache.set("simple", "just a string")
        assert cache.get("simple") == "just a string"

    def test_numeric_value(self, cache: MySQLCache) -> None:
        cache.set("count", 42)
        assert cache.get("count") == 42

    def test_boolean_value(self, cache: MySQLCache) -> None:
        cache.set("flag", True)
        assert cache.get("flag") is True
