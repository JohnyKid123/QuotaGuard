"""End-to-end rate limiting, dry-run, quota inspection, and batch checks."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from quotaguard.clock import FakeClock


async def _policy(client: AsyncClient, algorithm: str, **overrides: object) -> str:
    payload: dict[str, object] = {
        "name": f"{algorithm}-policy",
        "algorithm": algorithm,
        "limit": 2,
        "window_seconds": 10,
        "burst_capacity": 2,
        "cost_per_request": 1,
    }
    payload.update(overrides)
    response = await client.post("/api/v1/policies", json=payload)
    assert response.status_code == 201
    return str(response.json()["id"])


@pytest.mark.parametrize("algorithm", ["token_bucket", "sliding_window", "fixed_window"])
async def test_end_to_end_limit_deny_and_recover(
    client: AsyncClient, clock: FakeClock, algorithm: str
) -> None:
    policy_id = await _policy(client, algorithm)
    subject = f"subject-{algorithm}"
    body = {"subject": subject, "policy_id": policy_id}

    first = await client.post("/api/v1/check", json=body)
    second = await client.post("/api/v1/check", json=body)
    denied = await client.post("/api/v1/check", json=body)

    assert first.status_code == 200 and first.json()["allowed"] is True
    assert second.status_code == 200 and second.json()["allowed"] is True
    assert denied.status_code == 200
    assert denied.json()["allowed"] is False
    assert denied.headers["Retry-After"]
    assert denied.headers["X-RateLimit-Remaining"] == "0"
    assert "X-RateLimit-Reset" in denied.headers

    enforced = await client.post("/api/v1/check?enforce=true", json=body)
    assert enforced.status_code == 429
    assert enforced.headers["Retry-After"]
    assert enforced.json()["status"] == 429

    clock.advance(10.0)
    recovered = await client.post("/api/v1/check", json=body)
    assert recovered.status_code == 200
    assert recovered.json()["allowed"] is True


async def test_dry_run_and_quota_inspection_do_not_consume(client: AsyncClient) -> None:
    policy_id = await _policy(client, "sliding_window", limit=1, burst_capacity=None)
    subject = "inspector"
    dry = await client.post(
        "/api/v1/check",
        json={"subject": subject, "policy_id": policy_id, "dry_run": True},
    )
    quota = await client.get(f"/api/v1/quotas/{subject}", params={"policy_id": policy_id})
    real = await client.post(
        "/api/v1/check", json={"subject": subject, "policy_id": policy_id}
    )
    assert dry.json()["allowed"] is True
    assert quota.status_code == 200
    assert quota.json()["remaining"] == 1
    assert real.json()["allowed"] is True
    assert real.json()["remaining"] == 0

    after = await client.get(f"/api/v1/quotas/{subject}", params={"policy_id": policy_id})
    assert after.json()["remaining"] == 0
    still = await client.post(
        "/api/v1/check",
        json={"subject": subject, "policy_id": policy_id, "dry_run": True},
    )
    assert still.json()["allowed"] is False
    consumed = await client.get(f"/api/v1/quotas/{subject}", params={"policy_id": policy_id})
    assert consumed.json()["used"] == 1


async def test_batch_check_endpoint(client: AsyncClient) -> None:
    policy_id = await _policy(client, "fixed_window", limit=1, burst_capacity=None)
    response = await client.post(
        "/api/v1/check/batch",
        json={
            "checks": [
                {"subject": "a", "policy_id": policy_id},
                {"subject": "a", "policy_id": policy_id},
                {"subject": "b", "policy_id": policy_id},
            ]
        },
    )
    assert response.status_code == 200
    results = response.json()["results"]
    assert [item["allowed"] for item in results] == [True, False, True]
    assert results[1]["retry_after"] is not None
