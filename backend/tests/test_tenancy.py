import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from app.core.tenancy import CurrentTenant


@pytest.fixture(autouse=True)
def _tenant_route(app: FastAPI) -> None:
    @app.get("/api/_test/tenant")
    async def whoami(ctx: CurrentTenant) -> dict[str, str]:
        return {"organization_id": str(ctx.organization_id)}


async def test_tenant_route_requires_auth(client: AsyncClient) -> None:
    response = await client.get("/api/_test/tenant")
    assert response.status_code == 401
    error = response.json()["error"]
    assert error["code"] == "unauthenticated"
    assert error["request_id"] == response.headers["x-request-id"]


def test_bind_tenant_to_log_adds_org_and_user(capsys: pytest.CaptureFixture[str]) -> None:
    import json
    from uuid import uuid4

    import structlog

    from app.core.config import Settings
    from app.core.logging import configure_logging
    from app.core.tenancy import TenantContext, bind_tenant_to_log

    configure_logging(Settings(app_env="test", database_url="postgresql://u:p@h/db"))
    ctx = TenantContext(organization_id=uuid4(), user_id=uuid4())
    structlog.contextvars.clear_contextvars()
    bind_tenant_to_log(ctx)
    structlog.get_logger().info("probe")
    structlog.contextvars.clear_contextvars()
    entry = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert entry["organization_id"] == str(ctx.organization_id)
    assert entry["user_id"] == str(ctx.user_id)
