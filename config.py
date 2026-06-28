"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True, slots=True)
class Settings:
    """Runtime settings for the Meta Ad Library MCP server."""

    meta_access_token: str
    meta_api_version: str
    cache_ttl_seconds: int
    cache_db_path: Path
    mcp_transport: str
    mcp_host: str
    mcp_port: int
    log_level: str
    request_timeout_seconds: float
    max_retries: int

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            meta_access_token=os.getenv("META_ACCESS_TOKEN", "").strip(),
            meta_api_version=os.getenv("META_API_VERSION", "v25.0").strip(),
            cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "3600")),
            cache_db_path=Path(os.getenv("CACHE_DB_PATH", "./data/cache.db")),
            mcp_transport=os.getenv("MCP_TRANSPORT", "stdio").strip().lower(),
            mcp_host=os.getenv("MCP_HOST", "0.0.0.0").strip(),
            mcp_port=int(os.getenv("MCP_PORT", "8000")),
            log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper(),
            request_timeout_seconds=float(os.getenv("REQUEST_TIMEOUT_SECONDS", "30")),
            max_retries=int(os.getenv("MAX_RETRIES", "3")),
        )

    @property
    def meta_api_base_url(self) -> str:
        return f"https://graph.facebook.com/{self.meta_api_version}"

    @property
    def token_configured(self) -> bool:
        return bool(self.meta_access_token)


def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings.from_env()