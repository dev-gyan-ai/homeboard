"""Builder-side lead form settings (S1-007). Every function requires `leads.manage` and reads
only the caller's organization's form (a foreign id is `NotFoundError`).

The public routes resolve the form from the database on every request (no cache), so turning the
form off or replacing its key takes effect on the next public request. Toggling and key
replacement are audited in the same transaction; keys are never written to the audit log."""

import html
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.permissions import Perm
from app.core.tenancy import TenantContext
from app.modules.audit import service as audit
from app.modules.leads.lead_forms import core
from app.modules.leads.lead_forms.models import LeadForm
from app.modules.leads.lead_forms.schemas import LeadFormOut, LeadFormUpdate

ENTITY_TYPE = "lead_form"


def _out(form: LeadForm, base_url: str | None) -> LeadFormOut:
    base = (base_url if base_url is not None else get_settings().app_base_url).rstrip("/")
    public_url = f"{base}/f/{form.public_key}"
    title = html.escape(f"Contact {form.company_name}", quote=True)
    url = html.escape(public_url, quote=True)
    snippet = (
        f'<iframe src="{url}" title="{title}" '
        'style="width:100%;max-width:640px;height:820px;border:0" loading="lazy"></iframe>\n'
        f'<p><a href="{url}" target="_blank" rel="noopener">'
        "Can't see the form? Open it here.</a></p>"
    )
    return LeadFormOut(
        id=form.id,
        enabled=form.enabled,
        public_url=public_url,
        embed_snippet=snippet,
        key_rotated_at=form.key_rotated_at,
        updated_at=form.updated_at,
    )


async def _load_locked(db: AsyncSession, ctx: TenantContext, lead_form_id: UUID) -> LeadForm:
    form = (
        await db.execute(
            select(LeadForm)
            .where(LeadForm.id == lead_form_id, LeadForm.organization_id == ctx.organization_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if form is None:
        raise NotFoundError(core.LEAD_FORM_NOT_FOUND)
    return form


async def list_lead_forms(
    db: AsyncSession, ctx: TenantContext, *, base_url: str | None = None
) -> list[LeadFormOut]:
    """Always exactly one item: the organization's form, created enabled on first use."""
    ctx.require(Perm.LEADS_MANAGE)
    return [_out(await core.ensure_lead_form(db, ctx), base_url)]


async def get_lead_form(
    db: AsyncSession, ctx: TenantContext, lead_form_id: UUID, *, base_url: str | None = None
) -> LeadFormOut:
    return _out(await core.get_lead_form(db, ctx, lead_form_id), base_url)


async def update_lead_form(
    db: AsyncSession,
    ctx: TenantContext,
    lead_form_id: UUID,
    data: LeadFormUpdate,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
    base_url: str | None = None,
) -> LeadFormOut:
    """Turn the form on or off. An unchanged value writes nothing and records nothing."""
    ctx.require(Perm.LEADS_MANAGE)
    try:
        form = await _load_locked(db, ctx, lead_form_id)
        if form.enabled != data.enabled:
            form.enabled = data.enabled
            await audit.record(
                db,
                action="lead_form.enabled" if data.enabled else "lead_form.disabled",
                actor_user_id=ctx.user_id,
                organization_id=ctx.organization_id,
                entity_type=ENTITY_TYPE,
                entity_id=form.id,
                ip=ip,
                user_agent=user_agent,
            )
            await db.flush()
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return _out(form, base_url)


async def rotate_lead_form_key(
    db: AsyncSession,
    ctx: TenantContext,
    lead_form_id: UUID,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
    base_url: str | None = None,
) -> LeadFormOut:
    """Replace the public key: the old address and any pasted snippet stop working at once."""
    ctx.require(Perm.LEADS_MANAGE)
    for attempt in (1, 2):
        try:
            form = await _load_locked(db, ctx, lead_form_id)
            form.public_key = core.new_public_key()
            form.key_rotated_at = func.now()
            await audit.record(
                db,
                action="lead_form.key_rotated",
                actor_user_id=ctx.user_id,
                organization_id=ctx.organization_id,
                entity_type=ENTITY_TYPE,
                entity_id=form.id,
                ip=ip,
                user_agent=user_agent,
            )
            await db.flush()
            await db.commit()
            break
        except IntegrityError:  # the practically impossible duplicate key: draw once more
            await db.rollback()
            if attempt == 2:
                raise
        except Exception:
            await db.rollback()
            raise
    await db.refresh(form)
    return _out(form, base_url)
