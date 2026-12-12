"""S0-009 AC7: the minimal local seed."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import seed
from app.core.config import Settings
from app.core.permissions import Role
from app.modules.auth.models import User
from app.modules.orgs.models import Membership, Organization
from app.seed import SEED_PASSWORD, SEED_USERS, run_seed
from tests.helpers.client import ApiClient

EXPECTED = {
    ("owner.acme@example.com", "Acme Builders", Role.OWNER.value),
    ("pm.acme@example.com", "Acme Builders", Role.PROJECT_MANAGER.value),
    ("field.acme@example.com", "Acme Builders", Role.FIELD.value),
    ("owner.beta@example.com", "Beta Remodeling", Role.OWNER.value),
}


async def _snapshot(db: AsyncSession) -> set[tuple[str, str, str]]:
    rows = await db.execute(
        select(User.email, Organization.name, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(User.email.in_([s.email for s in SEED_USERS]))
    )
    return {(r.email, r.name, r.role) for r in rows}


async def _count(db: AsyncSession, model: type[User] | type[Organization]) -> int:
    return int((await db.execute(select(func.count()).select_from(model))).scalar_one())


async def test_seed_creates_two_orgs_idempotently(
    db_session: AsyncSession, settings: Settings
) -> None:
    users_before = await _count(db_session, User)
    orgs_before = await _count(db_session, Organization)

    first = await run_seed(db_session, settings)
    assert sorted(first.created_users) == sorted(s.email for s in SEED_USERS)
    assert sorted(first.created_organizations) == ["Acme Builders", "Beta Remodeling"]
    assert await _snapshot(db_session) == EXPECTED

    second = await run_seed(db_session, settings)
    assert second.created_users == []
    assert second.created_organizations == []
    assert second.created_memberships == []
    assert await _snapshot(db_session) == EXPECTED
    assert await _count(db_session, User) == users_before + 4
    assert await _count(db_session, Organization) == orgs_before + 2

    verified = await db_session.execute(
        select(User.email_verified_at).where(User.email.in_([s.email for s in SEED_USERS]))
    )
    assert all(value is not None for value in verified.scalars())


async def test_seeded_users_sign_in_with_the_documented_password(
    client: ApiClient, db_session: AsyncSession, settings: Settings
) -> None:
    await run_seed(db_session, settings)
    response = await client.post(
        "/api/v1/auth/sign-in",
        json={"email": "owner.beta@example.com", "password": SEED_PASSWORD},
    )
    assert response.status_code == 200
    assert [m["organization_name"] for m in response.json()["memberships"]] == ["Beta Remodeling"]


def test_main_refuses_outside_local(capsys: pytest.CaptureFixture[str]) -> None:
    # The test process runs with APP_ENV=test.
    assert seed.main() == 2
    assert "APP_ENV must be local" in capsys.readouterr().err
