"""S1-007 AC6: Owner and Project Manager manage the form; Office, Field, Client and Sub get 403
on all four routes."""

from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.core.permissions import Role
from app.modules.leads.lead_forms import core, service
from app.modules.leads.lead_forms.schemas import LeadFormUpdate
from tests.leads.leadkit import client_for, member, new_org

FORMS = "/api/v1/lead-forms"


def _routes(form_id: UUID) -> list[tuple[str, str, dict[str, Any] | None]]:
    return [
        ("GET", FORMS, None),
        ("GET", f"{FORMS}/{form_id}", None),
        ("PATCH", f"{FORMS}/{form_id}", {"enabled": False}),
        ("POST", f"{FORMS}/{form_id}/rotate-key", None),
    ]


@pytest.mark.parametrize("role", [Role.OWNER, Role.PROJECT_MANAGER])
async def test_owner_and_pm_reach_every_route(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    org = await new_org(db_session, settings)
    user, _ = await member(db_session, settings, org, role)
    form = await core.ensure_lead_form(db_session, org.ctx)
    async with await client_for(app, db_session, user.id, org.id) as c:
        for method, url, body in _routes(form.id):
            response = await c.request(method, url, json=body)
            assert response.is_success, (method, url, response.status_code)


@pytest.mark.parametrize("role", [Role.OFFICE, Role.FIELD, Role.CLIENT, Role.SUB])
async def test_other_roles_get_403_on_every_route(
    app: FastAPI, db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    org = await new_org(db_session, settings)
    user, ctx = await member(db_session, settings, org, role)
    form_id = (await core.ensure_lead_form(db_session, org.ctx)).id
    async with await client_for(app, db_session, user.id, org.id) as c:
        for method, url, body in _routes(form_id):
            response = await c.request(method, url, json=body)
            assert response.status_code == 403, (method, url, response.status_code)
    # The services refuse too, and nothing changed.
    with pytest.raises(PermissionDeniedError):
        await service.list_lead_forms(db_session, ctx)
    with pytest.raises(PermissionDeniedError):
        await service.get_lead_form(db_session, ctx, form_id)
    with pytest.raises(PermissionDeniedError):
        await service.update_lead_form(db_session, ctx, form_id, LeadFormUpdate(enabled=False))
    with pytest.raises(PermissionDeniedError):
        await service.rotate_lead_form_key(db_session, ctx, form_id)
    row = (
        await db_session.execute(
            text("SELECT enabled, key_rotated_at FROM lead_forms WHERE id = :i"), {"i": form_id}
        )
    ).one()
    assert (row.enabled, row.key_rotated_at) == (True, None)
