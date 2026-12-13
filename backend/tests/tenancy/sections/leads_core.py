"""Leads core (S1-003): leads, their contact links and the status history.

Adapters call the real leads service. Link and history rows are reached only through their
parent lead (`get_lead`, `update_lead`, `list_status_history`); the adapters look up a row's
parent id with plain SQL (as a caller holding only that row's id would address it) and let the
service decide whether the caller may see the parent.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.modules.contacts import service as contacts
from app.modules.leads import service as leads
from app.modules.leads.models import LeadContact, LeadStatusChange
from app.modules.leads.options import LeadStatus
from app.modules.leads.schemas import (
    LeadContactIn,
    LeadCreate,
    LeadFilters,
    LeadStatusChangeIn,
    LeadUpdate,
    NewContactIn,
)
from tests.tenancy.spec import (
    ApiAction,
    ApiOps,
    RecordRef,
    ScopedRoute,
    ServiceOps,
    TenantResource,
)

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def _new_lead(org: OrgHandle, session: AsyncSession, title: str) -> UUID:
    contact = await contacts.create_linked_contact(
        session, org.ctx, type="client", name=f"{title} contact", email=None, phone=None
    )
    out = await leads.create_lead(
        session,
        org.ctx,
        LeadCreate(title=title, contacts=[LeadContactIn(contact_id=contact.id, is_primary=True)]),
    )
    return out.id


# --- lead -------------------------------------------------------------------------------------


async def _create_lead(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    return await _new_lead(org, session, "Isolation lead")


async def _list_leads(ctx: TenantContext, session: AsyncSession) -> Any:
    return await leads.list_leads(session, ctx, LeadFilters())


async def _get_lead(ctx: TenantContext, session: AsyncSession, lead_id: UUID) -> Any:
    return await leads.get_lead(session, ctx, lead_id)


async def _update_lead(ctx: TenantContext, session: AsyncSession, lead_id: UUID) -> Any:
    return await leads.update_lead(session, ctx, lead_id, LeadUpdate(notes="isolation"))


async def _archive_lead(ctx: TenantContext, session: AsyncSession, lead_id: UUID) -> Any:
    await leads.archive_lead(session, ctx, lead_id)


async def _change_status(ctx: TenantContext, session: AsyncSession, lead_id: UUID) -> Any:
    return await leads.change_status(
        session, ctx, lead_id, LeadStatusChangeIn(status=LeadStatus.CONTACTED)
    )


async def _acknowledge(ctx: TenantContext, session: AsyncSession, lead_id: UUID) -> Any:
    await leads.acknowledge_lead(session, ctx, lead_id)


async def _history(ctx: TenantContext, session: AsyncSession, lead_id: UUID) -> Any:
    return await leads.list_status_history(session, ctx, lead_id)


async def _brief(ctx: TenantContext, session: AsyncSession, lead_id: UUID) -> Any:
    return await leads.get_lead_brief(session, ctx, lead_id)


async def _briefs(ctx: TenantContext, session: AsyncSession, lead_id: UUID) -> Any:
    """Bulk briefs: a foreign id is simply absent, which the harness must see as not found."""
    found = await leads.get_lead_briefs(session, ctx, [lead_id])
    if lead_id not in found:
        raise NotFoundError
    return found[lead_id]


# --- lead_contact -----------------------------------------------------------------------------


async def _create_lead_contact(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    lead_id = await _new_lead(org, session, "Isolation lead with link")
    link_id = await session.scalar(select(LeadContact.id).where(LeadContact.lead_id == lead_id))
    assert link_id is not None
    return RecordRef(id=link_id, path_params={"lead_id": lead_id})


async def _link(session: AsyncSession, link_id: UUID) -> LeadContact:
    link = await session.get(LeadContact, link_id, populate_existing=True)
    assert link is not None, "the sample link must exist"
    return link


async def _list_lead_contacts(ctx: TenantContext, session: AsyncSession) -> Sequence[Any]:
    """Every contact link the service shows: each listed lead's contacts, as link rows."""
    items: list[dict[str, Any]] = []
    page = await leads.list_leads(session, ctx, LeadFilters())
    for item in page.items:
        out = await leads.get_lead(session, ctx, item.id)
        for contact in out.contacts:
            link_id = await session.scalar(
                select(LeadContact.id).where(
                    LeadContact.lead_id == item.id, LeadContact.contact_id == contact.contact_id
                )
            )
            items.append({"id": link_id, "lead_id": item.id})
    return items


async def _get_lead_contact(ctx: TenantContext, session: AsyncSession, link_id: UUID) -> Any:
    link = await _link(session, link_id)
    out = await leads.get_lead(session, ctx, link.lead_id)
    if not any(c.contact_id == link.contact_id for c in out.contacts):
        raise NotFoundError
    return out


async def _update_lead_contact(ctx: TenantContext, session: AsyncSession, link_id: UUID) -> Any:
    """Re-save the parent's contact set with this contact as the only (primary) one."""
    link = await _link(session, link_id)
    body = LeadUpdate(contacts=[LeadContactIn(contact_id=link.contact_id, is_primary=True)])
    return await leads.update_lead(session, ctx, link.lead_id, body)


async def _delete_lead_contact(ctx: TenantContext, session: AsyncSession, link_id: UUID) -> Any:
    """Remove this link by replacing the parent's contact set with a new inline contact."""
    link = await _link(session, link_id)
    body = LeadUpdate(
        contacts=[LeadContactIn(new_contact=NewContactIn(name="Replacement"), is_primary=True)]
    )
    return await leads.update_lead(session, ctx, link.lead_id, body)


# --- lead_status_change -----------------------------------------------------------------------


async def _create_status_change(
    world: TenantWorld, org: OrgHandle, session: AsyncSession
) -> RecordRef:
    lead_id = await _new_lead(org, session, "Isolation lead with history")
    history = await leads.list_status_history(session, org.ctx, lead_id)
    return RecordRef(id=history[0].id, path_params={"lead_id": lead_id})


async def _list_status_changes(ctx: TenantContext, session: AsyncSession) -> Sequence[Any]:
    """Every history row the service shows: the history of each listed lead."""
    rows: list[Any] = []
    page = await leads.list_leads(session, ctx, LeadFilters())
    for item in page.items:
        rows.extend(await leads.list_status_history(session, ctx, item.id))
    return rows


async def _get_status_change(ctx: TenantContext, session: AsyncSession, change_id: UUID) -> Any:
    lead_id = await session.scalar(
        select(LeadStatusChange.lead_id).where(LeadStatusChange.id == change_id)
    )
    assert lead_id is not None, "the sample history row must exist"
    history = await leads.list_status_history(session, ctx, lead_id)
    match = [row for row in history if row.id == change_id]
    if not match:
        raise NotFoundError
    return match[0]


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="lead",
        table="leads",
        create=_create_lead,
        service=ServiceOps(
            list=_list_leads,
            get=_get_lead,
            update=_update_lead,
            delete=_archive_lead,
            actions=(_change_status, _acknowledge, _history, _brief, _briefs),
        ),
        api=ApiOps(
            list="GET /api/v1/leads",
            get="GET /api/v1/leads/{lead_id}",
            update=("PATCH /api/v1/leads/{lead_id}", lambda: {"notes": "isolation"}),
            delete="DELETE /api/v1/leads/{lead_id}",
            actions=(
                ApiAction("POST /api/v1/leads/{lead_id}/status", lambda: {"status": "contacted"}),
                ApiAction("POST /api/v1/leads/{lead_id}/acknowledge"),
            ),
        ),
    ),
    TenantResource(
        name="lead_contact",
        table="lead_contacts",
        create=_create_lead_contact,
        service=ServiceOps(
            list=_list_lead_contacts,
            get=_get_lead_contact,
            update=_update_lead_contact,
            delete=_delete_lead_contact,
        ),
    ),
    TenantResource(
        name="lead_status_change",
        table="lead_status_changes",
        create=_create_status_change,
        # Append-only: no update or delete path exists.
        service=ServiceOps(list=_list_status_changes, get=_get_status_change),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {}
SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/leads",
        proof="tests/leads/test_leads_api.py::test_foreign_contact_rejected",
    ),
    ScopedRoute(
        # Needs a flagged lead, which the harness's own leads are not (it would 422 on its own org).
        "POST /api/v1/leads/{lead_id}/not-spam",
        proof="tests/leads/test_lead_not_spam.py::test_other_organization_gets_404",
    ),
]
