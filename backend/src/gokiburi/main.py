from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from gokiburi.config import Settings, SourceMode
from gokiburi.knowledge_cache import KnowledgeSummary, load_profile, summarize_profile
from gokiburi.storage import SyncCache
from gokiburi.sync import SyncRequest, SyncService, SyncStatus
from gokiburi.sync_errors import ERRORS, SyncError, SyncErrorDetail


class HealthResponse(BaseModel):
    status: Literal["ok"]
    wanikani_mode: SourceMode
    generation_mode: SourceMode


def create_app(
    settings: Settings | None = None, *, wanikani_transport: httpx.BaseTransport | None = None
) -> FastAPI:
    config = Settings() if settings is None else settings
    cache = SyncCache(config.data_dir / f"gokiburi-{config.wanikani_mode}.sqlite3")
    sync = SyncService(config, cache, transport=wanikani_transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            cache.engine.dispose()

    app = FastAPI(title="gokiburi", version="0.1.0", lifespan=lifespan)

    @app.exception_handler(SyncError)
    async def sync_error_response(_: Request, error: SyncError) -> JSONResponse:
        detail = SyncErrorDetail.from_code(error.code)
        headers = {"Retry-After": str(error.retry_after)} if error.retry_after is not None else None
        return JSONResponse(
            status_code=ERRORS[error.code][0],
            content={"detail": detail.model_dump()},
            headers=headers,
        )

    @app.get("/api/v1/health")
    async def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            wanikani_mode=config.wanikani_mode,
            generation_mode=config.generation_mode,
        )

    @app.get("/api/v1/sync/status")
    def sync_status() -> SyncStatus:
        return sync.status()

    @app.post("/api/v1/sync")
    def manual_sync(request: SyncRequest | None = None) -> SyncStatus:
        return sync.sync(full=request.full if request is not None else False)

    @app.get("/api/v1/knowledge/summary")
    def knowledge_summary() -> KnowledgeSummary:
        profile = load_profile(cache)
        if profile is None:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "knowledge_profile_missing",
                    "message": "Sync WaniKani to build a knowledge profile.",
                },
            )
        return summarize_profile(profile, config.wanikani_mode)

    return app

