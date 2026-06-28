"""Meta Ad Library MCP Server — official Graph API /ads_archive tools."""

from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastmcp import FastMCP

from cache.sqlite_cache import SqliteCache
from clients.meta_api_client import MetaApiClient, MetaApiError
from config import Settings, get_settings
from models.ad_models import AdActiveStatus, AdType, HealthCheckResponse, SearchResponse

logger = logging.getLogger(__name__)

settings: Settings = get_settings()
cache = SqliteCache(settings.cache_db_path)
meta_client: MetaApiClient | None = None


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        stream=sys.stderr,
    )


@asynccontextmanager
async def lifespan(_server: FastMCP) -> AsyncIterator[None]:
    """Initialize shared resources on startup and release them on shutdown."""
    global meta_client

    configure_logging(settings.log_level)
    await cache.initialize()
    await cache.purge_expired()
    meta_client = MetaApiClient(settings, cache)
    logger.info("Meta Ad Library MCP server started (api=%s)", settings.meta_api_version)

    try:
        yield
    finally:
        if meta_client is not None:
            await meta_client.close()
        await cache.close()
        logger.info("Meta Ad Library MCP server stopped")


mcp = FastMCP(
    "Meta Ad Library MCP",
    instructions=(
        "Query the official Meta Ad Library API (/ads_archive) for archived Facebook "
        "and Instagram ads. Use search_meta_ads for keyword searches and "
        "get_ads_from_page for a specific page_id. Commercial ads outside the EU/UK "
        "have limited API visibility — see tool docstrings."
    ),
    lifespan=lifespan,
)


def _get_client() -> MetaApiClient:
    if meta_client is None:
        raise RuntimeError("Server is not fully initialized yet.")
    return meta_client


@mcp.tool
async def search_meta_ads(
    search_terms: str,
    country: str = "US",
    ad_active_status: AdActiveStatus = AdActiveStatus.ACTIVE,
    ad_type: AdType = AdType.ALL,
    limit: int = 25,
    after: str | None = None,
    use_cache: bool = True,
) -> SearchResponse:
    """Search archived Meta ads by keyword within a target country.

    Uses the official Graph API endpoint ``/ads_archive`` — no scraping.

    Args:
        search_terms: Keywords to match in ad text, images, video audio, or CTA.
            Write queries in the language of the ads you expect (Meta does not translate).
        country: ISO 3166-1 alpha-2 country code (e.g. US, BR, GB). Required by Meta.
        ad_active_status: ACTIVE (default), INACTIVE, or ALL.
        ad_type: Filter by ad category. Use ALL for broadest results.
        limit: Page size (1–100). Default 25.
        after: Pagination cursor from a previous response's ``paging.next_cursor``.
        use_cache: Serve from SQLite cache when a fresh entry exists (default True).

    Returns:
        SearchResponse with typed MetaAd objects and pagination metadata.

    Note:
        Outside the EU/UK, the API primarily returns political/issue ads and ads
        that reached EU audiences. EU/UK queries return broader commercial ad data.
    """
    client = _get_client()
    try:
        return await client.search_ads(
            search_terms=search_terms,
            country=country,
            ad_active_status=ad_active_status,
            ad_type=ad_type,
            limit=limit,
            after=after,
            use_cache=use_cache,
        )
    except MetaApiError as exc:
        logger.error("search_meta_ads failed: %s", exc.to_dict())
        raise


@mcp.tool
async def get_ads_from_page(
    page_id: str,
    country: str = "US",
    ad_active_status: AdActiveStatus = AdActiveStatus.ALL,
    ad_type: AdType = AdType.ALL,
    limit: int = 25,
    after: str | None = None,
    use_cache: bool = True,
) -> SearchResponse:
    """Fetch archived ads published by a specific Facebook Page.

    Uses ``search_page_ids`` on the official ``/ads_archive`` endpoint.

    Args:
        page_id: Numeric Facebook Page ID (not the @username).
        country: ISO country code for ``ad_reached_countries`` (required by Meta).
        ad_active_status: ACTIVE, INACTIVE, or ALL (default ALL).
        ad_type: Ad category filter. ALL returns the broadest set allowed by Meta.
        limit: Page size (1–100). Default 25.
        after: Pagination cursor from ``paging.next_cursor`` of a prior call.
        use_cache: Use SQLite cache when available (default True).

    Returns:
        SearchResponse with ads from the specified page.

    Tip:
        Paginate by passing ``after`` with the ``next_cursor`` value until
        ``paging.has_next`` is False.
    """
    client = _get_client()
    try:
        return await client.get_ads_from_page(
            page_id=page_id,
            country=country,
            ad_active_status=ad_active_status,
            ad_type=ad_type,
            limit=limit,
            after=after,
            use_cache=use_cache,
        )
    except MetaApiError as exc:
        logger.error("get_ads_from_page failed: %s", exc.to_dict())
        raise


@mcp.tool
async def health_check() -> HealthCheckResponse:
    """Verify server health and Meta access token configuration.

    Checks whether ``META_ACCESS_TOKEN`` is set and performs a lightweight
    API call to validate token reachability.

    Returns:
        HealthCheckResponse with status healthy, degraded, or unhealthy.
    """
    token_configured = settings.token_configured
    token_valid: bool | None = None
    status = "healthy"
    message = "Server is operational."

    if not token_configured:
        status = "unhealthy"
        message = "META_ACCESS_TOKEN is not configured."
    else:
        client = _get_client()
        token_valid = await client.verify_token()
        if not token_valid:
            status = "unhealthy"
            message = "META_ACCESS_TOKEN is configured but appears invalid or expired."
        else:
            message = "Token configured and API reachable."

    return HealthCheckResponse(
        status=status,
        token_configured=token_configured,
        token_valid=token_valid,
        cache_enabled=True,
        api_version=settings.meta_api_version,
        message=message,
    )


def main() -> None:
    if settings.mcp_transport == "http":
        mcp.run(transport="http", host=settings.mcp_host, port=settings.mcp_port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()