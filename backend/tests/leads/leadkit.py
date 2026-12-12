"""Shared builders for the leads tests (S1-003)."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.auth.schemas import UserOut
from app.modules.contacts import service as contacts
from app.modules.leads import service as leads
from app.modules.leads.schemas import LeadContactIn, LeadCreate, LeadOut
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient

LEADS = "/api/v1/leads"


@dataclass
class Org:
    id: UUID
    owner: UserOut
    ctx: TenantContext  # the owner's


async def new_org(db: AsyncSession, settings: Settings, *, name: str = "Owner One") -> Org:
    owner = await make_user(db, settings, name=name)
    org = await make_org(db, owner)
    return Org(id=org.id, owner=owner, ctx=await tenant_context(db, owner.id, org.id))


async def member(
    db: AsyncSession, settings: Settings, org: Org, role: Role, *, name: str = "Member"
) -> tuple[UserOut, TenantContext]:
    user = await make_user(db, settings, name=name)
    await add_member(db, org.id, user, role)
    return user, await tenant_context(db, user.id, org.id)


async def contact(
    db: AsyncSession,
    ctx: TenantContext,
    name: str = "Pat Client",
    *,
    email: str | None = None,
    phone: str | None = None,
) -> UUID:
    summary = await contacts.create_linked_contact(
        db, ctx, type="client", name=name, email=email, phone=phone
    )
    return summary.id


async def archive_contact(db: AsyncSession, contact_id: UUID) -> None:
    """Archive a contact the way S1-002 does (soft delete). Plain SQL: the leads tests need an
    archived contact, and the contacts archive endpoint belongs to S1-002."""
    await db.execute(
        text("UPDATE contacts SET deleted_at = now() WHERE id = :id"), {"id": contact_id}
    )
    await db.commit()


async def lead(
    db: AsyncSession, ctx: TenantContext, *, contact_id: UUID | None = None, **fields: Any
) -> LeadOut:
    """A lead through the service, with one primary contact (a new one unless given)."""
    cid = contact_id or await contact(db, ctx, fields.pop("contact_name", "Pat Client"))
    data = LeadCreate.model_validate(
        {"contacts": [LeadContactIn(contact_id=cid, is_primary=True)], **fields}
    )
    return await leads.create_lead(db, ctx, data)


async def client_for(app: FastAPI, db: AsyncSession, user_id: UUID, org_id: UUID) -> ApiClient:
    return await signed_in_client(app, db, user_id, org_id=org_id)


def fields_of(response_json: dict[str, Any]) -> list[str | None]:
    return [d.get("field") for d in response_json["error"]["details"] or []]
