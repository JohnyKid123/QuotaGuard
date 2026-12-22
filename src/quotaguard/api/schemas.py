"""Request and response schemas for the public HTTP API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from quotaguard.domain.models import RateLimitAlgorithm


class PolicyResponse(BaseModel):
    id: str
    name: str
    algorithm: RateLimitAlgorithm
    limit: int
    window_seconds: int
    burst_capacity: int | None
    cost_per_request: int
    created_at: datetime
    updated_at: datetime


class ApiKeyResponse(BaseModel):
    id: str
    name: str
    policy_id: str
    key_prefix: str
    created_at: datetime
    revoked_at: datetime | None
    last_used_at: datetime | None
    active: bool


class ApiKeyCreatedResponse(ApiKeyResponse):
    api_key: str = Field(description="Plaintext secret returned only at creation time")


class CheckBody(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=256)
    policy_id: str | None = None
    cost: int | None = Field(default=None, ge=1)
    dry_run: bool = False


class CheckDecisionResponse(BaseModel):
    allowed: bool
    remaining: int
    limit: int
    reset_at: float
    retry_after: float | None
    algorithm: RateLimitAlgorithm
    policy_id: str
    subject: str
    cost: int
    dry_run: bool
    used: int


class BatchCheckItem(BaseModel):
    subject: str = Field(min_length=1, max_length=256)
    policy_id: str
    cost: int | None = Field(default=None, ge=1)
    dry_run: bool = False


class BatchCheckBody(BaseModel):
    checks: list[BatchCheckItem] = Field(min_length=1, max_length=100)


class BatchCheckResponse(BaseModel):
    results: list[CheckDecisionResponse]


class QuotaResponse(BaseModel):
    subject: str
    policy_id: str
    algorithm: RateLimitAlgorithm
    limit: int
    remaining: int
    used: int
    reset_at: float
    retry_after: float | None


class HealthResponse(BaseModel):
    status: str
    storage: dict[str, object]
    catalog: dict[str, object]
