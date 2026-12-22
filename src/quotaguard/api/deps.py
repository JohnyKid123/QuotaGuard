"""FastAPI dependency injection helpers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, Request

from quotaguard.config import Settings
from quotaguard.exceptions import UnauthorizedError
from quotaguard.service import QuotaGuardService


def get_service(request: Request) -> QuotaGuardService:
    service = request.app.state.service
    if not isinstance(service, QuotaGuardService):
        raise RuntimeError("QuotaGuard service is not configured")
    return service


def get_settings(request: Request) -> Settings:
    settings = request.app.state.settings
    if not isinstance(settings, Settings):
        raise RuntimeError("QuotaGuard settings are not configured")
    return settings


async def require_admin(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
    x_admin_token: Annotated[str | None, Header()] = None,
) -> None:
    """Enforce the optional admin token on management endpoints."""
    expected = settings.admin_token
    if not expected:
        return
    provided: str | None = x_admin_token
    if provided is None and authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer":
            provided = token
    if provided != expected:
        raise UnauthorizedError("admin authentication required")


ServiceDep = Annotated[QuotaGuardService, Depends(get_service)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
AdminDep = Annotated[None, Depends(require_admin)]
