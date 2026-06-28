"""SQLite-backed response cache with TTL.

Designed for local development and Railway persistent volumes.
To migrate to Redis, implement ``CacheBackend`` with the same method signatures.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

import aiosqlite

logger = logging.getLogger(__name__)

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS cache_entries (
    cache_key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    expires_at REAL NOT NULL,
    created_at REAL NOT NULL
);
"""

_CREATE_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_cache_expires_at ON cache_entries (expires_at);
"""


class SqliteCache:
    """Async SQLite cache with TTL-based expiration."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._connection: aiosqlite.Connection | None = None

    async def initialize(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = await aiosqlite.connect(self._db_path)
        await self._connection.execute("PRAGMA journal_mode=WAL;")
        await self._connection.execute(_CREATE_TABLE_SQL)
        await self._connection.execute(_CREATE_INDEX_SQL)
        await self._connection.commit()
        logger.info("SQLite cache initialized at %s", self._db_path)

    async def get(self, key: str) -> str | None:
        if self._connection is None:
            raise RuntimeError("Cache not initialized. Call initialize() first.")

        now = time.time()
        async with self._connection.execute(
            "SELECT payload FROM cache_entries WHERE cache_key = ? AND expires_at > ?",
            (key, now),
        ) as cursor:
            row = await cursor.fetchone()

        if row is None:
            return None

        logger.debug("Cache hit for key=%s", key)
        return row[0]

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        if self._connection is None:
            raise RuntimeError("Cache not initialized. Call initialize() first.")

        now = time.time()
        expires_at = now + ttl_seconds
        await self._connection.execute(
            """
            INSERT INTO cache_entries (cache_key, payload, expires_at, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                payload = excluded.payload,
                expires_at = excluded.expires_at,
                created_at = excluded.created_at
            """,
            (key, value, expires_at, now),
        )
        await self._connection.commit()
        logger.debug("Cache set key=%s ttl=%ss", key, ttl_seconds)

    async def delete(self, key: str) -> None:
        if self._connection is None:
            raise RuntimeError("Cache not initialized. Call initialize() first.")

        await self._connection.execute(
            "DELETE FROM cache_entries WHERE cache_key = ?",
            (key,),
        )
        await self._connection.commit()

    async def purge_expired(self) -> int:
        if self._connection is None:
            raise RuntimeError("Cache not initialized. Call initialize() first.")

        now = time.time()
        cursor = await self._connection.execute(
            "DELETE FROM cache_entries WHERE expires_at <= ?",
            (now,),
        )
        await self._connection.commit()
        removed = cursor.rowcount if cursor.rowcount is not None else 0
        if removed:
            logger.info("Purged %s expired cache entries", removed)
        return removed

    async def close(self) -> None:
        if self._connection is not None:
            await self._connection.close()
            self._connection = None
            logger.info("SQLite cache connection closed")