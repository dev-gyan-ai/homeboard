"""AC7: services check permissions themselves, with no HTTP involved."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import PermissionDeniedError
from app.core.permissions import Role
from app.modules.orgs import service
from tests.factories import add_member, make_org, make_user, tenant_context


@pytest.mark.parametrize("role", [Role.PROJECT_MANAGER, Role.FIELD, Role.OFFICE, Role.CLIENT])
async def test_change_member_role_requires_members_manage(
    db_session: AsyncSession, settings: Settings, role: Role
) -> None:
    owner = await make_user(db_session, settings)
    actor = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await add_member(db_session, org.id, actor, role)
    ctx = await tenant_context(db_session, actor.id, org.id)
    owner_ctx = await tenant_context(db_session, owner.id, org.id)

    with pytest.raises(PermissionDeniedError):
        await service.change_member_role(
            db_session, ctx, membership_id=owner_ctx.membership_id, role=Role.FIELD
        )
    with pytest.raises(PermissionDeniedError):
        await service.remove_member(db_session, ctx, membership_id=owner_ctx.membership_id)
    # Nothing changed.
    assert (await tenant_context(db_session, owner.id, org.id)).role is Role.OWNER
