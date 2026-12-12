import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.permissions import Role
from app.core.tenancy import Principal, TenantContext
from app.modules.auth import service
from app.modules.auth.schemas import UserOut
from app.modules.orgs import service as orgs_service
from app.modules.orgs.schemas import OrganizationOut

DEFAULT_PASSWORD = "correct-horse-1"  # noqa: S105


async def make_user(
    db: AsyncSession,
    settings: Settings,
    *,
    email: str | None = None,
    name: str = "Test User",
    password: str | None = DEFAULT_PASSWORD,
    verified: bool = True,
) -> UserOut:
    """Create a user through the auth service (committed to the test savepoint)."""
    user = await service.create_user(
        db,
        settings,
        email=email or f"user-{uuid.uuid4().hex[:12]}@example.com",
        name=name,
        password=password,
        verified=verified,
    )
    await db.commit()
    return user


def principal_of(user: UserOut, session_id: uuid.UUID | None = None) -> Principal:
    """A `Principal` for service-level tests (no real session row needed)."""
    return Principal(
        user_id=user.id,
        session_id=session_id or uuid.uuid4(),
        email=user.email,
        email_verified=user.email_verified,
    )


async def make_org(
    db: AsyncSession, owner: UserOut, *, name: str = "Acme Builders"
) -> OrganizationOut:
    """Create an organization through the service; `owner` becomes its Owner (committed)."""
    return await orgs_service.create_organization(db, principal_of(owner), name=name)


async def add_member(db: AsyncSession, org_id: uuid.UUID, user: UserOut, role: Role) -> uuid.UUID:
    """Add a membership with the system function (committed). Returns the membership ID."""
    membership_id = await orgs_service.system_add_member(
        db, organization_id=org_id, user_id=user.id, role=role
    )
    await db.commit()
    return membership_id


async def tenant_context(
    db: AsyncSession, user_id: uuid.UUID, organization_id: uuid.UUID
) -> TenantContext:
    """The TenantContext the request dependency would build (membership must exist)."""
    grant = await orgs_service.resolve_membership(
        db, user_id=user_id, organization_id=organization_id
    )
    assert grant is not None, "not a member"
    return TenantContext(
        organization_id=organization_id,
        user_id=user_id,
        session_id=uuid.uuid4(),
        membership_id=grant.membership_id,
        role=grant.role,
        permissions=grant.permissions,
    )
