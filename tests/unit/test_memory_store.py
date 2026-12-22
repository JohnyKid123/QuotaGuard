"""In-memory store concurrency and TTL tests."""

from __future__ import annotations

import asyncio

from quotaguard.domain.models import Policy, RateLimitAlgorithm, utcnow
from quotaguard.storage.memory import MemoryRateLimitStore


def _policy() -> Policy:
    now = utcnow()
    return Policy(
        id="pol_mem",
        name="memory",
        algorithm=RateLimitAlgorithm.FIXED_WINDOW,
        limit=5,
        window_seconds=60,
        burst_capacity=None,
        cost_per_request=1,
        created_at=now,
        updated_at=now,
    )


async def test_concurrent_consumes_do_not_exceed_limit() -> None:
    store = MemoryRateLimitStore()
    policy = _policy()
    now = 1_700_000_000.0

    async def _hit() -> bool:
        decision = await store.consume(
            subject="shared", policy=policy, cost=1, dry_run=False, now=now
        )
        return decision.allowed

    results = await asyncio.gather(*[_hit() for _ in range(20)])
    assert sum(results) == 5
    snapshot = await store.peek(subject="shared", policy=policy, now=now)
    assert snapshot.remaining == 0
    assert snapshot.used == 5


async def test_ttl_cleanup_drops_expired_keys() -> None:
    store = MemoryRateLimitStore(ttl_seconds=1)
    policy = _policy()
    await store.consume(
        subject="ttl", policy=policy, cost=1, dry_run=False, now=100.0
    )
    removed = await store.cleanup(now=221.0)
    assert removed == 1
    snapshot = await store.peek(subject="ttl", policy=policy, now=221.0)
    assert snapshot.remaining == policy.limit
