"""Redis Lua script tests using fakeredis."""

from __future__ import annotations

import pytest
from fakeredis import FakeAsyncRedis

from quotaguard.clock import FakeClock
from quotaguard.domain.models import Policy, RateLimitAlgorithm, utcnow
from quotaguard.storage.redis_store import RedisRateLimitStore


def _policy(algorithm: RateLimitAlgorithm, **overrides: object) -> Policy:
    now = utcnow()
    data: dict[str, object] = {
        "id": "pol_test",
        "name": "test",
        "algorithm": algorithm,
        "limit": 2,
        "window_seconds": 10,
        "burst_capacity": 2,
        "cost_per_request": 1,
        "created_at": now,
        "updated_at": now,
    }
    data.update(overrides)
    return Policy.model_validate(data)


@pytest.fixture
async def redis_store() -> RedisRateLimitStore:
    client = FakeAsyncRedis(decode_responses=True)
    store = RedisRateLimitStore(client, ttl_seconds=120)
    try:
        yield store
    finally:
        await client.aclose()


@pytest.mark.parametrize(
    "algorithm",
    [
        RateLimitAlgorithm.TOKEN_BUCKET,
        RateLimitAlgorithm.SLIDING_WINDOW,
        RateLimitAlgorithm.FIXED_WINDOW,
    ],
)
async def test_lua_allows_then_denies_then_recovers(
    redis_store: RedisRateLimitStore, algorithm: RateLimitAlgorithm
) -> None:
    clock = FakeClock(start=1_700_000_000.0)
    policy = _policy(algorithm)
    subject = f"user-{algorithm.value}"

    first = await redis_store.consume(
        subject=subject, policy=policy, cost=1, dry_run=False, now=clock.time()
    )
    second = await redis_store.consume(
        subject=subject, policy=policy, cost=1, dry_run=False, now=clock.time()
    )
    denied = await redis_store.consume(
        subject=subject, policy=policy, cost=1, dry_run=False, now=clock.time()
    )
    assert first.allowed and second.allowed
    assert denied.allowed is False
    assert denied.retry_after is not None and denied.retry_after > 0

    clock.advance(10.0)
    recovered = await redis_store.consume(
        subject=subject, policy=policy, cost=1, dry_run=False, now=clock.time()
    )
    assert recovered.allowed is True


async def test_lua_dry_run_and_peek_do_not_consume(redis_store: RedisRateLimitStore) -> None:
    clock = FakeClock(start=1_700_000_000.0)
    policy = _policy(RateLimitAlgorithm.SLIDING_WINDOW, limit=1, burst_capacity=None)
    preview = await redis_store.consume(
        subject="dry", policy=policy, cost=1, dry_run=True, now=clock.time()
    )
    snapshot = await redis_store.peek(subject="dry", policy=policy, now=clock.time())
    real = await redis_store.consume(
        subject="dry", policy=policy, cost=1, dry_run=False, now=clock.time()
    )
    assert preview.allowed is True
    assert snapshot.remaining == 1
    assert real.allowed is True
    assert real.remaining == 0


async def test_lua_token_bucket_fractional_retry(redis_store: RedisRateLimitStore) -> None:
    clock = FakeClock(start=1_700_000_000.0)
    policy = _policy(
        RateLimitAlgorithm.TOKEN_BUCKET, limit=2, window_seconds=2, burst_capacity=2
    )
    await redis_store.consume(
        subject="tb", policy=policy, cost=2, dry_run=False, now=clock.time()
    )
    denied = await redis_store.consume(
        subject="tb", policy=policy, cost=1, dry_run=False, now=clock.time()
    )
    assert denied.allowed is False
    assert denied.retry_after == pytest.approx(1.0)
