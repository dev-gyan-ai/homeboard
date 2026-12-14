"""Dev-only fixture for the Playwright demo test (S2-014): a fresh organization with one user per
role plus a second organization, created through the services.

Guards: the app refuses to start with DEV_LOGIN=true outside APP_ENV=local (settings), the dev
router is mounted only when APP_ENV=local (app.main), and the handler re-checks the flag (404 when
off). It is hidden from OpenAPI, takes no cookies (so it sits outside the /v1 CSRF check) and
returns only user ids and throwaway example.test addresses; sign in with the dev-login shortcut.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import DbSession
from app.core.errors import NotFoundError
from app.core.ids import uuid7
from app.core.permissions import Role
from app.core.tenancy import Principal
from app.modules.auth import service as auth
from app.modules.orgs import service as orgs

FIXTURE_HEADER = "X-E2E-Fixture"  # must be sent as "1"

router = APIRouter(prefix="/v1/dev/e2e", tags=["dev"], include_in_schema=False)


class E2EUser(BaseModel):
    user_id: UUID
    email: str


class E2EUsers(BaseModel):
    owner: E2EUser
    project_manager: E2EUser
    office: E2EUser
    field: E2EUser


class E2EOrgOut(BaseModel):
    organization_id: UUID
    users: E2EUsers
    other_org_owner: E2EUser


async def _new_user(db: AsyncSession, settings: Settings, label: str, run: str) -> E2EUser:
    # "zz-" sorts after the seeded users in the dev-login list (50 users, ordered by email).
    email = f"zz-e2e+{label}-{run}@example.test"
    user = await auth.create_user(
        db, settings, email=email, name=f"E2E {label}", password=None, verified=True
    )
    return E2EUser(user_id=user.id, email=user.email)


async def _new_org(db: AsyncSession, owner: E2EUser, name: str) -> UUID:
    principal = Principal(
        user_id=owner.user_id, session_id=uuid7(), email=owner.email, email_verified=True
    )
    org = await orgs.create_organization(db, principal, name=name)
    return org.id


@router.post("/organization")
async def create_e2e_organization(
    db: DbSession,
    settings: Annotated[Settings, Depends(get_settings)],
    fixture_header: Annotated[str | None, Header(alias=FIXTURE_HEADER)] = None,
) -> E2EOrgOut:
    """Create a fresh organization (Owner, Project Manager, Office, Field) and a second one."""
    # A custom header makes the request non-simple, so a web page must pass a CORS preflight
    # (never allowed here) before it can create accounts on a developer's local stack.
    if not settings.dev_login_enabled or fixture_header != "1":
        raise NotFoundError
    run = uuid7().hex
    owner = await _new_user(db, settings, "owner", run)
    org_id = await _new_org(db, owner, f"E2E Builders {run[-12:]}")
    others: dict[str, E2EUser] = {}
    for label, role in (
        ("project_manager", Role.PROJECT_MANAGER),
        ("office", Role.OFFICE),
        ("field", Role.FIELD),
    ):
        user = await _new_user(db, settings, label, run)
        await orgs.system_add_member(db, organization_id=org_id, user_id=user.user_id, role=role)
        others[label] = user
    other_owner = await _new_user(db, settings, "other-owner", run)
    await _new_org(db, other_owner, f"E2E Other Co {run[-12:]}")
    await db.commit()
    return E2EOrgOut(
        organization_id=org_id,
        users=E2EUsers(
            owner=owner,
            project_manager=others["project_manager"],
            office=others["office"],
            field=others["field"],
        ),
        other_org_owner=other_owner,
    )
