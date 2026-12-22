"""RFC 7807 problem responses and FastAPI exception handlers."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from quotaguard.exceptions import QuotaGuardError, RateLimitExceeded

PROBLEM_BASE = "https://quotaguard.dev/errors"


def problem_body(
    *,
    type_slug: str,
    title: str,
    status: int,
    detail: str,
    instance: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "type": f"{PROBLEM_BASE}/{type_slug}",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
    }
    if extra:
        body.update(extra)
    return body


def problem_response(
    *,
    type_slug: str,
    title: str,
    status: int,
    detail: str,
    instance: str,
    headers: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=problem_body(
            type_slug=type_slug,
            title=title,
            status=status,
            detail=detail,
            instance=instance,
            extra=extra,
        ),
        headers=headers,
        media_type="application/problem+json",
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(QuotaGuardError)
    async def quotaguard_error_handler(request: Request, exc: QuotaGuardError) -> JSONResponse:
        headers = exc.headers if isinstance(exc, RateLimitExceeded) else None
        return problem_response(
            type_slug=exc.type_slug,
            title=exc.title,
            status=exc.status_code,
            detail=exc.detail,
            instance=str(request.url.path),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return problem_response(
            type_slug="validation-error",
            title="Validation Error",
            status=422,
            detail="request validation failed",
            instance=str(request.url.path),
            extra={"errors": exc.errors()},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "request failed"
        return problem_response(
            type_slug="http-error",
            title=detail,
            status=exc.status_code,
            detail=detail,
            instance=str(request.url.path),
        )
