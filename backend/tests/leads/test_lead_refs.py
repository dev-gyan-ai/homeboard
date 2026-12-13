"""S2-001: lead read helpers for estimates (`get_lead_refs`, `require_active_lead`,
`search_lead_ids`, `system_lead_in_org`)."""

from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BusinessRuleError, NotFoundError, PermissionDeniedError
from app.core.permissions import Perm, Role
from app.modules.leads import service as leads
from app.modules.leads.options import LeadStatus
from tests.leads.leadkit import lead, member, new_org


async def test_office_reads_refs_field_is_denied(
    db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    _, office = await member(db_session, settings, org, Role.OFFICE)
    _, field = await member(db_session, settings, org, Role.FIELD)
    made = await lead(db_session, org.ctx, title="Kitchen")
    refs = await leads.get_lead_refs(db_session, office, [made.id, uuid4()])
    assert refs == {
        made.id: leads.LeadRef(id=made.id, title="Kitchen", status=LeadStatus.NEW, archived=False)
    }
    assert await leads.get_lead_refs(db_session, office, []) == {}
    with pytest.raises(PermissionDeniedError):
        await leads.get_lead_refs(db_session, field, [made.id])
    with pytest.raises(PermissionDeniedError):
        await leads.require_active_lead(db_session, field, made.id)
    with pytest.raises(PermissionDeniedError):
        await leads.search_lead_ids(db_session, field, "kit")


async def test_archived_flagged_foreign_absent(
    db_session: AsyncSession, settings: Settings
) -> None:
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings, name="Other Owner")
    mine = await lead(db_session, org.ctx, title="Mine")
    gone = await lead(db_session, org.ctx, title="Gone")
    await leads.archive_lead(db_session, org.ctx, gone.id)
    foreign = await lead(db_session, other.ctx, title="Foreign")

    refs = await leads.get_lead_refs(db_session, org.ctx, [mine.id, gone.id, foreign.id])
    assert set(refs) == {mine.id, gone.id}
    assert refs[gone.id].archived is True
    assert refs[mine.id].archived is False

    assert (await leads.require_active_lead(db_session, org.ctx, mine.id)).id == mine.id
    for missing in (gone.id, foreign.id, uuid4()):
        with pytest.raises(NotFoundError):
            await leads.require_active_lead(db_session, org.ctx, missing)


async def test_search_lead_ids(db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings, name="Other Owner")
    kitchen = await lead(db_session, org.ctx, title="Kitchen remodel")
    old = await lead(db_session, org.ctx, title="Old kitchen")
    await leads.archive_lead(db_session, org.ctx, old.id)
    await lead(db_session, org.ctx, title="Deck")
    await lead(db_session, other.ctx, title="Kitchen elsewhere")

    assert set(await leads.search_lead_ids(db_session, org.ctx, "KITCHEN")) == {kitchen.id, old.id}
    assert await leads.search_lead_ids(db_session, org.ctx, "  ") == []
    assert await leads.search_lead_ids(db_session, org.ctx, "100%") == []  # wildcards are escaped
    assert len(await leads.search_lead_ids(db_session, org.ctx, "kitchen", limit=1)) == 1
    for bad in ("x" * 101, "a\x00b"):
        with pytest.raises(BusinessRuleError):
            await leads.search_lead_ids(db_session, org.ctx, bad)


async def test_system_lead_in_org(db_session: AsyncSession, settings: Settings) -> None:
    org = await new_org(db_session, settings)
    other = await new_org(db_session, settings, name="Other Owner")
    mine = await lead(db_session, org.ctx, title="Mine")
    assert await leads.system_lead_in_org(db_session, organization_id=org.id, lead_id=mine.id)
    assert not await leads.system_lead_in_org(db_session, organization_id=other.id, lead_id=mine.id)
    assert not await leads.system_lead_in_org(db_session, organization_id=org.id, lead_id=uuid4())


async def test_ref_helpers_accept_proposals_view_when_defined(
    db_session: AsyncSession, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    org = await new_org(db_session, settings)
    made = await lead(db_session, org.ctx, title="Kitchen")
    only_proposals = replace(org.ctx, permissions=frozenset({"proposals.view"}))
    with pytest.raises(PermissionDeniedError):
        await leads.get_lead_refs(db_session, only_proposals, [made.id])
    # Sprint 3 adds the member; the tuple is resolved by `_optional_perms` at import.
    stand_in = SimpleNamespace(value="proposals.view")
    monkeypatch.setattr(leads, "_REF_READ_PERMS", (*leads._REF_READ_PERMS, stand_in))
    assert made.id in await leads.get_lead_refs(db_session, only_proposals, [made.id])


def test_optional_perms_only_returns_defined_members() -> None:
    assert leads._optional_perms("no.such.perm") == ()
    assert leads._optional_perms("app.access", "no.such.perm") == (Perm.APP_ACCESS,)
    assert leads._REF_READ_PERMS[:2] == (Perm.LEADS_MANAGE, Perm.FINANCIALS_VIEW)
