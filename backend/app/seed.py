"""Minimal local seed (S0-009): `python -m app.seed` (`make seed`).

Two organizations and four email-verified users sharing the documented local password, so the
"Log in as..." shortcut, manual testing and cross-tenant checks have data. Idempotent: existing
users, organizations and memberships are left alone. Uses services only. Refuses to run unless
APP_ENV=local.
"""

import asyncio
import sys
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, SettingsError, get_settings
from app.core.ids import uuid7
from app.core.permissions import Role
from app.core.tenancy import Principal
from app.modules.auth import service as auth
from app.modules.auth.schemas import UserOut
from app.modules.orgs import service as orgs

SEED_PASSWORD = "local-password-1"  # noqa: S105  (public, documented in the README; local only)


@dataclass(frozen=True, slots=True)
class SeedUser:
    email: str
    name: str
    organization: str
    role: Role


SEED_USERS: tuple[SeedUser, ...] = (
    SeedUser("owner.acme@example.com", "Olivia Owner", "Acme Builders", Role.OWNER),
    SeedUser("pm.acme@example.com", "Paul Manager", "Acme Builders", Role.PROJECT_MANAGER),
    SeedUser("field.acme@example.com", "Fiona Field", "Acme Builders", Role.FIELD),
    SeedUser("owner.beta@example.com", "Bob Beta", "Beta Remodeling", Role.OWNER),
)


@dataclass(slots=True)
class SeedResult:
    created_users: list[str] = field(default_factory=list)
    created_organizations: list[str] = field(default_factory=list)
    created_memberships: list[str] = field(default_factory=list)
    organization_ids: dict[str, UUID] = field(default_factory=dict)


async def _ensure_user(
    db: AsyncSession, settings: Settings, spec: SeedUser, out: SeedResult
) -> UserOut:
    existing = await auth.find_user_by_email(db, email=spec.email)
    if existing is not None:
        return existing
    user = await auth.create_user(
        db, settings, email=spec.email, name=spec.name, password=SEED_PASSWORD, verified=True
    )
    await db.commit()
    out.created_users.append(spec.email)
    return user


async def _org_id_of(db: AsyncSession, user_id: UUID, name: str) -> UUID | None:
    for membership in await orgs.list_memberships(db, user_id=user_id):
        if membership.organization_name == name:
            return membership.organization_id
    return None


async def run_seed(db: AsyncSession, settings: Settings) -> SeedResult:
    out = SeedResult()
    # Owners first: each organization is created by (and owned by) its owner.
    for spec in sorted(SEED_USERS, key=lambda s: s.role != Role.OWNER):
        user = await _ensure_user(db, settings, spec, out)
        org_id = out.organization_ids.get(spec.organization) or await _org_id_of(
            db, user.id, spec.organization
        )
        if org_id is None and spec.role == Role.OWNER:
            principal = Principal(
                user_id=user.id, session_id=uuid7(), email=user.email, email_verified=True
            )
            org = await orgs.create_organization(db, principal, name=spec.organization)
            out.created_organizations.append(org.name)
            org_id = org.id
        if org_id is None:
            raise RuntimeError(f"seed: no owner seeded for {spec.organization!r}")
        out.organization_ids[spec.organization] = org_id
        if await _org_id_of(db, user.id, spec.organization) is None:
            await orgs.system_add_member(
                db, organization_id=org_id, user_id=user.id, role=spec.role
            )
            await db.commit()
            out.created_memberships.append(f"{spec.email} -> {spec.organization} ({spec.role})")
    return out


async def _main(settings: Settings) -> SeedResult:
    from app.core.db import get_engine, get_sessionmaker

    try:
        async with get_sessionmaker()() as db:
            return await run_seed(db, settings)
    finally:
        await get_engine().dispose()


def main() -> int:
    try:
        settings = get_settings()
    except SettingsError as exc:
        print(exc, file=sys.stderr)
        return 2
    if settings.app_env != "local":
        print("Refusing to seed: APP_ENV must be local.", file=sys.stderr)
        return 2
    result = asyncio.run(_main(settings))
    print(
        f"Seed done: {len(result.created_users)} user(s), "
        f"{len(result.created_organizations)} organization(s), "
        f"{len(result.created_memberships)} membership(s) created."
    )
    for spec in SEED_USERS:
        print(f"  {spec.email:<26} {spec.organization} ({spec.role})")
    print("Shared password: see the README (Seed data).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
