"""Rate-limit check endpoints.

Decision mode (default): ``POST /api/v1/check`` always returns HTTP 200 with an
``allowed`` flag so gateways can inspect the decision.

Enforce mode: pass ``?enforce=true`` to receive HTTP 429 when the request is
denied. Both modes set ``X-RateLimit-*`` headers and ``Retry-After`` on deny.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Query, Response

from quotaguard.api.deps import ServiceDep
from quotaguard.api.headers import rate_limit_headers
from quotaguard.api.schemas import (
    BatchCheckBody,
    BatchCheckResponse,
    CheckBody,
    CheckDecisionResponse,
)
from quotaguard.domain.models import CheckDecision, CheckRequest
from quotaguard.exceptions import QuotaGuardError, RateLimitExceeded

router = APIRouter(prefix="/api/v1", tags=["check"])


def _to_response(decision: CheckDecision) -> CheckDecisionResponse:
    return CheckDecisionResponse.model_validate(decision.model_dump())


async def _resolve_check_request(
    *,
    service: ServiceDep,
    body: CheckBody,
    api_key: str | None,
) -> CheckRequest:
    if api_key:
        subject, policy = await service.authenticate_api_key(api_key)
        return CheckRequest(
            subject=body.subject or subject,
            policy_id=policy.id,
            cost=body.cost,
            dry_run=body.dry_run,
        )
    if not body.subject or not body.policy_id:
        raise QuotaGuardError("provide X-API-Key or both subject and policy_id")
    return CheckRequest(
        subject=body.subject,
        policy_id=body.policy_id,
        cost=body.cost,
        dry_run=body.dry_run,
    )


@router.post("/check", response_model=CheckDecisionResponse)
async def check_quota(
    body: CheckBody,
    response: Response,
    service: ServiceDep,
    x_api_key: Annotated[str | None, Header()] = None,
    enforce: Annotated[bool, Query()] = False,
) -> CheckDecisionResponse:
    request = await _resolve_check_request(service=service, body=body, api_key=x_api_key)
    decision = await service.check(request)
    headers = rate_limit_headers(decision)
    for key, value in headers.items():
        response.headers[key] = value
    if enforce and not decision.allowed:
        raise RateLimitExceeded("rate limit exceeded", headers=headers)
    return _to_response(decision)


@router.post("/check/batch", response_model=BatchCheckResponse)
async def check_quota_batch(
    body: BatchCheckBody, service: ServiceDep
) -> BatchCheckResponse:
    requests = [
        CheckRequest(
            subject=item.subject,
            policy_id=item.policy_id,
            cost=item.cost,
            dry_run=item.dry_run,
        )
        for item in body.checks
    ]
    decisions = await service.check_many(requests)
    return BatchCheckResponse(results=[_to_response(decision) for decision in decisions])
