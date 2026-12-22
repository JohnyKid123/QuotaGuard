"""Health and metrics exposition tests."""

from __future__ import annotations

from httpx import AsyncClient


async def test_health_reports_memory_backend(client: AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["storage"]["backend"] == "memory"
    assert body["storage"]["ok"] is True
    assert body["catalog"]["ok"] is True


async def test_metrics_json_and_prometheus_reflect_checks(client: AsyncClient) -> None:
    created = await client.post(
        "/api/v1/policies",
        json={
            "name": "metrics",
            "algorithm": "fixed_window",
            "limit": 1,
            "window_seconds": 60,
        },
    )
    policy_id = created.json()["id"]
    await client.post("/api/v1/check", json={"subject": "m1", "policy_id": policy_id})
    denied = await client.post(
        "/api/v1/check", json={"subject": "m1", "policy_id": policy_id}
    )
    assert denied.json()["allowed"] is False

    json_metrics = await client.get("/metrics")
    assert json_metrics.status_code == 200
    payload = json_metrics.json()
    assert payload["allowed_total"] == 1
    assert payload["denied_total"] == 1
    assert payload["checks_total"] == 2
    assert payload["by_policy"][policy_id]["denied"] == 1
    assert payload["top_throttled_keys"][0]["subject"] == "m1"
    assert payload["latency_ms"]["count"] == 2

    prom = await client.get("/metrics", params={"format": "prometheus"})
    assert prom.status_code == 200
    assert "text/plain" in prom.headers["content-type"]
    text = prom.text
    assert "quotaguard_allowed_total 1" in text
    assert "quotaguard_denied_total 1" in text
    assert f'policy_id="{policy_id}"' in text

    accept = await client.get("/metrics", headers={"Accept": "text/plain"})
    assert "quotaguard_checks_total 2" in accept.text
