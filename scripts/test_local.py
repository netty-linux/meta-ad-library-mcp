"""Local smoke test for Meta Ad Library MCP (no MCP client required)."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cache.sqlite_cache import SqliteCache
from clients.meta_api_client import MetaApiClient, MetaApiError
from config import get_settings


async def main() -> None:
    settings = get_settings()
    cache = SqliteCache(settings.cache_db_path)
    await cache.initialize()

    print("=== Meta Ad Library MCP — Local Test ===")
    print(f"API version: {settings.meta_api_version}")
    print(f"Token configured: {settings.token_configured}")

    client = MetaApiClient(settings, cache)

    try:
        token_ok = await client.verify_token()
        print(f"Token valid: {token_ok}")

        if not token_ok:
            print("\nFAIL: Token invalid or expired. Regenerate in Graph API Explorer.")
            return

        print("\n--- search_meta_ads (GB, keyword: coffee) ---")
        try:
            result = await client.search_ads(
                search_terms="coffee",
                country="GB",
                limit=3,
                use_cache=False,
            )
            print(f"Returned: {result.total_returned} ads")
            print(f"Has next page: {result.paging.has_next}")
            if result.ads:
                first = result.ads[0]
                print(f"First ad id: {first.id}")
                print(f"Page: {first.page_name} ({first.page_id})")
        except MetaApiError as exc:
            print(f"Search error: {exc.to_dict()}")

        if result.total_returned > 0:
            print("\n--- Cache test ---")
            cached = await client.search_ads(
                search_terms="coffee",
                country="GB",
                limit=3,
                use_cache=True,
            )
            print(f"From cache: {cached.from_cache}")
            print("\nPASS: Local API smoke test completed.")
        else:
            print(
                "\nWARN: Token OK, but search returned 0 ads or failed. "
                "Check app permissions (ads_read + identity verification)."
            )
    finally:
        await client.close()
        await cache.close()


if __name__ == "__main__":
    asyncio.run(main())