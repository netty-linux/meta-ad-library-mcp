"""Abstract cache interface — swap SQLite for Redis without changing callers."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class CacheBackend(Protocol):
    """Minimal async cache contract shared by SQLite and future Redis backends."""

    async def initialize(self) -> None:
        """Prepare storage (create tables, connect pools, etc.)."""

    async def get(self, key: str) -> str | None:
        """Return cached JSON string if present and not expired."""

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        """Store a JSON string with a time-to-live in seconds."""

    async def delete(self, key: str) -> None:
        """Remove a single cache entry."""

    async def purge_expired(self) -> int:
        """Delete expired entries. Returns number of rows removed."""

    async def close(self) -> None:
        """Release connections and flush pending writes."""