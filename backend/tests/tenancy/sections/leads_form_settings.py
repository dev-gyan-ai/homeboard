"""S1-007: the builder-side lead form settings (list, get, toggle, replace the key).

Registered as its own resource on the `lead_forms` table that S1-006's section also covers (the
harness allows several resources per table). The two public routes stay in S1-006's section.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.leads.lead_forms import core, service
from app.modules.leads.lead_forms.schemas import LeadFormUpdate
from tests.tenancy.spec import ApiAction, ApiOps, ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld

_BASE = "https://app.example.test"


async def _create(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    return (await core.ensure_lead_form(session, org.ctx)).id


async def _list(ctx: TenantContext, session: AsyncSession) -> Any:
    return await service.list_lead_forms(session, ctx, base_url=_BASE)


async def _get(ctx: TenantContext, session: AsyncSession, lead_form_id: UUID) -> Any:
    return await service.get_lead_form(session, ctx, lead_form_id, base_url=_BASE)


async def _toggle(ctx: TenantContext, session: AsyncSession, lead_form_id: UUID) -> Any:
    return await service.update_lead_form(
        session, ctx, lead_form_id, LeadFormUpdate(enabled=False), base_url=_BASE
    )


async def _rotate(ctx: TenantContext, session: AsyncSession, lead_form_id: UUID) -> Any:
    return await service.rotate_lead_form_key(session, ctx, lead_form_id, base_url=_BASE)


RESOURCES: list[TenantResource] = [
    TenantResource(
        name="lead_form_settings",
        table="lead_forms",
        create=_create,
        service=ServiceOps(list=_list, get=_get, update=_toggle, actions=(_rotate,)),
        api=ApiOps(
            list="GET /api/v1/lead-forms",
            get="GET /api/v1/lead-forms/{lead_form_id}",
            update=("PATCH /api/v1/lead-forms/{lead_form_id}", lambda: {"enabled": False}),
            actions=(ApiAction("POST /api/v1/lead-forms/{lead_form_id}/rotate-key"),),
        ),
    ),
]

GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {}
SCOPED_ROUTES: list[ScopedRoute] = []
