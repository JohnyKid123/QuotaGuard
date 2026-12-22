"""Drop-in FastAPI middleware that enforces QuotaGuard decisions.

Example::

    from fastapi import FastAPI
    from quotaguard.middleware import QuotaGuardMiddleware

    app = FastAPI()
    app.add_middleware(
        QuotaGuardMiddleware,
        checker=my_async_checker,  # returns a CheckDecision
    )
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from quotaguard.api.errors import problem_body
from quotaguard.api.headers import rate_limit_headers
from quotaguard.domain.models import CheckDecision

Checker = Callable[[Request], Awaitable[CheckDecision | None]]


class QuotaGuardMiddleware(BaseHTTPMiddleware):
    """Reject requests with HTTP 429 when the injected checker denies quota.

    ``checker`` may return ``None`` to skip rate limiting for a given request
    (for example health checks). Denied requests never reach the route handler.
    """

    def __init__(
        self,
        app: ASGIApp,
        checker: Checker,
        *,
        skip_paths: set[str] | None = None,
    ) -> None:
        super().__init__(app)
        self._checker = checker
        self._skip_paths = skip_paths or {"/health", "/metrics"}

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path in self._skip_paths:
            return await call_next(request)

        decision = await self._checker(request)
        if decision is None:
            return await call_next(request)

        headers = rate_limit_headers(decision)
        if not decision.allowed:
            body = problem_body(
                type_slug="rate-limit-exceeded",
                title="Too Many Requests",
                status=429,
                detail="rate limit exceeded",
                instance=str(request.url.path),
            )
            return JSONResponse(
                status_code=429,
                content=body,
                headers=headers,
                media_type="application/problem+json",
            )

        response = await call_next(request)
        for key, value in headers.items():
            response.headers[key] = value
        return response
