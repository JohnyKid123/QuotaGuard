"""O(1) fixed-window counter with aligned reset timestamps."""

from __future__ import annotations

import math
from dataclasses import dataclass

from quotaguard.algorithms.types import AlgorithmResult


@dataclass(slots=True)
class FixedWindowState:
    """Counter for a single aligned window."""

    window_start: float
    count: int


def window_start_for(now: float, window_seconds: float) -> float:
    """Return the aligned start timestamp of the window containing ``now``."""
    return math.floor(now / window_seconds) * window_seconds


def _normalize(
    state: FixedWindowState | None,
    *,
    now: float,
    window_seconds: float,
) -> FixedWindowState:
    start = window_start_for(now, window_seconds)
    if state is None or state.window_start != start:
        return FixedWindowState(window_start=start, count=0)
    return FixedWindowState(window_start=state.window_start, count=state.count)


def evaluate_fixed_window(
    state: FixedWindowState | None,
    *,
    now: float,
    limit: int,
    window_seconds: float,
    cost: int,
    dry_run: bool = False,
) -> tuple[FixedWindowState, AlgorithmResult]:
    """Evaluate a fixed-window counter check."""
    if limit < 1 or window_seconds <= 0:
        raise ValueError("limit and window_seconds must be positive")
    if cost < 1:
        raise ValueError("cost must be positive")

    current = _normalize(state, now=now, window_seconds=window_seconds)
    reset_at = current.window_start + window_seconds

    if current.count + cost <= limit:
        next_count = current.count if dry_run else current.count + cost
        next_state = FixedWindowState(window_start=current.window_start, count=next_count)
        result = AlgorithmResult(
            allowed=True,
            remaining=max(0, limit - next_count),
            used=next_count,
            reset_at=reset_at,
            retry_after=None,
        )
        return next_state, result

    result = AlgorithmResult(
        allowed=False,
        remaining=max(0, limit - current.count),
        used=current.count,
        reset_at=reset_at,
        retry_after=max(0.0, reset_at - now),
    )
    return current, result


def peek_fixed_window(
    state: FixedWindowState | None,
    *,
    now: float,
    limit: int,
    window_seconds: float,
) -> tuple[FixedWindowState, AlgorithmResult]:
    """Report remaining quota for the current aligned window."""
    current = _normalize(state, now=now, window_seconds=window_seconds)
    reset_at = current.window_start + window_seconds
    remaining = max(0, limit - current.count)
    retry_after = None if remaining > 0 else max(0.0, reset_at - now)
    result = AlgorithmResult(
        allowed=remaining > 0,
        remaining=remaining,
        used=current.count,
        reset_at=reset_at,
        retry_after=retry_after,
    )
    return current, result
