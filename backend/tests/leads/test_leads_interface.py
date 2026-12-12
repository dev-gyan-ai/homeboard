"""S1-003 AC7, AC10: the leads service interface other S1 tickets use (create, list by status,
move status, history, briefs, acknowledge) and the S1-006 system function."""

from datetime import date
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.modules.leads import service as leads
from app.modules.leads.models import Lead, LeadContact, LeadStatusChange
from app.modules.leads.options import LeadStatus, ProjectType
from app.modules.leads.schemas import (
    LeadContactIn,
    LeadCreate,
    LeadFilters,
    LeadStatusChangeIn,
    NewContactIn,
)
from tests.leads.leadkit import LEADS, Org, client_for, contact, lead, new_org


async def test_create_list_and_move_through_the_service(
    db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    created = await leads.create_lead(
        db_session,
        org.ctx,
        LeadCreate.model_validate(
            {
                "contacts": [
                    LeadContactIn(
                        new_contact=NewContactIn(name="Sam Service", email="sam@example.com"),
                        is_primary=True,
                    )
                ],
                "source": "referral",
                "estimated_value": "1200.5",
                "projected_sale_date": date(2027, 2, 1),
            }
        ),
    )
    assert created.status is LeadStatus.NEW
    assert created.title == "Sam Service"
    assert str(created.estimated_value) == "1200.50"
    other = await lead(db_session, org.ctx, title="Other")
    await leads.change_status(
        db_session, org.ctx, other.id, LeadStatusChangeIn(status=LeadStatus.ESTIMATING)
    )

    new_only = await leads.list_leads(db_session, org.ctx, LeadFilters(statuses=[LeadStatus.NEW]))
    assert [i.id for i in new_only.items] == [created.id]
    estimating = await leads.list_leads(
        db_session, org.ctx, LeadFilters(statuses=[LeadStatus.ESTIMATING])
    )
    assert [i.id for i in estimating.items] == [other.id]

    moved = await leads.change_status(
        db_session,
        org.ctx,
        created.id,
        LeadStatusChangeIn(status=LeadStatus.LOST, lost_reason="Budget"),
    )
    assert moved.status is LeadStatus.LOST
    assert moved.lost_reason == "Budget"


async def test_briefs(db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings)
    mine = await lead(db_session, org.ctx, title="Mine", salesperson_user_id=org.owner.id)
    archived = await lead(db_session, org.ctx, title="Archived")
    await leads.archive_lead(db_session, org.ctx, archived.id)
    foreign = await lead(db_session, other.ctx, title="Foreign")

    brief = await leads.get_lead_brief(db_session, org.ctx, mine.id)
    assert (brief.id, brief.title, brief.status, brief.salesperson_user_id) == (
        mine.id,
        "Mine",
        LeadStatus.NEW,
        org.owner.id,
    )
    for missing in (archived.id, foreign.id, uuid4()):
        with pytest.raises(NotFoundError):
            await leads.get_lead_brief(db_session, org.ctx, missing)
    briefs = await leads.get_lead_briefs(
        db_session, org.ctx, [mine.id, archived.id, foreign.id, uuid4()]
    )
    assert list(briefs) == [mine.id]
    assert await leads.get_lead_briefs(db_session, org.ctx, []) == {}


async def test_history_of_archived_or_foreign_lead_is_not_found(
    db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings)
    foreign = await lead(db_session, other.ctx)
    archived = await lead(db_session, org.ctx)
    await leads.archive_lead(db_session, org.ctx, archived.id)
    for lead_id in (foreign.id, archived.id):
        with pytest.raises(NotFoundError):
            await leads.list_status_history(db_session, org.ctx, lead_id)


async def _inbound(
    db: AsyncSession, settings: Settings, *, commit: bool = True
) -> tuple[Org, UUID, UUID]:
    org = await new_org(db, settings)
    cid = await contact(db, org.ctx, "Web Visitor", email="visitor@example.com")
    lead_id = await leads.system_create_inbound_lead(
        db,
        organization_id=org.id,
        contact_id=cid,
        title="Web Visitor - bathroom",
        address="9 Pine Rd",
        project_type=ProjectType.BATH,
        notes="From the website",
        commit=commit,
    )
    return org, cid, lead_id


async def test_system_create_inbound_lead(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org, cid, lead_id = await _inbound(db_session, settings)
    out = await leads.get_lead(db_session, org.ctx, lead_id)
    assert out.origin == "public_form"
    assert out.source == "website_form"
    assert out.status is LeadStatus.NEW
    assert out.project_type is ProjectType.BATH
    assert out.is_unseen is True
    assert out.created_by is None
    assert out.updated_by is None
    assert [(c.contact_id, c.is_primary) for c in out.contacts] == [(cid, True)]
    history = await leads.list_status_history(db_session, org.ctx, lead_id)
    assert [(h.from_status, h.to_status, h.origin, h.changed_by) for h in history] == [
        (None, LeadStatus.NEW, "public_form", None)
    ]
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        listed = (await c.get(LEADS)).json()["items"]
        assert listed[0]["is_unseen"] is True
        updated_at = out.updated_at
        assert (await c.post(f"{LEADS}/{lead_id}/acknowledge")).status_code == 204
        assert (await c.post(f"{LEADS}/{lead_id}/acknowledge")).status_code == 204  # idempotent
        seen = (await c.get(f"{LEADS}/{lead_id}")).json()
    assert seen["is_unseen"] is False
    assert seen["updated_by"] is None  # opening is not an edit
    assert (await leads.get_lead(db_session, org.ctx, lead_id)).updated_at == updated_at


async def test_system_create_inbound_lead_rejects_another_orgs_contact(
    db_session: AsyncSession, settings: Settings
) -> None:
    """Review A3: a contact from another organization (or an unknown id) is NotFoundError and
    nothing is written for either organization."""
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings)
    foreign = await contact(db_session, other.ctx, "Other Org Person")
    for contact_id in (foreign, uuid4()):
        with pytest.raises(NotFoundError):
            await leads.system_create_inbound_lead(
                db_session,
                organization_id=org.id,
                contact_id=contact_id,
                title="Should not exist",
                address=None,
                project_type=None,
                notes=None,
            )
    for model in (Lead, LeadContact, LeadStatusChange):
        count = await db_session.scalar(
            select(func.count())
            .select_from(model)
            .where(model.organization_id.in_([org.id, other.id]))
        )
        assert count == 0


async def test_status_change_acknowledges_an_unseen_lead(
    db_session: AsyncSession, settings: Settings
) -> None:
    org, _, lead_id = await _inbound(db_session, settings)
    moved = await leads.change_status(
        db_session, org.ctx, lead_id, LeadStatusChangeIn(status=LeadStatus.CONTACTED)
    )
    assert moved.is_unseen is False
    assert moved.updated_by is not None
    assert moved.updated_by.id == org.owner.id


async def test_system_create_without_commit_rolls_back(
    db_session: AsyncSession, settings: Settings
) -> None:
    org, _, lead_id = await _inbound(db_session, settings, commit=False)
    assert await db_session.get(Lead, lead_id) is not None  # flushed in the caller's transaction
    await db_session.rollback()
    for model in (Lead, LeadContact, LeadStatusChange):
        count = await db_session.scalar(
            select(func.count()).select_from(model).where(model.organization_id == org.id)
        )
        assert count == 0
