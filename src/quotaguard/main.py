"""FastAPI application factory and process entrypoint."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from redis.asyncio import Redis

from quotaguard.api.errors import register_exception_handlers
from quotaguard.api.routers import check, keys, ops, policies, quotas
from quotaguard.clock import Clock, SystemClock
from quotaguard.config import Settings
from quotaguard.domain.protocols import Catalog, RateLimitStore
from quotaguard.observability.metrics import MetricsCollector
from quotaguard.service import QuotaGuardService
from quotaguard.storage.catalog import MemoryCatalog, build_catalog
from quotaguard.storage.memory import MemoryRateLimitStore
from quotaguard.storage.redis_store import build_store


def create_app(
    settings: Settings | None = None,
    *,
    clock: Clock | None = None,
    store: RateLimitStore | None = None,
    catalog: Catalog | None = None,
    metrics: MetricsCollector | None = None,
) -> FastAPI:
    """Build a QuotaGuard application with optional test doubles."""
    resolved = settings or Settings()
    resolved_clock = clock or SystemClock()
    resolved_metrics = metrics or MetricsCollector(top_n=resolved.metrics_top_throttled)

    redis_client: Redis | None = None
    owns_redis = False
    if store is None or catalog is None:
        if resolved.storage_backend == "redis":
            redis_client = Redis.from_url(resolved.redis_url, decode_responses=True)
            owns_redis = True
        resolved_store = store or build_store(resolved, redis_client)
        resolved_catalog = catalog or build_catalog(resolved, redis_client)
    else:
        resolved_store = store
        resolved_catalog = catalog

    service = QuotaGuardService(
        settings=resolved,
        catalog=resolved_catalog,
        store=resolved_store,
        metrics=resolved_metrics,
        clock=resolved_clock,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        cleanup_task: asyncio.Task[None] | None = None
        if isinstance(resolved_store, MemoryRateLimitStore):

            async def _cleanup_loop() -> None:
                while True:
                    await asyncio.sleep(resolved.memory_cleanup_interval_seconds)
                    await resolved_store.cleanup(now=resolved_clock.time())

            cleanup_task = asyncio.create_task(_cleanup_loop())
        try:
            yield
        finally:
            if cleanup_task is not None:
                cleanup_task.cancel()
                with suppress(asyncio.CancelledError):
                    await cleanup_task
            await resolved_store.close()
            if isinstance(resolved_catalog, MemoryCatalog):
                await resolved_catalog.close()
            if owns_redis and redis_client is not None:
                await redis_client.aclose()

    app = FastAPI(
        title=resolved.app_name,
        version=resolved.app_version,
        description=(
            "Async API rate limiter and multi-tenant quota management engine. "
            "Supports token bucket, sliding window log, and fixed window algorithms "
            "with in-memory or Redis Lua storage."
        ),
        lifespan=lifespan,
        contact={"name": "QuotaGuard", "url": "https://github.com/JohnyKid123/QuotaGuard"},
        license_info={"name": "MIT", "identifier": "MIT"},
    )
    app.state.settings = resolved
    app.state.service = service
    app.state.clock = resolved_clock

    register_exception_handlers(app)
    app.include_router(ops.router)
    app.include_router(policies.router)
    app.include_router(keys.router)
    app.include_router(check.router)
    app.include_router(quotas.router)
    return app


app = create_app()
