from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app import __version__
from app.core.db import get_engine


async def test_health_ok(client: AsyncClient) -> None:
    response = await client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert body["database"] is True


async def test_health_db_down(app: FastAPI, client: AsyncClient) -> None:
    dead: AsyncEngine = create_async_engine(
        "postgresql+asyncpg://x:x@127.0.0.1:1/x", poolclass=NullPool
    )
    app.dependency_overrides[get_engine] = lambda: dead
    try:
        response = await client.get("/api/health")
    finally:
        await dead.dispose()
    assert response.status_code == 503
    body = response.json()
    assert body["database"] is False
    assert body["status"] == "degraded"
