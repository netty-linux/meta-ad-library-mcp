"""Async client for the official Meta Ad Library Graph API (/ads_archive)."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from cache.base import CacheBackend
from config import Settings
from models.ad_models import (
    AdActiveStatus,
    AdType,
    MetaAd,
    PagingInfo,
    SearchResponse,
)

logger = logging.getLogger(__name__)

# Fields requested on every query — balance richness vs. payload size.
DEFAULT_FIELDS = ",".join(
    [
        "id",
        "page_id",
        "page_name",
        "ad_creation_time",
        "ad_delivery_start_time",
        "ad_delivery_stop_time",
        "ad_creative_bodies",
        "ad_creative_link_titles",
        "ad_creative_link_descriptions",
        "ad_creative_link_captions",
        "ad_snapshot_url",
        "publisher_platforms",
        "languages",
        "eu_total_reach",
        "spend",
        "impressions",
    ]
)


class MetaApiError(Exception):
    """Raised when the Meta Graph API returns an error response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: int | None = None,
        error_subcode: int | None = None,
        fbtrace_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.error_subcode = error_subcode
        self.fbtrace_id = fbtrace_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "message": str(self),
            "status_code": self.status_code,
            "error_code": self.error_code,
            "error_subcode": self.error_subcode,
            "fbtrace_id": self.fbtrace_id,
        }


class MetaApiClient:
    """High-level client for /ads_archive with caching and pagination."""

    def __init__(self, settings: Settings, cache: CacheBackend) -> None:
        self._settings = settings
        self._cache = cache
        self._client = httpx.AsyncClient(
            base_url=settings.meta_api_base_url,
            timeout=httpx.Timeout(settings.request_timeout_seconds),
            headers={"Accept": "application/json"},
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def search_ads(
        self,
        *,
        search_terms: str,
        country: str,
        ad_active_status: AdActiveStatus = AdActiveStatus.ACTIVE,
        ad_type: AdType = AdType.ALL,
        limit: int = 25,
        after: str | None = None,
        use_cache: bool = True,
    ) -> SearchResponse:
        """Search archived ads by keyword within a target country."""
        params = self._base_params(
            ad_reached_countries=[country.upper()],
            ad_active_status=ad_active_status,
            ad_type=ad_type,
            limit=limit,
            after=after,
        )
        params["search_terms"] = search_terms

        summary = (
            f"search_terms='{search_terms}' country={country.upper()} "
            f"status={ad_active_status.value} type={ad_type.value} limit={limit}"
        )
        return await self._fetch_search_response(
            params=params,
            summary=summary,
            use_cache=use_cache,
        )

    async def get_ads_from_page(
        self,
        *,
        page_id: str,
        country: str,
        ad_active_status: AdActiveStatus = AdActiveStatus.ALL,
        ad_type: AdType = AdType.ALL,
        limit: int = 25,
        after: str | None = None,
        use_cache: bool = True,
    ) -> SearchResponse:
        """Fetch archived ads for a specific Facebook Page ID."""
        params = self._base_params(
            ad_reached_countries=[country.upper()],
            ad_active_status=ad_active_status,
            ad_type=ad_type,
            limit=limit,
            after=after,
        )
        params["search_page_ids"] = json.dumps([page_id])

        summary = (
            f"page_id={page_id} country={country.upper()} "
            f"status={ad_active_status.value} type={ad_type.value} limit={limit}"
        )
        return await self._fetch_search_response(
            params=params,
            summary=summary,
            use_cache=use_cache,
        )

    async def verify_token(self) -> bool:
        """Lightweight token check using a minimal ads_archive request."""
        if not self._settings.token_configured:
            return False

        try:
            await self._request_ads_archive(
                {
                    "search_terms": "test",
                    "ad_reached_countries": json.dumps(["US"]),
                    "ad_type": AdType.POLITICAL_AND_ISSUE_ADS.value,
                    "limit": 1,
                    "fields": "id",
                }
            )
            return True
        except MetaApiError as exc:
            # Invalid/expired tokens typically return OAuth error code 190.
            if exc.error_code == 190:
                logger.warning("Meta access token is invalid or expired")
                return False
            # Other errors (rate limit, permissions) still mean the token reached the API.
            logger.warning("Token verification returned API error: %s", exc)
            return True

    def _base_params(
        self,
        *,
        ad_reached_countries: list[str],
        ad_active_status: AdActiveStatus,
        ad_type: AdType,
        limit: int,
        after: str | None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "access_token": self._settings.meta_access_token,
            "fields": DEFAULT_FIELDS,
            "ad_reached_countries": json.dumps(ad_reached_countries),
            "ad_active_status": ad_active_status.value,
            "ad_type": ad_type.value,
            "limit": max(1, min(limit, 100)),
        }
        if after:
            params["after"] = after
        return params

    async def _fetch_search_response(
        self,
        *,
        params: dict[str, Any],
        summary: str,
        use_cache: bool,
    ) -> SearchResponse:
        cache_key = self._build_cache_key(params)

        if use_cache:
            cached = await self._cache.get(cache_key)
            if cached is not None:
                payload = json.loads(cached)
                response = SearchResponse.model_validate(payload)
                response.from_cache = True
                return response

        raw = await self._request_ads_archive(params)
        ads = [MetaAd.model_validate(item) for item in raw.get("data", [])]
        paging = self._parse_paging(raw.get("paging", {}))

        response = SearchResponse(
            ads=ads,
            paging=paging,
            total_returned=len(ads),
            from_cache=False,
            query_summary=summary,
        )

        if use_cache:
            await self._cache.set(
                cache_key,
                response.model_dump_json(),
                self._settings.cache_ttl_seconds,
            )

        return response

    async def _request_ads_archive(self, params: dict[str, Any]) -> dict[str, Any]:
        if not self._settings.token_configured:
            raise MetaApiError(
                "META_ACCESS_TOKEN is not configured. "
                "Set it in your environment or .env file."
            )

        safe_params = {key: value for key, value in params.items() if key != "access_token"}
        logger.info("Meta API request params=%s", safe_params)

        last_error: MetaApiError | None = None
        for attempt in range(1, self._settings.max_retries + 1):
            try:
                response = await self._client.get("/ads_archive", params=params)
                return self._parse_response(response)
            except MetaApiError as exc:
                last_error = exc
                if exc.status_code in {429, 500, 502, 503, 504} and attempt < self._settings.max_retries:
                    logger.warning(
                        "Retrying Meta API request (%s/%s) after error: %s",
                        attempt,
                        self._settings.max_retries,
                        exc,
                    )
                    continue
                raise

        if last_error is not None:
            raise last_error
        raise MetaApiError("Unknown error while calling Meta Ad Library API")

    def _parse_response(self, response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except json.JSONDecodeError as exc:
            raise MetaApiError(
                f"Invalid JSON from Meta API (status {response.status_code})",
                status_code=response.status_code,
            ) from exc

        if response.is_success:
            return payload

        error = payload.get("error", {})
        raise MetaApiError(
            error.get("message", "Meta API request failed"),
            status_code=response.status_code,
            error_code=error.get("code"),
            error_subcode=error.get("error_subcode"),
            fbtrace_id=error.get("fbtrace_id"),
        )

    @staticmethod
    def _parse_paging(paging: dict[str, Any]) -> PagingInfo:
        cursors = paging.get("cursors", {})
        next_url = paging.get("next")
        next_cursor = cursors.get("after")

        if not next_cursor and next_url:
            parsed = urlparse(next_url)
            query = parse_qs(parsed.query)
            after_values = query.get("after")
            if after_values:
                next_cursor = after_values[0]

        return PagingInfo(
            next_cursor=next_cursor,
            previous_cursor=cursors.get("before"),
            has_next=bool(next_cursor or next_url),
        )

    @staticmethod
    def _build_cache_key(params: dict[str, Any]) -> str:
        normalized = {
            key: value
            for key, value in sorted(params.items())
            if key not in {"access_token"}
        }
        digest = hashlib.sha256(
            json.dumps(normalized, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()
        return f"ads_archive:{digest}"