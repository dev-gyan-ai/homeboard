import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


async def test_openapi_served_and_all_routes_under_api(app: FastAPI, client: AsyncClient) -> None:
    spec = (await client.get("/openapi.json")).json()
    assert (await client.get("/docs")).status_code == 200
    assert {"ErrorResponse", "HealthResponse"} <= set(spec["components"]["schemas"])
    assert spec["paths"]["/api/health"]["get"]["operationId"] == "system_get_health"
    for route in app.routes:
        if isinstance(route, APIRoute):
            assert route.path.startswith("/api"), route.path


@pytest.mark.parametrize("env", ["staging", "production"])
async def test_docs_disabled_outside_local_and_test(test_settings: Settings, env: str) -> None:
    application = create_app(test_settings.model_copy(update={"app_env": env}))
    async with AsyncClient(transport=ASGITransport(app=application), base_url="http://t") as c:
        assert (await c.get("/openapi.json")).status_code == 404
        assert (await c.get("/docs")).status_code == 404


async def test_dev_routes_only_in_local(test_settings: Settings) -> None:
    for env, expected in (("test", 404), ("local", 401)):
        application = create_app(test_settings.model_copy(update={"app_env": env}))
        async with AsyncClient(transport=ASGITransport(app=application), base_url="http://t") as c:
            assert (await c.get("/api/cron/_smoke")).status_code == expected
