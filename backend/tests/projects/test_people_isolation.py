"""S1-009 AC8: another organization's teammates and contacts are never saved on a project, and
another organization can't read or change a project's people (404). Proofs for the scoped routes
in `tests/tenancy/sections/projects_people.py`; the removal routes (including every mix of A's
and B's project, user and contact ids) run in `tests/tenancy/test_isolation.py`."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BusinessRuleError, NotFoundError
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.contacts import service as contacts
from app.modules.contacts.schemas import ContactCreate
from app.modules.projects import service, service_people
from app.modules.projects.models import ProjectClient, ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient
from tests.projects.conftest import PROJECTS


@dataclass
class Side:
    org_id: UUID
    owner_id: UUID
    field_id: UUID
    project_id: UUID
    contact_id: UUID


@dataclass
class TwoOrgs:
    a: Side
    b: Side
    app: FastAPI
    db: AsyncSession

    async def client_a(self) -> ApiClient:
        return await signed_in_client(self.app, self.db, self.a.owner_id, org_id=self.a.org_id)


async def _side(db: AsyncSession, settings: Settings, label: str) -> Side:
    owner = await make_user(db, settings, name=f"{label} Owner")
    field = await make_user(db, settings, name=f"{label} Field")
    org = await make_org(db, owner, name=label)
    await add_member(db, org.id, field, Role.FIELD)
    ctx = await tenant_context(db, owner.id, org.id)
    project = await service.create_project(db, ctx, ProjectCreate(name=f"{label} job"))
    contact = await contacts.create_contact(
        db, ctx, ContactCreate(type="client", name=f"{label} Client")
    )
    await service_people.add_client(db, ctx, project.id, contact.id)
    await service_people.add_team_members(db, ctx, project.id, [field.id])
    return Side(org.id, owner.id, field.id, project.id, contact.id)


@pytest.fixture
async def two_orgs(app: FastAPI, db_session: AsyncSession, settings: Settings) -> TwoOrgs:
    a = await _side(db_session, settings, "A")
    b = await _side(db_session, settings, "B")
    return TwoOrgs(a, b, app, db_session)


async def _snapshot(db: AsyncSession, project_id: UUID) -> dict[str, Any]:
    team = (
        await db.scalars(
            select(ProjectTeamMember.user_id).where(ProjectTeamMember.project_id == project_id)
        )
    ).all()
    clients = (
        await db.scalars(
            select(ProjectClient.contact_id).where(ProjectClient.project_id == project_id)
        )
    ).all()
    audits = (await db.scalars(select(AuditLog.id).where(AuditLog.entity_id == project_id))).all()
    return {"team": sorted(team), "clients": sorted(clients), "audit": sorted(audits)}


def _no_b_ids(response: Any, b: Side) -> None:
    for value in (b.org_id, b.owner_id, b.field_id, b.project_id, b.contact_id):
        assert str(value) not in response.text


async def test_other_org_cannot_read_or_change_people(two_orgs: TwoOrgs) -> None:
    """A's owner on B's project: read, add team, add client, remove team, remove client are all
    404, echo none of B's ids, and change nothing of B's."""
    a, b = two_orgs.a, two_orgs.b
    before = await _snapshot(two_orgs.db, b.project_id)
    base = f"{PROJECTS}/{b.project_id}"
    async with await two_orgs.client_a() as c:
        responses = [
            await c.get(f"{base}/people"),
            await c.post(f"{base}/team", json={"user_ids": [str(a.field_id)]}),
            await c.post(f"{base}/team", json={"user_ids": [str(b.field_id)]}),
            await c.post(f"{base}/clients", json={"contact_id": str(a.contact_id)}),
            await c.post(f"{base}/clients", json={"contact_id": str(b.contact_id)}),
            await c.delete(f"{base}/team/{b.field_id}"),
            await c.delete(f"{base}/clients/{b.contact_id}"),
        ]
        own = await c.get(f"{PROJECTS}/{a.project_id}/people")
    for response in responses:
        assert response.status_code == 404, response.text
        assert response.json()["error"]["code"] == "not_found"
        _no_b_ids(response, b)
    assert await _snapshot(two_orgs.db, b.project_id) == before
    assert own.status_code == 200  # positive control


async def test_foreign_teammate_or_project_never_saved(two_orgs: TwoOrgs) -> None:
    """A adding B's users to A's project: 422 `not_a_team_member`, nothing saved on either side;
    A adding to B's project: 404."""
    a, b = two_orgs.a, two_orgs.b
    a_before = await _snapshot(two_orgs.db, a.project_id)
    b_before = await _snapshot(two_orgs.db, b.project_id)
    async with await two_orgs.client_a() as c:
        foreign_user = await c.post(
            f"{PROJECTS}/{a.project_id}/team", json={"user_ids": [str(b.field_id)]}
        )
        foreign_owner = await c.post(
            f"{PROJECTS}/{a.project_id}/team", json={"user_ids": [str(b.owner_id)]}
        )
        foreign_project = await c.post(
            f"{PROJECTS}/{b.project_id}/team", json={"user_ids": [str(a.field_id)]}
        )
    for response in (foreign_user, foreign_owner):
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "not_a_team_member"
        _no_b_ids(response, b)
    assert foreign_project.status_code == 404
    _no_b_ids(foreign_project, b)
    assert await _snapshot(two_orgs.db, a.project_id) == a_before
    assert await _snapshot(two_orgs.db, b.project_id) == b_before
    stray = await two_orgs.db.scalar(
        select(ProjectTeamMember.id).where(
            ProjectTeamMember.organization_id == a.org_id,
            ProjectTeamMember.user_id.in_([b.field_id, b.owner_id]),
        )
    )
    assert stray is None


async def test_foreign_contact_or_project_never_saved(two_orgs: TwoOrgs) -> None:
    """A linking B's contact to A's project: 404, nothing saved; A linking to B's project: 404."""
    a, b = two_orgs.a, two_orgs.b
    a_before = await _snapshot(two_orgs.db, a.project_id)
    b_before = await _snapshot(two_orgs.db, b.project_id)
    async with await two_orgs.client_a() as c:
        foreign_contact = await c.post(
            f"{PROJECTS}/{a.project_id}/clients", json={"contact_id": str(b.contact_id)}
        )
        foreign_project = await c.post(
            f"{PROJECTS}/{b.project_id}/clients", json={"contact_id": str(a.contact_id)}
        )
    for response in (foreign_contact, foreign_project):
        assert response.status_code == 404, response.text
        _no_b_ids(response, b)
    assert await _snapshot(two_orgs.db, a.project_id) == a_before
    assert await _snapshot(two_orgs.db, b.project_id) == b_before
    stray = await two_orgs.db.scalar(
        select(ProjectClient.id)
        .where(ProjectClient.contact_id == b.contact_id)
        .where(ProjectClient.organization_id == a.org_id)
    )
    assert stray is None


async def test_service_layer_rejects_foreign_ids(two_orgs: TwoOrgs) -> None:
    a, b = two_orgs.a, two_orgs.b
    ctx = await tenant_context(two_orgs.db, a.owner_id, a.org_id)
    with pytest.raises(BusinessRuleError):
        await service_people.add_team_members(two_orgs.db, ctx, a.project_id, [b.field_id])
    with pytest.raises(NotFoundError):
        await service_people.add_client(two_orgs.db, ctx, a.project_id, b.contact_id)
    with pytest.raises(NotFoundError):
        await service_people.get_people(two_orgs.db, ctx, b.project_id)
    summaries = await service_people.summaries_for(two_orgs.db, ctx, [b.project_id])
    assert summaries[b.project_id].team == []
    assert summaries[b.project_id].client_names == []
