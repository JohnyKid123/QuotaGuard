"""Redis rate-limit store using atomic Lua scripts."""

from __future__ import annotations

import uuid
from importlib.resources import files
from typing import Any

from redis.asyncio import Redis

from quotaguard.config import Settings
from quotaguard.domain.models import CheckDecision, Policy, QuotaSnapshot, RateLimitAlgorithm
from quotaguard.storage.memory import MemoryRateLimitStore


def _load_lua(name: str) -> str:
    return files("quotaguard.storage.lua").joinpath(name).read_text(encoding="utf-8")


class RedisRateLimitStore:
    """Distributed store. Lua scripts keep consume/peek atomic across instances."""

    def __init__(self, redis: Redis, *, ttl_seconds: int = 3600) -> None:
        self._redis = redis
        self._ttl_seconds = ttl_seconds
        self._token_bucket = self._redis.register_script(_load_lua("token_bucket.lua"))
        self._sliding_window = self._redis.register_script(_load_lua("sliding_window.lua"))
        self._fixed_window = self._redis.register_script(_load_lua("fixed_window.lua"))

    def _ttl_ms(self, policy: Policy) -> int:
        return int(max(self._ttl_seconds, policy.window_seconds * 2) * 1000)

    def _base_key(self, policy: Policy, subject: str) -> str:
        return f"qg:rl:{policy.algorithm.value}:{policy.id}:{subject}"

    def _fixed_key(self, policy: Policy, subject: str, now: float) -> str:
        window_id = int(now // policy.window_seconds)
        return f"{self._base_key(policy, subject)}:{window_id}"

    @staticmethod
    def _as_float(value: Any) -> float:
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        return float(value)

    @staticmethod
    def _as_int(value: Any) -> int:
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        return int(float(value))

    @staticmethod
    def _optional_retry(value: Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        text = str(value).strip()
        if text == "":
            return None
        return float(text)

    def _decision_from_lua(
        self,
        raw: list[Any],
        *,
        policy: Policy,
        subject: str,
        cost: int,
        dry_run: bool,
    ) -> CheckDecision:
        allowed = self._as_int(raw[0]) == 1
        remaining = max(0, self._as_int(raw[1]))
        used = max(0, self._as_int(raw[2]))
        reset_at = self._as_float(raw[3])
        retry_after = self._optional_retry(raw[4])
        return CheckDecision(
            allowed=allowed,
            remaining=remaining,
            limit=policy.effective_capacity,
            reset_at=reset_at,
            retry_after=retry_after,
            algorithm=policy.algorithm,
            policy_id=policy.id,
            subject=subject,
            cost=cost,
            dry_run=dry_run,
            used=used,
        )

    async def _eval(
        self,
        *,
        policy: Policy,
        subject: str,
        cost: int,
        mode: str,
        now: float,
    ) -> list[Any]:
        ttl_ms = self._ttl_ms(policy)
        if policy.algorithm == RateLimitAlgorithm.TOKEN_BUCKET:
            result = await self._token_bucket(
                keys=[self._base_key(policy, subject)],
                args=[
                    now,
                    policy.effective_capacity,
                    policy.refill_rate,
                    cost,
                    mode,
                    ttl_ms,
                ],
            )
        elif policy.algorithm == RateLimitAlgorithm.SLIDING_WINDOW:
            result = await self._sliding_window(
                keys=[self._base_key(policy, subject)],
                args=[
                    now,
                    policy.limit,
                    policy.window_seconds,
                    cost,
                    mode,
                    ttl_ms,
                    uuid.uuid4().hex,
                ],
            )
        else:
            result = await self._fixed_window(
                keys=[self._fixed_key(policy, subject, now)],
                args=[
                    now,
                    policy.limit,
                    policy.window_seconds,
                    cost,
                    mode,
                    ttl_ms,
                ],
            )
        if not isinstance(result, list):
            raise RuntimeError("unexpected Lua script result")
        return result

    async def consume(
        self,
        *,
        subject: str,
        policy: Policy,
        cost: int,
        dry_run: bool,
        now: float,
    ) -> CheckDecision:
        mode = "dry_run" if dry_run else "consume"
        raw = await self._eval(policy=policy, subject=subject, cost=cost, mode=mode, now=now)
        return self._decision_from_lua(
            raw, policy=policy, subject=subject, cost=cost, dry_run=dry_run
        )

    async def peek(self, *, subject: str, policy: Policy, now: float) -> QuotaSnapshot:
        raw = await self._eval(policy=policy, subject=subject, cost=0, mode="peek", now=now)
        remaining = max(0, self._as_int(raw[1]))
        used = max(0, self._as_int(raw[2]))
        return QuotaSnapshot(
            subject=subject,
            policy_id=policy.id,
            algorithm=policy.algorithm,
            limit=policy.effective_capacity,
            remaining=remaining,
            used=used,
            reset_at=self._as_float(raw[3]),
            retry_after=self._optional_retry(raw[4]),
        )

    async def health(self) -> dict[str, object]:
        pong = await self._redis.ping()
        return {"backend": "redis", "ok": bool(pong)}

    async def close(self) -> None:
        await self._redis.aclose()


def build_store(
    settings: Settings, redis: Redis | None = None
) -> MemoryRateLimitStore | RedisRateLimitStore:
    """Construct the configured rate-limit store."""
    if settings.storage_backend == "redis":
        client = redis or Redis.from_url(settings.redis_url, decode_responses=True)
        return RedisRateLimitStore(client, ttl_seconds=settings.memory_ttl_seconds)
    return MemoryRateLimitStore(ttl_seconds=settings.memory_ttl_seconds)
