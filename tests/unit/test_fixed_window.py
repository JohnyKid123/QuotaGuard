"""Deterministic fixed-window counter tests."""

from __future__ import annotations

from quotaguard.algorithms.fixed_window import evaluate_fixed_window, window_start_for
from quotaguard.clock import FakeClock


def test_window_alignment() -> None:
    assert window_start_for(1_700_000_005.0, 10.0) == 1_700_000_000.0
    assert window_start_for(1_700_000_010.0, 10.0) == 1_700_000_010.0


def test_window_rollover_resets_counter() -> None:
    clock = FakeClock(start=1_700_000_000.0)
    state, first = evaluate_fixed_window(
        None, now=clock.time(), limit=2, window_seconds=10.0, cost=1
    )
    state, second = evaluate_fixed_window(
        state, now=clock.time(), limit=2, window_seconds=10.0, cost=1
    )
    _, denied = evaluate_fixed_window(
        state, now=clock.time(), limit=2, window_seconds=10.0, cost=1
    )
    assert first.allowed and second.allowed
    assert denied.allowed is False
    assert denied.retry_after == 10.0
    assert denied.reset_at == 1_700_000_010.0

    clock.set(1_700_000_010.0)
    _, recovered = evaluate_fixed_window(
        state, now=clock.time(), limit=2, window_seconds=10.0, cost=1
    )
    assert recovered.allowed is True
    assert recovered.remaining == 1
    assert recovered.reset_at == 1_700_000_020.0


def test_dry_run_does_not_increment() -> None:
    state, preview = evaluate_fixed_window(
        None, now=1_700_000_000.0, limit=1, window_seconds=60.0, cost=1, dry_run=True
    )
    assert preview.allowed is True
    assert state.count == 0
