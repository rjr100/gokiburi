import asyncio

import httpx
from fastapi import FastAPI

from gokiburi.config import Settings
from gokiburi.main import create_app


async def fetch_health(app: FastAPI) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        return await client.get("/api/v1/health")


def test_health_defaults_to_mock(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GOKIBURI_WANIKANI_MODE", raising=False)
    monkeypatch.delenv("GOKIBURI_GENERATION_MODE", raising=False)

    response = asyncio.run(fetch_health(create_app()))

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "wanikani_mode": "mock",
        "generation_mode": "mock",
    }
    assert list(tmp_path.iterdir()) == []


def test_health_reports_configured_modes_without_secrets(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GOKIBURI_WANIKANI_MODE", raising=False)
    monkeypatch.setenv("GOKIBURI_GENERATION_MODE", "mock")
    monkeypatch.delenv("WANIKANI_API_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    (tmp_path / ".env").write_text(
        "GOKIBURI_WANIKANI_MODE=live\n"
        "GOKIBURI_GENERATION_MODE=live\n"
        "WANIKANI_API_TOKEN=example-wanikani-token\n"
        "OPENAI_API_KEY=example-openai-key\n",
        encoding="utf-8",
    )

    config = Settings()
    assert config.wanikani_api_token is not None
    assert config.openai_api_key is not None
    assert config.wanikani_api_token.get_secret_value() == "example-wanikani-token"
    assert config.openai_api_key.get_secret_value() == "example-openai-key"

    response = asyncio.run(fetch_health(create_app(config)))

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "wanikani_mode": "live",
        "generation_mode": "mock",
    }

