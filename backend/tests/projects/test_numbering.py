"""S1-008 AC2: project numbers (auto `P-0001`, unique per organization, safe under concurrency)."""

import asyncio
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.core.errors import BusinessRuleError
from app.core.permissions import Role
from app.modules.audit.models import AuditLog
from app.modules.auth.models import User
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.projects import service
from app.modules.projects.models import Project, ProjectNumberSequence, ProjectTeamMember
from app.modules.projects.schemas import ProjectCreate
from tests.factories import add_member, make_org, make_user, tenant_context
from tests.projects.conftest import PROJECTS, Crew


async def test_auto_numbers_sequential(crew: Crew) -> None:
    numbers = [(await crew.create(name=f"Job {n}")).number for n in range(3)]
    assert numbers == ["P-0001", "P-0002", "P-0003"]
    counter = await crew.db.scalar(
        select(ProjectNumberSequence.last_value).where(
            ProjectNumberSequence.organization_id == crew.org_id
        )
    )
    assert counter == 3


async def test_skips_user_taken_number(crew: Crew) -> None:
    await crew.create(name="Typed", number="P-0002")
    await crew.create(name="Typed lower", number="p-0003")  # uniqueness ignores case
    numbers = [(await crew.create(name=f"Auto {n}")).number for n in range(3)]
    assert numbers == ["P-0001", "P-0004", "P-0005"]


async def test_typed_duplicate_422_names_field(crew: Crew) -> None:
    first = await crew.create(name="First")
    async with await crew.client("owner") as c:
        duplicate = await c.post(PROJECTS, json={"name": "Second", "number": first.number})
        case_dup = await c.post(PROJECTS, json={"name": "Third", "number": "p-0001"})
        other = await c.post(PROJECTS, json={"name": "Fourth", "number": "K-1"})
        renumber = await c.patch(f"{PROJECTS}/{other.json()['id']}", json={"number": "P-0001"})
        keep_own = await c.patch(f"{PROJECTS}/{first.id}", json={"number": "p-0001"})
    for response in (duplicate, case_dup, renumber):
        assert response.status_code == 422, response.text
        error = response.json()["error"]
        assert error["code"] == "validation_error"
        assert [(d["field"], d["code"]) for d in error["details"]] == [
            ("body.number", "number_taken")
        ]
    assert duplicate.json()["error"]["details"][0]["message"] == (
        "Project number P-0001 is already used."
    )
    assert other.status_code == 201
    assert keep_own.status_code == 200  # a project may keep (or re-case) its own number
    assert keep_own.json()["number"] == "p-0001"


async def test_archived_numbers_are_not_reused(crew: Crew) -> None:
    first = await crew.create(name="First")
    await service.archive_project(crew.db, await crew.ctx("owner"), first.id)
    second = await crew.create(name="Second")
    assert second.number == "P-0002"
    with pytest.raises(BusinessRuleError):
        await crew.create(name="Typed", number="P-0001")


async def test_same_number_other_org_ok(
    crew: Crew, db_session: AsyncSession, settings: Settings
) -> None:
    await crew.create(name="Ours", number="SHARED-1")
    other_owner = await make_user(db_session, settings)
    other = await make_org(db_session, other_owner, name="Other")
    ctx = await tenant_context(db_session, other_owner.id, other.id)
    theirs = await service.create_project(
        db_session, ctx, ProjectCreate(name="Theirs", number="SHARED-1")
    )
    auto = await service.create_project(db_session, ctx, ProjectCreate(name="Auto"))
    assert theirs.number == "SHARED-1"
    assert auto.number == "P-0001"  # each organization has its own counter


# --- Concurrency (real commits on separate connections) -----------------------------------------


@pytest.fixture
async def committed_org(
    test_engine: AsyncEngine, test_settings: Settings
) -> AsyncIterator[tuple[UUID, list[UUID]]]:
    async with AsyncSession(test_engine, expire_on_commit=False) as db:
        first = await make_user(db, test_settings)
        second = await make_user(db, test_settings)
        org = await make_org(db, first)
        await add_member(db, org.id, second, Role.PROJECT_MANAGER)
    try:
        yield org.id, [first.id, second.id]
    finally:
        async with AsyncSession(test_engine) as db:
            await db.execute(
                delete(ProjectTeamMember).where(ProjectTeamMember.organization_id == org.id)
            )
            await db.execute(delete(Project).where(Project.organization_id == org.id))
            await db.execute(
                delete(ProjectNumberSequence).where(ProjectNumberSequence.organization_id == org.id)
            )
            await db.execute(delete(AuditLog).where(AuditLog.organization_id == org.id))
            await db.execute(delete(RolePermission).where(RolePermission.organization_id == org.id))
            await db.execute(delete(Membership).where(Membership.organization_id == org.id))
            await db.execute(delete(Organization).where(Organization.id == org.id))
            await db.execute(delete(User).where(User.id.in_([first.id, second.id])))
            await db.commit()


async def _create_in_own_session(
    engine: AsyncEngine, org_id: UUID, user_id: UUID, data: ProjectCreate
) -> str:
    async with AsyncSession(engine, expire_on_commit=False) as db:
        ctx = await tenant_context(db, user_id, org_id)
        await db.commit()  # end the read transaction before the create starts
        return (await service.create_project(db, ctx, data)).number


async def test_concurrent_creates_unique(
    test_engine: AsyncEngine, committed_org: tuple[UUID, list[UUID]]
) -> None:
    org_id, (a, b) = committed_org
    numbers = await asyncio.gather(
        *(
            _create_in_own_session(test_engine, org_id, user, ProjectCreate(name=f"Job {n}"))
            for n, user in enumerate([a, b, a, b, a, b])
        )
    )
    assert sorted(numbers) == [f"P-{n:04d}" for n in range(1, 7)]


async def test_concurrent_typed_duplicates_one_wins(
    test_engine: AsyncEngine, committed_org: tuple[UUID, list[UUID]]
) -> None:
    """Two people typing the same number at once: exactly one gets it, the other a 422."""
    org_id, (a, b) = committed_org
    results = await asyncio.gather(
        _create_in_own_session(test_engine, org_id, a, ProjectCreate(name="A", number="X-1")),
        _create_in_own_session(test_engine, org_id, b, ProjectCreate(name="B", number="x-1")),
        return_exceptions=True,
    )
    wins = [r for r in results if isinstance(r, str)]
    losses = [r for r in results if isinstance(r, BusinessRuleError)]
    assert len(wins) == 1, results
    assert len(losses) == 1, results
    assert losses[0].details is not None
    assert losses[0].details[0].code == "number_taken"
    async with AsyncSession(test_engine) as db:
        count = len(
            (await db.scalars(select(Project.id).where(Project.organization_id == org_id))).all()
        )
    assert count == 1
