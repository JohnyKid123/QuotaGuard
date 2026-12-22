"""Exact sliding-window log with per-request timestamps."""

from __future__ import annotations

from dataclasses import dataclass, field

from quotaguard.algorithms.types import AlgorithmResult


@dataclass(slots=True)
class SlidingWindowState:
    """Log of ``(timestamp, cost)`` entries still inside the active window."""

    entries: list[tuple[float, int]] = field(default_factory=list)


def _prune(
    entries: list[tuple[float, int]], *, now: float, window_seconds: float
) -> list[tuple[float, int]]:
    cutoff = now - window_seconds
    return [(ts, cost) for ts, cost in entries if ts > cutoff]


def _used(entries: list[tuple[float, int]]) -> int:
    return sum(cost for _, cost in entries)


def _reset_at(entries: list[tuple[float, int]], *, now: float, window_seconds: float) -> float:
    if not entries:
        return now
    oldest = min(ts for ts, _ in entries)
    return oldest + window_seconds


def _retry_after(
    entries: list[tuple[float, int]],
    *,
    now: float,
    window_seconds: float,
    limit: int,
    cost: int,
) -> float:
    """Seconds until enough logged cost expires to admit ``cost`` units."""
    used = _used(entries)
    need = used + cost - limit
    if need <= 0:
        return 0.0
    units: list[float] = []
    for ts, entry_cost in sorted(entries, key=lambda item: item[0]):
        units.extend([ts] * entry_cost)
    if need > len(units):
        # Cost itself exceeds the limit; the request can never succeed.
        return window_seconds
    expiry_ts = units[need - 1]
    return max(0.0, (expiry_ts + window_seconds) - now)


def evaluate_sliding_window(
    state: SlidingWindowState | None,
    *,
    now: float,
    limit: int,
    window_seconds: float,
    cost: int,
    dry_run: bool = False,
) -> tuple[SlidingWindowState, AlgorithmResult]:
    """Evaluate an exact sliding-window log check."""
    if limit < 1 or window_seconds <= 0:
        raise ValueError("limit and window_seconds must be positive")
    if cost < 1:
        raise ValueError("cost must be positive")

    raw_entries = state.entries if state is not None else []
    entries = _prune(raw_entries, now=now, window_seconds=window_seconds)
    used = _used(entries)

    if used + cost <= limit:
        next_entries = entries if dry_run else [*entries, (now, cost)]
        next_used = used if dry_run else used + cost
        remaining = max(0, limit - next_used)
        result = AlgorithmResult(
            allowed=True,
            remaining=remaining,
            used=next_used,
            reset_at=_reset_at(next_entries, now=now, window_seconds=window_seconds),
            retry_after=None,
        )
        return SlidingWindowState(entries=next_entries), result

    retry_after = _retry_after(
        entries, now=now, window_seconds=window_seconds, limit=limit, cost=cost
    )
    result = AlgorithmResult(
        allowed=False,
        remaining=max(0, limit - used),
        used=used,
        reset_at=_reset_at(entries, now=now, window_seconds=window_seconds),
        retry_after=retry_after,
    )
    return SlidingWindowState(entries=entries), result


def peek_sliding_window(
    state: SlidingWindowState | None,
    *,
    now: float,
    limit: int,
    window_seconds: float,
) -> tuple[SlidingWindowState, AlgorithmResult]:
    """Prune expired entries and report remaining quota."""
    raw_entries = state.entries if state is not None else []
    entries = _prune(raw_entries, now=now, window_seconds=window_seconds)
    used = _used(entries)
    remaining = max(0, limit - used)
    retry_after = None
    if remaining == 0 and entries:
        retry_after = _retry_after(
            entries, now=now, window_seconds=window_seconds, limit=limit, cost=1
        )
    result = AlgorithmResult(
        allowed=remaining > 0,
        remaining=remaining,
        used=used,
        reset_at=_reset_at(entries, now=now, window_seconds=window_seconds),
        retry_after=retry_after,
    )
    return SlidingWindowState(entries=entries), result
