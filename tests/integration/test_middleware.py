"""Drop-in FastAPI middleware integration tests."""

from __future__ import annotations

from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from quotaguard.clock import FakeClock
from quotaguard.domain.models import CheckRequest
from quotaguard.middleware import QuotaGuardMiddleware
from quotaguard.service import QuotaGuardService


async def test_middleware_returns_429_with_standard_headers(
    app: FastAPI, clock: FakeClock
) -> None:
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://qg") as admin:
            created = await admin.post(
                "/api/v1/policies",
                json={
                    "name": "mw",
                    "algorithm": "fixed_window",
                    "limit": 1,
                    "window_seconds": 30,
                },
            )
            policy_id = created.json()["id"]

        service: QuotaGuardService = app.state.service

        async def checker(request: Request):
            subject = request.headers.get("X-Client-Id", "anonymous")
            return await service.check(
                CheckRequest(subject=subject, policy_id=policy_id, cost=1, dry_run=False)
            )

        guarded = FastAPI()
        guarded.add_middleware(QuotaGuardMiddleware, checker=checker)

        @guarded.get("/demo")
        async def demo() -> dict[str, bool]:
            return {"ok": True}

        demo_transport = ASGITransport(app=guarded)
        async with AsyncClient(transport=demo_transport, base_url="http://demo") as demo_client:
            allowed = await demo_client.get("/demo", headers={"X-Client-Id": "user-1"})
            denied = await demo_client.get("/demo", headers={"X-Client-Id": "user-1"})

        assert allowed.status_code == 200
        assert allowed.json() == {"ok": True}
        assert allowed.headers["X-RateLimit-Limit"] == "1"
        assert allowed.headers["X-RateLimit-Remaining"] == "0"

        assert denied.status_code == 429
        assert denied.headers["Retry-After"]
        assert denied.headers["X-RateLimit-Remaining"] == "0"
        assert denied.json()["status"] == 429
        assert denied.json()["title"] == "Too Many Requests"

        clock.advance(30.0)
        async with AsyncClient(transport=demo_transport, base_url="http://demo") as demo_client:
            recovered = await demo_client.get("/demo", headers={"X-Client-Id": "user-1"})
        assert recovered.status_code == 200
