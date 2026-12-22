"""Shared algorithm result type."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AlgorithmResult:
    """Normalized output of a rate-limit algorithm evaluation."""

    allowed: bool
    remaining: int
    used: int
    reset_at: float
    retry_after: float | None
