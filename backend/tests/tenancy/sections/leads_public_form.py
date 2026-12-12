"""Leads public form (S1-006): the per-organization form settings and the submission ledger.

The builder-side settings routes on `lead_forms` belong to S1-007, which registers them as a
separate resource in its own section file. The two public routes are global: the organization is
resolved server-side from the unguessable form key only (see the AC7 tests in
`tests/leads/public_form/test_public_form_api.py`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenancy import TenantContext
from app.modules.leads.lead_forms import core
from app.modules.leads.lead_forms.models import LeadFormSubmission
from tests.tenancy.spec import ScopedRoute, ServiceOps, TenantResource

if TYPE_CHECKING:
    from tests.tenancy.harness import OrgHandle, TenantWorld


async def _create_lead_form(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    return (await core.ensure_lead_form(session, org.ctx)).id


async def _get_lead_form(ctx: TenantContext, session: AsyncSession, lead_form_id: UUID) -> Any:
    return await core.get_lead_form(session, ctx, lead_form_id)


async def _create_submission(world: TenantWorld, org: OrgHandle, session: AsyncSession) -> UUID:
    """A ledger row as the public service writes it (no service reads or changes it)."""
    form = await core.ensure_lead_form(session, org.ctx)
    row = LeadFormSubmission(
        organization_id=org.organization_id, lead_form_id=form.id, submission_id=uuid4()
    )
    session.add(row)
    await session.commit()
    return row.id


_PUBLIC = (
    "public lead form: organization resolved server-side from an unguessable form key; no "
    "cookies, no tenant context, returns no internal IDs"
)

RESOURCES: list[TenantResource] = [
    TenantResource(
        name="lead_form",
        table="lead_forms",
        create=_create_lead_form,
        service=ServiceOps(get=_get_lead_form),
    ),
    TenantResource(
        name="lead_form_submission",
        table="lead_form_submissions",
        create=_create_submission,
        no_access_path_reason="write-only idempotency ledger; no endpoint or service reads it",
    ),
]

GLOBAL_TABLES: dict[str, str] = {}
GLOBAL_ROUTES: dict[str, str] = {
    "GET /api/v1/public/lead-forms/{public_key}": _PUBLIC,
    "POST /api/v1/public/lead-forms/{public_key}/submissions": _PUBLIC,
}
SCOPED_ROUTES: list[ScopedRoute] = [
    # Local-only e2e helper (APP_ENV=local): the caller's active organization's form key.
    ScopedRoute(
        "GET /api/dev/lead-form",
        proof=(
            "tests/leads/public_form/test_dev_lead_form_key.py"
            "::test_dev_key_is_scoped_to_callers_org"
        ),
    ),
]
