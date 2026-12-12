"""S1-002: the `contacts` table, its endpoints and its service interface."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.tenancy import TenantContext
from app.modules.contacts import service
from app.modules.contacts.schemas import ContactCreate, ContactUpdate
from tests.tenancy.spec import ApiOps, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def _create_contact(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    marker = uuid4().hex[:8]
    out = await service.create_contact(
        session,
        org.ctx,
        ContactCreate(type="client", name=f"Isolation {marker}", email=f"iso-{marker}@example.com"),
    )
    return out.id


async def _list(ctx: TenantContext, session: AsyncSession) -> Any:
    return await service.list_contacts(session, ctx, q=None, type=None, cursor=None)


async def _get(ctx: TenantContext, session: AsyncSession, contact_id: UUID) -> Any:
    return await service.get_contact(session, ctx, contact_id)


async def _update(ctx: TenantContext, session: AsyncSession, contact_id: UUID) -> Any:
    return await service.update_contact(session, ctx, contact_id, ContactUpdate(notes="x"))


async def _archive(ctx: TenantContext, session: AsyncSession, contact_id: UUID) -> Any:
    await service.archive_contact(session, ctx, contact_id)


async def _summaries(ctx: TenantContext, session: AsyncSession, contact_id: UUID) -> Any:
    """The summaries read returns foreign ids as absent; surface that as not found."""
    found = await service.get_contact_summaries(session, ctx, [contact_id])
    if contact_id not in found:
        raise NotFoundError
    return found


async def _linkable(ctx: TenantContext, session: AsyncSession, contact_id: UUID) -> Any:
    await service.assert_contacts_linkable(session, ctx, [contact_id])


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="contact",
        table="contacts",
        create=_create_contact,
        service=ServiceOps(
            list=_list,
            get=_get,
            update=_update,
            delete=_archive,
            actions=(_summaries, _linkable),
        ),
        api=ApiOps(
            list="GET /api/v1/contacts",
            get="GET /api/v1/contacts/{contact_id}",
            update=("PATCH /api/v1/contacts/{contact_id}", lambda: {"notes": "x"}),
            delete="DELETE /api/v1/contacts/{contact_id}",
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {}

SCOPED_ROUTES: list[ScopedRoute] = [
    ScopedRoute(
        "POST /api/v1/contacts",
        proof="tests/contacts/test_contacts_api.py::test_create_never_sees_other_org_duplicates",
    ),
]
