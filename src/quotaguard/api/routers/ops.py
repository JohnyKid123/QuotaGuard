"""Health and metrics endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse

from quotaguard.api.deps import ServiceDep
from quotaguard.api.schemas import HealthResponse

router = APIRouter(tags=["ops"])


@router.get("/health", response_model=HealthResponse)
async def health(service: ServiceDep) -> HealthResponse:
    storage = await service.store.health()
    catalog = await service.catalog.health()
    ok = bool(storage.get("ok")) and bool(catalog.get("ok"))
    return HealthResponse(
        status="ok" if ok else "degraded",
        storage=storage,
        catalog=catalog,
    )


@router.get("/metrics")
async def metrics(
    request: Request,
    service: ServiceDep,
    format: Annotated[str | None, Query()] = None,
) -> Response:
    accept = request.headers.get("accept", "")
    wants_prometheus = format == "prometheus" or "text/plain" in accept
    collector = service.metrics
    if wants_prometheus:
        return PlainTextResponse(
            collector.prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )
    return JSONResponse(collector.snapshot())
