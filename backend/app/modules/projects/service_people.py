"""Project people (S1-009): team members and client contacts of a project.

Reads (`get_people`) need a project view permission and go through `require_visible_project`, so
a Field user sees only the people of projects they are on; anything else is a 404. Writes need
`projects.manage` (checked first, so a write without it is a 403), then lock the visible project
row (`FOR UPDATE`): every team or client change on one project runs one at a time, which keeps the
"last Owner or Project Manager" rule (AC4) race-free.

Teammates are validated through `orgs.service.get_team_member` and contacts through the contacts
interface (`get_contact_summaries`, `app.access` only), both scoped to `ctx.organization_id`, so
another organization's ids are never saved. Every add or remove writes an audit row (AC5).

`summaries_for` is called once per page by `get_project`, `list_projects` and `list_active_jobs`.
"""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BusinessRuleError, ErrorDetail, NotFoundError
from app.core.ids import uuid7
from app.core.permissions import Perm, Role
from app.core.tenancy import TenantContext
from app.modules.audit import service as audit
from app.modules.contacts import service as contacts
from app.modules.contacts.schemas import ContactSummary
from app.modules.orgs import service as orgs
from app.modules.projects import service as projects
from app.modules.projects.models import Project, ProjectClient, ProjectStatus, ProjectTeamMember
from app.modules.projects.schemas import PersonRef, ProjectPeopleSummary, ProjectRef
from app.modules.projects.schemas_people import (
    ProjectClientOut,
    ProjectPeopleOut,
    TeamMemberOnProject,
)

FORMER_TEAMMATE = "Former teammate"
MANAGER_ROLES: frozenset[Role] = frozenset({Role.OWNER, Role.PROJECT_MANAGER})
SUMMARY_CHUNK = contacts.MAX_SUMMARY_IDS
ENTITY = "project"
NOT_ON_TEAM = "This person isn't on the project's team."
NOT_A_CLIENT_OF_PROJECT = "This client isn't on the project."


class LastProjectManagerError(BusinessRuleError):
    code = "last_project_manager"
    default_message = (
        "Add another Owner or Project Manager to this project before removing this person."
    )


class ContactNotClientError(BusinessRuleError):
    code = "contact_not_client"
    default_message = "Only contacts of type client can be added as clients."


class NotATeamMemberError(BusinessRuleError):
    code = "not_a_team_member"
    default_message = "Only current members of your team can be added."


# --- Membership guards (S1-015, called by orgs.service) ---------------------------------------


async def _lock_projects_with_member(
    db: AsyncSession, ctx: TenantContext, user_id: UUID, *, live_only: bool
) -> list[ProjectRef]:
    """Lock (`FOR UPDATE`, in id order, the same row lock S1-009's team changes take) every
    project of `ctx`'s organization that has `user_id` on its team. `live_only` skips archived
    projects. Scoped to `ctx.organization_id`, so another organization's projects never appear."""
    stmt = (
        select(Project.id, Project.name, Project.number, Project.status)
        .where(
            Project.organization_id == ctx.organization_id,
            select(ProjectTeamMember.id)
            .where(
                ProjectTeamMember.organization_id == ctx.organization_id,
                ProjectTeamMember.project_id == Project.id,
                ProjectTeamMember.user_id == user_id,
            )
            .exists(),
        )
        .order_by(Project.id)
        .with_for_update(of=Project)
    )
    if live_only:
        stmt = stmt.where(Project.deleted_at.is_(None))
    return [
        ProjectRef(id=row.id, name=row.name, number=row.number, status=ProjectStatus(row.status))
        for row in (await db.execute(stmt)).all()
    ]


async def sole_manager_projects(
    db: AsyncSession, ctx: TenantContext, user_id: UUID
) -> list[ProjectRef]:
    """The live projects whose team has `user_id` as the only current Owner or Project Manager
    (AC1, AC2, AC7). Locks those projects and their team rows, so a concurrent S1-009 team
    change waits and then sees the outcome. The caller (`orgs.service`) holds the owner-row
    lock, which serializes role changes and removals, and keeps the transaction open until it
    commits. Call it only for someone who is currently an Owner or Project Manager."""
    candidates = await _lock_projects_with_member(db, ctx, user_id, live_only=True)
    if not candidates:
        return []
    roles = {m.user_id: m.role for m in await orgs.list_team_members(db, ctx)}
    sole: list[ProjectRef] = []
    for project in candidates:
        team_ids = await projects.list_team_user_ids(db, ctx, project.id, lock=True)
        others = [uid for uid in team_ids if uid != user_id and roles.get(uid) in MANAGER_ROLES]
        if not others:
            sole.append(project)
    return sole


async def remove_member_from_all_teams(db: AsyncSession, ctx: TenantContext, user_id: UUID) -> int:
    """Delete `user_id`'s team rows on every project of `ctx`'s organization (archived ones
    too) and return how many were deleted (AC4). Takes the project row locks first, so a
    concurrent S1-009 team change on those projects waits. A concurrent "add to team" for a
    project the person is not yet on is kept out differently: `add_team_members` and
    `create_project` hold `FOR SHARE` on the membership row (`orgs.lock_team_members`) until
    they commit, and `orgs.remove_member` holds `FOR UPDATE` on that row before calling this, so
    the two serialize. Does not commit; `orgs.remove_member` calls it in the same transaction
    as the membership delete."""
    await _lock_projects_with_member(db, ctx, user_id, live_only=False)
    deleted = (
        await db.execute(
            delete(ProjectTeamMember)
            .where(
                ProjectTeamMember.organization_id == ctx.organization_id,
                ProjectTeamMember.user_id == user_id,
            )
            .returning(ProjectTeamMember.id)
        )
    ).all()
    return len(deleted)


# --- Reads ------------------------------------------------------------------------------------


async def _contact_summaries(
    db: AsyncSession, ctx: TenantContext, contact_ids: Sequence[UUID]
) -> dict[UUID, ContactSummary]:
    """Contact summaries (archived included), read in chunks the contacts interface accepts."""
    ids = list(dict.fromkeys(contact_ids))
    found: dict[UUID, ContactSummary] = {}
    for start in range(0, len(ids), SUMMARY_CHUNK):
        chunk = ids[start : start + SUMMARY_CHUNK]
        found.update(await contacts.get_contact_summaries(db, ctx, chunk))
    return found


def _client_sort_key(client: ProjectClientOut) -> tuple[str, str]:
    return (client.display_name.casefold(), str(client.contact_id))


async def _people(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> ProjectPeopleOut:
    """The project's people. The caller has already checked the project is visible."""
    team_ids = await projects.list_team_user_ids(db, ctx, project_id)
    current = {m.user_id: m for m in await orgs.list_team_members(db, ctx)}
    former_names = await orgs.get_display_names(
        db, ctx, [user_id for user_id in team_ids if user_id not in current]
    )
    team: list[TeamMemberOnProject] = []
    for user_id in team_ids:
        member = current.get(user_id)
        if member is not None:
            team.append(
                TeamMemberOnProject(
                    user_id=user_id, name=member.name, role=member.role, is_former_member=False
                )
            )
        else:
            team.append(
                TeamMemberOnProject(
                    user_id=user_id,
                    name=former_names.get(user_id, FORMER_TEAMMATE),
                    role=None,
                    is_former_member=True,
                )
            )
    team.sort(key=lambda m: (m.is_former_member, m.name.casefold(), str(m.user_id)))

    contact_ids = list(
        (
            await db.execute(
                select(ProjectClient.contact_id)
                .where(
                    ProjectClient.organization_id == ctx.organization_id,
                    ProjectClient.project_id == project_id,
                )
                .order_by(ProjectClient.created_at, ProjectClient.id)
            )
        ).scalars()
    )
    summaries = await _contact_summaries(db, ctx, contact_ids)
    full_details = ctx.has(Perm.CONTACTS_MANAGE)  # AC7: Field sees name and phone only
    clients: list[ProjectClientOut] = []
    for contact_id in contact_ids:
        summary = summaries.get(contact_id)
        if summary is None:  # cannot happen (FK, same organization)
            continue
        data: dict[str, Any] = {
            "contact_id": contact_id,
            "display_name": summary.display_name,
            "phone": summary.phone,
            "is_archived": summary.archived,
        }
        if full_details:
            data["company"] = summary.company
            data["email"] = summary.email
        clients.append(ProjectClientOut(**data))
    clients.sort(key=_client_sort_key)
    return ProjectPeopleOut(team=team, clients=clients)


async def get_people(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> ProjectPeopleOut:
    """The team and clients of a project the caller may see; otherwise `NotFoundError`."""
    ctx.require_any(*projects.VIEW_PERMS)
    await projects.require_visible_project(db, ctx, project_id)
    return await _people(db, ctx, project_id)


async def summaries_for(
    db: AsyncSession, ctx: TenantContext, project_ids: Sequence[UUID]
) -> dict[UUID, ProjectPeopleSummary]:
    """One summary per id in `project_ids`: team names and client names (archived contacts
    included, AC9). Scoped to `ctx.organization_id`; callers pass only ids they already checked
    are visible."""
    ids = list(dict.fromkeys(project_ids))
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(ProjectTeamMember.project_id, ProjectTeamMember.user_id)
            .where(
                ProjectTeamMember.organization_id == ctx.organization_id,
                ProjectTeamMember.project_id.in_(ids),
            )
            .order_by(ProjectTeamMember.created_at, ProjectTeamMember.id)
        )
    ).all()
    names = await orgs.get_display_names(db, ctx, {user_id for _, user_id in rows})
    teams: dict[UUID, list[PersonRef]] = {project_id: [] for project_id in ids}
    for project_id, user_id in rows:
        teams[project_id].append(PersonRef(id=user_id, name=names.get(user_id, FORMER_TEAMMATE)))

    client_rows = (
        await db.execute(
            select(ProjectClient.project_id, ProjectClient.contact_id)
            .where(
                ProjectClient.organization_id == ctx.organization_id,
                ProjectClient.project_id.in_(ids),
            )
            .order_by(ProjectClient.created_at, ProjectClient.id)
        )
    ).all()
    summaries = await _contact_summaries(db, ctx, [contact_id for _, contact_id in client_rows])
    clients: dict[UUID, list[str]] = {project_id: [] for project_id in ids}
    for project_id, contact_id in client_rows:
        summary = summaries.get(contact_id)
        if summary is not None:
            clients[project_id].append(summary.display_name)
    return {
        project_id: ProjectPeopleSummary(
            team=sorted(team, key=lambda p: (p.name.casefold(), str(p.id))),
            client_names=sorted(clients[project_id], key=str.casefold),
        )
        for project_id, team in teams.items()
    }


# --- Writes -----------------------------------------------------------------------------------


async def _lock_visible_project(db: AsyncSession, ctx: TenantContext, project_id: UUID) -> None:
    """Lock the visible project row (`FOR UPDATE`) so changes to one project's people run one at
    a time; `NotFoundError` when the caller can't see it."""
    found = (
        await db.execute(
            select(Project.id)
            .where(Project.id == project_id, projects.visible_projects_clause(ctx))
            .with_for_update(of=Project)
        )
    ).scalar_one_or_none()
    if found is None:
        raise NotFoundError(projects.PROJECT_NOT_FOUND)


async def _audit(
    db: AsyncSession,
    ctx: TenantContext,
    action: str,
    project_id: UUID,
    metadata: dict[str, Any],
    ip: str | None,
    user_agent: str | None,
) -> None:
    await audit.record(
        db,
        action=action,
        actor_user_id=ctx.user_id,
        organization_id=ctx.organization_id,
        entity_type=ENTITY,
        entity_id=project_id,
        ip=ip,
        user_agent=user_agent,
        metadata=metadata,
    )


async def add_team_members(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    user_ids: Sequence[UUID],
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> ProjectPeopleOut:
    """`projects.manage`. Add current teammates to the project's team. Anyone already on it is
    skipped silently (AC1). Any id that is not a current builder-side member of the caller's
    organization (another organization's user, a Client or Sub, a removed member) is a 422
    `not_a_team_member` and nothing is saved. One audit row per person actually added."""
    ctx.require(Perm.PROJECTS_MANAGE)
    try:
        wanted = list(dict.fromkeys(user_ids))
        # Membership rows first (FOR SHARE), then the project row: the order
        # `orgs.remove_member` uses (owner rows, membership, projects). A concurrent removal
        # of a picked person then either finishes first (422 here) or waits for this commit
        # and deletes the row added here.
        current = await orgs.lock_team_members(db, ctx, wanted)
        await _lock_visible_project(db, ctx, project_id)
        for index, user_id in enumerate(wanted):
            if user_id not in current:
                raise NotATeamMemberError(
                    details=[
                        ErrorDetail(
                            field=f"body.user_ids.{index}",
                            code=NotATeamMemberError.code,
                            message=NotATeamMemberError.default_message,
                        )
                    ]
                )
        added = await projects.add_team_member_rows(db, ctx, project_id, wanted, commit=False)
        for user_id in added:
            await _audit(
                db,
                ctx,
                "project.team_member_added",
                project_id,
                {"user_id": str(user_id)},
                ip,
                user_agent,
            )
        await db.flush()
        out = await _people(db, ctx, project_id)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return out


async def remove_team_member(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    user_id: UUID,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> ProjectPeopleOut:
    """`projects.manage`. Remove one person from the team; they lose access at once (a Field
    user then gets 404 on the project). Someone not on this project's team is a 404. Removing the
    only remaining current Owner or Project Manager is a 422 `last_project_manager` (AC4);
    former members and other roles never count as managers."""
    ctx.require(Perm.PROJECTS_MANAGE)
    try:
        await _lock_visible_project(db, ctx, project_id)
        team_ids = await projects.list_team_user_ids(db, ctx, project_id, lock=True)
        if user_id not in team_ids:
            raise NotFoundError(NOT_ON_TEAM)
        roles = {m.user_id: m.role for m in await orgs.list_team_members(db, ctx)}
        managers = [uid for uid in team_ids if roles.get(uid) in MANAGER_ROLES]
        if managers == [user_id]:
            raise LastProjectManagerError
        await projects.remove_team_member_row(db, ctx, project_id, user_id, commit=False)
        await _audit(
            db,
            ctx,
            "project.team_member_removed",
            project_id,
            {"user_id": str(user_id)},
            ip,
            user_agent,
        )
        await db.flush()
        out = await _people(db, ctx, project_id)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return out


async def add_client(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    contact_id: UUID,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> ProjectPeopleOut:
    """`projects.manage`. Link a client contact to the project. A contact of another
    organization (or none) is a 404; an archived one a 422 `contact_archived`; a sub or vendor a
    422 `contact_not_client`. Linking it again changes nothing (no error, no audit row). No email
    is sent and the contact gets no access (portal invitations arrive with M13)."""
    ctx.require(Perm.PROJECTS_MANAGE)
    try:
        await _lock_visible_project(db, ctx, project_id)
        summary = (await contacts.get_contact_summaries(db, ctx, [contact_id])).get(contact_id)
        if summary is None:
            raise NotFoundError("Contact not found.")
        if summary.archived:
            raise contacts.ContactArchivedError
        if summary.type != "client":
            raise ContactNotClientError(
                details=[
                    ErrorDetail(
                        field="body.contact_id",
                        code=ContactNotClientError.code,
                        message=ContactNotClientError.default_message,
                    )
                ]
            )
        inserted = await db.scalar(
            pg_insert(ProjectClient)
            .values(
                id=uuid7(),
                organization_id=ctx.organization_id,
                project_id=project_id,
                contact_id=contact_id,
                added_by_user_id=ctx.user_id,
            )
            .on_conflict_do_nothing(
                constraint="uq_project_clients_organization_id_project_id_contact_id"
            )
            .returning(ProjectClient.id)
        )
        if inserted is not None:
            await _audit(
                db,
                ctx,
                "project.client_added",
                project_id,
                {"contact_id": str(contact_id)},
                ip,
                user_agent,
            )
            await db.flush()
        out = await _people(db, ctx, project_id)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return out


async def remove_client(
    db: AsyncSession,
    ctx: TenantContext,
    project_id: UUID,
    contact_id: UUID,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> ProjectPeopleOut:
    """`projects.manage`. Unlink a client (the link row is deleted, the contact stays). A contact
    not linked to this project is a 404."""
    ctx.require(Perm.PROJECTS_MANAGE)
    try:
        await _lock_visible_project(db, ctx, project_id)
        removed = await db.scalar(
            delete(ProjectClient)
            .where(
                ProjectClient.organization_id == ctx.organization_id,
                ProjectClient.project_id == project_id,
                ProjectClient.contact_id == contact_id,
            )
            .returning(ProjectClient.id)
        )
        if removed is None:
            raise NotFoundError(NOT_A_CLIENT_OF_PROJECT)
        await _audit(
            db,
            ctx,
            "project.client_removed",
            project_id,
            {"contact_id": str(contact_id)},
            ip,
            user_agent,
        )
        await db.flush()
        out = await _people(db, ctx, project_id)
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return out
