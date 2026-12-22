"""Core domain models for policies, API keys, and rate-limit decisions."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator, model_validator


class RateLimitAlgorithm(StrEnum):
    """Supported rate-limiting algorithms."""

    TOKEN_BUCKET = "token_bucket"
    SLIDING_WINDOW = "sliding_window"
    FIXED_WINDOW = "fixed_window"


class Policy(BaseModel):
    """A named rate-limit policy applied to one or more API keys."""

    id: str
    name: str = Field(min_length=1, max_length=128)
    algorithm: RateLimitAlgorithm
    limit: int = Field(ge=1, description="Allowed units per window")
    window_seconds: int = Field(ge=1)
    burst_capacity: int | None = Field(default=None, ge=1)
    cost_per_request: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def default_burst_for_token_bucket(self) -> Policy:
        if self.algorithm == RateLimitAlgorithm.TOKEN_BUCKET and self.burst_capacity is None:
            self.burst_capacity = self.limit
        return self

    @property
    def effective_capacity(self) -> int:
        """Maximum instantaneous allowance advertised in rate-limit headers."""
        if self.algorithm == RateLimitAlgorithm.TOKEN_BUCKET:
            return self.burst_capacity or self.limit
        return self.limit

    @property
    def refill_rate(self) -> float:
        """Tokens restored per second for the token-bucket algorithm."""
        return self.limit / self.window_seconds


class ApiKeyRecord(BaseModel):
    """Persisted API key metadata. Plaintext secrets are never stored."""

    id: str
    name: str = Field(min_length=1, max_length=128)
    policy_id: str
    key_hash: str
    key_prefix: str
    created_at: datetime
    revoked_at: datetime | None = None
    last_used_at: datetime | None = None

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


class IssuedApiKey(BaseModel):
    """API key creation result. ``plaintext`` is returned only once."""

    record: ApiKeyRecord
    plaintext: str


class CheckRequest(BaseModel):
    """A single quota evaluation request."""

    subject: str = Field(min_length=1, max_length=256)
    policy_id: str
    cost: int | None = Field(default=None, ge=1)
    dry_run: bool = False


class CheckDecision(BaseModel):
    """Outcome of a rate-limit evaluation."""

    allowed: bool
    remaining: int = Field(ge=0)
    limit: int = Field(ge=1)
    reset_at: float
    retry_after: float | None = None
    algorithm: RateLimitAlgorithm
    policy_id: str
    subject: str
    cost: int = Field(ge=0)
    dry_run: bool = False
    used: int = Field(default=0, ge=0)


class QuotaSnapshot(BaseModel):
    """Read-only view of remaining quota for a subject."""

    subject: str
    policy_id: str
    algorithm: RateLimitAlgorithm
    limit: int = Field(ge=1)
    remaining: int = Field(ge=0)
    used: int = Field(ge=0)
    reset_at: float
    retry_after: float | None = None


class PolicyCreate(BaseModel):
    """Payload for creating a policy."""

    name: str = Field(min_length=1, max_length=128)
    algorithm: RateLimitAlgorithm
    limit: int = Field(ge=1)
    window_seconds: int = Field(ge=1)
    burst_capacity: int | None = Field(default=None, ge=1)
    cost_per_request: int = Field(default=1, ge=1)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped


class PolicyUpdate(BaseModel):
    """Partial policy update. Unset fields are left unchanged."""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    algorithm: RateLimitAlgorithm | None = None
    limit: int | None = Field(default=None, ge=1)
    window_seconds: int | None = Field(default=None, ge=1)
    burst_capacity: int | None = Field(default=None, ge=1)
    cost_per_request: int | None = Field(default=None, ge=1)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped


class ApiKeyCreate(BaseModel):
    """Payload for issuing an API key bound to a policy."""

    name: str = Field(min_length=1, max_length=128)
    policy_id: str

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped


def utcnow() -> datetime:
    """Timezone-aware UTC timestamp."""
    return datetime.now(UTC)
