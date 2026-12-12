"""TenantContext resolution and the permission dependency (AC4, AC6), and the tenant log binding
reaching the `request_completed` line (S0-004 A6)."""

import json
from typing import Annotated
from uuid import uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import Perm, Role, require_permission
from app.core.tenancy import ORG_HEADER, BuilderTenant, CurrentTenant, TenantContext
from tests.factories import add_member, make_org, make_user
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient

TENANT_PATH = "/api/_test/tenant"
FINANCIALS_PATH = "/api/_test/financials"
BUILDER_PATH = "/api/_test/builder"


@pytest.fixture(autouse=True)
def _test_routes(app: FastAPI) -> None:
    @app.get(TENANT_PATH)
    async def whoami(ctx: CurrentTenant) -> dict[str, str]:
        return {"organization_id": str(ctx.organization_id), "role": ctx.role.value}

    @app.get(FINANCIALS_PATH)
    async def financials(
        ctx: Annotated[TenantContext, require_permission(Perm.FINANCIALS_VIEW)],
    ) -> dict[str, str]:
        return {"organization_id": str(ctx.organization_id)}

    @app.get(BUILDER_PATH)
    async def builder(ctx: BuilderTenant) -> dict[str, str]:
        return {"organization_id": str(ctx.organization_id)}


def _error(response: object) -> dict[str, str]:
    return response.json()["error"]  # type: ignore[attr-defined,no-any-return]


async def test_tenant_route_requires_auth(client: ApiClient) -> None:
    response = await client.get(TENANT_PATH, headers={ORG_HEADER: str(uuid4())})
    assert response.status_code == 401
    error = _error(response)
    assert error["code"] == "unauthenticated"
    assert error["request_id"] == response.headers["x-request-id"]


async def test_permission_route_anonymous_401(client: ApiClient) -> None:
    response = await client.get(FINANCIALS_PATH, headers={ORG_HEADER: str(uuid4())})
    assert response.status_code == 401


async def test_owner_passes_permission_check(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        response = await c.get(FINANCIALS_PATH)
    assert response.status_code == 200
    assert response.json() == {"organization_id": str(org.id)}


async def test_member_without_permission_gets_403(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    field = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await add_member(db_session, org.id, field, Role.FIELD)
    async with await signed_in_client(app, db_session, field.id, org_id=org.id) as c:
        response = await c.get(FINANCIALS_PATH)
        assert (await c.get(TENANT_PATH)).json()["role"] == "field"  # a member, just not allowed
    assert response.status_code == 403
    error = _error(response)
    assert error["code"] == "permission_denied"
    assert error["message"] == "You don't have permission to do this."
    assert error["request_id"] == response.headers["x-request-id"]


async def test_non_member_gets_404_not_403(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    outsider = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, outsider.id, org_id=org.id) as c:
        for path in (FINANCIALS_PATH, TENANT_PATH):
            response = await c.get(path)
            assert response.status_code == 404, path
            assert _error(response)["code"] == "not_found"


async def test_missing_header_is_400_organization_required(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, owner.id) as c:
        for headers in ({}, {ORG_HEADER: ""}, {ORG_HEADER: "   "}):
            response = await c.get(FINANCIALS_PATH, headers=headers)
            assert response.status_code == 400, headers
            assert _error(response)["code"] == "organization_required"


@pytest.mark.parametrize(
    "bad",
    [
        "not-a-uuid",
        "1" * 5000,
        b"\xe9" * 32,  # non-ASCII bytes (latin-1, as headers allow)
        "00000000-0000-0000-0000-000000000000",
        "1e10",
    ],
)
async def test_malformed_or_unknown_header_is_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings, bad: str | bytes
) -> None:
    owner = await make_user(db_session, settings)
    await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, owner.id) as c:
        response = await c.get(TENANT_PATH, headers={ORG_HEADER: bad})
    assert response.status_code == 404
    assert _error(response)["code"] == "not_found"


def test_non_ascii_digit_header_is_rejected_before_lookup() -> None:
    """`UUID()` would accept non-ASCII digits through int(); the parser refuses them."""
    from app.core.errors import NotFoundError
    from app.core.tenancy import _parse_org_id

    with pytest.raises(NotFoundError):
        _parse_org_id("\u0660" * 32)  # ARABIC-INDIC DIGIT ZERO


async def test_foreign_org_header_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """AC6: A sends B's organization ID; the session and membership decide, so it's 404 and
    nothing about B leaks."""
    user_a = await make_user(db_session, settings)
    user_b = await make_user(db_session, settings)
    await make_org(db_session, user_a, name="Alpha Homes")
    org_b = await make_org(db_session, user_b, name="Bravo Secret Remodeling")
    async with await signed_in_client(app, db_session, user_a.id, org_id=org_b.id) as c:
        response = await c.get("/api/v1/organizations/current")
    assert response.status_code == 404
    assert _error(response)["code"] == "not_found"
    assert "Bravo" not in response.text
    assert str(org_b.id) not in response.text


async def test_deleted_org_is_404_for_its_members(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    from sqlalchemy import func, update

    from app.modules.orgs.models import Organization

    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await db_session.execute(
        update(Organization).where(Organization.id == org.id).values(deleted_at=func.now())
    )
    await db_session.commit()
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        assert (await c.get(TENANT_PATH)).status_code == 404


async def test_request_completed_log_carries_org_and_user(
    app: FastAPI,
    db_session: AsyncSession,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S0-004 A6: the async dependency's binding reaches the middleware's final log line."""
    from app.core.logging import configure_logging

    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    configure_logging(settings)  # bind the JSON handler to the captured stdout
    capsys.readouterr()
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        response = await c.get(TENANT_PATH)
    assert response.status_code == 200
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    completed = [
        entry
        for entry in lines
        if entry.get("event") == "request_completed" and entry.get("path") == TENANT_PATH
    ]
    assert len(completed) == 1
    assert completed[0]["organization_id"] == str(org.id)
    assert completed[0]["user_id"] == str(owner.id)
    assert completed[0]["status"] == 200


def test_bind_tenant_to_log_adds_org_and_user(
    capsys: pytest.CaptureFixture[str], settings: Settings
) -> None:
    import structlog

    from app.core.logging import configure_logging
    from app.core.tenancy import bind_tenant_to_log

    configure_logging(settings)
    ctx = TenantContext(
        organization_id=uuid4(),
        user_id=uuid4(),
        session_id=uuid4(),
        membership_id=uuid4(),
        role=Role.OWNER,
        permissions=frozenset(),
    )
    structlog.contextvars.clear_contextvars()
    bind_tenant_to_log(ctx)
    structlog.get_logger().info("probe")
    structlog.contextvars.clear_contextvars()
    entry = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert entry["organization_id"] == str(ctx.organization_id)
    assert entry["user_id"] == str(ctx.user_id)


def test_tenant_context_require() -> None:
    from app.core.errors import PermissionDeniedError

    ctx = TenantContext(
        organization_id=uuid4(),
        user_id=uuid4(),
        session_id=uuid4(),
        membership_id=uuid4(),
        role=Role.FIELD,
        permissions=frozenset({Perm.SCHEDULE_EDIT.value}),
    )
    assert ctx.has(Perm.SCHEDULE_EDIT)
    assert not ctx.has(Perm.FINANCIALS_VIEW)
    ctx.require(Perm.SCHEDULE_EDIT)
    with pytest.raises(PermissionDeniedError):
        ctx.require(Perm.FINANCIALS_VIEW)


def test_get_tenant_context_is_async() -> None:
    """S0-004 A6: a sync dependency would lose the log binding (threadpool, copied context)."""
    import inspect

    from app.core.tenancy import get_tenant_context

    assert inspect.iscoroutinefunction(get_tenant_context)


async def test_builder_tenant_owner_200(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """S0-007 A2: `BuilderTenant` admits builder-side members."""
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, owner.id, org_id=org.id) as c:
        response = await c.get(BUILDER_PATH)
    assert response.status_code == 200
    assert response.json() == {"organization_id": str(org.id)}


@pytest.mark.parametrize("role", [Role.CLIENT, Role.SUB])
async def test_builder_tenant_client_and_sub_403(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    """S0-007 A2: Client and Sub members resolve a tenant but have no `app.access`: 403."""
    owner = await make_user(db_session, settings)
    portal_user = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await add_member(db_session, org.id, portal_user, role)
    async with await signed_in_client(app, db_session, portal_user.id, org_id=org.id) as c:
        response = await c.get(BUILDER_PATH)
        assert (await c.get(TENANT_PATH)).status_code == 200  # a member, just not a builder
    assert response.status_code == 403
    assert _error(response)["code"] == "permission_denied"


async def test_builder_tenant_outsider_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """S0-007 A2: a non-member gets 404 (existence not revealed), not 403."""
    owner = await make_user(db_session, settings)
    outsider = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    async with await signed_in_client(app, db_session, outsider.id, org_id=org.id) as c:
        response = await c.get(BUILDER_PATH)
    assert response.status_code == 404
