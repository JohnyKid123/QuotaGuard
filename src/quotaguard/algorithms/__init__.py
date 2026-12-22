"""Deterministic rate-limiting algorithms."""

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

__all__ = [
    "AlgorithmResult",
    "FixedWindowState",
    "SlidingWindowState",
    "TokenBucketState",
    "evaluate_fixed_window",
    "evaluate_sliding_window",
    "evaluate_token_bucket",
    "peek_fixed_window",
    "peek_sliding_window",
    "peek_token_bucket",
]
