"""Shared fixtures for the projects tests (S1-008): one organization with a user per builder
role, and helpers to call the API or the service as each of them."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID

import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from app.core.tenancy import TenantContext
from app.modules.auth.schemas import UserOut
from app.modules.projects import service
from app.modules.projects.schemas import ProjectCreate, ProjectOut
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.helpers.auth import signed_in_client
from tests.helpers.client import ApiClient

PROJECTS = "/api/v1/projects"


@dataclass
class Crew:
    org_id: UUID
    owner: UserOut
    pm: UserOut
    office: UserOut
    field: UserOut
    client_user: UserOut
    sub_user: UserOut
    db: AsyncSession
    app: FastAPI

    def user(self, role: str) -> UserOut:
        users = {
            "owner": self.owner,
            "project_manager": self.pm,
            "office": self.office,
            "field": self.field,
            "client": self.client_user,
            "sub": self.sub_user,
        }
        return users[role]

    async def ctx(self, role: str) -> TenantContext:
        return await tenant_context(self.db, self.user(role).id, self.org_id)

    async def client(self, role: str) -> ApiClient:
        """A signed-in browser for `role` with this organization active (caller closes it)."""
        return await signed_in_client(self.app, self.db, self.user(role).id, org_id=self.org_id)

    async def create(self, role: str = "owner", **fields: Any) -> ProjectOut:
        body = {"name": "Kitchen remodel", **fields}
        return await service.create_project(
            self.db, await self.ctx(role), ProjectCreate.model_validate(body)
        )


@pytest.fixture
async def crew(app: FastAPI, db_session: AsyncSession, settings: Settings) -> Crew:
    owner = await make_user(db_session, settings, name="Olive Owner")
    pm = await make_user(db_session, settings, name="Pat Manager")
    office = await make_user(db_session, settings, name="Oscar Office")
    field = await make_user(db_session, settings, name="Fran Field")
    client_user = await make_user(db_session, settings, name="Cleo Client")
    sub_user = await make_user(db_session, settings, name="Sam Sub")
    org = await make_org(db_session, owner)
    await add_member(db_session, org.id, pm, Role.PROJECT_MANAGER)
    await add_member(db_session, org.id, office, Role.OFFICE)
    await add_member(db_session, org.id, field, Role.FIELD)
    await add_member(db_session, org.id, client_user, Role.CLIENT)
    await add_member(db_session, org.id, sub_user, Role.SUB)
    return Crew(org.id, owner, pm, office, field, client_user, sub_user, db_session, app)
