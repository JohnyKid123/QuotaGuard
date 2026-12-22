"""Token bucket with fractional refill and exact retry-after."""

from __future__ import annotations

import math
from dataclasses import dataclass

from quotaguard.algorithms.types import AlgorithmResult

_EPSILON = 1e-12


@dataclass(slots=True)
class TokenBucketState:
    """Mutable token-bucket state persisted by a storage backend."""

    tokens: float
    last_refill: float


def _refill(
    state: TokenBucketState,
    *,
    now: float,
    capacity: float,
    refill_rate: float,
) -> TokenBucketState:
    elapsed = max(0.0, now - state.last_refill)
    tokens = min(capacity, state.tokens + elapsed * refill_rate)
    return TokenBucketState(tokens=tokens, last_refill=now)


def _remaining(tokens: float) -> int:
    return max(0, math.floor(tokens + _EPSILON))


def _reset_at(tokens: float, *, now: float, capacity: float, refill_rate: float) -> float:
    if tokens >= capacity - _EPSILON or refill_rate <= 0:
        return now
    return now + (capacity - tokens) / refill_rate


def evaluate_token_bucket(
    state: TokenBucketState | None,
    *,
    now: float,
    capacity: float,
    refill_rate: float,
    cost: float,
    dry_run: bool = False,
) -> tuple[TokenBucketState, AlgorithmResult]:
    """Consume ``cost`` tokens if available.

    Returns the next persisted state and the evaluation result. On ``dry_run``
    the returned state is the refilled snapshot and callers must not persist it.
    """
    if capacity <= 0 or refill_rate <= 0:
        raise ValueError("capacity and refill_rate must be positive")
    if cost <= 0:
        raise ValueError("cost must be positive")

    current = (
        TokenBucketState(tokens=capacity, last_refill=now)
        if state is None
        else _refill(state, now=now, capacity=capacity, refill_rate=refill_rate)
    )

    if current.tokens + _EPSILON >= cost:
        next_tokens = current.tokens if dry_run else current.tokens - cost
        next_state = TokenBucketState(tokens=next_tokens, last_refill=now)
        remaining = _remaining(next_tokens)
        used = max(0, math.ceil(capacity - next_tokens - _EPSILON))
        result = AlgorithmResult(
            allowed=True,
            remaining=remaining,
            used=min(used, int(capacity)),
            reset_at=_reset_at(next_tokens, now=now, capacity=capacity, refill_rate=refill_rate),
            retry_after=None,
        )
        return next_state, result

    retry_after = (cost - current.tokens) / refill_rate
    remaining = _remaining(current.tokens)
    used = max(0, math.ceil(capacity - current.tokens - _EPSILON))
    result = AlgorithmResult(
        allowed=False,
        remaining=remaining,
        used=min(used, int(capacity)),
        reset_at=_reset_at(current.tokens, now=now, capacity=capacity, refill_rate=refill_rate),
        retry_after=retry_after,
    )
    return current, result


def peek_token_bucket(
    state: TokenBucketState | None,
    *,
    now: float,
    capacity: float,
    refill_rate: float,
) -> tuple[TokenBucketState, AlgorithmResult]:
    """Refill and report remaining tokens without consuming."""
    current = (
        TokenBucketState(tokens=capacity, last_refill=now)
        if state is None
        else _refill(state, now=now, capacity=capacity, refill_rate=refill_rate)
    )
    remaining = _remaining(current.tokens)
    used = max(0, math.ceil(capacity - current.tokens - _EPSILON))
    retry_after = None if remaining > 0 else (1.0 / refill_rate)
    result = AlgorithmResult(
        allowed=remaining > 0,
        remaining=remaining,
        used=min(used, int(capacity)),
        reset_at=_reset_at(current.tokens, now=now, capacity=capacity, refill_rate=refill_rate),
        retry_after=retry_after,
    )
    return current, result
