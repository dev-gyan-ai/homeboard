"""S1-006 AC2 races: concurrent submissions and form creation, on real committed transactions."""

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.permissions import Perm, Role
from app.core.ratelimit import get_rate_limiter
from app.core.tenancy import TenantContext
from app.modules.leads.lead_forms import core, public_service
from app.modules.leads.lead_forms.models import LeadForm
from app.modules.leads.lead_forms.public_schemas import LeadFormSubmission
from app.modules.leads.models import Lead

_CLEANUP = (
    "DELETE FROM lead_form_submissions WHERE organization_id = :i",
    "DELETE FROM lead_status_changes WHERE organization_id = :i",
    "DELETE FROM lead_contacts WHERE organization_id = :i",
    "DELETE FROM leads WHERE organization_id = :i",
    "DELETE FROM contacts WHERE organization_id = :i",
    "DELETE FROM lead_forms WHERE organization_id = :i",
    "DELETE FROM organizations WHERE id = :i",
)


@pytest.fixture
async def race_org(test_engine: AsyncEngine) -> AsyncIterator[tuple[UUID, str]]:
    """A committed organization with an enabled form; removed afterwards."""
    org_id = uuid4()
    key = core.new_public_key()
    async with test_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO organizations (id, name) VALUES (:i, 'Race Builders')"), {"i": org_id}
        )
        await conn.execute(
            text(
                "INSERT INTO lead_forms (id, organization_id, public_key, company_name) "
                "VALUES (:f, :i, :k, 'Race Builders')"
            ),
            {"f": uuid4(), "i": org_id, "k": key},
        )
    try:
        yield org_id, key
    finally:
        async with test_engine.begin() as conn:
            for statement in _CLEANUP:
                await conn.execute(text(statement), {"i": org_id})


async def test_concurrent_same_submission_id(
    test_engine: AsyncEngine, settings: Settings, race_org: tuple[UUID, str]
) -> None:
    org_id, key = race_org
    rl = get_rate_limiter(settings)
    data = LeadFormSubmission.model_validate(
        {"submission_id": str(uuid4()), "name": "Racer", "email": "racer@example.com"}
    )

    async def submit(n: int) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as s:
            result = await public_service.submit_public_form(
                s, rl, public_key=key, data=data, ip=f"10.9.0.{n}"
            )
            return result.message

    messages = await asyncio.gather(*(submit(n) for n in range(5)))
    assert set(messages) == {"Thanks, Race Builders will be in touch."}
    async with AsyncSession(test_engine) as s:
        count = await s.scalar(
            select(func.count()).select_from(Lead).where(Lead.organization_id == org_id)
        )
    assert count == 1


async def test_concurrent_different_submissions_same_email_one_contact(
    test_engine: AsyncEngine, settings: Settings, race_org: tuple[UUID, str]
) -> None:
    org_id, key = race_org
    rl = get_rate_limiter(settings)

    async def submit(n: int) -> None:
        data = LeadFormSubmission.model_validate(
            {"submission_id": str(uuid4()), "name": f"Racer {n}", "email": "same@example.com"}
        )
        async with AsyncSession(test_engine, expire_on_commit=False) as s:
            await public_service.submit_public_form(
                s, rl, public_key=key, data=data, ip=f"10.9.1.{n}"
            )

    await asyncio.gather(*(submit(n) for n in range(4)))
    async with test_engine.connect() as conn:
        leads_count = await conn.scalar(
            text("SELECT count(*) FROM leads WHERE organization_id = :i"), {"i": org_id}
        )
        contacts_count = await conn.scalar(
            text("SELECT count(*) FROM contacts WHERE organization_id = :i"), {"i": org_id}
        )
    assert (leads_count, contacts_count) == (4, 1)


async def test_concurrent_ensure_lead_form_creates_one(test_engine: AsyncEngine) -> None:
    org_id = uuid4()
    async with test_engine.begin() as conn:
        await conn.execute(
            text("INSERT INTO organizations (id, name) VALUES (:i, 'Ensure Org')"), {"i": org_id}
        )
    ctx = TenantContext(
        organization_id=org_id,
        user_id=uuid4(),
        session_id=uuid4(),
        membership_id=uuid4(),
        role=Role.OWNER,
        permissions=frozenset({Perm.LEADS_MANAGE.value}),
    )

    async def ensure() -> UUID:
        async with AsyncSession(test_engine, expire_on_commit=False) as s:
            return (await core.ensure_lead_form(s, ctx)).id

    try:
        ids = await asyncio.gather(*(ensure() for _ in range(5)))
        assert len(set(ids)) == 1
        async with AsyncSession(test_engine) as s:
            count = await s.scalar(
                select(func.count()).select_from(LeadForm).where(LeadForm.organization_id == org_id)
            )
        assert count == 1
    finally:
        async with test_engine.begin() as conn:
            for statement in _CLEANUP:
                await conn.execute(text(statement), {"i": org_id})
