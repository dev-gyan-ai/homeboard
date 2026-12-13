"""AC9: the last Owner can't be removed or demoted (service rule, under a row lock)."""

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.orgs import service
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.orgs.service import LastOwnerError
from tests.factories import add_member, make_org, make_user, tenant_context


async def _owner_count(db: AsyncSession, org_id: UUID) -> int:
    stmt = select(func.count()).where(
        Membership.organization_id == org_id, Membership.role == "owner"
    )
    return int((await db.execute(stmt)).scalar_one())


async def test_demoting_sole_owner_fails(db_session: AsyncSession, settings: Settings) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    ctx = await tenant_context(db_session, owner.id, org.id)
    with pytest.raises(LastOwnerError) as exc:
        await service.change_member_role(
            db_session, ctx, membership_id=ctx.membership_id, role=Role.PROJECT_MANAGER
        )
    assert exc.value.status_code == 422
    assert exc.value.code == "last_owner"
    assert await _owner_count(db_session, org.id) == 1


async def test_removing_sole_owner_fails(db_session: AsyncSession, settings: Settings) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    ctx = await tenant_context(db_session, owner.id, org.id)
    with pytest.raises(LastOwnerError):
        await service.remove_member(db_session, ctx, membership_id=ctx.membership_id)
    assert await _owner_count(db_session, org.id) == 1


async def test_with_two_owners_demoting_one_succeeds_and_is_audited(
    db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    second = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    second_id = await add_member(db_session, org.id, second, Role.OWNER)
    ctx = await tenant_context(db_session, owner.id, org.id)

    await service.change_member_role(db_session, ctx, membership_id=second_id, role=Role.OFFICE)

    assert await _owner_count(db_session, org.id) == 1
    row = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "membership.role_changed")
        )
    ).scalar_one()
    assert row.organization_id == org.id
    assert row.actor_user_id == owner.id
    assert row.entity_id == second_id
    assert row.metadata_ == {"user_id": str(second.id), "from": "owner", "to": "office"}

    # Now the original owner is the last one again.
    with pytest.raises(LastOwnerError):
        await service.change_member_role(
            db_session, ctx, membership_id=ctx.membership_id, role=Role.OFFICE
        )


async def test_removing_a_member_is_audited(db_session: AsyncSession, settings: Settings) -> None:
    owner = await make_user(db_session, settings)
    field = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    field_id = await add_member(db_session, org.id, field, Role.FIELD)
    ctx = await tenant_context(db_session, owner.id, org.id)

    await service.remove_member(db_session, ctx, membership_id=field_id)

    assert await db_session.get(Membership, field_id) is None
    row = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "membership.removed"))
    ).scalar_one()
    assert row.entity_id == field_id
    assert row.metadata_ == {
        "user_id": str(field.id),
        "role": "field",
        "project_teams_left": 0,
    }


async def test_removing_one_of_two_owners_succeeds(
    db_session: AsyncSession, settings: Settings
) -> None:
    owner = await make_user(db_session, settings)
    second = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    await add_member(db_session, org.id, second, Role.OWNER)
    ctx = await tenant_context(db_session, owner.id, org.id)
    await service.remove_member(db_session, ctx, membership_id=ctx.membership_id)  # self
    assert await _owner_count(db_session, org.id) == 1


async def test_target_in_another_org_is_not_found(
    db_session: AsyncSession, settings: Settings
) -> None:
    owner_a = await make_user(db_session, settings)
    owner_b = await make_user(db_session, settings)
    org_a = await make_org(db_session, owner_a)
    org_b = await make_org(db_session, owner_b)
    second_b = await make_user(db_session, settings)
    victim_id = await add_member(db_session, org_b.id, second_b, Role.OWNER)
    ctx_a = await tenant_context(db_session, owner_a.id, org_a.id)

    with pytest.raises(NotFoundError):
        await service.change_member_role(
            db_session, ctx_a, membership_id=victim_id, role=Role.FIELD
        )
    with pytest.raises(NotFoundError):
        await service.remove_member(db_session, ctx_a, membership_id=victim_id)
    assert (await db_session.get(Membership, victim_id)) is not None
    assert await _owner_count(db_session, org_b.id) == 2


async def test_same_role_is_a_no_op(db_session: AsyncSession, settings: Settings) -> None:
    owner = await make_user(db_session, settings)
    org = await make_org(db_session, owner)
    ctx = await tenant_context(db_session, owner.id, org.id)
    await service.change_member_role(
        db_session, ctx, membership_id=ctx.membership_id, role=Role.OWNER
    )
    count = select(func.count()).where(AuditLog.action == "membership.role_changed")
    assert (await db_session.execute(count)).scalar_one() == 0


# --- Concurrency: real committed rows, separate connections ---------------------------------


@pytest.fixture
async def committed_two_owner_org(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[tuple[UUID, list[UUID], list[UUID]]]:
    """An org with two owners committed for real (not inside the per-test rollback)."""
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        first = await make_user(db, test_settings)
        second = await make_user(db, test_settings)
        org = await make_org(db, first)
        await add_member(db, org.id, second, Role.OWNER)
        ids = list(
            (
                await db.execute(
                    select(Membership.id)
                    .where(Membership.organization_id == org.id)
                    .order_by(Membership.id)
                )
            ).scalars()
        )
    try:
        yield org.id, ids, [first.id, second.id]
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(delete(AuditLog).where(AuditLog.organization_id == org.id))
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id.in_([first.id, second.id])))
            await db.commit()


@pytest.mark.parametrize("operation", ["demote", "remove"])
async def test_concurrent_demotions_keep_one_owner(
    test_engine: AsyncEngine,
    committed_two_owner_org: tuple[UUID, list[UUID], list[UUID]],
    operation: str,
) -> None:
    """Two owners each demote (or remove) the *other* at the same time: the owner-row lock
    serializes them, so exactly one succeeds and one owner remains."""
    org_id, membership_ids, user_ids = committed_two_owner_org
    by_user: dict[UUID, UUID] = {}
    async with AsyncSession(test_engine) as db:
        for row in await db.execute(
            select(Membership.user_id, Membership.id).where(Membership.organization_id == org_id)
        ):
            by_user[row.user_id] = row.id

    # Both owners' contexts are built before either acts. Building them inside `act` let one
    # demotion commit before the other owner's context was read, so that owner was already Field
    # and got a 403 instead of reaching the owner-row lock (a flaky CI failure, 2026-12-13).
    contexts = {}
    for actor in user_ids:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            contexts[actor] = await tenant_context(db, actor, org_id)

    async def act(actor: UUID, target: UUID) -> str:
        async with AsyncSession(test_engine, expire_on_commit=False) as db:
            ctx = contexts[actor]
            try:
                if operation == "demote":
                    await service.change_member_role(db, ctx, membership_id=target, role=Role.FIELD)
                else:
                    await service.remove_member(db, ctx, membership_id=target)
            except LastOwnerError:
                return "blocked"
            return "ok"

    first, second = user_ids
    results = await asyncio.gather(act(first, by_user[second]), act(second, by_user[first]))
    assert sorted(results) == ["blocked", "ok"]
    async with AsyncSession(test_engine) as db:
        assert await _owner_count(db, org_id) == 1
    assert len(membership_ids) == 2
