"""Shared builders for the estimate header tests (S2-005)."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ids import uuid7
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.auth.schemas import UserOut
from app.modules.estimates.header.models import Estimate
from app.modules.leads import service as leads
from app.modules.leads.schemas import LeadContactIn, LeadCreate
from app.modules.projects import service as projects
from app.modules.projects.schemas import ProjectCreate
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient

ESTIMATES = "/api/v1/estimates"


@dataclass
class Crew:
    org_id: UUID
    users: dict[str, UserOut]
    db: AsyncSession
    app: FastAPI

    async def ctx(self, role: str) -> TenantContext:
        return await tenant_context(self.db, self.users[role].id, self.org_id)

    async def client(self, role: str) -> ApiClient:
        return await signed_in_client(self.app, self.db, self.users[role].id, org_id=self.org_id)

    async def lead(self, title: str = "Kitchen lead") -> UUID:
        return await make_lead(self.db, await self.ctx("owner"), title)

    async def project(self, name: str = "Kitchen remodel") -> UUID:
        out = await projects.create_project(
            self.db, await self.ctx("owner"), ProjectCreate(name=name)
        )
        return out.id


async def make_lead(db: AsyncSession, ctx: TenantContext, title: str = "Kitchen lead") -> UUID:
    from app.modules.contacts import service as contacts

    contact = await contacts.create_linked_contact(
        db, ctx, type="client", name="Pat Client", email=None, phone=None
    )
    lead = await leads.create_lead(
        db,
        ctx,
        LeadCreate.model_validate(
            {"title": title, "contacts": [LeadContactIn(contact_id=contact.id, is_primary=True)]}
        ),
    )
    return lead.id


async def build_crew(app: FastAPI, db: AsyncSession, settings: Any) -> Crew:
    owner = await make_user(db, settings, name="Olive Owner")
    org = await make_org(db, owner)
    users: dict[str, UserOut] = {"owner": owner}
    for role, name in {
        "project_manager": "Pat Manager",
        "office": "Oscar Office",
        "field": "Fran Field",
        "client": "Cleo Client",
        "sub": "Sam Sub",
    }.items():
        user = await make_user(db, settings, name=name)
        await add_member(db, org.id, user, Role(role))
        users[role] = user
    return Crew(org.id, users, db, app)


async def insert_estimate(
    db: AsyncSession,
    organization_id: UUID,
    *,
    lead_id: UUID | None = None,
    project_id: UUID | None = None,
    chain_id: UUID | None = None,
    version: int = 1,
    is_latest: bool = True,
    status: str = "draft",
    name: str = "Estimate",
    **extra: Any,
) -> Estimate:
    """A row straight into the table (status and version flows arrive in S2-009)."""
    row_id = uuid7()
    row = Estimate(
        id=row_id,
        organization_id=organization_id,
        chain_id=chain_id or row_id,
        version=version,
        is_latest=is_latest,
        status=status,
        name=name,
        lead_id=lead_id,
        project_id=project_id,
        global_markup_pct=Decimal("0.00"),
        tax_rate_pct=Decimal("0.00"),
        **extra,
    )
    db.add(row)
    await db.commit()
    return row
