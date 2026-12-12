import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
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


async def test_signed_in_user_without_organization_has_no_tenant(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """S0-007 resolves the organization; until then a principal alone is not a tenant."""
    from tests.factories import make_user
    from tests.helpers.auth import signed_in_client

    user = await make_user(db_session, settings)
    async with await signed_in_client(app, db_session, user.id) as signed_in:
        response = await signed_in.get("/api/_test/tenant")
    assert response.status_code == 403


def test_bind_tenant_to_log_adds_org_and_user(
    capsys: pytest.CaptureFixture[str], settings: Settings
) -> None:
    import json
    from uuid import uuid4

    import structlog

    from app.core.logging import configure_logging
    from app.core.tenancy import TenantContext, bind_tenant_to_log

    configure_logging(settings)
    ctx = TenantContext(organization_id=uuid4(), user_id=uuid4())
    structlog.contextvars.clear_contextvars()
    bind_tenant_to_log(ctx)
    structlog.get_logger().info("probe")
    structlog.contextvars.clear_contextvars()
    entry = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert entry["organization_id"] == str(ctx.organization_id)
    assert entry["user_id"] == str(ctx.user_id)
