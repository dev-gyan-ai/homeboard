"""S1-005 AC8: only `leads.manage` (Owner, Project Manager) reaches activities and follow-ups, at
the route and in every service function."""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.leads.activity import service as activity
from app.modules.leads.activity.models import LeadActivity, LeadFollowUp
from app.modules.leads.activity.schemas import ActivityCreate, ActivityUpdate, FollowUpSet
from app.modules.orgs import service as orgs
from tests.leads.activity.kit import (
    ACTIVITIES,
    FOLLOW_UPS,
    activities_url,
    follow_up_url,
    timeline_url,
)
from tests.leads.leadkit import client_for, lead, member, new_org


def _routes(
    lead_id: UUID, activity_id: UUID, follow_up_id: UUID, due: str
) -> list[tuple[str, str, dict[str, Any] | None]]:
    return [
        ("GET", timeline_url(lead_id), None),
        ("POST", activities_url(lead_id), {"kind": "note", "body": "x"}),
        ("GET", f"{ACTIVITIES}/{activity_id}", None),
        ("PATCH", f"{ACTIVITIES}/{activity_id}", {"body": "y"}),
        ("GET", follow_up_url(lead_id), None),
        ("GET", FOLLOW_UPS, None),
        ("GET", f"{FOLLOW_UPS}/{follow_up_id}", None),
        ("POST", f"{FOLLOW_UPS}/{follow_up_id}/complete", None),
        ("PUT", follow_up_url(lead_id), {"due_on": due}),
        ("DELETE", f"{FOLLOW_UPS}/{{new}}", None),  # clears the follow-up set just above
        ("DELETE", f"{ACTIVITIES}/{activity_id}", None),
    ]


async def _fixture(db: AsyncSession, ctx: TenantContext) -> tuple[UUID, UUID, UUID, str]:
    target = await lead(db, ctx)
    note = await activity.add_activity(db, ctx, target.id, ActivityCreate(kind="note", body="n"))
    today = await orgs.org_today(db, ctx)
    fu = await activity.set_follow_up(db, ctx, target.id, FollowUpSet(due_on=today))
    return target.id, note.id, fu.id, today.isoformat()


@pytest.mark.parametrize("role", [Role.OWNER, Role.PROJECT_MANAGER])
async def test_owner_and_pm_reach_every_route(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    org = await new_org(db_session, settings)
    user, ctx = await member(db_session, settings, org, role)
    lead_id, activity_id, follow_up_id, due = await _fixture(db_session, ctx)
    new_id = ""
    async with await client_for(app, db_session, user.id, org.id) as c:
        for method, url, body in _routes(lead_id, activity_id, follow_up_id, due):
            response = await c.request(method, url.replace("{new}", new_id), json=body)
            assert response.is_success, (method, url, response.status_code, response.text)
            if method == "PUT":
                new_id = response.json()["id"]


@pytest.mark.parametrize("role", [Role.OFFICE, Role.FIELD, Role.CLIENT, Role.SUB])
async def test_other_roles_get_403_on_every_route(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    org = await new_org(db_session, settings)
    user, _ = await member(db_session, settings, org, role)
    lead_id, activity_id, follow_up_id, due = await _fixture(db_session, org.ctx)
    async with await client_for(app, db_session, user.id, org.id) as c:
        for method, url, body in _routes(lead_id, activity_id, follow_up_id, due):
            response = await c.request(method, url.replace("{new}", str(follow_up_id)), json=body)
            assert response.status_code == 403, (method, url, response.status_code)
            assert response.json()["error"]["code"] == "permission_denied"
            assert str(lead_id) not in response.text
    activities = await db_session.scalar(
        select(func.count()).select_from(LeadActivity).where(LeadActivity.organization_id == org.id)
    )
    assert activities == 1
    statuses = list(
        (
            await db_session.execute(
                select(LeadFollowUp.status).where(LeadFollowUp.organization_id == org.id)
            )
        ).scalars()
    )
    assert statuses == ["open"]


ServiceCall = Callable[[AsyncSession, TenantContext, UUID, UUID, UUID], Awaitable[Any]]

_SERVICE_CALLS: list[tuple[str, ServiceCall]] = [
    ("list_timeline", lambda db, ctx, lid, aid, fid: activity.list_timeline(db, ctx, lid)),
    (
        "add_activity",
        lambda db, ctx, lid, aid, fid: activity.add_activity(
            db, ctx, lid, ActivityCreate(kind="note", body="x")
        ),
    ),
    ("get_activity", lambda db, ctx, lid, aid, fid: activity.get_activity(db, ctx, aid)),
    (
        "update_activity",
        lambda db, ctx, lid, aid, fid: activity.update_activity(
            db, ctx, aid, ActivityUpdate(body="y")
        ),
    ),
    ("remove_activity", lambda db, ctx, lid, aid, fid: activity.remove_activity(db, ctx, aid)),
    (
        "get_lead_follow_up",
        lambda db, ctx, lid, aid, fid: activity.get_lead_follow_up(db, ctx, lid),
    ),
    (
        "set_follow_up",
        lambda db, ctx, lid, aid, fid: activity.set_follow_up(
            db, ctx, lid, FollowUpSet(due_on=date(2099, 1, 1))
        ),
    ),
    ("get_follow_up", lambda db, ctx, lid, aid, fid: activity.get_follow_up(db, ctx, fid)),
    (
        "complete_follow_up",
        lambda db, ctx, lid, aid, fid: activity.complete_follow_up(db, ctx, fid),
    ),
    ("clear_follow_up", lambda db, ctx, lid, aid, fid: activity.clear_follow_up(db, ctx, fid)),
    (
        "list_follow_ups_due",
        lambda db, ctx, lid, aid, fid: activity.list_follow_ups_due(db, ctx, scope="all"),
    ),
    (
        "count_follow_ups_due",
        lambda db, ctx, lid, aid, fid: activity.count_follow_ups_due(db, ctx, scope="all"),
    ),
]


@pytest.mark.parametrize(("name", "call"), _SERVICE_CALLS, ids=[n for n, _ in _SERVICE_CALLS])
async def test_service_calls_require_leads_manage(
    db_session: AsyncSession, settings: Settings, name: str, call: ServiceCall
) -> None:
    org = await new_org(db_session, settings)
    _, office = await member(db_session, settings, org, Role.OFFICE)
    lead_id, activity_id, follow_up_id, _ = await _fixture(db_session, org.ctx)
    with pytest.raises(PermissionDeniedError):
        await call(db_session, office, lead_id, activity_id, follow_up_id)
