"""Read-only quota inspection."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Query, Response

from quotaguard.api.deps import ServiceDep
from quotaguard.api.headers import rate_limit_headers
from quotaguard.api.schemas import QuotaResponse
from quotaguard.exceptions import QuotaGuardError

router = APIRouter(prefix="/api/v1/quotas", tags=["quotas"])


@router.get("/{subject}", response_model=QuotaResponse)
async def inspect_quota(
    subject: str,
    response: Response,
    service: ServiceDep,
    policy_id: Annotated[str | None, Query()] = None,
    x_api_key: Annotated[str | None, Header()] = None,
) -> QuotaResponse:
    resolved_policy_id = policy_id
    resolved_subject = subject
    if x_api_key:
        key_subject, policy = await service.authenticate_api_key(x_api_key)
        resolved_policy_id = policy.id
        if subject in {"me", "self"}:
            resolved_subject = key_subject
    if not resolved_policy_id:
        raise QuotaGuardError("policy_id query parameter or X-API-Key is required")
    snapshot = await service.inspect(subject=resolved_subject, policy_id=resolved_policy_id)
    for key, value in rate_limit_headers(snapshot).items():
        response.headers[key] = value
    return QuotaResponse.model_validate(snapshot.model_dump())
