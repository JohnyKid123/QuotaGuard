"""Standard rate-limit response headers."""

from __future__ import annotations

import math

from quotaguard.domain.models import CheckDecision, QuotaSnapshot


def rate_limit_headers(decision: CheckDecision | QuotaSnapshot) -> dict[str, str]:
    """Build RFC-style ``X-RateLimit-*`` headers and ``Retry-After`` when denied."""
    headers = {
        "X-RateLimit-Limit": str(decision.limit),
        "X-RateLimit-Remaining": str(decision.remaining),
        "X-RateLimit-Reset": str(math.ceil(decision.reset_at)),
    }
    retry_after = decision.retry_after
    allowed = getattr(decision, "allowed", True)
    if retry_after is not None and (not allowed or retry_after > 0 and decision.remaining == 0):
        headers["Retry-After"] = str(max(1, math.ceil(retry_after)))
    return headers
