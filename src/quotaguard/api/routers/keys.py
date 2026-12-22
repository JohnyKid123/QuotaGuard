"""API key issuance and revocation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, status

from quotaguard.api.deps import AdminDep, ServiceDep
from quotaguard.api.schemas import ApiKeyCreatedResponse, ApiKeyResponse
from quotaguard.domain.models import ApiKeyCreate, ApiKeyRecord
from quotaguard.exceptions import NotFoundError

router = APIRouter(prefix="/api/v1/keys", tags=["keys"])


def _to_response(record: ApiKeyRecord) -> ApiKeyResponse:
    return ApiKeyResponse(
        id=record.id,
        name=record.name,
        policy_id=record.policy_id,
        key_prefix=record.key_prefix,
        created_at=record.created_at,
        revoked_at=record.revoked_at,
        last_used_at=record.last_used_at,
        active=record.is_active,
    )


@router.post("", response_model=ApiKeyCreatedResponse, status_code=status.HTTP_201_CREATED)
async def create_key(
    payload: ApiKeyCreate, service: ServiceDep, _: AdminDep
) -> ApiKeyCreatedResponse:
    policy = await service.catalog.get_policy(payload.policy_id)
    if policy is None:
        raise NotFoundError(f"policy '{payload.policy_id}' was not found")
    issued = await service.catalog.issue_key(
        name=payload.name,
        policy_id=payload.policy_id,
        prefix=service.settings.api_key_prefix,
    )
    base = _to_response(issued.record)
    return ApiKeyCreatedResponse(**base.model_dump(), api_key=issued.plaintext)


@router.get("", response_model=list[ApiKeyResponse])
async def list_keys(service: ServiceDep, _: AdminDep) -> list[ApiKeyResponse]:
    records = await service.catalog.list_keys()
    return [_to_response(record) for record in records]


@router.delete("/{key_id}", response_model=ApiKeyResponse)
async def revoke_key(key_id: str, service: ServiceDep, _: AdminDep) -> ApiKeyResponse:
    record = await service.catalog.revoke_key(key_id)
    if record is None:
        raise NotFoundError(f"API key '{key_id}' was not found")
    return _to_response(record)
