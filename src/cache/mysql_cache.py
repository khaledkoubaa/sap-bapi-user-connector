"""MySQL-backed caching layer for SAP user/role data.

Reduces round-trips to SAP by caching frequently accessed data
with configurable TTL.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

from src.utils.logger import ConnectorLogger

logger = ConnectorLogger.get_logger("cache")


# SQL for cache table creation
_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS connector_cache (
    cache_key   VARCHAR(255) PRIMARY KEY,
    cache_value MEDIUMTEXT NOT NULL,
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at  DATETIME NOT NULL,
    entity_type VARCHAR(50) DEFAULT NULL,
    INDEX idx_expires (expires_at),
    INDEX idx_entity  (entity_type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
"""

_UPSERT_SQL = """
INSERT INTO connector_cache (cache_key, cache_value, created_at, expires_at, entity_type)
VALUES (%s, %s, %s, %s, %s)
ON DUPLICATE KEY UPDATE
    cache_value = VALUES(cache_value),
    created_at  = VALUES(created_at),
    expires_at  = VALUES(expires_at)
"""

_SELECT_SQL = """
SELECT cache_value, expires_at FROM connector_cache
WHERE cache_key = %s AND expires_at > NOW()
"""

_DELETE_KEY_SQL = "DELETE FROM connector_cache WHERE cache_key = %s"
_DELETE_ENTITY_SQL = "DELETE FROM connector_cache WHERE entity_type = %s"
_DELETE_EXPIRED_SQL = "DELETE FROM connector_cache WHERE expires_at <= NOW()"
_COUNT_SQL = "SELECT COUNT(*) as cnt FROM connector_cache WHERE expires_at > NOW()"


class MySQLCache:
    """Cache layer using MySQL for persistence.

    Stores serialized JSON values with TTL-based expiration.
    Supports both real MySQL connections and an in-memory fallback.
    """

    def __init__(
        self,
        mysql_params: dict[str, Any] | None = None,
        default_ttl: int = 300,
        use_memory: bool = False,
    ) -> None:
        """
        Args:
            mysql_params: MySQL connection parameters (host, port, user, password, database)
            default_ttl: Default time-to-live in seconds
            use_memory: Use in-memory dict instead of MySQL (for testing)
        """
        self._default_ttl = default_ttl
        self._use_memory = use_memory
        self._memory_store: dict[str, dict[str, Any]] = {}
        self._pool = None

        if not use_memory and mysql_params:
            try:
                import mysql.connector.pooling as pooling

                self._pool = pooling.MySQLConnectionPool(
                    pool_name=mysql_params.get("pool_name", "cache_pool"),
                    pool_size=mysql_params.get("pool_size", 3),
                    host=mysql_params["host"],
                    port=mysql_params.get("port", 3306),
                    database=mysql_params["database"],
                    user=mysql_params["user"],
                    password=mysql_params["password"],
                )
                self._ensure_table()
                logger.info("MySQL cache initialized")
            except ImportError:
                logger.warning("mysql-connector-python not installed, falling back to memory cache")
                self._use_memory = True
            except Exception as e:
                logger.warning(f"MySQL connection failed ({e}), falling back to memory cache")
                self._use_memory = True
        else:
            self._use_memory = True

        if self._use_memory:
            logger.info("Using in-memory cache")

    def _ensure_table(self) -> None:
        """Create the cache table if it doesn't exist."""
        conn = self._pool.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(_CREATE_TABLE_SQL)
            conn.commit()
            cursor.close()
        finally:
            conn.close()

    def get(self, key: str) -> Any | None:
        """Retrieve a cached value by key. Returns None if missing or expired."""
        if self._use_memory:
            entry = self._memory_store.get(key)
            if entry and entry["expires_at"] > time.time():
                logger.debug(f"Cache HIT: {key}")
                return entry["value"]
            if entry:
                del self._memory_store[key]
            logger.debug(f"Cache MISS: {key}")
            return None

        conn = self._pool.get_connection()
        try:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(_SELECT_SQL, (key,))
            row = cursor.fetchone()
            cursor.close()

            if row:
                logger.debug(f"Cache HIT: {key}")
                return json.loads(row["cache_value"])
            logger.debug(f"Cache MISS: {key}")
            return None
        finally:
            conn.close()

    def set(
        self,
        key: str,
        value: Any,
        ttl: int | None = None,
        entity_type: str | None = None,
    ) -> None:
        """Store a value in cache with TTL.

        Args:
            key: Cache key
            value: Any JSON-serializable value
            ttl: Time-to-live in seconds (uses default if None)
            entity_type: Category tag (e.g. 'user', 'role_list') for bulk invalidation
        """
        ttl = ttl or self._default_ttl

        if self._use_memory:
            self._memory_store[key] = {
                "value": value,
                "expires_at": time.time() + ttl,
                "entity_type": entity_type,
            }
            logger.debug(f"Cache SET: {key} (ttl={ttl}s)")
            return

        now = datetime.now(timezone.utc)
        expires = datetime.fromtimestamp(time.time() + ttl, tz=timezone.utc)

        conn = self._pool.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                _UPSERT_SQL,
                (key, json.dumps(value, default=str), now, expires, entity_type),
            )
            conn.commit()
            cursor.close()
            logger.debug(f"Cache SET: {key} (ttl={ttl}s)")
        finally:
            conn.close()

    def delete(self, key: str) -> None:
        """Remove a specific key from cache."""
        if self._use_memory:
            self._memory_store.pop(key, None)
            return

        conn = self._pool.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(_DELETE_KEY_SQL, (key,))
            conn.commit()
            cursor.close()
        finally:
            conn.close()

    def invalidate_entity(self, entity_type: str) -> int:
        """Remove all cache entries for a given entity type.

        Args:
            entity_type: Category to invalidate (e.g. 'user', 'role')

        Returns:
            Number of entries removed
        """
        if self._use_memory:
            keys = [
                k for k, v in self._memory_store.items()
                if v.get("entity_type") == entity_type
            ]
            for k in keys:
                del self._memory_store[k]
            logger.info(f"Invalidated {len(keys)} entries of type '{entity_type}'")
            return len(keys)

        conn = self._pool.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(_DELETE_ENTITY_SQL, (entity_type,))
            count = cursor.rowcount
            conn.commit()
            cursor.close()
            logger.info(f"Invalidated {count} entries of type '{entity_type}'")
            return count
        finally:
            conn.close()

    def cleanup_expired(self) -> int:
        """Remove all expired entries. Returns count of removed entries."""
        if self._use_memory:
            now = time.time()
            expired = [k for k, v in self._memory_store.items() if v["expires_at"] <= now]
            for k in expired:
                del self._memory_store[k]
            return len(expired)

        conn = self._pool.get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(_DELETE_EXPIRED_SQL)
            count = cursor.rowcount
            conn.commit()
            cursor.close()
            return count
        finally:
            conn.close()

    def size(self) -> int:
        """Return number of non-expired entries."""
        if self._use_memory:
            now = time.time()
            return sum(1 for v in self._memory_store.values() if v["expires_at"] > now)

        conn = self._pool.get_connection()
        try:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(_COUNT_SQL)
            row = cursor.fetchone()
            cursor.close()
            return row["cnt"] if row else 0
        finally:
            conn.close()
