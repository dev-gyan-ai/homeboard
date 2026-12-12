"""S1-003 review A6 (carried into S1-006): the inbound-lead contact check is a contacts system
read (`system_contact_in_organization`), not a private TenantContext built inside leads."""

import inspect
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.modules.contacts import service as contacts
from app.modules.leads import service as leads
from tests.leads.leadkit import archive_contact, contact, new_org


async def test_system_contact_in_organization(db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings)
    mine = await contact(db_session, org.ctx, "Mine")
    archived = await contact(db_session, org.ctx, "Archived")
    await archive_contact(db_session, archived)
    foreign = await contact(db_session, other.ctx, "Foreign")

    async def check(contact_id: object) -> bool:
        return await contacts.system_contact_in_organization(
            db_session,
            organization_id=org.id,
            contact_id=contact_id,  # type: ignore[arg-type]
        )

    assert await check(mine) is True
    assert await check(archived) is False
    assert await check(foreign) is False
    assert await check(uuid4()) is False


async def test_inbound_lead_rejects_archived_contact(
    db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    archived = await contact(db_session, org.ctx, "Archived")
    await archive_contact(db_session, archived)
    with pytest.raises(NotFoundError):
        await leads.system_create_inbound_lead(
            db_session,
            organization_id=org.id,
            contact_id=archived,
            title="Nope",
            address=None,
            project_type=None,
            notes=None,
        )


def test_leads_builds_no_private_tenant_context() -> None:
    source = inspect.getsource(leads)
    assert "_system_read_context" not in source
    assert "TenantContext(" not in source
