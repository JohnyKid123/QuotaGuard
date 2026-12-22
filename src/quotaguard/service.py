"""Application service orchestrating catalog lookups, checks, and metrics."""

from __future__ import annotations

import time

from quotaguard.clock import Clock
from quotaguard.config import Settings
from quotaguard.domain.models import CheckDecision, CheckRequest, Policy, QuotaSnapshot
from quotaguard.domain.protocols import Catalog, RateLimitStore
from quotaguard.exceptions import NotFoundError, UnauthorizedError
from quotaguard.observability.metrics import MetricsCollector
from quotaguard.storage.hashing import hash_api_key, verify_api_key


class QuotaGuardService:
    """Coordinates policy resolution, quota evaluation, and observability."""

    def __init__(
        self,
        *,
        settings: Settings,
        catalog: Catalog,
        store: RateLimitStore,
        metrics: MetricsCollector,
        clock: Clock,
    ) -> None:
        self.settings = settings
        self.catalog = catalog
        self.store = store
        self.metrics = metrics
        self.clock = clock

    async def resolve_policy(self, policy_id: str) -> Policy:
        policy = await self.catalog.get_policy(policy_id)
        if policy is None:
            raise NotFoundError(f"policy '{policy_id}' was not found")
        return policy

    async def authenticate_api_key(self, plaintext: str) -> tuple[str, Policy]:
        """Return ``(subject, policy)`` for a valid, active API key."""
        record = await self.catalog.get_key_by_hash(hash_api_key(plaintext))
        if record is None or not verify_api_key(plaintext, record.key_hash):
            raise UnauthorizedError("invalid API key")
        if not record.is_active:
            raise UnauthorizedError("API key has been revoked")
        policy = await self.resolve_policy(record.policy_id)
        await self.catalog.touch_key(record.id)
        return record.id, policy

    def _cost_for(self, policy: Policy, cost: int | None) -> int:
        return policy.cost_per_request if cost is None else cost

    async def check(self, request: CheckRequest) -> CheckDecision:
        policy = await self.resolve_policy(request.policy_id)
        cost = self._cost_for(policy, request.cost)
        started = time.perf_counter()
        decision = await self.store.consume(
            subject=request.subject,
            policy=policy,
            cost=cost,
            dry_run=request.dry_run,
            now=self.clock.time(),
        )
        latency_ms = (time.perf_counter() - started) * 1000
        if not request.dry_run:
            self.metrics.record(
                allowed=decision.allowed,
                policy_id=policy.id,
                algorithm=policy.algorithm.value,
                subject=request.subject,
                latency_ms=latency_ms,
            )
        return decision

    async def check_many(self, requests: list[CheckRequest]) -> list[CheckDecision]:
        decisions: list[CheckDecision] = []
        for request in requests:
            decisions.append(await self.check(request))
        return decisions

    async def inspect(self, *, subject: str, policy_id: str) -> QuotaSnapshot:
        policy = await self.resolve_policy(policy_id)
        return await self.store.peek(subject=subject, policy=policy, now=self.clock.time())
