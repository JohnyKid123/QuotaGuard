"""Typed application configuration loaded from environment variables."""

from __future__ import annotations

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for QuotaGuard.

    Environment variables map case-insensitively, so ``STORAGE_BACKEND``
    populates ``storage_backend``.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "QuotaGuard"
    app_version: str = "1.0.0"
    storage_backend: Literal["memory", "redis"] = "memory"
    redis_url: str = "redis://localhost:6379/0"
    default_limit: int = Field(default=60, ge=1)
    default_window_seconds: int = Field(default=60, ge=1)
    default_burst_capacity: int | None = Field(default=None, ge=1)
    admin_token: str | None = None
    api_key_prefix: str = "qg_live_"
    memory_ttl_seconds: int = Field(default=3600, ge=1)
    memory_cleanup_interval_seconds: float = Field(default=30.0, gt=0)
    metrics_top_throttled: int = Field(default=10, ge=1)
