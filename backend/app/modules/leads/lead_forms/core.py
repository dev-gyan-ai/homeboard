"""Lead form records, shared by the public form (S1-006) and the builder settings (S1-007).

Builder-side functions take `ctx: TenantContext` first and require `leads.manage`. The one no-user
function, `system_resolve_public_form`, looks a form up by its public key only (the key is the
sole tenant selector on the public routes).
"""

import re
import secrets
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.leads.lead_forms.models import COMPANY_NAME_MAX, LeadForm
from app.modules.orgs import service as orgs

PUBLIC_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
LEAD_FORM_NOT_FOUND = "Lead form not found."


def new_public_key() -> str:
    """22 URL-safe characters, 128 random bits: unguessable and not derived from the org."""
    return secrets.token_urlsafe(16)


async def ensure_lead_form(db: AsyncSession, ctx: TenantContext) -> LeadForm:
    """The organization's form, created enabled on first use (idempotent and race-safe through
    `ON CONFLICT (organization_id) DO NOTHING`). Refreshes the `company_name` snapshot from the
    organization's current name. Commits."""
    ctx.require(Perm.LEADS_MANAGE)
    company_name = (await orgs.get_current_organization(db, ctx)).name[:COMPANY_NAME_MAX]
    await db.execute(
        insert(LeadForm)
        .values(
            organization_id=ctx.organization_id,
            public_key=new_public_key(),
            enabled=True,
            company_name=company_name,
        )
        .on_conflict_do_nothing(index_elements=[LeadForm.organization_id])
    )
    form = (
        await db.execute(
            select(LeadForm)
            .where(LeadForm.organization_id == ctx.organization_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    if form.company_name != company_name:
        form.company_name = company_name
        await db.flush()
    await db.commit()
    return form


async def get_lead_form(db: AsyncSession, ctx: TenantContext, lead_form_id: UUID) -> LeadForm:
    """The caller's organization's form by id; any other id is `NotFoundError`."""
    ctx.require(Perm.LEADS_MANAGE)
    form = (
        await db.execute(
            select(LeadForm).where(
                LeadForm.id == lead_form_id, LeadForm.organization_id == ctx.organization_id
            )
        )
    ).scalar_one_or_none()
    if form is None:
        raise NotFoundError(LEAD_FORM_NOT_FOUND)
    return form


async def system_resolve_public_form(db: AsyncSession, public_key: str) -> LeadForm | None:
    """No-user lookup for the public routes: the enabled form with this key whose organization
    is active, else None (unknown, malformed and disabled keys and deleted organizations are
    indistinguishable to the caller)."""
    if not PUBLIC_KEY_RE.fullmatch(public_key):
        return None
    form = (
        await db.execute(
            select(LeadForm).where(LeadForm.public_key == public_key, LeadForm.enabled.is_(True))
        )
    ).scalar_one_or_none()
    if form is None or not await orgs.system_organization_is_active(db, form.organization_id):
        return None
    return form
