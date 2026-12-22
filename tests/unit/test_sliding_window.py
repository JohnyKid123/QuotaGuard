"""Deterministic sliding-window log tests."""

from __future__ import annotations

import pytest

from quotaguard.algorithms.sliding_window import (
    SlidingWindowState,
    evaluate_sliding_window,
    peek_sliding_window,
)
from quotaguard.clock import FakeClock


def test_exact_boundary_expiry() -> None:
    clock = FakeClock(start=0.0)
    state, first = evaluate_sliding_window(
        None, now=clock.time(), limit=1, window_seconds=10.0, cost=1
    )
    assert first.allowed is True

    clock.set(10.0)
    state, still_denied = evaluate_sliding_window(
        state, now=clock.time(), limit=1, window_seconds=10.0, cost=1
    )
    # Entry at t=0 expires when ts > now - window is false at exactly now=10
    # because prune keeps ts > cutoff, and cutoff = 0. So t=0 is expired.
    assert still_denied.allowed is True


def test_request_inside_window_is_rejected() -> None:
    clock = FakeClock(start=0.0)
    state, _ = evaluate_sliding_window(
        None, now=clock.time(), limit=1, window_seconds=10.0, cost=1
    )
    clock.set(9.999)
    _, denied = evaluate_sliding_window(
        state, now=clock.time(), limit=1, window_seconds=10.0, cost=1
    )
    assert denied.allowed is False
    assert denied.retry_after == pytest.approx(0.001)
    assert denied.reset_at == pytest.approx(10.0)


def test_burst_rejection_and_retry_after() -> None:
    clock = FakeClock(start=100.0)
    state: SlidingWindowState | None = None
    for _ in range(3):
        state, result = evaluate_sliding_window(
            state, now=clock.time(), limit=3, window_seconds=30.0, cost=1
        )
        assert result.allowed is True
        clock.advance(1.0)

    _, denied = evaluate_sliding_window(
        state, now=clock.time(), limit=3, window_seconds=30.0, cost=1
    )
    assert denied.allowed is False
    # Oldest request was at t=100, now=103, retry after 27s
    assert denied.retry_after == pytest.approx(27.0)


def test_dry_run_does_not_append() -> None:
    state, preview = evaluate_sliding_window(
        None, now=5.0, limit=2, window_seconds=10.0, cost=1, dry_run=True
    )
    assert preview.allowed is True
    assert state.entries == []
    peeked, snapshot = peek_sliding_window(state, now=5.0, limit=2, window_seconds=10.0)
    assert snapshot.remaining == 2
    assert peeked.entries == []
