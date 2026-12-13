"""S1-007 (decided 2026-12-12): "Not spam" on a possible-spam lead. Owner and PM clear the flag;
the contact is created or linked from the details the visitor typed; the lead goes back to New;
one transaction, audited, race-safe, 422 when not flagged."""

import asyncio
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import BusinessRuleError, PermissionDeniedError
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.contacts.models import Contact
from app.modules.leads import service as leads
from app.modules.leads.lead_forms.public_schemas import LeadFormSubmission as SubmissionIn
from app.modules.leads.lead_forms.public_service import compose_notes
from app.modules.leads.models import Lead, LeadContact, LeadStatusChange
from app.modules.leads.options import LeadStatus
from app.modules.leads.schemas import LeadFilters
from tests.factories import tenant_context
from tests.leads.activity.kit import committed_org
from tests.leads.leadkit import LEADS, Org, client_for, contact, fields_of, member, new_org
from tests.leads.public_form.formkit import body


async def _spam_lead(
    db: AsyncSession, org: Org, *, email: str = "bot@example.com", **fields: str | None
) -> UUID:
    data = SubmissionIn.model_validate(body(email=email, hp_k3x9="x", **fields))
    return await leads.system_create_inbound_lead(
        db,
        organization_id=org.id,
        contact_id=None,
        title=data.name,
        address=data.address,
        project_type=data.project_type,
        notes=compose_notes(data, possible_spam=True),
        possible_spam=True,
    )


def _url(lead_id: UUID) -> str:
    return f"{LEADS}/{lead_id}/not-spam"


async def test_owner_and_pm_mark_not_spam(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    pm, _ = await member(db_session, settings, org, Role.PROJECT_MANAGER)
    for user, email in ((org.owner, "owner-case@example.com"), (pm, "pm-case@example.com")):
        lead_id = await _spam_lead(db_session, org, email=email)
        async with await client_for(app, db_session, user.id, org.id) as c:
            response = await c.post(_url(lead_id))
            assert response.status_code == 200, response.text
            out = response.json()
            assert out["possible_spam"] is False
            assert out["status"] == "new"
            assert out["is_unseen"] is True
            assert [x["is_primary"] for x in out["contacts"]] == [True]
            assert out["contacts"][0]["email"] == email
            assert out["contacts"][0]["display_name"] == "Hannah Homeowner"
            listed = (await c.get(LEADS)).json()
            assert str(lead_id) in [i["id"] for i in listed["items"]]
            only = (await c.get(LEADS, params={"possible_spam": "true"})).json()
            assert str(lead_id) not in [i["id"] for i in only["items"]]
        row = (await db_session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one()
        assert row.updated_by_user_id == user.id
        audit = (
            await db_session.execute(
                select(AuditLog).where(
                    AuditLog.action == "lead.marked_not_spam", AuditLog.entity_id == lead_id
                )
            )
        ).scalar_one()
        assert audit.actor_user_id == user.id
        assert audit.organization_id == org.id
        assert audit.entity_type == "lead"
        assert audit.metadata_["contact_created"] is True
        assert email not in str(audit.metadata_)  # ids only, no PII


async def test_existing_contact_with_that_email_is_linked_not_changed(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    existing = await contact(
        db_session, org.ctx, "Hannah H.", email="hannah@example.com", phone="111"
    )
    lead_id = await _spam_lead(db_session, org, email="Hannah@Example.com")
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        out = (await c.post(_url(lead_id))).json()
    assert out["contacts"][0]["contact_id"] == str(existing)
    assert out["contacts"][0]["display_name"] == "Hannah H."  # never modified
    assert await db_session.scalar(select(func.count()).select_from(Contact)) == 1
    audit = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "lead.marked_not_spam"))
    ).scalar_one()
    assert audit.metadata_["contact_created"] is False


async def test_lead_with_another_primary_keeps_it_and_adds_visitor_contact(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    """Review 2 B1: an Owner/PM may have added a contact to the flagged lead (Edit). Not spam
    keeps that primary and links the visitor's contact after it, instead of a 500."""
    org = await new_org(db_session, settings)
    other = await contact(db_session, org.ctx, "Office Pick", email="pick@example.com")
    lead_id = await _spam_lead(db_session, org, email="visitor@example.com")
    db_session.add(
        LeadContact(
            organization_id=org.id, lead_id=lead_id, contact_id=other, is_primary=True, position=0
        )
    )
    await db_session.flush()
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        res = await c.post(_url(lead_id))
    assert res.status_code == 200
    out = res.json()
    assert [(x["contact_id"] == str(other), x["is_primary"]) for x in out["contacts"]] == [
        (True, True),
        (False, False),
    ]
    assert out["contacts"][1]["email"] == "visitor@example.com"
    lead = await db_session.get(Lead, lead_id)
    assert lead is not None
    assert lead.possible_spam is False


async def test_visitor_contact_already_linked_is_not_added_twice(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    existing = await contact(db_session, org.ctx, "Hannah H.", email="hannah@example.com")
    lead_id = await _spam_lead(db_session, org, email="hannah@example.com")
    db_session.add(
        LeadContact(
            organization_id=org.id,
            lead_id=lead_id,
            contact_id=existing,
            is_primary=False,
            position=0,
        )
    )
    await db_session.flush()
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        res = await c.post(_url(lead_id))
    assert res.status_code == 200
    assert [x["contact_id"] for x in res.json()["contacts"]] == [str(existing)]
    lead = await db_session.get(Lead, lead_id)
    assert lead is not None
    assert lead.possible_spam is False


async def test_not_flagged_lead_is_422_and_changes_nothing(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    lead_id = await _spam_lead(db_session, org)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        assert (await c.post(_url(lead_id))).status_code == 200
        again = await c.post(_url(lead_id))
    assert again.status_code == 422
    assert fields_of(again.json()) == ["lead_id"]
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "lead.marked_not_spam")
        )
        == 1
    )
    assert await db_session.scalar(select(func.count()).select_from(LeadContact)) == 1


async def test_missing_email_is_422_and_stays_flagged(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    lead_id = await _spam_lead(db_session, org)
    await db_session.execute(update(Lead).where(Lead.id == lead_id).values(notes="edited"))
    await db_session.commit()
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(_url(lead_id))
    assert response.status_code == 422
    assert fields_of(response.json()) == ["notes"]
    row = (await db_session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one()
    assert row.possible_spam is True
    assert await db_session.scalar(select(func.count()).select_from(Contact)) == 0


async def test_invalid_email_rolls_everything_back(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    lead_id = await _spam_lead(db_session, org)
    await db_session.execute(
        update(Lead).where(Lead.id == lead_id).values(notes="Name: X\nEmail: not-an-email")
    )
    await db_session.commit()
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        response = await c.post(_url(lead_id))
    assert response.status_code == 422
    row = (await db_session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one()
    assert row.possible_spam is True
    assert await db_session.scalar(select(func.count()).select_from(LeadContact)) == 0
    assert (
        await db_session.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "lead.marked_not_spam")
        )
        == 0
    )


async def test_lead_moved_to_another_stage_returns_to_new_with_history(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    lead_id = await _spam_lead(db_session, org)
    await db_session.execute(
        update(Lead).where(Lead.id == lead_id).values(status=LeadStatus.CONTACTED.value)
    )
    await db_session.commit()
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        assert (await c.post(_url(lead_id))).json()["status"] == "new"
    change = (
        await db_session.execute(
            select(LeadStatusChange).where(
                LeadStatusChange.lead_id == lead_id, LeadStatusChange.from_status == "contacted"
            )
        )
    ).scalar_one()
    assert (change.to_status, change.changed_by_user_id) == ("new", org.owner.id)


async def test_other_roles_get_403_and_nothing_changes(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    lead_id = await _spam_lead(db_session, org)
    for role in (Role.OFFICE, Role.FIELD, Role.CLIENT, Role.SUB):
        user, ctx = await member(db_session, settings, org, role, name=role.value)
        async with await client_for(app, db_session, user.id, org.id) as c:
            assert (await c.post(_url(lead_id))).status_code == 403
        with pytest.raises(PermissionDeniedError):
            await leads.mark_not_spam(db_session, ctx, lead_id)
        await db_session.rollback()
    row = (await db_session.execute(select(Lead).where(Lead.id == lead_id))).scalar_one()
    assert row.possible_spam is True


async def test_other_organization_gets_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    a = await new_org(db_session, settings, name="Owner A")
    b = await new_org(db_session, settings, name="Owner B")
    theirs = await _spam_lead(db_session, b)
    async with await client_for(app, db_session, a.owner.id, a.id) as c:
        assert (await c.post(_url(theirs))).status_code == 404
    row = (await db_session.execute(select(Lead).where(Lead.id == theirs))).scalar_one()
    assert row.possible_spam is True
    assert await db_session.scalar(select(func.count()).select_from(Contact)) == 0


async def test_archived_lead_is_404(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    lead_id = await _spam_lead(db_session, org)
    await leads.archive_lead(db_session, org.ctx, lead_id)
    async with await client_for(app, db_session, org.owner.id, org.id) as c:
        assert (await c.post(_url(lead_id))).status_code == 404


async def test_concurrent_calls_one_wins(test_engine: AsyncEngine, settings: Settings) -> None:
    async with committed_org(test_engine, settings) as org:
        async with AsyncSession(test_engine) as db:
            await db.execute(
                update(Lead)
                .where(Lead.id == org.lead_id)
                .values(possible_spam=True, notes="Name: Racer\nEmail: racer@example.com")
            )
            await db.execute(delete(LeadContact).where(LeadContact.lead_id == org.lead_id))
            await db.commit()

        async def call() -> str:
            async with AsyncSession(test_engine, expire_on_commit=False) as db:
                ctx = await tenant_context(db, org.owner_id, org.org_id)
                try:
                    await leads.mark_not_spam(db, ctx, org.lead_id)
                except BusinessRuleError:
                    return "422"
                return "ok"

        assert sorted(await asyncio.gather(call(), call(), call())) == ["422", "422", "ok"]
        async with AsyncSession(test_engine) as db:
            for model, extra, expected in (
                (LeadContact, None, 1),
                (Contact, None, 2),  # the committed org's own contact and the one created
                (AuditLog, "lead.marked_not_spam", 1),
            ):
                stmt = (
                    select(func.count())
                    .select_from(model)
                    .where(model.organization_id == org.org_id)
                )
                if extra:
                    stmt = stmt.where(AuditLog.action == extra)
                assert await db.scalar(stmt) == expected


async def test_notes_header_round_trips_through_compose_notes() -> None:
    data = SubmissionIn.model_validate(
        body(message="Email: other@example.com\n\nName: sneaky", hp_k3x9="x")
    )
    lead = Lead(notes=compose_notes(data, possible_spam=True), title="t")
    assert leads._submission_details(lead) == {
        "name": "Hannah Homeowner",
        "email": "hannah@example.com",
        "phone": "(555) 010-2000",
    }


async def test_filters_default_unaffected(db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    lead_id = await _spam_lead(db_session, org)
    page = await leads.list_leads(db_session, org.ctx, LeadFilters())
    assert lead_id not in [i.id for i in page.items]
