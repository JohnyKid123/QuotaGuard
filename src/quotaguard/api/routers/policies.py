"""Policy management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, status

from quotaguard.api.deps import AdminDep, ServiceDep
from quotaguard.api.schemas import PolicyResponse
from quotaguard.domain.models import Policy, PolicyCreate, PolicyUpdate
from quotaguard.exceptions import ConflictError, NotFoundError

router = APIRouter(prefix="/api/v1/policies", tags=["policies"])


def _to_response(policy: Policy) -> PolicyResponse:
    return PolicyResponse.model_validate(policy.model_dump())


@router.post("", response_model=PolicyResponse, status_code=status.HTTP_201_CREATED)
async def create_policy(
    payload: PolicyCreate, service: ServiceDep, _: AdminDep
) -> PolicyResponse:
    policy = await service.catalog.create_policy(payload)
    return _to_response(policy)


@router.get("", response_model=list[PolicyResponse])
async def list_policies(service: ServiceDep, _: AdminDep) -> list[PolicyResponse]:
    policies = await service.catalog.list_policies()
    return [_to_response(policy) for policy in policies]


@router.get("/{policy_id}", response_model=PolicyResponse)
async def get_policy(policy_id: str, service: ServiceDep, _: AdminDep) -> PolicyResponse:
    policy = await service.catalog.get_policy(policy_id)
    if policy is None:
        raise NotFoundError(f"policy '{policy_id}' was not found")
    return _to_response(policy)


@router.patch("/{policy_id}", response_model=PolicyResponse)
async def update_policy(
    policy_id: str, payload: PolicyUpdate, service: ServiceDep, _: AdminDep
) -> PolicyResponse:
    policy = await service.catalog.update_policy(policy_id, payload)
    if policy is None:
        raise NotFoundError(f"policy '{policy_id}' was not found")
    return _to_response(policy)


@router.delete("/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy(policy_id: str, service: ServiceDep, _: AdminDep) -> None:
    existing = await service.catalog.get_policy(policy_id)
    if existing is None:
        raise NotFoundError(f"policy '{policy_id}' was not found")
    active_keys = await service.catalog.count_keys_for_policy(policy_id, active_only=True)
    if active_keys:
        raise ConflictError("cannot delete a policy that still has active API keys")
    await service.catalog.delete_policy(policy_id)
