"""Typed models for Meta Ad Library /ads_archive responses."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AdActiveStatus(StrEnum):
    """Ad delivery status filter supported by the Meta API."""

    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    ALL = "ALL"


class AdType(StrEnum):
    """Ad category filter supported by the Meta API."""

    ALL = "ALL"
    EMPLOYMENT_ADS = "EMPLOYMENT_ADS"
    FINANCIAL_PRODUCTS_AND_SERVICES_ADS = "FINANCIAL_PRODUCTS_AND_SERVICES_ADS"
    HOUSING_ADS = "HOUSING_ADS"
    POLITICAL_AND_ISSUE_ADS = "POLITICAL_AND_ISSUE_ADS"


class InsightsRangeValue(BaseModel):
    """Range-based insight value returned for spend/impressions on political ads."""

    model_config = ConfigDict(extra="ignore")

    lower_bound: str | None = None
    upper_bound: str | None = None


class MetaAd(BaseModel):
    """Normalized representation of a single archived ad."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(description="Library ID of the archived ad.")
    page_id: str | None = Field(default=None, description="Facebook Page ID that ran the ad.")
    page_name: str | None = Field(default=None, description="Name of the Facebook Page.")
    ad_creation_time: str | None = Field(
        default=None, description="UTC timestamp when the ad was created."
    )
    ad_delivery_start_time: str | None = Field(
        default=None, description="UTC timestamp when delivery started."
    )
    ad_delivery_stop_time: str | None = Field(
        default=None, description="UTC timestamp when delivery stopped, if set."
    )
    ad_creative_bodies: list[str] = Field(
        default_factory=list, description="Primary ad copy text variants."
    )
    ad_creative_link_titles: list[str] = Field(
        default_factory=list, description="Link title variants in the CTA section."
    )
    ad_creative_link_descriptions: list[str] = Field(
        default_factory=list, description="Link description variants in the CTA section."
    )
    ad_creative_link_captions: list[str] = Field(
        default_factory=list, description="Link caption variants in the CTA section."
    )
    ad_snapshot_url: str | None = Field(
        default=None, description="URL to view the archived ad snapshot."
    )
    publisher_platforms: list[str] = Field(
        default_factory=list,
        description="Platforms where the ad appeared (e.g. facebook, instagram).",
    )
    languages: list[str] = Field(
        default_factory=list, description="ISO 639-1 language codes detected in the ad."
    )
    eu_total_reach: int | None = Field(
        default=None, description="Estimated EU reach. Available for EU-delivered ads."
    )
    spend: InsightsRangeValue | None = Field(
        default=None, description="Spend range. Political/issue ads only."
    )
    impressions: InsightsRangeValue | None = Field(
        default=None, description="Impressions range. Political/issue ads only."
    )

    @field_validator(
        "ad_creative_bodies",
        "ad_creative_link_titles",
        "ad_creative_link_descriptions",
        "ad_creative_link_captions",
        "publisher_platforms",
        "languages",
        mode="before",
    )
    @classmethod
    def _coerce_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item) for item in value]
        return [str(value)]


class PagingInfo(BaseModel):
    """Cursor-based pagination metadata from the Graph API."""

    model_config = ConfigDict(extra="ignore")

    next_cursor: str | None = Field(
        default=None, description="Cursor for the next page of results."
    )
    previous_cursor: str | None = Field(
        default=None, description="Cursor for the previous page of results."
    )
    has_next: bool = Field(default=False, description="Whether more results are available.")


class SearchResponse(BaseModel):
    """Structured response returned by MCP search tools."""

    ads: list[MetaAd] = Field(default_factory=list, description="Matching archived ads.")
    paging: PagingInfo = Field(default_factory=PagingInfo, description="Pagination metadata.")
    total_returned: int = Field(description="Number of ads returned in this page.")
    from_cache: bool = Field(
        default=False, description="Whether this response was served from local cache."
    )
    query_summary: str = Field(description="Human-readable summary of the executed query.")


class HealthCheckResponse(BaseModel):
    """Server and token health status."""

    status: str = Field(description="Overall health: healthy, degraded, or unhealthy.")
    token_configured: bool = Field(description="Whether META_ACCESS_TOKEN is set.")
    token_valid: bool | None = Field(
        default=None, description="Whether the token passed a lightweight API check."
    )
    cache_enabled: bool = Field(description="Whether the response cache is active.")
    api_version: str = Field(description="Meta Graph API version in use.")
    message: str = Field(description="Additional context for operators and agents.")