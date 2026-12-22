"""Async in-memory rate-limit store with per-key locks and TTL cleanup."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from quotaguard.algorithms.fixed_window import (
    FixedWindowState,
    evaluate_fixed_window,
    peek_fixed_window,
)
from quotaguard.algorithms.sliding_window import (
    SlidingWindowState,
    evaluate_sliding_window,
    peek_sliding_window,
)
from quotaguard.algorithms.token_bucket import (
    TokenBucketState,
    evaluate_token_bucket,
    peek_token_bucket,
)
from quotaguard.algorithms.types import AlgorithmResult
from quotaguard.domain.models import CheckDecision, Policy, QuotaSnapshot, RateLimitAlgorithm

StoreState = TokenBucketState | SlidingWindowState | FixedWindowState


@dataclass(slots=True)
class _Entry:
    state: StoreState
    expires_at: float


class MemoryRateLimitStore:
    """Process-local store. Default backend so the API runs with zero deps."""

    def __init__(self, *, ttl_seconds: int = 3600) -> None:
        self._ttl_seconds = ttl_seconds
        self._entries: dict[str, _Entry] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._meta_lock = asyncio.Lock()

    def _storage_key(self, policy: Policy, subject: str) -> str:
        return f"{policy.id}:{subject}:{policy.algorithm.value}"

    async def _lock_for(self, key: str) -> asyncio.Lock:
        async with self._meta_lock:
            lock = self._locks.get(key)
            if lock is None:
                lock = asyncio.Lock()
                self._locks[key] = lock
            return lock

    def _ttl_for(self, policy: Policy) -> float:
        return float(max(self._ttl_seconds, policy.window_seconds * 2))

    def _load(
        self, key: str, *, now: float
    ) -> StoreState | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        if entry.expires_at <= now:
            self._entries.pop(key, None)
            return None
        return entry.state

    def _save(
        self,
        key: str,
        state: StoreState,
        *,
        now: float,
        policy: Policy,
    ) -> None:
        self._entries[key] = _Entry(state=state, expires_at=now + self._ttl_for(policy))

    def _decision(
        self,
        *,
        result: AlgorithmResult,
        policy: Policy,
        subject: str,
        cost: int,
        dry_run: bool,
    ) -> CheckDecision:
        return CheckDecision(
            allowed=result.allowed,
            remaining=result.remaining,
            limit=policy.effective_capacity,
            reset_at=result.reset_at,
            retry_after=result.retry_after,
            algorithm=policy.algorithm,
            policy_id=policy.id,
            subject=subject,
            cost=cost,
            dry_run=dry_run,
            used=result.used,
        )

    async def consume(
        self,
        *,
        subject: str,
        policy: Policy,
        cost: int,
        dry_run: bool,
        now: float,
    ) -> CheckDecision:
        key = self._storage_key(policy, subject)
        lock = await self._lock_for(key)
        async with lock:
            raw = self._load(key, now=now)
            next_state: StoreState
            if policy.algorithm == RateLimitAlgorithm.TOKEN_BUCKET:
                bucket = raw if isinstance(raw, TokenBucketState) else None
                next_state, result = evaluate_token_bucket(
                    bucket,
                    now=now,
                    capacity=float(policy.effective_capacity),
                    refill_rate=policy.refill_rate,
                    cost=float(cost),
                    dry_run=dry_run,
                )
            elif policy.algorithm == RateLimitAlgorithm.SLIDING_WINDOW:
                window = raw if isinstance(raw, SlidingWindowState) else None
                next_state, result = evaluate_sliding_window(
                    window,
                    now=now,
                    limit=policy.limit,
                    window_seconds=float(policy.window_seconds),
                    cost=cost,
                    dry_run=dry_run,
                )
            else:
                counter = raw if isinstance(raw, FixedWindowState) else None
                next_state, result = evaluate_fixed_window(
                    counter,
                    now=now,
                    limit=policy.limit,
                    window_seconds=float(policy.window_seconds),
                    cost=cost,
                    dry_run=dry_run,
                )
            if not dry_run:
                self._save(key, next_state, now=now, policy=policy)
            return self._decision(
                result=result, policy=policy, subject=subject, cost=cost, dry_run=dry_run
            )

    async def peek(self, *, subject: str, policy: Policy, now: float) -> QuotaSnapshot:
        key = self._storage_key(policy, subject)
        lock = await self._lock_for(key)
        async with lock:
            raw = self._load(key, now=now)
            next_state: StoreState
            if policy.algorithm == RateLimitAlgorithm.TOKEN_BUCKET:
                bucket = raw if isinstance(raw, TokenBucketState) else None
                next_state, result = peek_token_bucket(
                    bucket,
                    now=now,
                    capacity=float(policy.effective_capacity),
                    refill_rate=policy.refill_rate,
                )
            elif policy.algorithm == RateLimitAlgorithm.SLIDING_WINDOW:
                window = raw if isinstance(raw, SlidingWindowState) else None
                next_state, result = peek_sliding_window(
                    window,
                    now=now,
                    limit=policy.limit,
                    window_seconds=float(policy.window_seconds),
                )
            else:
                counter = raw if isinstance(raw, FixedWindowState) else None
                next_state, result = peek_fixed_window(
                    counter,
                    now=now,
                    limit=policy.limit,
                    window_seconds=float(policy.window_seconds),
                )
            # Persist pruned / refilled snapshot so subsequent peeks stay cheap.
            self._save(key, next_state, now=now, policy=policy)
            return QuotaSnapshot(
                subject=subject,
                policy_id=policy.id,
                algorithm=policy.algorithm,
                limit=policy.effective_capacity,
                remaining=result.remaining,
                used=result.used,
                reset_at=result.reset_at,
                retry_after=result.retry_after,
            )

    async def cleanup(self, *, now: float | None = None) -> int:
        """Drop expired keys. Returns the number of removed entries."""
        ts = time.time() if now is None else now
        async with self._meta_lock:
            expired = [key for key, entry in self._entries.items() if entry.expires_at <= ts]
            for key in expired:
                self._entries.pop(key, None)
                self._locks.pop(key, None)
            return len(expired)

    async def health(self) -> dict[str, object]:
        return {
            "backend": "memory",
            "ok": True,
            "keys": len(self._entries),
        }

    async def close(self) -> None:
        self._entries.clear()
        self._locks.clear()
