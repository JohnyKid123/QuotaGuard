"""Shared fixtures for unit and integration tests."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from quotaguard.clock import FakeClock
from quotaguard.config import Settings
from quotaguard.main import create_app
from quotaguard.observability.metrics import MetricsCollector
from quotaguard.storage.catalog import MemoryCatalog
from quotaguard.storage.memory import MemoryRateLimitStore


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(start=1_700_000_000.0)


@pytest.fixture
def settings() -> Settings:
    return Settings(storage_backend="memory", admin_token=None)


@pytest.fixture
def app(clock: FakeClock, settings: Settings) -> FastAPI:
    return create_app(
        settings,
        clock=clock,
        store=MemoryRateLimitStore(),
        catalog=MemoryCatalog(),
        metrics=MetricsCollector(),
    )


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as async_client:
            yield async_client
