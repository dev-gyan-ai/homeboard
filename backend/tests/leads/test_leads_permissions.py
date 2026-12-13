"""S1-003 AC8: only `leads.manage` (Owner, Project Manager) reaches leads, at the route and in
every service function; the salesperson must be a teammate in the caller's organization."""

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.leads import service as leads
from app.modules.leads.models import Lead
from app.modules.leads.options import LeadStatus
from app.modules.leads.schemas import (
    LeadContactIn,
    LeadCreate,
    LeadFilters,
    LeadStatusChangeIn,
    LeadUpdate,
    NewContactIn,
)
from tests.leads.leadkit import LEADS, client_for, fields_of, lead, member, new_org


def _routes(lead_id: UUID) -> list[tuple[str, str, dict[str, Any] | None]]:
    new_body = {"contacts": [{"new_contact": {"name": "Perm Test"}, "is_primary": True}]}
    return [
        ("GET", LEADS, None),
        ("POST", LEADS, new_body),
        ("GET", f"{LEADS}/{lead_id}", None),
        ("PATCH", f"{LEADS}/{lead_id}", {"notes": "x"}),
        ("POST", f"{LEADS}/{lead_id}/status", {"status": "contacted"}),
        ("POST", f"{LEADS}/{lead_id}/acknowledge", None),
        ("DELETE", f"{LEADS}/{lead_id}", None),  # last: it archives the lead
    ]


@pytest.mark.parametrize("role", [Role.OWNER, Role.PROJECT_MANAGER])
async def test_owner_and_pm_reach_every_route(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    org = await new_org(db_session, settings)
    user, _ = await member(db_session, settings, org, role)
    target = await lead(db_session, org.ctx)
    async with await client_for(app, db_session, user.id, org.id) as c:
        for method, url, body in _routes(target.id):
            response = await c.request(method, url, json=body)
            assert response.is_success, (method, url, response.status_code, response.text)


@pytest.mark.parametrize("role", [Role.OFFICE, Role.FIELD, Role.CLIENT, Role.SUB])
async def test_other_roles_get_403_on_every_route(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    org = await new_org(db_session, settings)
    user, _ = await member(db_session, settings, org, role)
    target = await lead(db_session, org.ctx, title="Untouched")
    before = await leads.get_lead(db_session, org.ctx, target.id)
    async with await client_for(app, db_session, user.id, org.id) as c:
        for method, url, body in _routes(target.id):
            response = await c.request(method, url, json=body)
            assert response.status_code == 403, (method, url, response.status_code)
            assert response.json()["error"]["code"] == "permission_denied"
            assert str(target.id) not in response.text
    assert await leads.get_lead(db_session, org.ctx, target.id) == before
    count = await db_session.scalar(
        select(func.count()).select_from(Lead).where(Lead.organization_id == org.id)
    )
    assert count == 1


async def test_non_member_gets_404_and_anonymous_401(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    outsider = await new_org(db_session, settings)
    async with await client_for(app, db_session, outsider.owner.id, org.id) as c:
        assert (await c.get(LEADS)).status_code == 404
    from tests.helpers.client import ApiClient

    async with ApiClient(app) as anon:
        response = await anon.get(LEADS, headers={"X-Organization-Id": str(org.id)})
    assert response.status_code == 401


ServiceCall = Callable[[AsyncSession, TenantContext, UUID], Awaitable[Any]]

SERVICE_CALLS: dict[str, ServiceCall] = {
    "list_leads": lambda db, ctx, _id: leads.list_leads(db, ctx, LeadFilters()),
    "get_lead": lambda db, ctx, lead_id: leads.get_lead(db, ctx, lead_id),
    "create_lead": lambda db, ctx, _id: leads.create_lead(
        db,
        ctx,
        LeadCreate(contacts=[LeadContactIn(new_contact=NewContactIn(name="X"), is_primary=True)]),
    ),
    "update_lead": lambda db, ctx, lead_id: leads.update_lead(
        db, ctx, lead_id, LeadUpdate(notes="x")
    ),
    "change_status": lambda db, ctx, lead_id: leads.change_status(
        db, ctx, lead_id, LeadStatusChangeIn(status=LeadStatus.WON)
    ),
    "archive_lead": lambda db, ctx, lead_id: leads.archive_lead(db, ctx, lead_id),
    "acknowledge_lead": lambda db, ctx, lead_id: leads.acknowledge_lead(db, ctx, lead_id),
    "list_status_history": lambda db, ctx, lead_id: leads.list_status_history(db, ctx, lead_id),
    "get_lead_brief": lambda db, ctx, lead_id: leads.get_lead_brief(db, ctx, lead_id),
    "get_lead_briefs": lambda db, ctx, lead_id: leads.get_lead_briefs(db, ctx, [lead_id]),
}


@pytest.mark.parametrize("role", [Role.OFFICE, Role.FIELD, Role.CLIENT, Role.SUB])
@pytest.mark.parametrize("name", sorted(SERVICE_CALLS))
async def test_service_requires_leads_manage(
    db_session: AsyncSession, settings: Settings, role: Role, name: str
) -> None:
    org = await new_org(db_session, settings)
    _, ctx = await member(db_session, settings, org, role)
    target = await lead(db_session, org.ctx)
    with pytest.raises(PermissionDeniedError):
        await SERVICE_CALLS[name](db_session, ctx, target.id)
    assert (await leads.get_lead(db_session, org.ctx, target.id)).status == "new"


async def test_salesperson_must_be_a_teammate(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """Another org's user, a Client or Sub member, or an unknown id: 422 on
    `body.salesperson_user_id`, nothing saved. Field and Office teammates are fine."""
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings)
    client_user, _ = await member(db_session, settings, org, Role.CLIENT)
    sub_user, _ = await member(db_session, settings, org, Role.SUB)
    field_user, _ = await member(db_session, settings, org, Role.FIELD, name="Fiona Field")

    def body(salesperson: UUID) -> dict[str, Any]:
        return {
            "contacts": [{"new_contact": {"name": "Somebody"}, "is_primary": True}],
            "salesperson_user_id": str(salesperson),
        }

    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        for bad in (other.owner.id, client_user.id, sub_user.id, uuid4()):
            response = await c.post(LEADS, json=body(bad))
            assert response.status_code == 422, response.text
            assert fields_of(response.json()) == ["body.salesperson_user_id"]
        count = await db_session.scalar(
            select(func.count()).select_from(Lead).where(Lead.organization_id == org.id)
        )
        assert count == 0
        ok = await c.post(LEADS, json=body(field_user.id))
    assert ok.status_code == 201
    assert ok.json()["salesperson"] == {"id": str(field_user.id), "display_name": "Fiona Field"}


async def test_former_salesperson_is_kept_on_unrelated_edits(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """A salesperson who left the team still shows by name, and editing other fields (or
    re-sending the same salesperson) doesn't fail; picking them anew does."""
    from app.modules.orgs import service as orgs

    org = await new_org(db_session, settings)
    leaver, _ = await member(db_session, settings, org, Role.PROJECT_MANAGER, name="Leo Leaver")
    target = await lead(db_session, org.ctx, salesperson_user_id=leaver.id)
    membership = await orgs.get_team_member(db_session, org.ctx, leaver.id)
    assert membership is not None
    await orgs.remove_member(db_session, org.ctx, membership_id=membership.id)
    other = await lead(db_session, org.ctx)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        shown = await c.get(f"{LEADS}/{target.id}")
        assert shown.json()["salesperson"] == {"id": str(leaver.id), "display_name": "Leo Leaver"}
        same = await c.patch(
            f"{LEADS}/{target.id}",
            json={"notes": "x", "salesperson_user_id": str(leaver.id)},
        )
        assert same.status_code == 200
        picked = await c.patch(f"{LEADS}/{other.id}", json={"salesperson_user_id": str(leaver.id)})
        assert picked.status_code == 422
        cleared = await c.patch(f"{LEADS}/{target.id}", json={"salesperson_user_id": None})
    assert cleared.json()["salesperson"] is None


async def test_status_move_foreign_lead_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """S1-004 AC9: moving another organization's lead (the board's move request) answers 404
    and changes nothing, even though the caller may manage leads in their own organization."""
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings)
    target = await lead(db_session, other.ctx)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        for status in ("won", "lost"):
            response = await c.post(f"{LEADS}/{target.id}/status", json={"status": status})
            assert response.status_code == 404, response.text
        listed = (await c.get(LEADS, params={"status": ["new"]})).json()
    assert listed["total_count"] == 0
    assert (await leads.get_lead(db_session, other.ctx, target.id)).status == "new"
