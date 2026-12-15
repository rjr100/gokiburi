from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from gokiburi.config import Settings, SourceMode


class HealthResponse(BaseModel):
    status: Literal["ok"]
    wanikani_mode: SourceMode
    generation_mode: SourceMode


def create_app(settings: Settings | None = None) -> FastAPI:
    config = Settings() if settings is None else settings
    app = FastAPI(title="gokiburi", version="0.1.0")

    @app.get("/api/v1/health")
    async def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            wanikani_mode=config.wanikani_mode,
            generation_mode=config.generation_mode,
        )

    return app

