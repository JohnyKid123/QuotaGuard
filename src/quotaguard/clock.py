"""Injectable clock protocol for deterministic rate-limit tests."""

from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    """Wall-clock source returning Unix timestamps in seconds."""

    def time(self) -> float:
        """Return the current Unix timestamp in seconds."""


class SystemClock:
    """Production clock backed by ``time.time``."""

    def time(self) -> float:
        return time.time()


class FakeClock:
    """Manually advanced clock for flake-free unit and integration tests."""

    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self._now = start

    def time(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("FakeClock cannot move backwards")
        self._now += seconds

    def set(self, timestamp: float) -> None:
        self._now = timestamp
