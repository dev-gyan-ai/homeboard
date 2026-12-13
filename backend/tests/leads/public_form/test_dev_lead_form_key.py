"""The local-only e2e helper `GET /api/dev/lead-form` (S1-006): returns the caller's active
organization's form key; never served outside APP_ENV=local; another organization is a 404."""

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.permissions import Role
from app.main import create_app
from app.modules.leads.lead_forms import core
from app.modules.leads.lead_forms.models import LeadForm
from tests.leads.leadkit import client_for, member, new_org

DEV_KEY = "/api/dev/lead-form"


@pytest.fixture
def local_app(app: FastAPI, settings: Settings) -> FastAPI:
    local_settings = settings.model_copy(update={"app_env": "local"})
    application = create_app(local_settings)
    application.dependency_overrides.update(app.dependency_overrides)
    application.dependency_overrides[get_settings] = lambda: local_settings
    return application


async def _forms(db: AsyncSession, org_id: object) -> int:
    return (
        await db.scalar(
            select(func.count()).select_from(LeadForm).where(LeadForm.organization_id == org_id)
        )
        or 0
    )


async def test_dev_key_is_scoped_to_callers_org(
    local_app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    a = await new_org(db_session, settings, name="Owner A")
    b = await new_org(db_session, settings, name="Owner B")
    async with await client_for(local_app, db_session, a.owner.id, a.id) as owner_a:
        own = await owner_a.get(DEV_KEY)
        assert own.status_code == 200
        form = await core.ensure_lead_form(db_session, a.ctx)
        assert own.json() == {"public_key": form.public_key}
        # A's user naming B's organization: not a member, so 404, and nothing is created for B.
        foreign = await owner_a.get(DEV_KEY, headers={"X-Organization-Id": str(b.id)})
        assert foreign.status_code == 404
    assert await _forms(db_session, b.id) == 0


async def test_dev_key_needs_leads_manage(
    local_app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    a = await new_org(db_session, settings)
    field_user, _ = await member(db_session, settings, a, Role.FIELD, name="Field Person")
    async with await client_for(local_app, db_session, field_user.id, a.id) as field:
        assert (await field.get(DEV_KEY)).status_code == 403
    assert await _forms(db_session, a.id) == 0


async def test_dev_key_not_served_outside_local(
    app: FastAPI, db_session: AsyncSession, settings: Settings
) -> None:
    a = await new_org(db_session, settings)
    async with await client_for(app, db_session, a.owner.id, a.id) as owner:
        assert (await owner.get(DEV_KEY)).status_code == 404
