"""Storage and catalog protocols used by the service layer."""

from __future__ import annotations

from typing import Protocol

from quotaguard.domain.models import (
    ApiKeyRecord,
    CheckDecision,
    IssuedApiKey,
    Policy,
    PolicyCreate,
    PolicyUpdate,
    QuotaSnapshot,
)


class RateLimitStore(Protocol):
    """Atomic quota store for a single rate-limit evaluation."""

    async def consume(
        self,
        *,
        subject: str,
        policy: Policy,
        cost: int,
        dry_run: bool,
        now: float,
    ) -> CheckDecision:
        """Evaluate and optionally consume quota for ``subject``."""

    async def peek(self, *, subject: str, policy: Policy, now: float) -> QuotaSnapshot:
        """Return remaining quota without consuming tokens."""

    async def health(self) -> dict[str, object]:
        """Return backend health details."""

    async def close(self) -> None:
        """Release backend resources."""


class Catalog(Protocol):
    """Policy and API-key repository."""

    async def create_policy(self, payload: PolicyCreate) -> Policy: ...

    async def list_policies(self) -> list[Policy]: ...

    async def get_policy(self, policy_id: str) -> Policy | None: ...

    async def update_policy(self, policy_id: str, payload: PolicyUpdate) -> Policy | None: ...

    async def delete_policy(self, policy_id: str) -> bool: ...

    async def count_keys_for_policy(self, policy_id: str, *, active_only: bool = True) -> int: ...

    async def issue_key(self, *, name: str, policy_id: str, prefix: str) -> IssuedApiKey: ...

    async def list_keys(self) -> list[ApiKeyRecord]: ...

    async def get_key(self, key_id: str) -> ApiKeyRecord | None: ...

    async def get_key_by_hash(self, key_hash: str) -> ApiKeyRecord | None: ...

    async def revoke_key(self, key_id: str) -> ApiKeyRecord | None: ...

    async def touch_key(self, key_id: str) -> None: ...

    async def health(self) -> dict[str, object]: ...

    async def close(self) -> None: ...
