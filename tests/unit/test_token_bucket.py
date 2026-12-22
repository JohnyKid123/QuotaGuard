"""Deterministic token-bucket algorithm tests."""

from __future__ import annotations

import pytest

from quotaguard.algorithms.token_bucket import (
    TokenBucketState,
    evaluate_token_bucket,
    peek_token_bucket,
)
from quotaguard.clock import FakeClock


def test_burst_allows_capacity_then_denies() -> None:
    clock = FakeClock(start=100.0)
    state: TokenBucketState | None = None
    capacity = 3.0
    rate = 1.0

    for expected_remaining in (2, 1, 0):
        state, result = evaluate_token_bucket(
            state, now=clock.time(), capacity=capacity, refill_rate=rate, cost=1
        )
        assert result.allowed is True
        assert result.remaining == expected_remaining

    _, denied = evaluate_token_bucket(
        state, now=clock.time(), capacity=capacity, refill_rate=rate, cost=1
    )
    assert denied.allowed is False
    assert denied.remaining == 0
    assert denied.retry_after == pytest.approx(1.0)


def test_steady_refill_restores_tokens() -> None:
    clock = FakeClock(start=0.0)
    state, _ = evaluate_token_bucket(
        None, now=clock.time(), capacity=2.0, refill_rate=1.0, cost=2
    )
    clock.advance(0.5)
    _, denied = evaluate_token_bucket(
        state, now=clock.time(), capacity=2.0, refill_rate=1.0, cost=1
    )
    assert denied.allowed is False
    assert denied.retry_after == pytest.approx(0.5)

    clock.advance(0.5)
    _, allowed = evaluate_token_bucket(
        state, now=clock.time(), capacity=2.0, refill_rate=1.0, cost=1
    )
    assert allowed.allowed is True
    assert allowed.remaining == 0


def test_partial_cost_and_fractional_precision() -> None:
    clock = FakeClock(start=10.0)
    state, first = evaluate_token_bucket(
        None, now=clock.time(), capacity=5.0, refill_rate=2.0, cost=1.5
    )
    assert first.allowed is True
    assert state.tokens == pytest.approx(3.5)

    clock.advance(0.25)
    _, denied = evaluate_token_bucket(
        state, now=clock.time(), capacity=5.0, refill_rate=2.0, cost=4.1
    )
    # 3.5 + 0.5 refill = 4.0 tokens; 4.1 requested.
    assert denied.allowed is False
    assert denied.retry_after == pytest.approx(0.05)


def test_retry_after_matches_missing_tokens() -> None:
    state = TokenBucketState(tokens=0.25, last_refill=50.0)
    _, result = evaluate_token_bucket(
        state, now=50.0, capacity=10.0, refill_rate=2.0, cost=1.0
    )
    assert result.allowed is False
    assert result.retry_after == pytest.approx(0.375)


def test_dry_run_does_not_consume() -> None:
    state, preview = evaluate_token_bucket(
        None, now=1.0, capacity=2.0, refill_rate=1.0, cost=1.0, dry_run=True
    )
    assert preview.allowed is True
    assert state.tokens == pytest.approx(2.0)
    _, peek = peek_token_bucket(state, now=1.0, capacity=2.0, refill_rate=1.0)
    assert peek.remaining == 2
