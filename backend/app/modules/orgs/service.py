"""Organizations, memberships and the per-organization role-permission rows.

Tenant services take `ctx: TenantContext` and call `ctx.require(...)` before anything else,
whether or not the router already checked. Documented exceptions (no tenant exists yet, or the
caller is choosing one): `create_organization`, `resolve_membership`, `list_memberships`,
`memberships_for_user`, `activate_organization` and the system functions `system_add_member` and
`system_organization_is_active`.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Protocol
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ConflictError, ErrorDetail, NotFoundError
from app.core.localtime import DEFAULT_ORG_TIMEZONE, is_valid_timezone, local_date, zone
from app.core.permissions import DEFAULT_ROLE_PERMISSIONS, Perm, Role
from app.core.tenancy import ORG_NOT_FOUND_MESSAGE, Principal, TenantContext
from app.modules.audit import service as audit
from app.modules.orgs.models import Membership, Organization, RolePermission
from app.modules.orgs.schemas import (
    CurrentOrganizationOut,
    MembershipGrant,
    MembershipSummary,
    OrganizationOut,
    TeamMemberOut,
)

MEMBER_NOT_FOUND_MESSAGE = "Member not found."
TIMEZONE_KEY = "timezone"  # organizations.settings key holding the IANA zone name
UNNAMED_TEAMMATE = "Unnamed teammate"
# Builder-side roles: the people a picker may assign work to. Client and Sub are never "team".
TEAM_ROLES: frozenset[Role] = frozenset({Role.OWNER, Role.PROJECT_MANAGER, Role.FIELD, Role.OFFICE})


class LastOwnerError(BusinessRuleError):
    code = "last_owner"
    default_message = "An organization must keep at least one owner."


MANAGER_ROLES: frozenset[Role] = frozenset({Role.OWNER, Role.PROJECT_MANAGER})


class _ProjectLike(Protocol):
    @property
    def id(self) -> UUID: ...
    @property
    def name(self) -> str: ...


class SoleProjectManagerError(ConflictError):
    """409 `sole_project_manager`: the member is the only current Owner or Project Manager on
    the team of the listed projects. `details` has one entry per project: `field` is the project
    id, `message` its name, `code` is `sole_project_manager`."""

    code = "sole_project_manager"
    default_message = (
        "This person is the only Owner or Project Manager on some projects. "
        "Assign another manager to those projects first."
    )

    def __init__(self, project_refs: Sequence[_ProjectLike]) -> None:
        super().__init__(
            details=[
                ErrorDetail(field=str(ref.id), message=ref.name, code=self.code)
                for ref in project_refs
            ]
        )


@dataclass(frozen=True, slots=True)
class UserMemberships:
    memberships: list[MembershipSummary]
    default_organization_id: UUID | None


def _live_org(organization_id: Any) -> ColumnElement[bool]:
    """Join condition: the membership's organization exists and is not soft-deleted."""
    return and_(Organization.id == organization_id, Organization.deleted_at.is_(None))


# --- Creating and choosing an organization (principal, no tenant yet) ---------------------


async def create_organization(
    db: AsyncSession,
    principal: Principal,
    *,
    name: str,
    timezone: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> OrganizationOut:
    """Organization, Owner membership, seeded role permissions and the audit row: one
    transaction, one commit. Any failure before the commit leaves nothing behind.

    `timezone` is the browser's IANA zone; a missing or unknown one stores
    `DEFAULT_ORG_TIMEZONE`, and creation still succeeds."""
    stored_zone = timezone if is_valid_timezone(timezone) else DEFAULT_ORG_TIMEZONE
    try:
        org = Organization(name=name, settings={TIMEZONE_KEY: stored_zone})
        db.add(org)
        await db.flush()
        membership = Membership(
            organization_id=org.id,
            user_id=principal.user_id,
            role=Role.OWNER.value,
            last_active_at=func.clock_timestamp(),  # one DB clock orders every choice
        )
        db.add(membership)
        await db.execute(
            insert(RolePermission),
            [
                {"organization_id": org.id, "role": role.value, "permission": perm.value}
                for role, perms in DEFAULT_ROLE_PERMISSIONS.items()
                for perm in sorted(perms)
            ],
        )
        await db.flush()
        await audit.record(
            db,
            action="org.created",
            actor_user_id=principal.user_id,
            organization_id=org.id,
            entity_type="organization",
            entity_id=org.id,
            ip=ip,
            user_agent=user_agent,
            metadata={"membership_id": str(membership.id), "timezone": stored_zone},
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return OrganizationOut(id=org.id, name=org.name, role=Role.OWNER)


async def resolve_membership(
    db: AsyncSession, *, user_id: UUID, organization_id: UUID
) -> MembershipGrant | None:
    """One query: membership + live organization + that role's permission rows."""
    permissions = func.array_agg(RolePermission.permission).filter(
        RolePermission.permission.is_not(None)
    )
    row = (
        await db.execute(
            select(Membership.id, Membership.role, permissions.label("permissions"))
            .join(Organization, _live_org(Membership.organization_id))
            .outerjoin(
                RolePermission,
                and_(
                    RolePermission.organization_id == Membership.organization_id,
                    RolePermission.role == Membership.role,
                ),
            )
            .where(Membership.user_id == user_id, Membership.organization_id == organization_id)
            .group_by(Membership.id, Membership.role)
        )
    ).first()
    if row is None:
        return None
    return MembershipGrant(
        membership_id=row.id,
        role=Role(row.role),
        permissions=frozenset(row.permissions or ()),
    )


async def list_memberships(db: AsyncSession, *, user_id: UUID) -> list[MembershipSummary]:
    return (await memberships_for_user(db, user_id=user_id)).memberships


async def memberships_for_user(db: AsyncSession, *, user_id: UUID) -> UserMemberships:
    """Memberships ordered by organization name, and the organization to open by default: the
    latest non-null `last_active_at`, else the only membership, else none."""
    rows = (
        await db.execute(
            select(
                Membership.organization_id,
                Organization.name,
                Membership.role,
                Membership.last_active_at,
            )
            .join(Organization, _live_org(Membership.organization_id))
            .where(Membership.user_id == user_id)
            .order_by(Organization.name, Membership.organization_id)
        )
    ).all()
    summaries = [
        MembershipSummary(
            organization_id=row.organization_id,
            organization_name=row.name,
            role=Role(row.role),
        )
        for row in rows
    ]
    active = [row for row in rows if row.last_active_at is not None]
    default: UUID | None = None
    if active:
        default = max(active, key=lambda row: row.last_active_at).organization_id
    elif len(rows) == 1:
        default = rows[0].organization_id
    return UserMemberships(memberships=summaries, default_organization_id=default)


async def activate_organization(
    db: AsyncSession, principal: Principal, organization_id: UUID
) -> None:
    """Remember the organization the user last chose. Non-members get 404."""
    live = select(Organization.id).where(_live_org(organization_id))
    result = await db.execute(
        update(Membership)
        .where(
            Membership.user_id == principal.user_id,
            Membership.organization_id == organization_id,
            Membership.organization_id.in_(live),
        )
        .values(last_active_at=func.clock_timestamp())
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        await db.rollback()
        raise NotFoundError(ORG_NOT_FOUND_MESSAGE)
    await db.commit()


# --- Tenant services -----------------------------------------------------------------------


def _stored_timezone(settings: dict[str, Any] | None) -> str:
    """The organization's zone name: `settings["timezone"]` if it is a known IANA name, else
    `DEFAULT_ORG_TIMEZONE` (never set, or a value that is no longer in the zone database)."""
    value = (settings or {}).get(TIMEZONE_KEY)
    return value if is_valid_timezone(value) else DEFAULT_ORG_TIMEZONE


def _current_out(org: Organization, ctx: TenantContext) -> CurrentOrganizationOut:
    return CurrentOrganizationOut(
        id=org.id,
        name=org.name,
        role=ctx.role,
        permissions=sorted(ctx.permissions),
        timezone=_stored_timezone(org.settings),
    )


async def get_current_organization(db: AsyncSession, ctx: TenantContext) -> CurrentOrganizationOut:
    """Any member may read it (including the zone name); no permission beyond membership."""
    org = (
        await db.execute(select(Organization).where(_live_org(ctx.organization_id)))
    ).scalar_one_or_none()
    if org is None:
        raise NotFoundError(ORG_NOT_FOUND_MESSAGE)
    return _current_out(org, ctx)


class TimezoneInvalidError(BusinessRuleError):
    code = "validation_error"
    default_message = "Request validation failed."

    def __init__(self) -> None:
        super().__init__(
            details=[
                ErrorDetail(
                    field="body.timezone",
                    message="Choose a time zone from the list.",
                    code="timezone_invalid",
                )
            ]
        )


async def update_timezone(
    db: AsyncSession,
    ctx: TenantContext,
    *,
    timezone: str,
    ip: str | None = None,
    user_agent: str | None = None,
) -> CurrentOrganizationOut:
    """Owner-only (`org.manage`): set the organization's IANA zone. The row is locked, so two
    concurrent changes serialize and each audit row records the true previous value. Setting the
    current zone again is a no-op (no audit row)."""
    ctx.require(Perm.ORG_MANAGE)
    if not is_valid_timezone(timezone):
        raise TimezoneInvalidError
    try:
        org = (
            await db.execute(
                select(Organization)
                .where(_live_org(ctx.organization_id))
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
        if org is None:
            raise NotFoundError(ORG_NOT_FOUND_MESSAGE)
        previous = (org.settings or {}).get(TIMEZONE_KEY)
        if previous == timezone:
            out = _current_out(org, ctx)  # before the rollback expires `org`
            await db.rollback()  # releases the row lock
            return out
        org.settings = {**(org.settings or {}), TIMEZONE_KEY: timezone}
        out = _current_out(org, ctx)
        await audit.record(
            db,
            action="org.timezone_changed",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="organization",
            entity_id=ctx.organization_id,
            ip=ip,
            user_agent=user_agent,
            metadata={"from": previous if isinstance(previous, str) else None, "to": timezone},
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return out


async def get_org_timezone(db: AsyncSession, ctx: TenantContext) -> ZoneInfo:
    """The organization's zone for date rules ("today", overdue, day counts). Any member's
    context may ask: the zone is not sensitive, and callers have checked their own permission."""
    ctx.require_any(Perm.APP_ACCESS, Perm.PORTAL_CLIENT, Perm.PORTAL_SUB)
    stored = await db.scalar(select(Organization.settings).where(_live_org(ctx.organization_id)))
    if stored is None:
        raise NotFoundError(ORG_NOT_FOUND_MESSAGE)
    return zone(_stored_timezone(stored))


async def get_org_timezone_for_job(db: AsyncSession, organization_id: UUID) -> ZoneInfo:
    """System function for background jobs (no TenantContext): the zone of one organization,
    the default when it is missing. Never call it from a request."""
    stored = await db.scalar(select(Organization.settings).where(_live_org(organization_id)))
    return zone(_stored_timezone(stored))


async def org_today(db: AsyncSession, ctx: TenantContext, *, now: datetime | None = None) -> date:
    """Today's date in the organization's zone. Pass `now` (timezone-aware) in tests to cross
    midnight deterministically; production callers leave it out."""
    return local_date(now or datetime.now(UTC), await get_org_timezone(db, ctx))


# --- Team directory (pickers) ----------------------------------------------------------------


def _display_name(name: str | None) -> str:
    return (name or "").strip() or UNNAMED_TEAMMATE


async def list_team_members(db: AsyncSession, ctx: TenantContext) -> list[TeamMemberOut]:
    """Every current builder-side member (Owner, Project Manager, Field, Office) of the caller's
    organization: membership id, user id, name and role, sorted by name. Removed members have no
    membership row, so they never appear. No email, ever. Not paginated (bounded by team size)."""
    ctx.require(Perm.APP_ACCESS)
    return await _team(db, ctx.organization_id)


async def get_team_member(
    db: AsyncSession, ctx: TenantContext, user_id: UUID
) -> TeamMemberOut | None:
    """The current teammate with this user id, or None (not a member, removed, a Client or Sub,
    or in another organization). For validating a picked person (salesperson, assignee, team)."""
    ctx.require(Perm.APP_ACCESS)
    found = await _team(db, ctx.organization_id, user_id=user_id)
    return found[0] if found else None


async def lock_team_members(
    db: AsyncSession, ctx: TenantContext, user_ids: Collection[UUID]
) -> set[UUID]:
    """Take `FOR SHARE` on the membership rows of those users that are current teammates of
    `ctx`'s organization (owners first, then by id: the same owner-rows-then-member order as
    `remove_member` and `change_member_role`, so they can't deadlock) and return their user
    ids. A concurrent `remove_member` (which takes `FOR UPDATE` on the row) waits for the
    caller's transaction, and a caller that arrives after a removal has started waits for it
    and no longer sees the row. Callers that also lock projects must call this first (S1-015
    lock order: owner rows, membership, projects), and keep the transaction open until their
    insert commits."""
    ctx.require(Perm.APP_ACCESS)
    if not user_ids:
        return set()
    stmt = (
        select(Membership.user_id)
        .where(
            Membership.organization_id == ctx.organization_id,
            Membership.role.in_([role.value for role in TEAM_ROLES]),
            Membership.user_id.in_(list(user_ids)),
        )
        .order_by(Membership.role != Role.OWNER.value, Membership.id)
        .with_for_update(read=True)
    )
    return set((await db.execute(stmt)).scalars())


async def _team(
    db: AsyncSession, organization_id: UUID, *, user_id: UUID | None = None
) -> list[TeamMemberOut]:
    from app.modules.auth import service as auth  # lazy: auth.service imports this module

    stmt = select(Membership.id, Membership.user_id, Membership.role).where(
        Membership.organization_id == organization_id,
        Membership.role.in_([role.value for role in TEAM_ROLES]),
    )
    if user_id is not None:
        stmt = stmt.where(Membership.user_id == user_id)
    rows = (await db.execute(stmt)).all()
    names = await auth.get_user_names(db, [row.user_id for row in rows])
    members = [
        TeamMemberOut(
            id=row.id,
            user_id=row.user_id,
            name=_display_name(names.get(row.user_id)),
            role=Role(row.role),
        )
        for row in rows
    ]
    members.sort(key=lambda m: (m.name.casefold(), str(m.id)))
    return members


async def get_display_names(
    db: AsyncSession, ctx: TenantContext, user_ids: Collection[UUID]
) -> dict[UUID, str]:
    """Display names for user ids stored on this organization's rows (created_by, assignee,
    salesperson), including former members, so history still shows a name.

    Org-scoped: a name is returned only for a user tied to `ctx.organization_id`, that is a
    current member (any role) or a user this organization's audit trail names (an actor, or a
    removed member). Any other id, including one from another organization or one taken
    straight from a request, is left out, as are unknown ids. Names only, never email. A picked
    person (salesperson, assignee) is still validated with `get_team_member` first."""
    ctx.require_any(Perm.APP_ACCESS, Perm.PORTAL_CLIENT, Perm.PORTAL_SUB)
    from app.modules.auth import service as auth  # lazy: auth.service imports this module

    wanted = set(user_ids)
    if not wanted:
        return {}
    tied = set(
        (
            await db.execute(
                select(Membership.user_id).where(
                    Membership.organization_id == ctx.organization_id,
                    Membership.user_id.in_(wanted),
                )
            )
        ).scalars()
    )
    if wanted - tied:  # former members: only through this organization's audit trail
        tied |= await audit.users_seen_in_organization(db, ctx.organization_id, wanted - tied)
    names = await auth.get_user_names(db, tied)
    return {user_id: _display_name(name) for user_id, name in names.items()}


async def _lock_owners(db: AsyncSession, organization_id: UUID) -> list[UUID]:
    """Lock every owner row of the organization (in id order, so lockers never deadlock)."""
    return list(
        (
            await db.execute(
                select(Membership.id)
                .where(
                    Membership.organization_id == organization_id,
                    Membership.role == Role.OWNER.value,
                )
                .order_by(Membership.id)
                .with_for_update()
            )
        ).scalars()
    )


async def _load_member_for_update(
    db: AsyncSession, ctx: TenantContext, membership_id: UUID
) -> Membership:
    member = (
        await db.execute(
            select(Membership)
            .where(
                Membership.id == membership_id, Membership.organization_id == ctx.organization_id
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if member is None:
        raise NotFoundError(MEMBER_NOT_FOUND_MESSAGE)
    return member


async def _refuse_if_sole_project_manager(
    db: AsyncSession, ctx: TenantContext, user_id: UUID
) -> None:
    """S1-015 AC1-AC3: `SoleProjectManagerError` (409) when `user_id` is the only current Owner
    or Project Manager on a project's team. Locks those projects, so call it inside the open
    transaction, after the owner-row lock."""
    from app.modules.projects import service_people  # lazy: it imports this module

    sole = await service_people.sole_manager_projects(db, ctx, user_id)
    if sole:
        raise SoleProjectManagerError(sole)


async def change_member_role(
    db: AsyncSession, ctx: TenantContext, *, membership_id: UUID, role: Role
) -> None:
    """Change a member's role. The last owner can't be demoted (owner rows are locked first)."""
    ctx.require(Perm.MEMBERS_MANAGE)
    try:
        owners = await _lock_owners(db, ctx.organization_id)
        member = await _load_member_for_update(db, ctx, membership_id)
        previous = Role(member.role)
        if previous == role:
            await db.rollback()
            return
        if previous == Role.OWNER and owners == [member.id]:
            raise LastOwnerError
        if previous in MANAGER_ROLES and role not in MANAGER_ROLES:
            await _refuse_if_sole_project_manager(db, ctx, member.user_id)
        member.role = role.value
        await audit.record(
            db,
            action="membership.role_changed",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="membership",
            entity_id=member.id,
            metadata={"user_id": str(member.user_id), "from": previous.value, "to": role.value},
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise


async def remove_member(db: AsyncSession, ctx: TenantContext, *, membership_id: UUID) -> None:
    """Hard-delete a membership (audited). The last owner can't be removed."""
    ctx.require(Perm.MEMBERS_MANAGE)
    try:
        owners = await _lock_owners(db, ctx.organization_id)
        member = await _load_member_for_update(db, ctx, membership_id)
        if member.role == Role.OWNER.value and owners == [member.id]:
            raise LastOwnerError
        if Role(member.role) in MANAGER_ROLES:
            await _refuse_if_sole_project_manager(db, ctx, member.user_id)
        # S1-015 AC4: they leave every project team in the same transaction, so a member invited
        # back starts with no project memberships.
        from app.modules.projects import service_people  # lazy: it imports this module

        teams_left = await service_people.remove_member_from_all_teams(db, ctx, member.user_id)
        await audit.record(
            db,
            action="membership.removed",
            actor_user_id=ctx.user_id,
            organization_id=ctx.organization_id,
            entity_type="membership",
            entity_id=member.id,
            metadata={
                "user_id": str(member.user_id),
                "role": member.role,
                "project_teams_left": teams_left,
            },
        )
        await db.execute(
            delete(Membership).where(
                Membership.id == member.id, Membership.organization_id == ctx.organization_id
            )
        )
        await db.commit()
    except Exception:
        await db.rollback()
        raise


# --- System functions (no endpoint, no TenantContext) --------------------------------------


async def system_add_member(
    db: AsyncSession, *, organization_id: UUID, user_id: UUID, role: Role
) -> UUID:
    """SYSTEM FUNCTION for seed scripts and tests only: adds a membership with no permission
    check and no audit row. Never call it from a request path, except the local-only e2e fixture
    (app/dev/e2e_fixtures.py, 404 outside APP_ENV=local with DEV_LOGIN).
    Flushes; the caller commits.
    Also deletes any project-team rows left for this (organization, user), so a membership
    that is created again never inherits an old project team (S1-015 AC4 safeguard)."""
    from app.modules.projects import service as projects  # lazy: it imports this module

    await projects.system_delete_team_rows(db, organization_id, user_id)
    membership = Membership(organization_id=organization_id, user_id=user_id, role=role.value)
    db.add(membership)
    await db.flush()
    return membership.id


async def system_organization_is_active(db: AsyncSession, organization_id: UUID) -> bool:
    """SYSTEM FUNCTION (no TenantContext): True when the organization exists and is not
    soft-deleted. For system paths that receive a server-resolved organization id, such as
    `contacts.service.system_get_or_create_by_email`. Reveals nothing beyond existence."""
    stmt = select(Organization.id).where(_live_org(organization_id))
    return (await db.execute(stmt)).scalar_one_or_none() is not None
