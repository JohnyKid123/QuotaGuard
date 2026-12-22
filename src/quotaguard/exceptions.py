"""Domain errors mapped to RFC 7807 responses."""

from __future__ import annotations


class QuotaGuardError(Exception):
    """Base application error."""

    status_code = 400
    title = "Bad Request"
    type_slug = "bad-request"

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(QuotaGuardError):
    status_code = 404
    title = "Not Found"
    type_slug = "not-found"


class ConflictError(QuotaGuardError):
    status_code = 409
    title = "Conflict"
    type_slug = "conflict"


class UnauthorizedError(QuotaGuardError):
    status_code = 401
    title = "Unauthorized"
    type_slug = "unauthorized"


class ForbiddenError(QuotaGuardError):
    status_code = 403
    title = "Forbidden"
    type_slug = "forbidden"


class RateLimitExceeded(QuotaGuardError):
    status_code = 429
    title = "Too Many Requests"
    type_slug = "rate-limit-exceeded"

    def __init__(self, detail: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(detail)
        self.headers = headers or {}
