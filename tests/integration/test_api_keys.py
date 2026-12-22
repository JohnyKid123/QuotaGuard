"""API key issuance, authentication, and revocation tests."""

from __future__ import annotations

from fastapi import FastAPI
from httpx import AsyncClient

from quotaguard.storage.hashing import hash_api_key


async def _create_policy(client: AsyncClient) -> str:
    response = await client.post(
        "/api/v1/policies",
        json={
            "name": "keys-policy",
            "algorithm": "fixed_window",
            "limit": 5,
            "window_seconds": 60,
        },
    )
    assert response.status_code == 201
    return str(response.json()["id"])


async def test_issue_key_returns_plaintext_once_and_stores_hash(
    client: AsyncClient, app: FastAPI
) -> None:
    policy_id = await _create_policy(client)
    created = await client.post(
        "/api/v1/keys", json={"name": "ci-bot", "policy_id": policy_id}
    )
    assert created.status_code == 201
    body = created.json()
    plaintext = body["api_key"]
    assert plaintext.startswith("qg_live_")
    assert "key_hash" not in body
    assert body["key_prefix"] == plaintext[:16]

    listed = await client.get("/api/v1/keys")
    assert listed.status_code == 200
    record = next(item for item in listed.json() if item["id"] == body["id"])
    assert "api_key" not in record
    assert "key_hash" not in record
    assert record["key_prefix"] == plaintext[:16]

    stored = await app.state.service.catalog.get_key(body["id"])
    assert stored is not None
    assert stored.key_hash == hash_api_key(plaintext)
    assert stored.key_hash != plaintext


async def test_check_with_api_key_and_revocation(client: AsyncClient) -> None:
    policy_id = await _create_policy(client)
    created = await client.post(
        "/api/v1/keys", json={"name": "edge", "policy_id": policy_id}
    )
    key_id = created.json()["id"]
    plaintext = created.json()["api_key"]

    allowed = await client.post("/api/v1/check", headers={"X-API-Key": plaintext}, json={})
    assert allowed.status_code == 200
    assert allowed.json()["allowed"] is True
    assert allowed.headers["X-RateLimit-Limit"] == "5"

    revoked = await client.delete(f"/api/v1/keys/{key_id}")
    assert revoked.status_code == 200
    assert revoked.json()["active"] is False

    denied = await client.post("/api/v1/check", headers={"X-API-Key": plaintext}, json={})
    assert denied.status_code == 401
    assert denied.json()["title"] == "Unauthorized"


async def test_invalid_api_key_is_rejected(client: AsyncClient) -> None:
    response = await client.post(
        "/api/v1/check", headers={"X-API-Key": "qg_live_not-a-real-key"}, json={}
    )
    assert response.status_code == 401
