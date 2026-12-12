"""S1-001 shared helper: `require_any_permission` and `TenantContext.has_any/require_any`."""

import uuid
from typing import Annotated

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.core.permissions import Perm, Role, require_any_permission
from app.core.tenancy import TenantContext
from tests.factories import add_member, make_org, make_user
from tests.helpers.auth import signed_in_client


def _ctx(*perms: Perm) -> TenantContext:
    return TenantContext(
        organization_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        session_id=uuid.uuid4(),
        membership_id=uuid.uuid4(),
        role=Role.FIELD,
        permissions=frozenset(p.value for p in perms),
    )


def test_has_any_and_require_any() -> None:
    ctx = _ctx(Perm.PROJECTS_VIEW_ASSIGNED)
    assert ctx.has_any(Perm.PROJECTS_VIEW_ALL, Perm.PROJECTS_VIEW_ASSIGNED)
    assert not ctx.has_any(Perm.PROJECTS_VIEW_ALL, Perm.LEADS_MANAGE)
    assert not ctx.has_any()
    ctx.require_any(Perm.PROJECTS_VIEW_ALL, Perm.PROJECTS_VIEW_ASSIGNED)
    with pytest.raises(PermissionDeniedError):
        ctx.require_any(Perm.PROJECTS_VIEW_ALL)
    with pytest.raises(PermissionDeniedError):
        ctx.require_any()


def test_requires_at_least_one_permission() -> None:
    with pytest.raises(ValueError, match="at least one"):
        require_any_permission()


@pytest.mark.parametrize(
    ("role", "status"),
    [
        (Role.OWNER, 200),
        (Role.OFFICE, 200),  # view_all
        (Role.FIELD, 200),  # view_assigned
        (Role.CLIENT, 403),
        (Role.SUB, 403),
    ],
)
async def test_dependency_through_a_route(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role, status: int
) -> None:
    @app.get("/api/v1/_probe/any")
    async def probe(
        ctx: Annotated[
            TenantContext,
            require_any_permission(Perm.PROJECTS_VIEW_ALL, Perm.PROJECTS_VIEW_ASSIGNED),
        ],
    ) -> dict[str, str]:
        return {"role": ctx.role.value}

    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    user = owner
    if role != Role.OWNER:
        user = await make_user(db_session, settings)
        await add_member(db_session, org.id, user, role)
    async with await signed_in_client(app, db_session, user.id, org_id=org.id) as c:
        response = await c.get("/api/v1/_probe/any")
        other = await c.get("/api/v1/_probe/any", headers={"X-Organization-Id": str(uuid.uuid4())})
    assert response.status_code == status
    assert other.status_code == 404  # non-members still get 404, never 403
