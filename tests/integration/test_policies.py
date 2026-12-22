"""Policy CRUD and validation integration tests."""

from __future__ import annotations

from httpx import AsyncClient


async def test_policy_crud_round_trip(client: AsyncClient) -> None:
    created = await client.post(
        "/api/v1/policies",
        json={
            "name": "public-api",
            "algorithm": "token_bucket",
            "limit": 10,
            "window_seconds": 60,
            "burst_capacity": 20,
        },
    )
    assert created.status_code == 201
    policy = created.json()
    policy_id = policy["id"]
    assert policy["burst_capacity"] == 20

    listed = await client.get("/api/v1/policies")
    assert listed.status_code == 200
    assert any(item["id"] == policy_id for item in listed.json())

    fetched = await client.get(f"/api/v1/policies/{policy_id}")
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "public-api"

    patched = await client.patch(
        f"/api/v1/policies/{policy_id}", json={"limit": 15, "name": "public-api-v2"}
    )
    assert patched.status_code == 200
    assert patched.json()["limit"] == 15
    assert patched.json()["name"] == "public-api-v2"

    deleted = await client.delete(f"/api/v1/policies/{policy_id}")
    assert deleted.status_code == 204
    missing = await client.get(f"/api/v1/policies/{policy_id}")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")
    assert missing.json()["status"] == 404


async def test_policy_validation_errors(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/policies",
        json={
            "name": "",
            "algorithm": "not-an-algorithm",
            "limit": 0,
            "window_seconds": -1,
        },
    )
    assert response.status_code == 422
    body = response.json()
    assert body["title"] == "Validation Error"
    assert body["status"] == 422
    assert "errors" in body
